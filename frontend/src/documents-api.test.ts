import { afterEach, expect, it, vi } from "vitest";
import * as api from "./documents-api";
const row:api.Document={id:"11111111-1111-4111-8111-111111111111",owner_id:"22222222-2222-4222-8222-222222222222",scope:"member_a_private",state:"active",revision:1,created_at:"2026-11-08T00:00:00Z",updated_at:"2026-11-08T00:00:00Z",can_edit:true,title:"Synthetic text",filename:"source.md",source_reference:"Synthetic manual source",sha256:"a".repeat(64),byte_size:19,reviewed:false,line_count:2,text_origin:"original_utf8",content_text:"Synthetic text\nline"};
const filters:api.Filters={scope:"member_a_private",search:"100%_literal",reviewed_only:false,after:null};
const page={schema_version:1,mode:"document_page",actor_id:row.owner_id,checked_at:row.created_at,page_limit:25,managed_copy:null,filters,items:[row],next_cursor:null};
const signal=()=>new AbortController().signal;
function mock(v:unknown){const fetch=vi.fn().mockResolvedValue(new Response(JSON.stringify(v)));vi.stubGlobal("fetch",fetch);return fetch;}
afterEach(()=>vi.unstubAllGlobals());
it("uses protected no-store POST search without putting source text into URLs",async()=>{const fetch=mock(page),abort=signal();expect((await api.list(filters,"synthetic",abort)).items[0].title).toBe(row.title);expect(fetch).toHaveBeenCalledWith("/api/v1/documents/query",expect.objectContaining({method:"POST",credentials:"same-origin",cache:"no-store",redirect:"error",signal:abort,body:JSON.stringify(filters),headers:{"Content-Type":"application/json","X-CSRF-Token":"synthetic"}}));});
it.each([401,403,404,409,410,422,503])("sanitizes %s denial and does not retry",async status=>{const fetch=vi.fn().mockResolvedValue(new Response("Synthetic private error",{status}));vi.stubGlobal("fetch",fetch);await expect(api.list(filters,"synthetic",signal())).rejects.toBeInstanceOf(api.DocumentError);expect(fetch).toHaveBeenCalledTimes(1);});
it.each([{revision:true},{scope:"technical_admin"},{can_edit:"yes"},{reviewed:1},{byte_size:8*1024*1024+1},{sha256:"bad"},{title:" "},{text_origin:"model"},{content_text:"x".repeat(32001)},{line_count:0}])("rejects malformed source metadata %j",change=>expect(()=>api.parseDocument({...row,...change})).toThrow("Invalid document"));
it.each([{items:[row,row]},{items:Array(26).fill(row)},{items:[{...row,scope:"household_shared"}]},{next_cursor:row.id},{actor_id:null},{filters:{...filters,search:"other"}},{managed_copy:false},{page_limit:50}])("rejects misleading or mismatched pages %j",async change=>{mock({...page,...change});await expect(api.list(filters,"synthetic",signal())).rejects.toThrow("Invalid document");});
it("requires a fresh acknowledged unmanaged page export",async()=>{const fetch=mock({...page,managed_copy:false});await api.list(filters,"synthetic",signal(),true);expect(fetch.mock.calls[0][0]).toBe("/api/v1/documents/export");expect(JSON.parse(fetch.mock.calls[0][1].body).acknowledge_copy_limits).toBe(true);});
it("pins mutations to stable identity and next revision and strips tombstone content",async()=>{const fetch=mock({...row,revision:2});await api.action(row,"correct",{reviewed:true},"synthetic",signal());expect(JSON.parse(fetch.mock.calls[0][1].body)).toMatchObject({scope:row.scope,expected_revision:1});mock({...row,revision:2,id:row.owner_id});await expect(api.action(row,"correct",{},"synthetic",signal())).rejects.toThrow();expect(api.parseDocument({...row,state:"forgotten"})).not.toHaveProperty("content_text");});
it("requires unreviewed own uploads",async()=>{mock(row);expect((await api.upload(row.scope,{},"synthetic",signal())).reviewed).toBe(false);mock({...row,reviewed:true});await expect(api.upload(row.scope,{},"synthetic",signal())).rejects.toThrow();});
it("validates owner-only sequential version history and terminal redaction",async()=>{const item={revision:1,actor_id:row.owner_id,operation:"uploaded",created_at:row.created_at,snapshot:row};const h={schema_version:1,document_id:row.id,current_revision:1,state:"active",items:[item],next_cursor:null};mock(h);expect((await api.history(row,0,"synthetic",signal())).items).toHaveLength(1);mock({...h,items:[{...item,actor_id:row.id}]});await expect(api.history(row,0,"synthetic",signal())).rejects.toThrow();mock({...h,state:"forgotten",items:[{...item,snapshot:null}]});expect((await api.history(row,0,"synthetic",signal())).items[0].snapshot).toBeNull();});
it("binds cited excerpts to reviewed exact current source and requested lines",async()=>{const v={...row,reviewed:true,start_line:1,end_line:1,excerpt:"Synthetic text",notice:"Owner reviewed source"};mock(v);expect((await api.excerpt({...row,reviewed:true},1,1,"synthetic",signal())).excerpt).toBe(v.excerpt);mock({...v,revision:2});await expect(api.excerpt(row,1,1,"synthetic",signal())).rejects.toThrow();mock({...v,reviewed:false});await expect(api.excerpt(row,1,1,"synthetic",signal())).rejects.toThrow();});
it("verifies exact original SHA-256 before releasing a binary download",async()=>{const bytes=new TextEncoder().encode("Synthetic original\r\n");const sha=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),x=>x.toString(16).padStart(2,"0")).join("");const v={schema_version:1,document_id:row.id,revision:1,current_revision:1,managed_copy:false,sha256:sha,download_filename:`${row.id}-v1.txt`,original_base64:btoa("Synthetic original\r\n")};mock(v);expect((await api.original({...row,sha256:sha},1,"synthetic",signal())).bytes).toEqual(bytes);mock({...v,sha256:"0".repeat(64)});await expect(api.original(row,1,"synthetic",signal())).rejects.toThrow();});
it("suppresses a downloaded original when aborted during digest verification",async()=>{const bytes=new TextEncoder().encode("a"),sha=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),x=>x.toString(16).padStart(2,"0")).join("");mock({schema_version:1,document_id:row.id,revision:1,current_revision:1,managed_copy:false,sha256:sha,download_filename:`${row.id}-v1.txt`,original_base64:"YQ=="});const c=new AbortController();c.abort();await expect(api.original({...row,sha256:sha},1,"synthetic",c.signal)).rejects.toMatchObject({name:"AbortError"});});
it("preserves UTF-8 BOM/CRLF bytes and rejects unsupported/malformed files",async()=>{const original="\ufeffSynthetic\r\n";const file={name:"source.md",size:14,arrayBuffer:async()=>new TextEncoder().encode(original).buffer} as File;expect((await api.fileValues(file)).original_base64).toBe(btoa(String.fromCharCode(...new TextEncoder().encode(original))));await expect(api.fileValues({...file,name:"source.pdf"} as File)).rejects.toThrow();await expect(api.fileValues({...file,size:131073} as File)).rejects.toThrow();await expect(api.fileValues({...file,arrayBuffer:async()=>new Uint8Array([255]).buffer} as File)).rejects.toThrow();});

it("pins archive status and capture to the current revision without automatic retries",async()=>{
 const v={schema_version:1,document_id:row.id,revision:1,state:"verified",versions:1,verified_versions:1,verified_bytes:19,checked_at:row.updated_at};
 const fetch=mock(v);expect((await api.archive(row,true,"synthetic",signal())).state).toBe("verified");expect(fetch).toHaveBeenCalledTimes(1);expect(fetch.mock.calls[0][0]).toBe(`/api/v1/documents/${row.id}/archive`);expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({scope:row.scope,expected_revision:1});
 mock({...v,state:"disabled",verified_versions:0,verified_bytes:0});expect((await api.archive(row,false,"synthetic",signal())).state).toBe("disabled");
 for(const change of [{document_id:row.owner_id},{revision:2},{versions:2},{verified_versions:2},{verified_bytes:-1},{verified_bytes:131073},{state:"verified",verified_versions:0},{state:"partial"},{state:"disabled"},{checked_at:"bad"}]){mock({...v,...change});await expect(api.archive(row,false,"synthetic",signal())).rejects.toThrow("Invalid document");}
});

const extraction={engine:"poppler-text-v1",version:"25.03.0",status:"ready",pages:2,page_spans:[{page:1,start_line:1,end_line:1},{page:2,start_line:2,end_line:2}],empty_pages:[]};
it("validates PDF derivation, failed states and strict page provenance",()=>{
 const pdf={...row,filename:"source.pdf",text_origin:"pdf_text",text_sha256:"b".repeat(64),extraction};
 expect(api.parseDocument(pdf).extraction?.pages).toBe(2);
 expect(api.parseDocument({...pdf,line_count:0,content_text:"",extraction:{...extraction,status:"no_text",pages:1,page_spans:[]}}).extraction?.status).toBe("no_text");
 for(const change of [{text_sha256:"bad"},{reviewed:true,line_count:0,content_text:"",extraction:{...extraction,status:"no_text",page_spans:[]}},{extraction:{...extraction,page_spans:[{page:2,start_line:1,end_line:2}]}},{extraction:{...extraction,empty_pages:[2,1]}},{extraction:{...extraction,status:"unavailable",version:"unavailable"}},{filename:"source.txt"}])expect(()=>api.parseDocument({...pdf,...change})).toThrow("Invalid document");
});
it("preserves PDF bytes without decoding them as UTF-8 and retains the upload key",async()=>{
 const file=new File([new Uint8Array([37,80,68,70,45,255,0])],"synthetic.pdf");
 expect((await api.fileValues(file)).original_base64).toBe("JVBERi3/AA==");
 const pdf={...row,filename:"synthetic.pdf",text_origin:"pdf_text",text_sha256:"b".repeat(64),extraction};
 const fetch=mock(pdf);await api.upload(row.scope,{ingest_key:"33333333-3333-4333-8333-333333333333",filename:file.name,original_base64:"JVBERi3/AA=="},"synthetic",signal());
 expect(JSON.parse(fetch.mock.calls[0][1].body).ingest_key).toBe("33333333-3333-4333-8333-333333333333");
});

it("validates explicit OCR provenance and its two-page bound",async()=>{
 const ocr={...row,revision:2,filename:"synthetic.pdf",text_origin:"pdf_text",text_sha256:"b".repeat(64),extraction:{...extraction,engine:"poppler-tesseract-v1"}};
 const fetch=mock(ocr);expect((await api.action(row,"extract",{mode:"ocr"},"synthetic",signal())).extraction?.engine).toBe("poppler-tesseract-v1");
 expect(JSON.parse(fetch.mock.calls[0][1].body)).toMatchObject({mode:"ocr",expected_revision:1});
 expect(()=>api.parseExtraction({...ocr.extraction,status:"no_text",pages:3,page_spans:[]},0)).toThrow("Invalid document");
 expect(()=>api.parseExtraction({...ocr.extraction,engine:"unknown-ocr"},2)).toThrow("Invalid document");
});
it("lets only a marked background OCR result use the 12-page cap",()=>{
 const twelve=(over:object={})=>({engine:"poppler-tesseract-v1",version:"25.03.0",status:"ready",pages:12,page_spans:Array.from({length:12},(_,i)=>({page:i+1,start_line:i+1,end_line:i+1})),empty_pages:[],...over});
 expect(api.parseExtraction(twelve({mode:"background"}),12)).toMatchObject({pages:12,mode:"background"});
 expect(()=>api.parseExtraction(twelve(),12)).toThrow("Invalid document");
 expect(()=>api.parseExtraction(twelve({mode:"background",pages:13}),13)).toThrow("Invalid document");
 for(const mode of ["sync","",null,1,true])expect(()=>api.parseExtraction(twelve({mode}),12)).toThrow("Invalid document");
 expect(()=>api.parseExtraction(twelve({mode:"background",engine:"poppler-text-v1"}),12)).toThrow("Invalid document");
 const two=twelve({pages:2,page_spans:twelve().page_spans.slice(0,2)});
 expect(api.parseExtraction(two,2)).not.toHaveProperty("mode");
});

// Spec 112: raw-byte PDF upload and download above the 128 KiB encoded limit.
const MIB=1024*1024;
const sha=async(bytes:Uint8Array<ArrayBuffer>)=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),x=>x.toString(16).padStart(2,"0")).join("");
const pdfBytes=(size:number)=>{const b=new Uint8Array(size);b.set([37,80,68,70,45]);for(let i=5;i<size;i++)b[i]=i%251;return b as Uint8Array<ArrayBuffer>;};
const pdfRow=(over:Partial<api.Document>={})=>({...row,filename:"report.pdf",text_origin:"pdf_text" as const,text_sha256:"b".repeat(64),extraction,...over}) as unknown as api.Document;
it("accepts a document of exactly 8 MiB and refuses one byte more",()=>{
 expect(api.parseDocument(pdfRow({byte_size:8*MIB})).byte_size).toBe(8*MIB);
 expect(()=>api.parseDocument(pdfRow({byte_size:8*MIB+1}))).toThrow("Invalid document");
});
it("sends a PDF above 128 KiB as raw bytes with its digest and checks the reply against both",async()=>{
 const bytes=pdfBytes(300000),file=new File([bytes],"report.pdf"),digest=await sha(bytes);
 const prepared=await api.prepareFile(file);expect(prepared.kind).toBe("binary");
 const reply=pdfRow({filename:"report.pdf",sha256:digest,byte_size:bytes.length});
 const fetch=mock(reply);
 const key="33333333-3333-4333-8333-333333333333";
 const saved=await api.uploadBinary(row.scope,{title:"Synthetic report",source_reference:"Synthetic source",ingest_key:key},file,"synthetic",signal());
 expect(saved.byte_size).toBe(300000);
 const [url,init]=fetch.mock.calls[0];
 expect(url).toBe("/api/v1/documents/upload");
 expect(init).toMatchObject({method:"POST",credentials:"same-origin",cache:"no-store",redirect:"error",body:file});
 expect(init.headers["Content-Type"]).toBe("application/pdf");
 expect(init.headers["X-Butler-Sha256"]).toBe(digest);
 expect(init.headers["X-CSRF-Token"]).toBe("synthetic");
 const meta=JSON.parse(atob(init.headers["X-Butler-Upload"].replaceAll("-","+").replaceAll("_","/")));
 expect(meta).toEqual({scope:row.scope,title:"Synthetic report",source_reference:"Synthetic source",filename:"report.pdf",ingest_key:key});
 // A reply that names other bytes than were sent is refused.
 mock({...reply,sha256:"0".repeat(64)});
 await expect(api.uploadBinary(row.scope,{title:"t",source_reference:"s",ingest_key:key},file,"synthetic",signal())).rejects.toThrow("Invalid document");
 mock({...reply,byte_size:299999});
 await expect(api.uploadBinary(row.scope,{title:"t",source_reference:"s",ingest_key:key},file,"synthetic",signal())).rejects.toThrow("Invalid document");
});
it("chooses the encoded path for small files and refuses oversized, mislabelled or empty PDFs before any request",async()=>{
 const fetch=vi.fn();vi.stubGlobal("fetch",fetch);
 expect((await api.prepareFile(new File([pdfBytes(1000)],"small.pdf"))).kind).toBe("json");
 expect((await api.prepareFile(new File(["Synthetic note"],"note.md"))).kind).toBe("json");
 await expect(api.prepareFile(new File([pdfBytes(8*MIB+1)],"big.pdf"))).rejects.toThrow("8 MiB");
 const notPdf=pdfBytes(200000);notPdf[0]=71;
 await expect(api.prepareFile(new File([notPdf],"fake.pdf"))).rejects.toThrow("valid header");
 await expect(api.prepareFile(new File([new Uint8Array(200000)],"big.md"))).rejects.toThrow();
 await expect(api.uploadBinary(row.scope,{title:"t",source_reference:"s",ingest_key:"x"},new File([],"empty.pdf"),"synthetic",signal())).rejects.toThrow();
 await expect(api.uploadBinary(row.scope,{title:"t",source_reference:"s",ingest_key:"x"},new File([pdfBytes(300000)],"report.txt"),"synthetic",signal())).rejects.toThrow();
 expect(fetch).not.toHaveBeenCalled();
});
it.each([413,400,408,411,429,415])("explains a %s refusal of an upload without echoing the server",async status=>{
 vi.stubGlobal("fetch",vi.fn().mockResolvedValue(new Response("Synthetic private error",{status})));
 const err=await api.uploadBinary(row.scope,{title:"t",source_reference:"s",ingest_key:"k"},new File([pdfBytes(200000)],"r.pdf"),"synthetic",signal()).catch(e=>e);
 expect(err).toBeInstanceOf(api.DocumentError);expect(err.message).toContain("Nothing was saved");expect(err.message).not.toContain("Synthetic private");
});
function binaryReply(bytes:Uint8Array<ArrayBuffer>,digest:string,over:Record<string,string>={}){
 return new Response(bytes,{headers:{"Content-Type":"application/pdf","Content-Disposition":`attachment; filename="${row.id}-v1.pdf"`,"X-Butler-Sha256":digest,"X-Butler-Revision":"1","X-Butler-Current-Revision":"1",...over}});
}
it("downloads a large current original as bytes and verifies the digest before returning it",async()=>{
 const bytes=pdfBytes(500000),digest=await sha(bytes),current=pdfRow({sha256:digest,byte_size:bytes.length});
 const fetch=vi.fn().mockResolvedValue(binaryReply(bytes,digest));vi.stubGlobal("fetch",fetch);
 const got=await api.original(current,1,"synthetic",signal());
 expect(got.bytes).toEqual(bytes);expect(got.filename).toBe(`${row.id}-v1.pdf`);
 expect(fetch.mock.calls[0][0]).toBe(`/api/v1/documents/${row.id}/original/download`);
 expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({scope:row.scope,expected_revision:1,version:1,acknowledge_copy_limits:true});
 for(const over of <Record<string,string>[]>[{"X-Butler-Sha256":"0".repeat(64)},{"X-Butler-Revision":"2"},{"X-Butler-Current-Revision":"2"},{"Content-Disposition":'attachment; filename="../x.pdf"'},{"X-Butler-Sha256":"bad"}]){
  vi.stubGlobal("fetch",vi.fn().mockResolvedValue(binaryReply(bytes,digest,over)));
  await expect(api.original(current,1,"synthetic",signal())).rejects.toThrow("Invalid document");
 }
 vi.stubGlobal("fetch",vi.fn().mockResolvedValue(binaryReply(bytes.slice(0,100) as Uint8Array<ArrayBuffer>,digest)));
 await expect(api.original(current,1,"synthetic",signal())).rejects.toThrow("Invalid document");
});
it("falls back to the binary reply when the encoded one answers 413 for an older version",async()=>{
 const bytes=pdfBytes(400000),digest=await sha(bytes);
 const older=pdfRow({revision:2,sha256:"c".repeat(64),byte_size:100});
 const fetch=vi.fn().mockResolvedValueOnce(new Response("{}",{status:413})).mockResolvedValueOnce(binaryReply(bytes,digest,{"X-Butler-Current-Revision":"2",'Content-Disposition':`attachment; filename="${row.id}-v1.pdf"`}));
 vi.stubGlobal("fetch",fetch);
 expect((await api.original(older,1,"synthetic",signal())).bytes).toEqual(bytes);
 expect(fetch).toHaveBeenCalledTimes(2);expect(fetch.mock.calls[1][0]).toContain("/original/download");
});
