// Single source of truth for browser recordings, imported by both synthetic Playwright configs.
// Video and interactive trace are always on (passing and failing tests); screenshots keep their old setting (off here,
// the specs write their own PNGs). Output stays outside Git: the private root is BUTLER_RECORDINGS_DIR, default
// ~/Movies/Butler Playwright. The layout must match scripts/recording.py (which the shell entry points use).
import type { ReporterDescription } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { chmodSync, existsSync, mkdirSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

const env = process.env;
const stamp = () => new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");
const safe = (value: string, pattern: RegExp, fallback: string) => (pattern.test(value) ? value : fallback);

function commit(): string {
  const given = env.BUTLER_RECORDING_SHA ?? "";
  if (/^[0-9a-f]{40}$/.test(given)) return given;
  try {
    const head = execFileSync("git", ["rev-parse", "HEAD"], { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }).trim();
    return /^[0-9a-f]{40}$/.test(head) ? head : "unknown-sha";
  } catch { return "unknown-sha"; }
}

function root(): string {
  if (env.BUTLER_RECORDINGS_DIR) return env.BUTLER_RECORDINGS_DIR.replace(/^~(?=$|\/)/, homedir());
  if (env.GITHUB_ACTIONS === "true" && env.RUNNER_TEMP) return join(env.RUNNER_TEMP, "butler-recordings");
  return join(homedir(), "Movies", "Butler Playwright");
}

function privateDir(path: string): string {
  mkdirSync(path, { recursive: true, mode: 0o700 });
  try { chmodSync(path, 0o700); } catch { /* A container bind mount may not allow it; the host root is already private. */ }
  return path;
}

/** One folder per run + exact commit (+ attempt in CI). Fixed once per process tree through the environment. */
export function recordingRunDir(): string {
  if (!env.BUTLER_RECORDING_RUN_DIR) {
    const sha = commit(), run = env.GITHUB_RUN_ID ?? "";
    env.BUTLER_RECORDING_RUN_DIR = /^\d+$/.test(run)
      ? join(root(), "github-ci", sha, `${run}-${safe(env.GITHUB_RUN_ATTEMPT ?? "", /^\d+$/, "1")}`)
      : join(root(), "local", sha, `${stamp()}-${process.pid}`);
  }
  return privateDir(env.BUTLER_RECORDING_RUN_DIR);
}

/** Every Playwright invocation gets its own folder: Playwright empties its output directory at start. */
export function recordingInvocationDir(config: string): string {
  const run = recordingRunDir();
  env.BUTLER_RECORDING_INVOCATION ??= `${stamp()}-${config}-${process.pid}`;
  const dir = privateDir(join(run, safe(env.BUTLER_RECORDING_INVOCATION, /^[\w.-]+$/, `invocation-${process.pid}`)));
  const note = join(dir, "invocation.json");
  if (!existsSync(note)) {
    writeFileSync(note, JSON.stringify({
      schema_version: 1, config, argv: process.argv.slice(2),
      lane: env.BUTLER_RECORDING_LANE ?? "unspecified", environment: env.BUTLER_RECORDING_ENV ?? "synthetic",
      spec: env.BUTLER_RECORDING_SPEC ?? "", gate: env.BUTLER_RECORDING_GATE ?? "", viewport: { width: 1280, height: 720 },
    }, null, 2));
  }
  return dir;
}

export const recordingUse = { trace: "on", video: "on", screenshot: "off", viewport: { width: 1280, height: 720 } } as const;

export function recording(config: string) {
  const dir = recordingInvocationDir(config);
  return {
    outputDir: join(dir, "test-results"),
    // A command-line --reporter / --output (the Mini harness uses both) still overrides these.
    reporter: [["line"], ["json", { outputFile: join(dir, "report.json") }]] as ReporterDescription[],
    use: recordingUse,
  };
}
