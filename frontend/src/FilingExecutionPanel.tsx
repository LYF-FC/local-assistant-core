import {useCallback,useEffect,useRef,useState} from "react";
import { UNKNOWN_IS_NOT_ZERO } from "./pdf-extraction";
import type {Session} from "./api";
import type {Document} from "./documents-api";
import type {FilingPlan,Receipt} from "./invoices-api";
import * as api from "./filing-api";
import { filingExplanation, filingReceipt, folderPath, requestRefusal, unreadReceipt } from "./filing-reasons";
const POLL_MS=5000,MAX_POLLS=24;
const lostAccess=(e:unknown)=>e instanceof api.FilingError&&[401,403,404,410].includes(e.status);
const definite=(e:unknown)=>e instanceof api.FilingError&&[401,403,404,409,410,422,429].includes(e.status);
// Why what is on screen may be behind the server. Nothing new is offered until a status read succeeds.
type Behind=null|{kind:"read"}|{kind:"accepted"|"cancelled";id:string}|{kind:"unconfirmed"};
function behindText(b:NonNullable<Behind>){
 const tail=" Use Refresh filing status; no new request is offered until it succeeds.";
 if(b.kind==="accepted")return `The request was accepted (filing ${b.id}). Reading its status failed, so it may be out of date: the separate worker may already have acted on it, or may still. Do not request it again.${tail}`;
 if(b.kind==="cancelled")return `The cancellation was accepted (filing ${b.id}). Reading the current status failed.${tail}`;
 if(b.kind==="unconfirmed")return `Whether the last change was recorded is not known.${tail}`;
 return `The current filing status could not be read. Anything shown is from the last successful check.${tail}`;
}
const destinations={synthetic:"synthetic metadata simulation",local_folder:"pilot folder"} as const;
export default function FilingExecutionPanel({document:doc,receipt,plan,session,onUnauthorized,onWithdrawn,folderOnly=false}:{document:Document;receipt:Receipt;plan:FilingPlan;session:Session;onUnauthorized:()=>void;onWithdrawn:(message:string)=>void;folderOnly?:boolean}){
 const [listing,setListing]=useState<api.Listing|null>(null),[events,setEvents]=useState<Record<string,api.Events>>({}),[intent,setIntent]=useState(false),[limits,setLimits]=useState(false),[folderIntent,setFolderIntent]=useState(false),[folderLimits,setFolderLimits]=useState(false),[alphaIntent,setAlphaIntent]=useState(false),[alphaLimits,setAlphaLimits]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(""),[notice,setNotice]=useState(""),[polls,setPolls]=useState(0),[behind,setBehind]=useState<Behind>(null);
 const active=useRef<AbortController|null>(null),epoch=useRef(0),unauthorized=useRef(onUnauthorized),withdrawn=useRef(onWithdrawn);
 unauthorized.current=onUnauthorized;withdrawn.current=onWithdrawn; // a new callback identity must not re-run the mount refresh or abort an in-flight request
 useEffect(()=>()=>{active.current?.abort();epoch.current++;},[]);
 const run=useCallback(async(action:(s:AbortSignal)=>Promise<void>,describe?:(e:unknown)=>string)=>{active.current?.abort();const ctl=new AbortController(),generation=++epoch.current;active.current=ctl;setBusy(true);setError("");try{await action(ctl.signal);}catch(e){if(ctl.signal.aborted||generation!==epoch.current)return;
 // A confirmed loss of session, scope or source access takes the protected view and its pending consents with it.
 if(lostAccess(e)){setListing(null);setEvents({});setIntent(false);setLimits(false);setFolderIntent(false);setFolderLimits(false);setAlphaIntent(false);setAlphaLimits(false);setNotice("");withdrawn.current("Access to this document is no longer available. It was removed from this view together with its pending filing controls. If Butler was opened again in another tab, this tab's sign-in may be out of date: reload the page.");if((e as api.FilingError).status===401)unauthorized.current();return;}
 setError(describe?describe(e):e instanceof api.FilingError?e.message:"Synthetic filing data is invalid. Reload the document before repeating a request.");}finally{if(!ctl.signal.aborted&&generation===epoch.current)setBusy(false);}},[]);
 // A failed status read is only that: it never turns an accepted change into a refused one.
 const read=useCallback(async(s:AbortSignal,after:Behind={kind:"read"})=>{try{const l=await api.queryFilings(doc,session.csrfToken,s,session.user.id);if(!s.aborted){setListing(l);setBehind(null);if(!l.local_folder_available){setFolderIntent(false);setFolderLimits(false);}if(!l.local_folder_alpha){setAlphaIntent(false);setAlphaLimits(false);}}}catch(e){if(s.aborted)return;if(lostAccess(e))throw e;setBehind(previous=>after?.kind==="read"&&previous?previous:after);}},[doc,session.csrfToken,session.user.id]);
 const refresh=useCallback(()=>{void run(s=>read(s));},[run,read]);
 // The panel appears only after the invoice review is loaded and a plan is approved; reading its own filings then is a
 // read-only query, so the status (waiting, filed, failed) is shown without a second click and the request form is
 // never offered before we know whether this exact request already exists.
 const refreshRef=useRef(refresh);refreshRef.current=refresh;
 // Keyed on what the read depends on, not on object identities, so a re-render with equal values never aborts an in-flight request.
 useEffect(()=>{refreshRef.current();},[doc.id,doc.revision,doc.scope,session.csrfToken,session.user.id]);
 const open=listing?.items.some(i=>i.state==="pending"||i.state==="unknown")??false;
 useEffect(()=>{if(!open||busy||polls>=MAX_POLLS)return;const t=setTimeout(()=>{setPolls(n=>n+1);refresh();},POLL_MS);return()=>clearTimeout(t);},[open,busy,polls,refresh]);
 // The button that sent the request disappears with its form: focus moves to the receipt it produced.
 const focusReceipt=useRef<string|null>(null),receipts=useRef(new Map<string,HTMLDivElement>()),failure=useRef<HTMLParagraphElement>(null);
 useEffect(()=>{const id=focusReceipt.current;if(!id||busy)return;const node=receipts.current.get(id);if(node){focusReceipt.current=null;node.focus();}else if(error){focusReceipt.current=null;failure.current?.focus();}},[listing,busy,error]);
 useEffect(()=>{if(error&&!busy&&document.activeElement===document.body)failure.current?.focus();},[error,busy]);
 function hold(item:api.Filing){setListing(l=>l&&{...l,items:[item,...l.items.filter(i=>i.id!==item.id)]});}
 function request(destination:"synthetic"|"local_folder"="synthetic",alpha?:api.Alpha){void run(async s=>{
  const reset=()=>{setIntent(false);setLimits(false);setFolderIntent(false);setFolderLimits(false);setAlphaIntent(false);setAlphaLimits(false);};
  let c:api.Created;
  try{c=await api.requestFiling(doc,receipt,session.csrfToken,s,destination,alpha);}catch(e){if(!s.aborted){reset();if(!definite(e))setBehind({kind:"unconfirmed"});}throw e;}
  if(s.aborted)return;
  // Accepted: the returned request is kept before anything else is asked of the server.
  hold(c.filing);setBehind({kind:"accepted",id:c.filing.id});setNotice(c.replayed?"This exact request already existed; nothing new was started.":"Request recorded. A separate worker applies it; this page only shows its status.");reset();setPolls(0);focusReceipt.current=c.filing.id;
  await read(s,{kind:"accepted",id:c.filing.id});
 },e=>requestRefusal(e instanceof api.FilingError?e.status:null,destination));}
 function inspect(f:api.Filing){void run(async s=>{const h=await api.filingHistory(doc,f,0,session.csrfToken,s);if(!s.aborted)setEvents(v=>({...v,[f.id]:h}));});}
 function cancel(f:api.Filing){void run(async s=>{
  let next:api.Filing;
  try{next=await api.cancelFiling(doc,f,session.csrfToken,s);}catch(e){if(!s.aborted&&!definite(e))setBehind({kind:"unconfirmed"});throw e;}
  if(s.aborted)return;hold(next);setNotice("Unstarted request cancelled. No filing effect occurred.");await read(s,{kind:"cancelled",id:next.id});
 },e=>e instanceof api.FilingError&&definite(e)?"The cancellation was refused: the request may already have started. Use Refresh filing status.":"Butler could not confirm the cancellation. Use Refresh filing status before anything else.");}
 const isOwner=doc.can_edit&&doc.owner_id===session.user.id;
 const mine=listing?.items.find(i=>i.plan_revision===receipt.review_revision&&i.source_revision===doc.revision);
 const isPdf=doc.filename?.toLowerCase().endsWith(".pdf")??false;
 // Server-advertised static configuration. It only decides what is offered; existing receipts are shown regardless.
 const folderAvailable=listing?.local_folder_available??false;
 const alphaRoot=folderAvailable?listing?.local_folder_alpha?.root_id??null:null;
 const target={folder:plan.folder,filename:plan.filename};
 const current=(f:api.Filing)=>f.plan_revision===receipt.review_revision&&f.source_revision===doc.revision;
 const summary=<dl><dt>Document</dt><dd>{doc.title} · {doc.filename} · <code>{doc.id}</code> · source revision {doc.revision}</dd><dt>Approved plan</dt><dd>review revision {receipt.review_revision} · <code>{plan.relative_path}</code></dd><dt>Original SHA-256</dt><dd><code>{plan.source_sha256}</code></dd></dl>;
 const folderConsent=<><p>This writes a real file: one exact copy of <strong>{doc.filename}</strong> as <code className="filing-path">{folderPath(target)}</code> in the dedicated, unsynced pilot folder of a disposable test project. Only published synthetic fixture PDFs are accepted. A file with the same name is never overwritten or adopted.</p>
 <label className="reminder-toggle"><input type="checkbox" checked={folderIntent} onChange={e=>setFolderIntent(e.target.checked)}/>I authorize writing one copy of exactly this saved synthetic PDF into the pilot folder.</label>{!folderOnly&&<label className="reminder-toggle"><input type="checkbox" checked={folderLimits} onChange={e=>setFolderLimits(e.target.checked)}/>I understand this writes a real file that forgetting the document cannot recall and that Butler never deletes or replaces.</label>}</>;

 const alphaConsent=alphaRoot&&<fieldset disabled={busy}><legend>File this exact reviewed PDF (family alpha)</legend>
 <p>This is a separate consent. It writes a real file and does not need the PDF's hash to be on a list. It names exactly this and nothing else:</p>
 <dl><dt>Destination</dt><dd><code className="filing-path">{folderPath(target)}</code> in the marked folder <code>{alphaRoot}</code></dd><dt>Reviewed source</dt><dd>{doc.filename} · source revision {doc.revision} · {doc.byte_size??"unknown"} bytes · SHA-256 <code>{plan.source_sha256}</code></dd><dt>Approved plan</dt><dd>review revision {receipt.review_revision} · <code>{plan.relative_path}</code></dd></dl>
 <label className="reminder-toggle"><input type="checkbox" checked={alphaIntent} onChange={e=>setAlphaIntent(e.target.checked)}/>I reviewed this exact PDF and authorize writing one copy of exactly these bytes to exactly this path in the folder named above.</label>
 <label className="reminder-toggle"><input type="checkbox" checked={alphaLimits} onChange={e=>setAlphaLimits(e.target.checked)}/>I understand this consent is used once, writes a real file that forgetting the document cannot recall, and that Butler never deletes or replaces it.</label>
 <button disabled={!alphaIntent||!alphaLimits} onClick={()=>request("local_folder",{plan,rootId:alphaRoot})}>File this exact reviewed PDF</button></fieldset>;
 return <section aria-label={folderOnly?"File this PDF":"Synthetic filing execution"} className="filing-execution"><h4>{folderOnly?"File this PDF":"Synthetic filing execution"}</h4><p>{UNKNOWN_IS_NOT_ZERO}</p>
 <p>Saving or approving a plan authorized nothing. A filing needs this separate request, bound to the exact saved source and approved plan below{folderOnly?".":folderAvailable?", for one destination: either a metadata simulation that writes nothing, or a real copy in the pilot folder.":", for a metadata simulation that writes nothing."}</p>
 {summary}
 {isOwner&&listing&&!mine&&!behind&&!folderOnly&&<fieldset disabled={busy}><legend>Request this exact filing</legend><p>Destination: <strong>synthetic metadata simulation</strong> for the local rehearsal. It records filing identity, logical path, SHA-256 and size. It does not copy the invoice and writes no real folder, share or NAS.</p><label className="reminder-toggle"><input type="checkbox" checked={intent} onChange={e=>setIntent(e.target.checked)}/>I authorize one filing of exactly this saved source and approved plan to the synthetic metadata destination.</label><label className="reminder-toggle"><input type="checkbox" checked={limits} onChange={e=>setLimits(e.target.checked)}/>I understand this simulates a destination: nothing is copied and no real folder exists.</label><button disabled={!intent||!limits} onClick={()=>request()}>Request synthetic filing</button></fieldset>}
 {isOwner&&listing&&!mine&&!behind&&isPdf&&!folderOnly&&folderAvailable&&<fieldset disabled={busy}><legend>Write one synthetic test PDF into the pilot folder</legend>{folderConsent}<p className="hint">Forgetting the document cannot recall the copy.</p><button disabled={!folderIntent||!folderLimits} onClick={()=>request("local_folder")}>Write synthetic PDF to pilot folder</button></fieldset>}
 {isOwner&&listing&&!mine&&!behind&&folderOnly&&(!folderAvailable?<p>Folder filing is not configured for this installation, so this view offers no filing.</p>:isPdf?<fieldset disabled={busy}><legend>Authorize one copy</legend>{folderConsent}<p>Forgetting the document cannot recall the copy, and Butler never deletes or replaces it.</p><button disabled={!folderIntent} onClick={()=>request("local_folder")}>File this PDF</button></fieldset>:<p>Only a PDF original can be filed to the pilot folder.</p>)}
 {isOwner&&listing&&!mine&&!behind&&isPdf&&alphaConsent}
 {mine&&<p>A request for this exact source and plan already exists ({destinations[mine.destination]}, state: {mine.state}). It is not offered again.</p>}
 <button disabled={busy} onClick={refresh}>Refresh filing status</button>
 {behind&&!busy&&!(error&&behind.kind==="unconfirmed")&&<p role="alert">{behindText(behind)}</p>}{busy&&<p role="status">Checking filing status…</p>}{error&&<p role="alert" tabIndex={-1} ref={failure}>{error}</p>}{notice&&<p role="status">{notice}</p>}
 {listing&&<><p>{behind?"Last successful filing check":"Filing records checked"} {listing.checked_at}.</p>{listing.items.length===0&&behind?.kind!=="unconfirmed"&&<p>{isOwner?"No filing requested for this document.":"You have no filing of your own for this document."}</p>}{listing.next_cursor&&<p>Only the first 25 filings are shown; older ones are not listed here.</p>}{!isOwner&&<p>Only the document owner can request, cancel or list filings of this document; this view shows only your own.</p>}<ul>{listing.items.map(f=>{const unread=!!behind&&!["filed","failed","cancelled"].includes(f.state),text=(unread?unreadReceipt:filingReceipt)(f,current(f)?target:null),short=f.id.slice(0,8);return <li key={f.id}>
 <div role="status" tabIndex={-1} className="filing-receipt" aria-label={`Filing receipt ${short}`} ref={node=>{if(node)receipts.current.set(f.id,node);else receipts.current.delete(f.id);}}><p><strong>{text.headline}</strong></p><p className="filing-path">{text.where}</p>{!unread&&<p>{filingExplanation(f)}</p>}<p>Next: {text.next}</p></div>
 <p className="hint">Filing <code>{f.id}</code> · destination: {destinations[f.destination]} · attempts {f.attempts} · plan revision {f.plan_revision??"scrubbed"} · source revision {f.source_revision??"scrubbed"}{current(f)?"":" (an earlier source or plan)"}{f.reason?` · reason: ${f.reason.replaceAll("_"," ")}`:""}</p>
 <button disabled={busy} onClick={()=>inspect(f)}>Show filing history {short}</button>{isOwner&&!behind&&f.state==="pending"&&f.attempts===0&&<button disabled={busy} onClick={()=>cancel(f)}>Cancel unstarted filing {short}</button>}
 {events[f.id]?.next_cursor!=null&&<p>Only the first 25 history entries are shown.</p>}{events[f.id]&&<ol aria-label={`Filing history ${short}`}>{events[f.id].items.map(e=><li key={e.revision}>Revision {e.revision}: {e.operation.replaceAll("_"," ")} · {e.recorded_at}{e.snapshot?` · ${e.snapshot.state}`:""}</li>)}</ol>}</li>;})}</ul></>}
 </section>;
}
