import { afterEach, describe, expect, it, vi } from "vitest";
import { canvasScale, hasVisiblePixels, DESTROY_WAIT_MS, type Engine, MAX_PAGE_AREA, MAX_PAGE_WIDTH, MAX_PAGES, pageFits, renderOriginalPages } from "./original-pages";

// A fake pdf.js: records teardown, and lets a test decide when (or whether) a page render settles.
function fake(options: { pages?: number; width?: number; height?: number; render?: "never" | "ok" } = {}) {
  const log = { terminated: 0, workerDestroyed: 0, taskDestroyed: 0, cancelled: 0, rendered: 0 };
  let release: () => void = () => undefined;
  const engine: Engine = {
    Worker: class { terminate() { log.terminated++; } } as never,
    PDFWorker: class { destroy() { log.workerDestroyed++; } } as never,
    getDocument: () => ({
      promise: Promise.resolve({
        numPages: options.pages ?? 1,
        getPage: async () => ({
          getViewport: ({ scale }: { scale: number }) => ({ width: (options.width ?? 612) * scale, height: (options.height ?? 792) * scale }),
          render: () => ({
            promise: options.render === "never" ? new Promise<void>(() => undefined) : Promise.resolve().then(() => { log.rendered++; release(); }),
            cancel: () => { log.cancelled++; },
          }),
          cleanup: () => undefined,
        }),
      }),
      destroy: async () => { log.taskDestroyed++; },
    }),
  };
  return { engine, log };
}

const canvases: unknown[] = [];
function stubDom() {
  canvases.length = 0;
  vi.stubGlobal("document", { createElement: () => { const c = { width: 0, height: 0, className: "", setAttribute() {}, getContext: () => ({ getImageData: () => ({ data: new Uint8ClampedArray([0, 0, 0, 255]) }) }) }; canvases.push(c); return c; } });
}
const container = () => ({ clientWidth: 600, replaceChildren() {}, append() {} }) as unknown as HTMLElement;
afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

describe("bounded in-page PDF view (spec 078)", () => {
  it("never appends an old canvas when render resolves and abort/replacement happen in the same turn", async () => {
    stubDom();
    const state = fake();
    let entered!: () => void;
    const ready = new Promise<void>(resolve => { entered = resolve; });
    let finish!: () => void;
    const pending = new Promise<void>(resolve => { finish = resolve; });
    const original = state.engine.getDocument;
    state.engine.getDocument = options => {
      const task = original(options);
      task.promise = task.promise.then(doc => ({ ...doc, getPage: async (number: number) => {
        const page = await doc.getPage(number);
        return { ...page, render: () => { entered(); return { promise: pending, cancel() {} }; } };
      } }));
      return task;
    };
    const contents: unknown[] = [];
    const host = { clientWidth: 600, replaceChildren: () => { contents.length = 0; }, append: (value: unknown) => contents.push(value) } as unknown as HTMLElement;
    const control = new AbortController();
    const ending = renderOriginalPages(new Uint8Array([1]), host, control.signal, state.engine).then(() => null, error => error);
    await ready;
    finish();
    control.abort();
    contents.splice(0, contents.length, "replacement view");
    expect(await ending).toMatchObject({ name: "AbortError" });
    expect(contents).toEqual(["replacement view"]);
    expect(state.log.terminated).toBe(1);
  });
  it("clears page one if the following rendered page has no visible content", async () => {
    let reads = 0;
    vi.stubGlobal("document", { createElement: () => ({ width: 0, height: 0, setAttribute() {}, getContext: () => ({ getImageData: () => ({ data: new Uint8ClampedArray(++reads === 1 ? [0, 0, 0, 255] : [255, 255, 255, 255]) }) }) }) });
    const contents: unknown[] = [];
    const append = vi.fn((value: unknown) => contents.push(value));
    const host = { clientWidth: 600, append, replaceChildren: () => { contents.length = 0; } } as unknown as HTMLElement;
    const state = fake({ pages: 2 });
    await expect(renderOriginalPages(new Uint8Array([1]), host, new AbortController().signal, state.engine)).rejects.toThrow("no visible rendered content");
    expect(append).toHaveBeenCalledTimes(1);
    expect(contents).toHaveLength(0);
    expect(state.log.terminated).toBe(1);
  });

  it("distinguishes transparent/near-white pixels from composited visible colour without claiming readability", () => {
    for (const rgba of [[0, 0, 0, 0], [255, 255, 255, 255], [252, 252, 252, 255], [0, 0, 0, 5]])
      expect(hasVisiblePixels(new Uint8ClampedArray(rgba))).toBe(false);
    for (const rgba of [[0, 0, 0, 255], [255, 0, 255, 255], [240, 240, 240, 255]])
      expect(hasVisiblePixels(new Uint8ClampedArray(rgba))).toBe(true);
  });
  it("refuses no-page or wholly white output, clears partial pages and tears down the worker", async () => {
    stubDom();
    const empty = fake({ pages: 0 });
    await expect(renderOriginalPages(new Uint8Array([1]), container(), new AbortController().signal, empty.engine)).rejects.toThrow("no drawable pages");
    expect(empty.log.terminated).toBe(1);
    const host = { clientWidth: 600, replaceChildren: vi.fn(), append: vi.fn() } as unknown as HTMLElement;
    const white = fake();
    vi.stubGlobal("document", { createElement: () => ({ width: 0, height: 0, setAttribute() {}, getContext: () => ({ getImageData: () => ({ data: new Uint8ClampedArray([255, 255, 255, 255]) }) }) }) });
    await expect(renderOriginalPages(new Uint8Array([1]), host, new AbortController().signal, white.engine)).rejects.toThrow("no visible rendered content");
    expect(host.append).not.toHaveBeenCalled();
    expect(white.log.terminated).toBe(1);
    expect(white.log.taskDestroyed).toBe(1);
  });
  it("refuses unreadable canvas evidence and still releases the worker", async () => {
    stubDom();
    const state = fake();
    vi.stubGlobal("document", { createElement: () => ({ width: 0, height: 0, setAttribute() {}, getContext: () => ({ getImageData: () => { throw new Error("read failed"); } }) }) });
    await expect(renderOriginalPages(new Uint8Array([1]), container(), new AbortController().signal, state.engine)).rejects.toThrow("read failed");
    expect(state.log.terminated).toBe(1);
  });

  it("bounds a stalled engine import and never creates a late worker", async () => {
    stubDom();
    vi.useFakeTimers();
    const { engine, log } = fake();
    let release!: (engine: Engine) => void;
    const loader = vi.fn(() => new Promise<Engine>(resolve => { release = resolve; }));
    const settled: unknown[] = [];
    const running = renderOriginalPages(new Uint8Array([1]), container(), new AbortController().signal, undefined, 100, loader).catch(error => { settled.push(error); });
    await vi.advanceTimersByTimeAsync(101);
    const bounded = settled.length;
    release(engine);
    await running;
    vi.useRealTimers();
    expect(bounded).toBe(1);
    expect(settled[0]).toBeInstanceOf(Error);
    expect(log.taskDestroyed).toBe(0);
    expect(log.terminated).toBe(0);
  });
  it("aborts a pending engine import without creating workers when it later resolves", async () => {
    stubDom();
    const { engine, log } = fake();
    let release!: (engine: Engine) => void;
    const control = new AbortController();
    const settled: unknown[] = [];
    const running = renderOriginalPages(new Uint8Array([1]), container(), control.signal, undefined, 1000, () => new Promise<Engine>(resolve => { release = resolve; })).catch(error => { settled.push(error); });
    control.abort();
    await new Promise(resolve => setTimeout(resolve, 0));
    const cancelled = settled.length;
    release(engine);
    await running;
    expect(cancelled).toBe(1);
    expect(settled[0]).toMatchObject({ name: "AbortError" });
    expect(log.taskDestroyed).toBe(0);
    expect(log.terminated).toBe(0);
  });

  it("draws at most 3 pages and tears the worker and task down when it is done", async () => {
    stubDom();
    const { engine, log } = fake({ pages: 9 });
    const result = await renderOriginalPages(new Uint8Array([1]), container(), new AbortController().signal, engine);
    expect(result).toEqual({ pages: 9, shown: MAX_PAGES });
    expect(canvases).toHaveLength(MAX_PAGES);
    expect(log.workerDestroyed).toBe(1);
    expect(log.terminated).toBe(1);
    expect(log.taskDestroyed).toBe(1);
  });
  it("Hide mid-render aborts: the render is cancelled, the task destroyed and the worker terminated", async () => {
    stubDom();
    const { engine, log } = fake({ render: "never" });
    const control = new AbortController();
    const running = renderOriginalPages(new Uint8Array([1]), container(), control.signal, engine);
    await new Promise(r => setTimeout(r, 0));
    control.abort();
    await expect(running).rejects.toMatchObject({ name: "AbortError" });
    expect(log.cancelled).toBe(1);
    expect(log.taskDestroyed).toBe(1);
    expect(log.workerDestroyed).toBe(1);
    expect(log.terminated).toBe(1);
  });
  it("switching document or unmounting (both abort the same signal) terminates the thread exactly once, even if aborted twice", async () => {
    stubDom();
    const { engine, log } = fake({ render: "never" });
    const control = new AbortController();
    const running = renderOriginalPages(new Uint8Array([1]), container(), control.signal, engine);
    await new Promise(r => setTimeout(r, 0));
    control.abort();
    control.abort();
    await expect(running).rejects.toMatchObject({ name: "AbortError" });
    expect(log.terminated).toBe(1);
  });
  it("a synchronous getDocument failure, or a PDFWorker that cannot be built, still terminates the thread", async () => {
    stubDom();
    const { engine, log } = fake();
    await expect(renderOriginalPages(new Uint8Array([1]), container(), new AbortController().signal, { ...engine, getDocument: () => { throw new Error("boom"); } })).rejects.toThrow("boom");
    expect(log.terminated).toBe(1);
    expect(log.workerDestroyed).toBe(1);
    const second = fake();
    await expect(renderOriginalPages(new Uint8Array([1]), container(), new AbortController().signal, { ...second.engine, PDFWorker: class { constructor() { throw new Error("no worker"); } } as never })).rejects.toThrow("no worker");
    expect(second.log.terminated).toBe(1);
  });
  it("waits at most a bounded moment for destroy() before terminating, and never builds anything for an aborted signal", async () => {
    stubDom();
    vi.useFakeTimers();
    const { engine, log } = fake({ render: "never" });
    const hung = { ...engine, getDocument: (o: Record<string, unknown>) => ({ ...engine.getDocument(o), destroy: () => new Promise(() => undefined) }) };
    const control = new AbortController();
    const running = renderOriginalPages(new Uint8Array([1]), container(), control.signal, hung);
    const outcome = expect(running).rejects.toMatchObject({ name: "AbortError" });
    await vi.advanceTimersByTimeAsync(10);
    control.abort();
    await vi.advanceTimersByTimeAsync(10);
    expect(log.terminated).toBe(0); // still waiting for destroy()
    await vi.advanceTimersByTimeAsync(DESTROY_WAIT_MS + 1);
    await outcome;
    expect(log.terminated).toBe(1);
    vi.useRealTimers();
    const aborted = new AbortController();
    aborted.abort();
    const second = fake();
    await expect(renderOriginalPages(new Uint8Array([1]), container(), aborted.signal, second.engine)).rejects.toMatchObject({ name: "AbortError" });
    expect(second.log.terminated).toBe(0);
  });
  it("a render that never finishes is stopped by the time limit with a visible error", async () => {
    stubDom();
    vi.useFakeTimers();
    const { engine, log } = fake({ render: "never" });
    const running = renderOriginalPages(new Uint8Array([1]), container(), new AbortController().signal, engine, 5000);
    const outcome = expect(running).rejects.toThrow("too long");
    await vi.advanceTimersByTimeAsync(5001);
    await outcome;
    expect(log.workerDestroyed).toBe(1);
    expect(log.terminated).toBe(1);
    expect(log.taskDestroyed).toBe(1);
  });
  it("an already aborted signal starts nothing that keeps running", async () => {
    stubDom();
    const { engine, log } = fake();
    const control = new AbortController();
    control.abort();
    await expect(renderOriginalPages(new Uint8Array([1]), container(), control.signal, engine)).rejects.toMatchObject({ name: "AbortError" });
    expect(log.terminated).toBe(0); // nothing was created
  });
  it("refuses very tall, very narrow and non-finite pages instead of drawing a distorted or huge canvas", async () => {
    expect(pageFits(612, 792, 0.98)).toBe(true);
    expect(pageFits(10, 10000, 0.5)).toBe(false);
    expect(pageFits(10000, 10, 0.5)).toBe(false);
    expect(pageFits(Number.NaN, 792, 1)).toBe(false);
    expect(pageFits(612, 792, 100)).toBe(false);
    for (const [w, h] of [[3024, 4032], [4032, 3024], [612, 6000], [2384, 3370], [4000, 4000]]) // photo, long export, A0
      expect(pageFits(w, h, canvasScale(w, h, 390, 1)), `${w}x${h}`).toBe(true);
    expect(pageFits(4001, 4001, 0.5)).toBe(false); // area above what the pixel budget allows at the minimum scale
    expect(pageFits(MAX_PAGE_WIDTH + 1, 600, 0.5)).toBe(false); // too wide to stay legible once shrunk to the view
    expect(4000 * 4000).toBe(MAX_PAGE_AREA);
    expect(pageFits(100000, 100000, 0.012)).toBe(false); // refused by size, before downscaling can hide it
    // Never below half a canvas pixel per point, even on a narrow screen, and never above the pixel budget.
    expect(canvasScale(2384, 3370, 300, 1)).toBeCloseTo(0.5, 2);
    expect(canvasScale(4000, 4000, 300, 1)).toBe(0.5);
    expect(canvasScale(612, 792, 600, 1)).toBeCloseTo(600 / 612, 5);
    stubDom();
    const { engine, log } = fake({ width: 10, height: 10000 });
    await expect(renderOriginalPages(new Uint8Array([1]), container(), new AbortController().signal, engine)).rejects.toThrow("cannot be drawn");
    expect(canvases).toHaveLength(0);
    expect(log.workerDestroyed).toBe(1);
    expect(log.terminated).toBe(1);
  });
});
