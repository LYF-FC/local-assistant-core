import {test,expect,type Page} from "@playwright/test";
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";

// Spec 112: a binary PDF above the old 128 KiB limit from upload through original view, review and a cited excerpt,
// and the refusals that must leave the library unchanged. Runs in the isolated PDF worker phase with the generated
// synthetic cases (scripts/pdf-worker-cases.py). Filing to the local folder needs the folder-pilot stack, which hosted
// CI does not run; that part is covered by the filing-worker tests and the owner-run local-folder rehearsal.
test.skip(process.env.BUTLER_PDF_BROWSER_TESTS!=="1","Requires the isolated PDF worker phase");
const cases:{name:string;original:string;status:string;text:string;pages:number}[]=process.env.BUTLER_PDF_BROWSER_TESTS==="1"?JSON.parse(readFileSync(process.env.BUTLER_PDF_BROWSER_CASES!,"utf8")):[];
const MIB=1024*1024;
const sha=(bytes:Buffer)=>createHash("sha256").update(bytes).digest("hex");
const fixture=(name:string)=>Buffer.from(cases.find(x=>x.name===name)!.original,"base64");
async function login(page:Page){await page.goto("/");await page.getByLabel("Username",{exact:true}).fill("browser-documents-binary");await page.getByLabel("Password",{exact:true}).fill("synthetic-browser-password-only-0123456789");const response=page.waitForResponse(r=>r.url().endsWith("/api/v1/auth/login"));await page.getByRole("button",{name:"Sign in",exact:true}).click();expect((await response).status()).toBe(200);await page.getByRole("navigation",{name:"Local records"}).getByRole("button",{name:"Documents",exact:true}).click();await expect(page.getByRole("button",{name:"Reload documents",exact:true})).toBeEnabled();}
async function draft(page:Page,title:string,file:{name:string;mimeType:string;buffer:Buffer}){await page.getByRole("button",{name:"Upload document",exact:true}).click();await page.getByLabel("Document title",{exact:true}).fill(title);await page.getByLabel("Original file",{exact:true}).setInputFiles(file);}
const listed=(page:Page)=>page.getByRole("region",{name:"Documents",exact:true}).getByRole("listitem");

test("a 12-page digital PDF above 128 KiB uploads as raw bytes and is reviewed, cited and downloaded byte for byte",async({page})=>{
 const original=fixture("large-digital");
 expect(original.length).toBe(12*131072);
 await login(page);
 await draft(page,"Synthetic twelve page report",{name:"report.pdf",mimeType:"application/pdf",buffer:original});
 const upload=page.waitForResponse(r=>new URL(r.url()).pathname==="/api/v1/documents/upload"&&r.request().method()==="POST");
 await page.getByRole("button",{name:"Save document",exact:true}).click();
 const response=await upload;expect(response.status()).toBe(201);
 // The request body is the file itself, not an encoded copy, and the stored record names the same bytes.
 const request=response.request();
 expect(request.headers()["content-type"]).toBe("application/pdf");
 // Chromium does not expose a File body to postDataBuffer(), so the declared length is checked here and the server's own SHA-256 below.
 expect((await request.allHeaders())["content-length"]).toBe(String(original.length));
 const row=await response.json();
 expect(row.byte_size).toBe(original.length);expect(row.sha256).toBe(sha(original));
 expect(row.extraction.status).toBe("ready");expect(row.extraction.pages).toBe(12);expect(row.reviewed).toBe(false);
 await page.getByRole("button",{name:"Synthetic twelve page report",exact:true}).click();
 const panel=page.getByRole("region",{name:"PDF extraction",exact:true});
 await expect(panel).toContainText("12 pages");
 // The original view renders its first pages from the binary reply.
 await page.getByLabel("Acknowledge document copy limits",{exact:true}).check();
 const view=page.waitForResponse(r=>new URL(r.url()).pathname===`/api/v1/documents/${row.id}/original/download`);
 await page.getByRole("button",{name:"View original pages",exact:true}).click();
 expect((await view).status()).toBe(200);
 await expect(page.getByRole("img",{name:"Original page 1 of 12"})).toBeVisible();
 // Review and a cited excerpt from the first page.
 await page.getByRole("button",{name:"Correct and review",exact:true}).click();
 await page.getByRole("form",{name:"Correct document form"}).getByRole("checkbox").check();
 await page.getByRole("button",{name:"Save document",exact:true}).click();
 await page.getByRole("button",{name:"Synthetic twelve page report",exact:true}).click();
 await page.getByRole("button",{name:"Prepare cited excerpt",exact:true}).click();
 const cited=page.getByRole("region",{name:"Cited document excerpt",exact:true});
 await expect(cited).toContainText("Synthetic report page 1 line 1");await expect(cited).toContainText("PDF pages 1");
 // The download is exactly the uploaded file.
 await page.getByLabel("Acknowledge document copy limits",{exact:true}).check();
 const downloaded=page.waitForEvent("download");
 await page.getByRole("button",{name:"Download current original",exact:true}).click();
 const stream=await (await downloaded).createReadStream();const chunks:Buffer[]=[];for await(const chunk of stream!)chunks.push(chunk as Buffer);
 const got=Buffer.concat(chunks);expect(got.length).toBe(original.length);expect(sha(got)).toBe(sha(original));
 await page.setViewportSize({width:390,height:844});await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});

test("a 13-page PDF above 128 KiB is kept as an original, flagged over the page limit and cannot be reviewed",async({page})=>{
 await login(page);
 await draft(page,"Synthetic thirteen page report",{name:"long.pdf",mimeType:"application/pdf",buffer:fixture("large-page-limit")});
 const upload=page.waitForResponse(r=>new URL(r.url()).pathname==="/api/v1/documents/upload");
 await page.getByRole("button",{name:"Save document",exact:true}).click();
 const response=await upload;expect(response.status()).toBe(201);
 const row=await response.json();expect(row.extraction.status).toBe("resource_limit");expect(row.byte_size).toBe(fixture("large-page-limit").length);
 await page.getByRole("button",{name:"Synthetic thirteen page report",exact:true}).click();
 await expect(page.getByRole("region",{name:"PDF extraction",exact:true})).toContainText("resource limit");
 await expect(page.getByRole("button",{name:"Prepare cited excerpt",exact:true})).toHaveCount(0);
});

test("a PDF over 8 MiB and a file that is not a PDF are refused with nothing saved",async({page})=>{
 await login(page);
 const before=await listed(page).count();
 // Over the limit: refused in the browser before any request leaves it.
 let requests=0;page.on("request",r=>{if(new URL(r.url()).pathname==="/api/v1/documents/upload")requests++;});
 const big=Buffer.alloc(8*MIB+1,0x61);big.write("%PDF-1.4\n");
 await draft(page,"Synthetic oversized report",{name:"huge.pdf",mimeType:"application/pdf",buffer:big});
 await page.getByRole("button",{name:"Save document",exact:true}).click();
 await expect(page.getByRole("alert")).toContainText("8 MiB");
 expect(requests).toBe(0);
 // Wrong header above 128 KiB: refused in the browser too.
 await page.getByLabel("Original file",{exact:true}).setInputFiles({name:"fake.pdf",mimeType:"application/pdf",buffer:Buffer.alloc(200000,0x61)});
 await page.getByRole("button",{name:"Save document",exact:true}).click();
 await expect(page.getByRole("alert")).toContainText("valid header");
 expect(requests).toBe(0);
 // An oversized body that bypasses the page is refused, and nothing is stored.
 const refused=await page.evaluate(async size=>{
  const bytes=new Uint8Array(size);bytes.set([37,80,68,70,45]);
  const digest=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),x=>x.toString(16).padStart(2,"0")).join("");
  const meta=btoa(JSON.stringify({scope:"member_a_private",title:"t",filename:"x.pdf",ingest_key:crypto.randomUUID()})).replaceAll("+","-").replaceAll("/","_").replace(/=+$/,"");
  const r=await fetch("/api/v1/documents/upload",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/pdf","X-Butler-Upload":meta,"X-Butler-Sha256":digest},body:bytes});
  return r.status;
 },8*1024*1024+1);
 // The page is bypassed: the proxy bound for this one route answers before the API sees a byte.
 expect(refused).toBe(413);
 await page.getByRole("button",{name:"Reload documents",exact:true}).click();
 await expect(listed(page)).toHaveCount(before);
});

test("an interrupted upload stores nothing and the same draft key can be retried once without duplication",async({page})=>{
 await login(page);
 const original=fixture("large-digital");
 let first=true;const ids:string[]=[];
 await page.route("**/api/v1/documents/upload",async route=>{
  if(first){first=false;await route.abort("connectionreset");return;}
  const response=await route.fetch();ids.push((await response.json()).id);await route.fulfill({response});
 });
 await draft(page,"Synthetic retry report",{name:"retry.pdf",mimeType:"application/pdf",buffer:original});
 await page.getByRole("button",{name:"Save document",exact:true}).click();
 await expect(page.getByRole("alert")).toBeVisible();
 await expect(listed(page).filter({hasText:"Synthetic retry report"})).toHaveCount(0);
 await page.getByRole("button",{name:"Save document",exact:true}).click();
 await expect(page.getByRole("form",{name:"Upload document form"})).toHaveCount(0);
 await page.getByRole("button",{name:"Reload documents",exact:true}).click();
 await expect(listed(page).filter({hasText:"Synthetic retry report"})).toHaveCount(1);
 expect(ids.length).toBe(1);
});
