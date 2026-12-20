import {test,expect,type Page} from "@playwright/test";
import {createHash} from "node:crypto";
// Spec 116 browser pass for A5 against the isolated stack of scripts/answers-local-trial.sh, after its `seed` step.
// It needs the host Qwen4 and is deliberately NOT part of scripts/test-containers.sh: hosted CI has no host model,
// so a switched-on copy there could only fail or skip. Without the variable below it is skipped, which proves nothing.
test.skip(process.env.BUTLER_ANSWERS_LOCAL_QWEN_BROWSER_TESTS!=="1","Requires the isolated stack with the host Qwen4 and the seeded synthetic corpus");
const CASES:[string,"en"|"fr"|"es",string,string][]=[
 ["en","en","What is the total of the Northwind invoice?","TOTAL 123.45 EUR"],
 ["fr","fr","Quel est le montant total de la facture Lumière ?","87,60"],
 ["es-unaccented","es","Cual es el importe total de la factura Sol Norte?","45,00"],
 ["fr-late","fr","Jusqu'à quelle date la chaudière est-elle couverte ?","31 décembre 2031"],
];
async function login(page:Page,slug:string,password:string){await page.goto("/");await page.getByLabel("Username",{exact:true}).fill(slug);await page.getByLabel("Password",{exact:true}).fill(password);const response=page.waitForResponse(r=>r.url().endsWith("/api/v1/auth/login"));await page.getByRole("button",{name:"Sign in",exact:true}).click();expect((await response).status()).toBe(200);}
async function answers(page:Page){await page.getByRole("navigation",{name:"Local records"}).getByRole("button",{name:"Document answers",exact:true}).click();}
async function ask(page:Page,language:string,question:string){await page.getByLabel("Question language",{exact:true}).selectOption(language);await page.getByLabel("Ask Butler",{exact:true}).fill(question);const response=page.waitForResponse(r=>r.url().endsWith("/api/v1/document-answers"),{timeout:60000});await page.getByRole("button",{name:"Ask reviewed documents",exact:true}).click();const r=await response;expect(r.status()).toBe(200);const sent=JSON.parse(r.request().postData()??"{}");delete sent.question;test.info().annotations.push({type:"request",description:JSON.stringify(sent)});return r.json();}
// The same digest as scripts/answers-local-trial.py (sources_digest): line ranges and quoted text of the evidence offered to the model.
const digest=(a:{sources:{start_line:number;end_line:number;text:string}[]})=>createHash("sha256").update(JSON.stringify(a.sources.map(s=>[s.start_line,s.end_line,s.text]))).digest("hex");

test("the four synthetic cases give exact cited answers from the local Qwen4, and another account sees none",async({page,browser})=>{
 test.setTimeout(300000);
 await login(page,"mvp01-owner",process.env.BUTLER_MVP01_OWNER_PASSWORD??"");await answers(page);await page.getByLabel("Answer scope",{exact:true}).selectOption("household_shared");
 for(const [name,language,question,needle] of CASES){
  const started=Date.now();const answer=await ask(page,language,question);const wall=(Date.now()-started)/1000;
  test.info().annotations.push({type:`case ${name}`,description:`${answer.status} model_invoked=${answer.model_invoked} wall=${wall}s max_bytes=${answer.max_bytes} sources_sha256=${digest(answer)}`});
  expect(answer.status,name).toBe("answered");expect(answer.model_invoked).toBe(true);expect(answer.execution_allowed).toBe(false);
  const quotes=page.getByRole("region",{name:"Cited answer quotations",exact:true});await expect(quotes).toContainText(needle);await expect(quotes.locator("script")).toHaveCount(0);
  expect(answer.passages.every((p:{text:string;document:{title:string}})=>!p.document.title.endsWith("decoy"))).toBe(true);
 }
 const unanswerable=await ask(page,"en","Who signed the Northwind invoice?");
 test.info().annotations.push({type:"case unanswerable",description:`${unanswerable.status} model_invoked=${unanswerable.model_invoked}`});
 expect(["insufficient","conflicting","no_sources"]).toContain(unanswerable.status);await expect(page.getByRole("region",{name:"Cited answer quotations",exact:true})).toHaveCount(0);
 expect((await ask(page,"en","Zyxwvut quuxplugh frobnicate?")).model_invoked).toBe(false);
 expect(await page.evaluate(()=>JSON.stringify(localStorage))).not.toContain("Northwind");
 const context=await browser.newContext({baseURL:process.env.BUTLER_E2E_ORIGIN});
 try{const peer=await context.newPage();await login(peer,"mvp01-peer",process.env.BUTLER_MVP01_PEER_PASSWORD??"");await answers(peer);
  await peer.getByLabel("Answer scope",{exact:true}).selectOption("member_b_private");
  const other=await ask(peer,"en",CASES[0][2]);expect(other.status).toBe("no_sources");expect(other.model_invoked).toBe(false);await expect(peer.locator("body")).not.toContainText("123.45");
 }finally{await context.close();}
});
