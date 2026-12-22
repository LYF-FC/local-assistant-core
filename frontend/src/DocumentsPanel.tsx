import { readSearchSource, SearchDenied, type SourceTarget } from "./record-search";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import type { Session } from "./api";
import * as api from "./documents-api";
import InvoicePanel from "./InvoicePanel";
import InvoiceOneScreen from "./InvoiceOneScreen";
import OriginalFilingPanel from "./OriginalFilingPanel";
import OcrJobsPanel from "./OcrJobsPanel";
import type {DraftSetup} from "./invoice-draft";
import {EmailImportPanel,EmailProvenancePanel} from "./EmailPanels";
import OriginalPages from "./OriginalPages";
import {originalPackage} from "./original-package";
import {collectHistory,historyPackage} from "./history-export";
import {attemptsNeedConfirmation,extractionBadge,extractionExplanation} from "./pdf-extraction";

const COPY_LIMITS="Downloaded originals and JSON are unmanaged copies; forgetting cannot remove earlier backups or these files.";
function saveBlob(blob:Blob,name:string) {
  const url=URL.createObjectURL(blob),a=document.createElement("a"); a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),0);
}
function Editor({row,mode,busy,conflict,onSave}:{row:api.Document|null;mode:"upload"|"correct"|"replace";busy:boolean;conflict:boolean;onSave:(v:object)=>void}) {
  const [title,setTitle]=useState(row?.title??""),[source,setSource]=useState(row?.source_reference??"Manual upload"),[reviewed,setReviewed]=useState(row?.reviewed??false),[file,setFile]=useState<File|null>(null);
  const [ingestKey]=useState(()=>crypto.randomUUID());
  return <form aria-label={mode==="upload"?"Upload document form":mode==="correct"?"Correct document form":"Replace document form"} onSubmit={(e:FormEvent)=>{e.preventDefault();onSave(mode==="correct"?{title,source_reference:source,reviewed}:{file,...(mode==="upload"?{title,source_reference:source,ingest_key:ingestKey}:{})});}}><fieldset disabled={busy||conflict}>
    <legend>{mode==="upload"?"Upload document":mode==="replace"?"Replace original (resets review)":"Correct metadata and review"}</legend>
    {mode!=="replace"&&<><label>Document title<input aria-label="Document title" maxLength={160} value={title} onChange={e=>setTitle(e.target.value)} required/></label><label>Document source<input aria-label="Document source" maxLength={512} value={source} onChange={e=>setSource(e.target.value)} required/></label></>}
    {mode!=="correct"?<label>Original file<input aria-label="Original file" type="file" accept=".txt,.md,.pdf" required onChange={e=>setFile(e.target.files?.[0]??null)}/></label>:<label className="reminder-toggle"><input type="checkbox" disabled={row?.extraction!==undefined&&row.extraction.status!=="ready"} checked={reviewed} onChange={e=>setReviewed(e.target.checked)}/>I reviewed this text against its source; this is not independent verification.</label>}
    <button type="submit">{busy?"Saving…":"Save document"}</button></fieldset></form>;
}
// The spec 081 one-screen invoice review is a synthetic prototype: it exists only in a build that asks for it.
const PROTOTYPE=import.meta.env.VITE_BUTLER_INVOICE_PROTOTYPE==="1";
// Spec 082: the prototype replays its sample draft unless a build also asks for the local draft endpoint.
const LOCAL_DRAFT=import.meta.env.VITE_BUTLER_INVOICE_LOCAL_DRAFT==="1";
export default function DocumentsPanel({session,onUnauthorized,initialDocument,initialScope,initialSourceTarget,initialIdentity,invoicePrototype=PROTOTYPE,invoiceDraft,invoiceLocalDraft=LOCAL_DRAFT}:{invoiceLocalDraft?:boolean;invoicePrototype?:boolean;invoiceDraft?:DraftSetup;session:Session;onUnauthorized:()=>void;initialDocument?:api.Document;initialScope?:api.Scope;initialSourceTarget?:SourceTarget;initialIdentity?:api.DocumentIdentity}) {
  const scopes=session.user.scopes.filter((s):s is api.Scope=>Object.hasOwn(api.documentScopes,s));
  const searchTarget=useRef(initialSourceTarget?.kind==="document"&&scopes.includes(initialSourceTarget.scope)?initialSourceTarget:undefined);
  const identityTarget=useRef(initialIdentity&&scopes.includes(initialIdentity.scope)?initialIdentity:undefined);
  const [filters,setFilters]=useState<api.Filters>({scope:searchTarget.current?.scope??identityTarget.current?.scope??initialDocument?.scope??(initialScope&&scopes.includes(initialScope)?initialScope:scopes[0]??"household_shared"),reviewed_only:false,search:"",after:null});
  const [search,setSearch]=useState(""),[page,setPage]=useState<api.Page|null>(null),[row,setRow]=useState<api.Document|null>(null),[editor,setEditor]=useState<"upload"|"correct"|"replace"|null>(null),[history,setHistory]=useState<api.History|null>(null),[excerpt,setExcerpt]=useState<api.Excerpt|null>(null);
  const [start,setStart]=useState(1),[end,setEnd]=useState(1),[ack,setAck]=useState(false),[forget,setForget]=useState(false),[busy,setBusy]=useState(false),[conflict,setConflict]=useState(false),[error,setError]=useState(""),[notice,setNotice]=useState("");
  const [emailImport,setEmailImport]=useState(false),[pages,setPages]=useState<Uint8Array|null>(null),[retryOk,setRetryOk]=useState(false);
  const [archive,setArchive]=useState<api.ArchiveState|null>(null),[oneScreen,setOneScreen]=useState(false);
  // The drawn original and the "worker is back" confirmation belong to one document revision: any change of the open row clears them.
  useEffect(()=>{setPages(null);setRetryOk(false);},[row?.id,row?.revision]);
  const initialTarget=useRef(initialDocument),initialFilters=useRef(filters);
  const active=useRef<AbortController|null>(null),epoch=useRef(0);
  // A save or a forget reloads the library; its notice is kept here and shown once the reload has started.
  const reloadNotice=useRef("");
  // A saved document stays selected: it is read again after the reload, and focus goes to its next action.
  const reselect=useRef<api.Document|null>(null),focusSaved=useRef(false),selected=useRef<HTMLElement>(null);
  const viewButton=useRef<HTMLButtonElement>(null);
  function reloadWith(message:string,keep?:api.Document){reloadNotice.current=message;reselect.current=keep??null;focusSaved.current=!!keep;refresh();}
  // List-only reload after an email import or an extraction. It has its own controller: the import panel and its result stay open, and
  // opening the imported document (which aborts `run`) does not cancel it.
  const listRefresh=useRef<AbortController|null>(null);
  const refreshFailed="The document list could not be refreshed and may be out of date. Use Reload documents.";
  // Everything that clears the library also drops a list re-read in flight, so it cannot put the list back.
  function clear(){listRefresh.current?.abort();setPages(null);setRetryOk(false);setEmailImport(false);setArchive(null);setPage(null);setRow(null);setEditor(null);setHistory(null);setExcerpt(null);setAck(false);setForget(false);setConflict(false);setNotice("");}
  async function run<T>(operation:(signal:AbortSignal)=>Promise<T>,accept:(v:T)=>void){
    active.current?.abort();const c=new AbortController();active.current=c;const generation=++epoch.current;setBusy(true);setError("");setNotice("");setArchive(null);
    try{const result=await operation(c.signal);if(!c.signal.aborted&&epoch.current===generation)accept(result);}
    catch(e){if(c.signal.aborted||epoch.current!==generation)return;if(e instanceof api.DocumentError&&[401,403,404,410].includes(e.status)){clear();setSearch("");if(e.status===401)onUnauthorized();}else if(e instanceof api.DocumentError&&e.status===409){setConflict(true);setHistory(null);setExcerpt(null);setAck(false);setForget(false);}else{setPage(null);setHistory(null);setExcerpt(null);setAck(false);}setError(e instanceof api.DocumentError||e instanceof api.FileChoiceError?e.message:"Documents are unavailable or the selected file is invalid. Reload before repeating a change.");}
    finally{if(!c.signal.aborted&&epoch.current===generation)setBusy(false);}
  }
  function refreshList(){
    listRefresh.current?.abort();const c=new AbortController();listRefresh.current=c;
    api.list(filters,session.csrfToken,c.signal).then(v=>{if(!c.signal.aborted){setPage(v);setError(message=>message===refreshFailed?"":message);}}).catch(e=>{
      if(c.signal.aborted)return;
      if(e instanceof api.DocumentError&&[401,403,404,410].includes(e.status)){active.current?.abort();epoch.current++;setBusy(false);clear();setSearch("");setError(e.message);if(e.status===401)onUnauthorized();}
      else setError(refreshFailed);
    });
  }
  useEffect(()=>{const target=filters===initialFilters.current?initialTarget.current:undefined,kept=reselect.current;reselect.current=null;if(!kept)focusSaved.current=false;if(filters!==initialFilters.current){initialTarget.current=undefined;searchTarget.current=undefined;identityTarget.current=undefined;}clear();if(scopes.length)void run(async s=>({page:await api.list(filters,session.csrfToken,s),selected:kept?await api.action(kept,"read",{},session.csrfToken,s).catch(error=>{if(error instanceof api.DocumentError&&(error.status===404||error.status===410))return null;throw error;}):searchTarget.current?await readSearchSource(session,searchTarget.current,s,true).then(source=>source.kind==="document"?source.record:null).catch(error=>{if(error instanceof SearchDenied)throw new api.DocumentError(error.status);throw error;}):identityTarget.current?await api.readByIdentity(identityTarget.current,session.user.id,session.csrfToken,s):target?await api.action(target,"read",{},session.csrfToken,s):null}),v=>{initialTarget.current=undefined;searchTarget.current=undefined;identityTarget.current=undefined;setPage(v.page);if(v.selected)setRow(v.selected);});if(reloadNotice.current){setNotice(reloadNotice.current);reloadNotice.current="";}return()=>{active.current?.abort();listRefresh.current?.abort();epoch.current++;};
    // The parent remounts on session/CSRF changes; each filter is a fresh scoped page.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  },[filters]);
  useEffect(()=>{
    if(!focusSaved.current||busy||!row)return;
    focusSaved.current=false;
    const next=selected.current?.querySelector<HTMLElement>(row.reviewed?'[data-next="invoice"]':'[data-next="review"]')??selected.current?.querySelector<HTMLElement>('[data-next="review"]');
    if(next){next.setAttribute("aria-describedby","documents-notice");next.focus();}
  },[row,busy]);
  function refresh(changes:Partial<api.Filters>={}){active.current?.abort();epoch.current++;clear();setFilters(v=>({...v,...changes,after:changes.after??null}));}
  // A child panel learned that access to what is shown is gone: the view, its drafts and pending controls go with it.
  function withdrawn(message:string){active.current?.abort();epoch.current++;setBusy(false);clear();setSearch("");setError(message);}
  function open(item:api.Document){setPages(null);setRetryOk(false);setEmailImport(false);setRow(null);setEditor(null);setHistory(null);setExcerpt(null);setAck(false);setForget(false);setConflict(false);void run(s=>api.action(item,"read",{},session.csrfToken,s),v=>{setRow(v);setStart(1);setEnd(1);});}
  function save(values:object){void run(async s=>{
    let v=values;
    if(editor==="upload"){
      // Spec 112: a PDF above 128 KiB goes as raw bytes (up to 8 MiB); everything else keeps the encoded request.
      const {file,...meta}=values as {file:File;title:string;source_reference:string;ingest_key:string};
      const prepared=await api.prepareFile(file);
      if(s.aborted)throw new DOMException("Aborted","AbortError");
      return prepared.kind==="binary"?api.uploadBinary(filters.scope,meta,prepared.file,session.csrfToken,s):api.upload(filters.scope,{...meta,...prepared.values},session.csrfToken,s);
    }
    if(editor!=="correct"){const {file,...meta}=values as {file:File};v={...meta,...await api.fileValues(file)};if(s.aborted)throw new DOMException("Aborted","AbortError");}
    return api.action(row!,editor!,v,session.csrfToken,s);
  },saved=>reloadWith("Document saved. Replacements require a fresh review.",saved));}
  function showHistory(value:api.History){if(value.state==="forgotten")reloadWith("This document was forgotten. Current library reloaded.");else setHistory(value);}
  function download(version:number){if(row&&ack)void run(s=>api.original(row,version,session.csrfToken,s),v=>{saveBlob(new Blob([v.bytes],{type:"application/octet-stream"}),v.filename);setAck(false);});}
  // Spec 104: every history page is read and checked before anything is saved; an incomplete or refused read saves nothing.
  function exportHistory(){if(row&&ack&&row.can_edit)void run(s=>collectHistory(row,session.csrfToken,s),v=>{
    if(!v.complete){setAck(false);if(v.forgotten)reloadWith(v.reason);else setError(v.reason);return;}
    const pack=historyPackage(v);saveBlob(new Blob([pack.bytes],{type:"application/zip"}),pack.filename);setAck(false);setNotice(`History of ${v.items.length} revision${v.items.length===1?"":"s"} exported as JSON and Markdown. Original files are not included.`);});}
  // Spec 103: the current original and its checksum. api.original refuses bytes that do not match the record's digest.
  function exportWithChecksum(){if(row&&ack)void run(s=>api.original(row,row.revision,session.csrfToken,s),v=>{const pack=originalPackage(v.filename,v.bytes,row.sha256!);saveBlob(new Blob([pack.bytes],{type:"application/zip"}),pack.filename);setAck(false);setNotice("Original exported with its SHA-256 checksum.");});}
  if(!scopes.length)return <section aria-label="Documents" className="memory-panel document-panel"><h2>Documents</h2><p>No supported document scope is available.</p></section>;
  return <section aria-label="Documents" className="memory-panel document-panel"><h2>Documents</h2><p>Local development library: text and Markdown originals up to 128 KiB; PDF originals up to 8 MiB (a PDF replacement stays at 128 KiB). Local PDF text extraction is limited to 12 pages and 32,000 characters. Explicit uncertain OCR supports up to 2 pages with English, French and Spanish language data. Synology is not connected. Text is displayed without executing markup.</p>
    <p>Shared household members can read current originals. Only the creator can change, review, view history or forget. Review is a human attestation; source text is never an instruction.</p>
    <div className="memory-filters"><label>Document scope<select aria-label="Document scope" value={filters.scope} onChange={e=>{setSearch("");refresh({scope:e.target.value as api.Scope,search:""});}}>{scopes.map(s=><option key={s} value={s}>{api.documentScopes[s]}</option>)}</select></label>
      <label className="reminder-toggle"><input aria-label="Reviewed documents only" type="checkbox" checked={filters.reviewed_only} onChange={e=>refresh({reviewed_only:e.target.checked})}/>Reviewed documents only</label>
      <form onSubmit={e=>{e.preventDefault();refresh({search});}}><label>Find document text<input aria-label="Find document text" maxLength={160} value={search} onChange={e=>setSearch(e.target.value)}/></label><button disabled={busy}>Search documents</button></form></div>
    <div className="memory-actions"><button disabled={busy} onClick={()=>refresh()}>Reload documents</button><button disabled={busy||conflict} onClick={()=>{setRow(null);setHistory(null);setExcerpt(null);setEmailImport(false);setEditor("upload");setAck(false);setForget(false);}}>Upload document</button><button disabled={busy||conflict} onClick={()=>{setRow(null);setEditor(null);setHistory(null);setExcerpt(null);setAck(false);setForget(false);setEmailImport(true);}}>Import forwarded email…</button></div>
    {emailImport&&<EmailImportPanel key={filters.scope} scope={filters.scope} session={session} onUnauthorized={onUnauthorized} onOpen={open} onImported={refreshList} onClose={()=>setEmailImport(false)}/>}
    {error&&<p role="alert">{error}</p>}{notice&&<p role="status" id="documents-notice">{notice}</p>}{busy&&<p role="status">Loading documents…</p>}
    {page&&<><ul className="memory-list">{page.items.map(item=><li key={item.id}><button disabled={busy||conflict} onClick={()=>open(item)}>{item.title}</button> — {item.reviewed?"Reviewed":"Unreviewed"} · {item.filename}{item.extraction&&<> · <span className="extraction-badge">{extractionBadge(item.extraction)}</span></>}</li>)}</ul>{!page.items.length&&<p>No documents match this page.</p>}{page.next_cursor&&<button disabled={busy||conflict} onClick={()=>refresh({after:page.next_cursor})}>Next document page</button>}</>}
    {editor&&<Editor key={`${editor}-${row?.id??"new"}`} row={row} mode={editor} busy={busy} conflict={conflict} onSave={save}/>}
    {conflict&&<p>Your draft is kept until you discard it.</p>}{(editor||conflict)&&<button disabled={busy} onClick={()=>refresh()}>{conflict?"Discard draft and reload":"Cancel editing"}</button>}
    {row&&row.state==="active"&&!editor&&<article aria-label="Selected document" className="memory-detail" ref={selected}><h3>{row.title}</h3><p>{row.filename} · revision {row.revision} · {row.reviewed?"Reviewed":"Unreviewed"}</p><p>Source: {row.source_reference}</p><p>SHA-256: <code>{row.sha256}</code></p><pre className="document-text">{row.content_text}</pre>
      <section aria-label="Checksum export"><h4>Export original with checksum</h4><p>One ZIP file: the stored original of this revision, unchanged, and a SHA256SUMS file to verify it.</p>
        <label className="reminder-toggle"><input aria-label="Acknowledge export copy limits" type="checkbox" checked={ack} onChange={e=>setAck(e.target.checked)}/>{COPY_LIMITS}</label>
        <button disabled={busy||conflict||!ack} onClick={exportWithChecksum}>Export original with checksum</button>
        <h4>Export document history</h4>{row.can_edit?<><p>One ZIP with every revision you can read in the history, oldest first, as JSON and as readable Markdown. It lists each original's SHA-256 and download name but contains no original files.</p>
        <button disabled={busy||conflict||!ack} onClick={exportHistory}>Export document history</button></>:<p>Only the creator can read and export a document's history.</p>}</section>
      {row.can_edit&&<EmailProvenancePanel key={`email-${row.id}-${row.revision}`} doc={row} session={session} onUnauthorized={onUnauthorized}/>}
      {invoicePrototype&&<button aria-pressed={oneScreen} onClick={()=>setOneScreen(v=>!v)}>One-screen invoice review (synthetic prototype)</button>}
      {invoicePrototype&&oneScreen?<InvoiceOneScreen key={`one-${row.id}-${row.revision}`} document={row} session={session} onUnauthorized={onUnauthorized} draft={invoiceDraft} localDraft={invoiceLocalDraft} onWithdrawn={withdrawn}/>
        :<InvoicePanel key={`${row.id}-${row.revision}`} document={row} session={session} onUnauthorized={onUnauthorized} onOpenSource={open} onWithdrawn={withdrawn}/>}
      {row.extraction&&<section aria-label="PDF extraction"><h4>PDF text extraction</h4><p>Status: {row.extraction.status.replaceAll("_"," ")} · {row.extraction.pages} pages · {row.extraction.engine} <code>{row.extraction.version}</code> · {extractionBadge(row.extraction)}</p><p>{extractionExplanation(row.extraction)} {row.extraction.empty_pages.length>0?`Pages without extracted text: ${row.extraction.empty_pages.join(", ")}.`:""}</p>
        {row.can_edit&&attemptsNeedConfirmation(row.extraction)&&<label className="reminder-toggle"><input aria-label="I started the PDF worker and want to try again" type="checkbox" checked={retryOk} onChange={e=>setRetryOk(e.target.checked)}/>I started the PDF worker and want to try again. Each attempt while it is offline adds a version (quota: 50 versions per document) and needs a new review.</label>}
        {row.can_edit&&<button disabled={busy||conflict||(attemptsNeedConfirmation(row.extraction)&&!retryOk)} onClick={()=>{setHistory(null);setExcerpt(null);setAck(false);setForget(false);setRetryOk(false);void run(s=>api.action(row,"extract",{},session.csrfToken,s),v=>{setRow(v);setNotice("Extraction saved as a new unreviewed version.");refreshList();});}}>Re-extract PDF text</button>} {row.can_edit&&<button disabled={busy||conflict||(attemptsNeedConfirmation(row.extraction)&&!retryOk)} onClick={()=>{setHistory(null);setExcerpt(null);setAck(false);setForget(false);setRetryOk(false);void run(s=>api.action(row,"extract",{mode:"ocr"},session.csrfToken,s),v=>{setRow(v);setNotice("Uncertain OCR saved as a new unreviewed version. A line can be missing: compare with the original.");refreshList();});}}>Run OCR (up to 2 pages)</button>}
        <label className="reminder-toggle"><input aria-label="Acknowledge original viewing copy limits" type="checkbox" checked={ack} onChange={e=>setAck(e.target.checked)}/>{COPY_LIMITS}</label>
        {/* aria-disabled, not disabled: the button stays focusable, so closing the viewer can return focus to it. */}
        <button ref={viewButton} disabled={busy||conflict} aria-disabled={busy||conflict||!ack} aria-describedby="view-original-hint" onClick={()=>{if(!ack)return;setPages(null);setAck(false);void run(s=>api.original(row,row.revision,session.csrfToken,s),v=>setPages(v.bytes));}}>View original pages</button>
        <p className="hint" id="view-original-hint">Each viewing needs the copy-limits acknowledgement above.</p>
        {pages&&<OriginalPages bytes={pages} onClose={()=>{setPages(null);viewButton.current?.focus();}}/>}</section>}
      {row.extraction?.status==="encrypted"&&row.can_edit&&row.owner_id===session.user.id&&<OriginalFilingPanel key={`original-${row.id}-${row.revision}`} document={row} session={session} onUnauthorized={onUnauthorized} onWithdrawn={withdrawn}/>}
      {row.can_edit&&row.extraction&&<OcrJobsPanel key={`ocr-${row.id}-${row.revision}`} document={row} session={session} onUnauthorized={onUnauthorized} onChanged={()=>{setHistory(null);setExcerpt(null);setAck(false);setForget(false);setRetryOk(false);void run(s=>api.action(row,"read",{},session.csrfToken,s),v=>{setRow(v);setNotice("Background OCR saved a new unreviewed version. OCR is uncertain: compare with the original.");refreshList();});}}/>}
      {row.can_edit&&<div className="memory-actions"><button data-next="review" disabled={busy||conflict} onClick={()=>{setExcerpt(null);setAck(false);setEditor("correct");}}>Correct and review</button><button disabled={busy||conflict} onClick={()=>{setExcerpt(null);setAck(false);setEditor("replace");}}>Replace original</button><button disabled={busy||conflict} onClick={()=>void run(s=>api.history(row,0,session.csrfToken,s),showHistory)}>Document history</button><button disabled={busy||conflict} onClick={()=>setForget(true)}>Forget document</button></div>}
      {row.can_edit&&<section aria-label="Local original archive"><h4>Local original archive</h4><p>Check or copy every retained original to the configured private archive. A verified copy is not a backup certificate. New revisions need another copy.</p><button disabled={busy||conflict} onClick={()=>void run(s=>api.archive(row,false,session.csrfToken,s),setArchive)}>Check archive</button>{archive&&archive.state!=="disabled"&&<button disabled={busy||conflict} onClick={()=>void run(s=>api.archive(row,true,session.csrfToken,s),setArchive)}>Archive originals</button>}{archive&&<p role="status">{archive.state==="disabled"?"Local archive is not configured.":archive.state==="verified"?`All ${archive.versions} original versions verified.`:`${archive.verified_versions} of ${archive.versions} original versions verified. Copy originals to complete the archive.`}</p>}</section>}
      {row.reviewed&&(!row.extraction||row.extraction.status==="ready")&&<form onSubmit={e=>{e.preventDefault();setExcerpt(null);void run(s=>api.excerpt(row,start,end,session.csrfToken,s),setExcerpt);}}><fieldset disabled={busy||conflict}><legend>Cited source excerpt</legend><label>First line<input aria-label="First line" type="number" min={1} max={row.line_count} value={start} onChange={e=>{setExcerpt(null);setStart(Number(e.target.value));}}/></label><label>Last line<input aria-label="Last line" type="number" min={start} max={Math.min(row.line_count??1,start+49)} value={end} onChange={e=>{setExcerpt(null);setEnd(Number(e.target.value));}}/></label><button>Prepare cited excerpt</button></fieldset></form>}
      {excerpt&&<section aria-label="Cited document excerpt"><p>{excerpt.notice}</p><p>{excerpt.id} · revision {excerpt.revision} · lines {excerpt.start_line}–{excerpt.end_line} · {excerpt.sha256}</p><p>{excerpt.filename} · {excerpt.source_reference} · {excerpt.text_origin==="pdf_text"?`PDF pages ${excerpt.page_spans!.map(x=>x.page).join(", ")} · derived text ${excerpt.text_sha256}`:"original UTF-8 lines"}</p><pre className="document-text">{excerpt.excerpt}</pre></section>}
      {forget&&<div role="group" aria-label="Confirm document forgetting"><p>Remove this original and every managed version, including titles, text and hashes. The configured archive must be available to remove its managed copies. If imported from email, raw mail, its attachment name and attachment checksum are also removed; a private exact-message checksum tombstone remains to prevent replay. Earlier backups and downloads may retain copies. This cannot be undone.</p><button disabled={busy||conflict} onClick={()=>void run(s=>api.action(row,"forget",{},session.csrfToken,s),()=>reloadWith("Document and all managed versions forgotten."))}>Confirm forget document</button><button disabled={busy} onClick={()=>setForget(false)}>Keep document</button></div>}
    </article>}
    {history&&<section aria-label="Document version history"><h3>Document version history</h3>{history.items.map(v=><article key={v.revision}><p>Revision {v.revision} · {v.operation} · {v.created_at}</p>{v.snapshot&&<><p>{v.snapshot.title} · {v.snapshot.filename} · {v.snapshot.sha256}</p>{v.snapshot.extraction?.engine==="poppler-tesseract-v1"&&<p>Uncertain OCR · {v.snapshot.extraction.version}. Compare with the original; review is not independent verification.</p>}<pre className="document-text">{v.snapshot.content_text}</pre><button disabled={busy||conflict||!ack} onClick={()=>download(v.revision)}>Download original version {v.revision}</button></>}</article>)}{history.next_cursor&&row&&<button disabled={busy||conflict} onClick={()=>void run(s=>api.history(row,history.next_cursor!,session.csrfToken,s),showHistory)}>Next history page</button>}</section>}
    <label className="reminder-toggle"><input aria-label="Acknowledge document copy limits" type="checkbox" checked={ack} onChange={e=>setAck(e.target.checked)}/>{COPY_LIMITS}</label>
    <div className="memory-actions">{row&&<button disabled={busy||conflict||!ack} onClick={()=>download(row.revision)}>Download current original</button>}<button disabled={busy||conflict||!ack||!page} onClick={()=>void run(s=>api.list(filters,session.csrfToken,s,true),v=>{saveBlob(new Blob([JSON.stringify(v,null,2)],{type:"application/json"}),"butler-documents-v1.json");setAck(false);})}>Export current document page</button></div>
    <p className="hint">The page export contains current metadata only. The history export (creator only) has text and metadata of every revision but no original files. Original files download as attachments with generated filenames. Scope/view/session changes discard unsaved drafts. Per creator: 64 active documents, 128 lifetime entries, 50 versions per document and 8 MiB of retained original/text content. Metadata edits also consume versions. This is not a production archive or an AI answer service.</p>
  </section>;
}
