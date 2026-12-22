import { taskScopes } from "./tasks-api";
export const documentScopes = taskScopes;
export type Scope = keyof typeof documentScopes;
// Spec 112: the encoded JSON path stays at 128 KiB; a PDF above that travels as raw bytes, up to 8 MiB.
export const LEGACY_BYTES = 131072;
export const MAX_PDF_BYTES = 8 * 1024 * 1024;
export type Document = { id: string; owner_id: string; scope: Scope; state: "active" | "forgotten"; revision: number; created_at: string; updated_at: string; can_edit: boolean; title?: string; filename?: string; source_reference?: string; sha256?: string; byte_size?: number; reviewed?: boolean; line_count?: number; content_text?: string; text_origin?: "original_utf8"|"pdf_text"; text_sha256?:string; extraction?:Extraction };
export type Filters = { scope: Scope; reviewed_only: boolean; search: string; after: string | null };
export type Page = { schema_version: 1; mode: "document_page"; actor_id: string; checked_at: string; page_limit: 25; managed_copy: false | null; filters: Filters; items: Document[]; next_cursor: string | null };
export type History = { schema_version: 1; document_id: string; current_revision: number; state: "active" | "forgotten"; items: { revision: number; actor_id: string; operation: string; created_at: string; snapshot: Document | null }[]; next_cursor: number | null };
export type PageSpan = {page:number;start_line:number;end_line:number};
export type Extraction = {engine:"poppler-text-v1"|"poppler-tesseract-v1";version:string;status:"ready"|"no_text"|"encrypted"|"invalid"|"resource_limit"|"unavailable";pages:number;page_spans:PageSpan[];empty_pages:number[];mode?:"background"};
export type Excerpt = Document & { start_line: number; end_line: number; excerpt: string; notice: string;page_spans?:PageSpan[] };
const object = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const uuid = (v: unknown): v is string => typeof v === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(v);
const integer = (v: unknown): v is number => Number.isSafeInteger(v) && (v as number) > 0;
const date = (v: unknown): v is string => typeof v === "string" && Number.isFinite(Date.parse(v));
const text = (v: unknown, max: number): v is string => typeof v === "string" && Array.from(v).length <= max;
function invalid(): never { throw new Error("Invalid document response"); }
export function parseDocument(v: unknown, full = true, history = false): Document {
  if (!object(v) || !uuid(v.id) || !uuid(v.owner_id) || typeof v.scope !== "string" || !Object.hasOwn(documentScopes,v.scope) || !integer(v.revision) || !date(v.created_at) || !date(v.updated_at) || (!history && typeof v.can_edit !== "boolean")) invalid();
  const meta = { id:v.id, owner_id:v.owner_id, scope:v.scope as Scope, revision:v.revision, created_at:v.created_at, updated_at:v.updated_at, can_edit: history ? false : v.can_edit as boolean };
  if (v.state === "forgotten") return {...meta,state:"forgotten"};
  const pdf=v.text_origin==="pdf_text";
  if (v.state !== "active" || !text(v.title,160) || !v.title.trim() || !text(v.filename,120) || !text(v.source_reference,512) || !v.source_reference.trim() || typeof v.reviewed !== "boolean" || typeof v.sha256 !== "string" || !/^[a-f0-9]{64}$/.test(v.sha256) || !integer(v.byte_size) || v.byte_size>MAX_PDF_BYTES || (!pdf&&!integer(v.line_count)) || (pdf&&(!Number.isSafeInteger(v.line_count)||(v.line_count as number)<0)) || !["original_utf8","pdf_text"].includes(v.text_origin as string) || (full && (!text(v.content_text,32000) || (!pdf&&!v.content_text.length)))) invalid();
  let extraction:Extraction|undefined;
  if(pdf){
    if(!v.filename.toLowerCase().endsWith(".pdf")||typeof v.text_sha256!=="string"||!/^[a-f0-9]{64}$/.test(v.text_sha256))invalid();
    extraction=parseExtraction(v.extraction,v.line_count as number);
    if((v.reviewed&&extraction.status!=="ready")||(full&&(extraction.status==="ready"?!(v.content_text as string).trim():(v.content_text as string)!=="")))invalid();
  }
  return {...meta,state:"active",title:v.title,filename:v.filename,source_reference:v.source_reference,reviewed:v.reviewed,sha256:v.sha256,byte_size:v.byte_size,line_count:v.line_count as number,text_origin:pdf?"pdf_text":"original_utf8",...(pdf?{extraction,text_sha256:v.text_sha256 as string}:{}),...(full ? {content_text:v.content_text as string} : {})};
}
export function parseExtraction(v:unknown,lines:number):Extraction{
 if(!object(v)||!["poppler-text-v1","poppler-tesseract-v1"].includes(v.engine as string)||!text(v.version,80)||! /^(unavailable|[0-9.]{1,15}(\+[a-f0-9]{64})?)$/.test(v.version)||!["ready","no_text","encrypted","invalid","resource_limit","unavailable"].includes(v.status as string)||!Number.isSafeInteger(v.pages)||(v.pages as number)<0||(v.pages as number)>(v.engine==="poppler-tesseract-v1"?(v.mode==="background"?12:2):12)||(Object.hasOwn(v,"mode")&&(v.mode!=="background"||v.engine!=="poppler-tesseract-v1"))||!Array.isArray(v.page_spans)||v.page_spans.length>12||!Array.isArray(v.empty_pages)||v.empty_pages.length>12)invalid();
 if((v.status==="unavailable")!==(v.version==="unavailable"))invalid();
 const pages=v.pages as number;
 const spans:PageSpan[]=v.page_spans.map((span,i)=>{if(!object(span)||span.page!==i+1||!integer(span.start_line)||!integer(span.end_line)||span.end_line<span.start_line)invalid();return{page:i+1,start_line:span.start_line,end_line:span.end_line};});
 const empty:number[]=v.empty_pages.map((page,i)=>{if(!integer(page)||page>pages||(i>0&&page<=(v.empty_pages as number[])[i-1]))invalid();return page;});
 if(v.status==="ready"){if(!lines||!pages||spans.length!==pages||spans.some((span,i)=>span.start_line!==(i?spans[i-1].end_line+1:1))||spans.at(-1)?.end_line!==lines)invalid();}
 else if(lines||spans.length||empty.length||(v.status==="no_text"?!pages:pages!==0))invalid();
 return{engine:v.engine as Extraction["engine"],version:v.version,status:v.status as Extraction["status"],pages,page_spans:spans,empty_pages:empty,...(v.mode==="background"?{mode:"background" as const}:{})};
}
export class DocumentError extends Error {
  constructor(public status:number) { super(status === 413 ? "This file is larger than the limit (128 KiB for text, 8 MiB for a PDF). Nothing was saved." : [400,408,411,429].includes(status) ? "The file did not arrive completely or uploads are busy. Nothing was saved; try again." : status === 415 ? "Only a PDF can be uploaded this way. Nothing was saved." : status === 409 ? "The document changed or a library limit was reached. Your draft is kept; discard and reload before retrying." : status === 422 ? "Check the document details, file limits and requested lines." : [401,403,404,410].includes(status) ? "Documents are no longer available. Reload your session or library." : "Documents are unavailable. Reload before repeating a change."); }
}
export async function request(path:string, body:object, csrf:string, signal:AbortSignal):Promise<unknown> {
  const response = await fetch(`/api/v1/documents${path}`,{method:"POST",credentials:"same-origin",cache:"no-store",redirect:"error",signal,headers:{"Content-Type":"application/json","X-CSRF-Token":csrf},body:JSON.stringify(body)});
  if (!response.ok) throw new DocumentError(response.status);
  return response.json();
}
export async function list(filters:Filters,csrf:string,signal:AbortSignal,exported=false):Promise<Page> {
  const v=await request(exported?"/export":"/query",exported?{...filters,acknowledge_copy_limits:true}:filters,csrf,signal);
  if (!object(v) || v.schema_version!==1 || v.mode!=="document_page" || !uuid(v.actor_id) || !date(v.checked_at) || v.page_limit!==25 || v.managed_copy!==(exported?false:null) || !object(v.filters) || Object.keys(filters).some(k=>v.filters && (v.filters as Record<string,unknown>)[k]!==filters[k as keyof Filters]) || !Array.isArray(v.items) || v.items.length>25 || !(v.next_cursor===null || uuid(v.next_cursor))) invalid();
  const items=v.items.map(x=>parseDocument(x,false));
  if (items.some((x,i)=>x.state!=="active" || x.scope!==filters.scope || (filters.reviewed_only && !x.reviewed) || (i>0 && x.id<=items[i-1].id) || (filters.after!==null && x.id<=filters.after)) || (v.next_cursor!==null && (items.length!==25 || items[24].id!==v.next_cursor))) invalid();
  return {schema_version:1,mode:"document_page",actor_id:v.actor_id,checked_at:v.checked_at,page_limit:25,managed_copy:exported?false:null,filters,items,next_cursor:v.next_cursor as string|null};
}
export async function action(row:Document,op:"read"|"correct"|"replace"|"extract"|"forget",values:object,csrf:string,signal:AbortSignal):Promise<Document> {
  const v=parseDocument(await request(`/${row.id}/${op}`,{scope:row.scope,...(op==="read"?{}:{expected_revision:row.revision}),...values},csrf,signal));
  if (v.id!==row.id || v.owner_id!==row.owner_id || v.scope!==row.scope || (op!=="read" && v.revision!==row.revision+1) || (op==="forget"?v.state!=="forgotten":v.state!=="active")) invalid();
  return v;
}
export type DocumentIdentity={id:string;owner_id:string;scope:Scope;min_revision:number};
// Identity-only navigation read: sends only the id and scope, and trusts nothing but the current response.
export async function readByIdentity(target:DocumentIdentity,actorId:string,csrf:string,signal:AbortSignal):Promise<Document> {
  if (!uuid(target.id)||!uuid(target.owner_id)||!Number.isSafeInteger(target.min_revision)||target.min_revision<1||!Object.hasOwn(documentScopes,target.scope)||(target.scope!=="household_shared"&&target.owner_id!==actorId)) throw new Error("Invalid document target");
  const v=parseDocument(await request(`/${target.id}/read`,{scope:target.scope},csrf,signal));
  if (v.state!=="active"||v.id!==target.id||v.owner_id!==target.owner_id||v.scope!==target.scope||v.revision<target.min_revision||v.can_edit!==(v.owner_id===actorId)) throw new Error("Invalid document target");
  return v;
}
export async function upload(scope:Scope,values:object,csrf:string,signal:AbortSignal):Promise<Document> {
  const v=parseDocument(await request("",{scope,...values},csrf,signal));
  if (v.state!=="active" || v.scope!==scope || !v.can_edit || v.revision!==1 || v.reviewed!==false) invalid();
  return v;
}
export async function history(row:Document,after:number,csrf:string,signal:AbortSignal):Promise<History> {
  const v=await request(`/${row.id}/history`,{scope:row.scope,after},csrf,signal);
  if (!object(v) || v.schema_version!==1 || v.document_id!==row.id || !integer(v.current_revision) || !["active","forgotten"].includes(v.state as string) || !Array.isArray(v.items) || v.items.length>25 || !(v.next_cursor===null || integer(v.next_cursor))) invalid();
  const items=v.items.map((x,i)=>{
    if (!object(x) || x.revision!==after+i+1 || x.actor_id!==row.owner_id || !date(x.created_at) || !["uploaded","corrected","replaced","extracted","forgotten"].includes(x.operation as string)) invalid();
    const snapshot=x.snapshot===null?null:parseDocument(x.snapshot,true,true);
    if ((v.state==="forgotten"?snapshot!==null:snapshot===null) || (snapshot && (snapshot.id!==row.id || snapshot.scope!==row.scope || snapshot.owner_id!==row.owner_id || snapshot.revision!==x.revision))) invalid();
    return {revision:x.revision as number,actor_id:x.actor_id as string,operation:x.operation as string,created_at:x.created_at,snapshot};
  });
  if (items.some(x=>x.revision>(v.current_revision as number)) || (v.next_cursor!==null && (items.length!==25 || v.next_cursor!==items[24].revision))) invalid();
  return {schema_version:1,document_id:row.id,current_revision:v.current_revision,state:v.state as History["state"],items,next_cursor:v.next_cursor as number|null};
}
export async function excerpt(row:Document,start:number,end:number,csrf:string,signal:AbortSignal):Promise<Excerpt> {
  const v=await request(`/${row.id}/excerpt`,{scope:row.scope,expected_revision:row.revision,start_line:start,end_line:end},csrf,signal);
  // Excerpts deliberately have no mutation controls or full text.
  if (!object(v)) invalid();
  const doc=parseDocument({...v,can_edit:false},false);
  if (doc.id!==row.id || doc.scope!==row.scope || doc.owner_id!==row.owner_id || doc.revision!==row.revision || doc.sha256!==row.sha256 || !doc.reviewed || v.start_line!==start || v.end_line!==end || !text(v.excerpt,16384) || new TextEncoder().encode(v.excerpt).length>16384 || !text(v.notice,512)) invalid();
  let spans:PageSpan[]|undefined;
  if(doc.text_origin==="pdf_text"){
   spans=doc.extraction!.page_spans.filter(x=>x.start_line<=end&&x.end_line>=start).map(x=>({...x,start_line:Math.max(start,x.start_line),end_line:Math.min(end,x.end_line)}));
   if(doc.text_sha256!==row.text_sha256||(!Array.isArray(v.page_spans)||v.page_spans.length!==spans.length||spans.some((x,i)=>!object((v.page_spans as unknown[])[i])||Object.entries(x).some(([k,val])=>((v.page_spans as Record<string,unknown>[])[i])[k]!==val))))invalid();
  }
  return {...doc,start_line:start,end_line:end,excerpt:v.excerpt,notice:v.notice,...(spans?{page_spans:spans}:{})};
}
async function verifiedDigest(bytes:Uint8Array<ArrayBuffer>,sha:string,row:Document,version:number,signal:AbortSignal){
  const digest=await crypto.subtle.digest("SHA-256",bytes);
  if (Array.from(new Uint8Array(digest),x=>x.toString(16).padStart(2,"0")).join("")!==sha || (version===row.revision && sha!==row.sha256)) invalid();
  if (signal.aborted) throw new DOMException("Aborted","AbortError");
}
// Spec 112: the stored bytes as a binary reply. Its SHA-256 is checked against the record before anything is returned.
async function originalBinary(row:Document,version:number,csrf:string,signal:AbortSignal):Promise<{bytes:Uint8Array<ArrayBuffer>;filename:string}> {
  const response=await fetch(`/api/v1/documents/${row.id}/original/download`,{method:"POST",credentials:"same-origin",cache:"no-store",redirect:"error",signal,headers:{"Content-Type":"application/json","X-CSRF-Token":csrf},body:JSON.stringify({scope:row.scope,expected_revision:row.revision,version,acknowledge_copy_limits:true})});
  if (!response.ok) throw new DocumentError(response.status);
  const sha=response.headers.get("X-Butler-Sha256"),disposition=response.headers.get("Content-Disposition")??"";
  const name=/^attachment; filename="([0-9a-f-]{36}-v[0-9]+\.(?:pdf|txt))"$/.exec(disposition)?.[1];
  if (!sha || !/^[a-f0-9]{64}$/.test(sha) || !name || ![`${row.id}-v${version}.txt`,`${row.id}-v${version}.pdf`].includes(name) || response.headers.get("X-Butler-Revision")!==String(version) || response.headers.get("X-Butler-Current-Revision")!==String(row.revision)) invalid();
  if(version===row.revision&&name!==`${row.id}-v${version}.${row.text_origin==="pdf_text"?"pdf":"txt"}`)invalid();
  const bytes=new Uint8Array(await response.arrayBuffer());
  if (!bytes.length || bytes.length>MAX_PDF_BYTES) invalid();
  await verifiedDigest(bytes,sha,row,version,signal);
  return {bytes,filename:name};
}
export async function original(row:Document,version:number,csrf:string,signal:AbortSignal):Promise<{bytes:Uint8Array<ArrayBuffer>;filename:string}> {
  // A current original above the JSON limit goes straight to the binary reply; an older version tries JSON first.
  if (version===row.revision && (row.byte_size??0)>LEGACY_BYTES) return originalBinary(row,version,csrf,signal);
  let v:unknown;
  try { v=await request(`/${row.id}/original`,{scope:row.scope,expected_revision:row.revision,version,acknowledge_copy_limits:true},csrf,signal); }
  catch (e) { if (e instanceof DocumentError && e.status===413) return originalBinary(row,version,csrf,signal); throw e; }
  if (!object(v) || v.schema_version!==1 || v.document_id!==row.id || v.current_revision!==row.revision || v.revision!==version || v.managed_copy!==false || !text(v.original_base64,174764) || typeof v.sha256!=="string" || !/^[a-f0-9]{64}$/.test(v.sha256) || ![`${row.id}-v${version}.txt`,`${row.id}-v${version}.pdf`].includes(v.download_filename as string)) invalid();
  if(version===row.revision&&v.download_filename!==`${row.id}-v${version}.${row.text_origin==="pdf_text"?"pdf":"txt"}`)invalid();
  const raw=atob(v.original_base64),bytes=Uint8Array.from(raw,c=>c.charCodeAt(0));
  if (!bytes.length || bytes.length>LEGACY_BYTES || btoa(raw)!==v.original_base64) invalid();
  await verifiedDigest(bytes,v.sha256,row,version,signal);
  return {bytes,filename:v.download_filename as string};
}
function base64url(value:string):string {
  let raw=""; for (const byte of new TextEncoder().encode(value)) raw+=String.fromCharCode(byte);
  return btoa(raw).replaceAll("+","-").replaceAll("/","_").replace(/=+$/,"");
}
async function sha256Hex(blob:Blob):Promise<string> {
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",await blob.arrayBuffer())),x=>x.toString(16).padStart(2,"0")).join("");
}
// Spec 112: a PDF as the raw request body. The server checks the digest, so a corrupted or cut-off body is never stored.
export async function uploadBinary(scope:Scope,meta:{title:string;source_reference:string;ingest_key:string},file:File,csrf:string,signal:AbortSignal):Promise<Document> {
  if (!/\.pdf$/i.test(file.name) || !file.size || file.size>MAX_PDF_BYTES) throw new Error("Choose a nonempty PDF up to 8 MiB.");
  const digest=await sha256Hex(file);
  if (signal.aborted) throw new DOMException("Aborted","AbortError");
  const response=await fetch("/api/v1/documents/upload",{method:"POST",credentials:"same-origin",cache:"no-store",redirect:"error",signal,headers:{"Content-Type":"application/pdf","X-CSRF-Token":csrf,"X-Butler-Sha256":digest,"X-Butler-Upload":base64url(JSON.stringify({scope,title:meta.title,source_reference:meta.source_reference,filename:file.name,ingest_key:meta.ingest_key}))},body:file});
  if (!response.ok) throw new DocumentError(response.status);
  const v=parseDocument(await response.json());
  if (v.state!=="active" || v.scope!==scope || !v.can_edit || v.revision!==1 || v.reviewed!==false || v.sha256!==digest || v.byte_size!==file.size) invalid();
  return v;
}
// A refusal the browser makes about the chosen file itself; its message is safe to show and nothing was sent.
export class FileChoiceError extends Error {}
export type Prepared = {kind:"json";values:{filename:string;original_base64:string}} | {kind:"binary";file:File};
export async function prepareFile(file:File):Promise<Prepared> {
  if (/\.pdf$/i.test(file.name) && file.size>LEGACY_BYTES) {
    if (file.size>MAX_PDF_BYTES) throw new FileChoiceError("Choose a PDF up to 8 MiB.");
    if (new TextDecoder().decode(new Uint8Array(await file.slice(0,5).arrayBuffer()))!=="%PDF-") throw new FileChoiceError("Choose a PDF original with a valid header.");
    return {kind:"binary",file};
  }
  return {kind:"json",values:await fileValues(file)};
}
export async function fileValues(file:File):Promise<{filename:string;original_base64:string}> {
  if (!/\.(txt|md|pdf)$/i.test(file.name) || !file.size || file.size>131072) throw new Error("Choose a nonempty .txt or .md file, or a .pdf, up to 128 KiB here (a larger PDF is sent as a binary upload, up to 8 MiB); extracted text is limited to 32,000 characters.");
  const bytes=new Uint8Array(await file.arrayBuffer());
  if(file.name.toLowerCase().endsWith(".pdf")){
    if(new TextDecoder().decode(bytes.slice(0,5))!=="%PDF-")throw new Error("Choose a PDF original with a valid header.");
  }else{
    const text=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(bytes);
    if (Array.from(text).length>32000 || text.includes("\0")) throw new Error("Choose UTF-8 text without NUL, up to 32,000 characters.");
  }
  let raw=""; for (const byte of bytes) raw+=String.fromCharCode(byte);
  return {filename:file.name,original_base64:btoa(raw)};
}

export type ArchiveState = {schema_version:1;document_id:string;revision:number;state:"disabled"|"unarchived"|"partial"|"verified";versions:number;verified_versions:number;verified_bytes:number;checked_at:string};
export async function archive(row:Document,copy:boolean,csrf:string,signal:AbortSignal):Promise<ArchiveState> {
  const v=await request(`/${row.id}/archive${copy?"":"/status"}`,{scope:row.scope,expected_revision:row.revision},csrf,signal);
  if (!object(v)||v.schema_version!==1||v.document_id!==row.id||v.revision!==row.revision||!integer(v.versions)||v.versions!==row.revision||v.versions>50||!Number.isSafeInteger(v.verified_versions)||(v.verified_versions as number)<0||(v.verified_versions as number)>v.versions||!Number.isSafeInteger(v.verified_bytes)||(v.verified_bytes as number)<0||(v.verified_bytes as number)>v.versions*131072||!date(v.checked_at)||!["disabled","unarchived","partial","verified"].includes(v.state as string)) invalid();
  if ((v.state==="verified")!==(v.verified_versions===v.versions)||(["disabled","unarchived"].includes(v.state as string)&&v.verified_versions!==0)||(v.verified_versions===0?v.verified_bytes!==0:(v.verified_bytes as number)<(v.verified_versions as number))) invalid();
  return v as ArchiveState;
}
