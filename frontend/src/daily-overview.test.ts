import { afterEach, expect, it, vi } from "vitest";
import { documentAttention, loadOverview, localDay, OverviewDenied, validSelection, type Selection } from "./daily-overview";
import type { Document } from "./documents-api";
import {task} from "./test-support/tasks";
const owner="22222222-2222-4222-8222-222222222222",other="33333333-3333-4333-8333-333333333333",id="11111111-1111-4111-8111-111111111111";
const session={user:{id:owner,display_name:"Synthetic owner",scopes:["member_a_private"]},csrfToken:"synthetic-csrf"};
const choice:Selection={scope:"member_a_private",day:"2026-10-25",timezone:"UTC"};
const doc:Document={id,owner_id:owner,scope:choice.scope,state:"active",revision:1,created_at:"2026-11-08T00:00:00Z",updated_at:"2026-11-08T00:00:00Z",can_edit:true,title:"Synthetic review",filename:"synthetic.txt",source_reference:"Synthetic source",reviewed:false,sha256:"a".repeat(64),byte_size:5,line_count:1,text_origin:"original_utf8",content_text:"Private original not retained"};
function briefing(){return {schema_version:1,...choice,checked_at:new Date().toISOString(),valid_until:new Date(Date.now()+55000).toISOString(),start_at:"2026-10-25T00:00:00Z",end_at:"2026-10-26T00:00:00Z",calendars:[],events:[],tasks:[],memories:[],truncated:{calendars:false,events:false,tasks:false,memories:false},notice:"Synthetic bounded snapshot"};}
function documents(){return {schema_version:1,mode:"document_page",actor_id:owner,checked_at:new Date().toISOString(),page_limit:25,managed_copy:null,filters:{scope:choice.scope,reviewed_only:false,search:"",after:null},items:[doc],next_cursor:null};}
function reminders(){return {schema_version:1,checked_at:new Date().toISOString(),owner_id:owner,scope:choice.scope,state:"all",after:null,items:[],next_cursor:null,managed_copy:null,preferences:{schema_version:1,revision:0,enabled:false,timezone:"UTC",quiet_start:1320,quiet_end:480,daily_limit:5}};}
function mock(change?:(path:string)=>Response|undefined){const fetch=vi.fn(async(path:string)=>change?.(path)??new Response(JSON.stringify(path.includes("calendars")?briefing():path.includes("reminders")?reminders():documents())));vi.stubGlobal("fetch",fetch);return fetch;}
afterEach(()=>{vi.unstubAllGlobals();vi.useRealTimers();});
it("uses three protected bounded reads only, strips originals and pins source expiry",async()=>{vi.useFakeTimers();const fetch=mock(),signal=new AbortController().signal,result=await loadOverview(session,choice,signal);expect(fetch).toHaveBeenCalledTimes(3);for(const [path,options]of fetch.mock.calls as unknown as [string,RequestInit][]){expect(path).toMatch(/^\/api\/v1\/(calendars\/briefing|reminders\/query|documents\/query)$/);expect(options).toMatchObject({method:"POST",credentials:"same-origin",cache:"no-store",redirect:"error",signal,headers:{"X-CSRF-Token":session.csrfToken}});expect(JSON.parse(options.body as string)).toMatchObject({scope:choice.scope});}expect(result.documents.state).toBe("available");expect(JSON.stringify(result.documents)).not.toContain("Private original");expect(Date.parse(result.expiresAt)-Date.parse(result.startedAt)).toBeLessThanOrEqual(55000);});
it.each([401,403,404,410])("fails the entire batch closed on authority denial %s",async status=>{const fetch=mock(path=>path.includes("reminders")?new Response("Private internal error",{status}):undefined);await expect(loadOverview(session,choice,new AbortController().signal)).rejects.toMatchObject({status,name:"Error"});expect(fetch).toHaveBeenCalledTimes(3);});
it("refuses ungranted/admin-only selections before any request",async()=>{const fetch=mock();await expect(loadOverview({...session,user:{...session.user,scopes:["technical_admin"]}},choice,new AbortController().signal)).rejects.toBeInstanceOf(OverviewDenied);expect(fetch).not.toHaveBeenCalled();});
it.each(["calendars","reminders","documents"])("keeps independent sections but never calls failed %s empty",async service=>{mock(path=>path.includes(service)?new Response("secret provider traceback",{status:503}):undefined);const result=await loadOverview(session,choice,new AbortController().signal);const key=service==="calendars"?"briefing":service;expect(result[key as "briefing"|"reminders"|"documents"]).toEqual({state:"unavailable"});expect(JSON.stringify(result)).not.toContain("traceback");});
it.each(["actor","private_owner","scope","shape"])("withholds malformed/mismatched document %s",async change=>{mock(path=>{if(!path.includes("documents"))return;const value=documents();if(change==="actor")value.actor_id=other;if(change==="private_owner")value.items=[{...doc,owner_id:other}];if(change==="scope")value.filters.scope="member_b_private";if(change==="shape")value.items=[{} as Document];return new Response(JSON.stringify(value));});expect((await loadOverview(session,choice,new AbortController().signal)).documents).toEqual({state:"unavailable"});});
it("rejects revoked-owner reminders without publishing their payload",async()=>{mock(path=>path.includes("reminders")?new Response(JSON.stringify({...reminders(),owner_id:other})):undefined);expect((await loadOverview(session,choice,new AbortController().signal)).reminders).toEqual({state:"unavailable"});});
it("rejects an aborted generation even if transport resolves",async()=>{mock();const controller=new AbortController(),pending=loadOverview(session,choice,controller.signal);controller.abort();await expect(pending).rejects.toMatchObject({name:"AbortError"});});
it("caps fallback lifetime at request start rather than slow response completion",async()=>{vi.useFakeTimers();let release!:()=>void;const held=new Promise<void>(r=>release=r);mock(path=>path.includes("calendars")?new Response("Unavailable",{status:503}):undefined);const fetch=globalThis.fetch;vi.stubGlobal("fetch",async(...args:Parameters<typeof fetch>)=>{const response=await fetch(...args);await held;return response;});const start=Date.now(),pending=loadOverview(session,choice,new AbortController().signal);vi.setSystemTime(start+45000);release();expect(Date.parse((await pending).expiresAt)).toBe(start+60000);});
it.each([{day:"2026-02-30"},{day:"0000-01-01"},{day:"2026-1-01"},{timezone:"No/Such_Zone"},{timezone:"UTC\n"}])("rejects invalid selection without requests",async change=>{const fetch=mock();expect(validSelection({...choice,...change})).toBe(false);await expect(loadOverview(session,{...choice,...change},new AbortController().signal)).rejects.toThrow();expect(fetch).not.toHaveBeenCalled();});
it("uses local calendar components without UTC date slicing",()=>{const day=new Date(2026,10,9,23,30);vi.spyOn(day,"toISOString").mockImplementation(()=>{throw new Error("UTC slicing forbidden");});expect(localDay(day)).toBe("2026-11-09");});
it.each(["no_text","encrypted","invalid","resource_limit","unavailable"] as const)("exposes extraction %s as attention rather than success",status=>{expect(documentAttention({...doc,extraction:{engine:"poppler-text-v1",version:"unavailable",status,pages:0,page_spans:[],empty_pages:[]}})).not.toBeNull();});
it("distinguishes unreviewed text, reviewed text and forgotten sources",()=>{expect(documentAttention(doc)).toBe("Text review needed");expect(documentAttention({...doc,reviewed:true})).toBeNull();expect(documentAttention({...doc,state:"forgotten"})).toBeNull();});

it.each(["calendar","task"])("withholds another owner's private %s briefing",async kind=>{mock(path=>{if(!path.includes("calendars"))return;const value:Record<string,unknown>=briefing();if(kind==="calendar")value.calendars=[{id,owner_id:other,scope:choice.scope,state:"active",revision:1,created_at:new Date().toISOString(),updated_at:new Date().toISOString(),can_edit:false,label:"Forbidden calendar marker",status:"ready",fetched_at:new Date().toISOString(),start_date:choice.day,end_date:"2026-10-26",timezone:"UTC",covers_day:true,stale:false}];else value.tasks=[{...task,owner_id:other,due_at:"2026-10-25T12:00:00Z",overdue:false}];return new Response(JSON.stringify(value));});const result=await loadOverview(session,choice,new AbortController().signal);expect(result.briefing).toEqual({state:"unavailable"});expect(JSON.stringify(result)).not.toContain(other);});

// ---- Honest source wording, limits and markers (briefing version 2) --------------------------------
import { eventMarks, limitNotes, sourceNote } from "./daily-overview";
import type { AgendaCalendar, AgendaEvent, Briefing } from "./calendars-api";
const cal=(change:Partial<AgendaCalendar>)=>({covers_day:true,stale:false,status:"setup_required",mode:"provider",as_of:"2026-11-08T10:00:00Z",unreadable:0,...change}) as AgendaCalendar;
it.each([
 ["available",/available as of .*not a live provider check/],
 ["stale",/stale as of .*last-known/],
 ["unavailable",/unavailable as of .*out of date/],
 ["blocked",/sync blocked \(freq_unsupported\).*may be incomplete/],
 ["limit_reached",/limit reached \(series_limit\).*may be incomplete/],
 ["unknown_coverage",/coverage unknown.*does not mean a free day/],
] as const)("words the %s state without implying a free day or a live check",(state,expected)=>{const text=sourceNote(cal({source_state:state,blocked_reason:state==="blocked"?"freq_unsupported":state==="limit_reached"?"series_limit":null}));expect(text).toMatch(expected);if(state!=="available")expect(text).not.toMatch(/live provider check\.$/);});
it("reports unreadable stored items in the source note and the limit notes",()=>{expect(sourceNote(cal({source_state:"unknown_coverage",unreadable:2}))).toContain("2 stored items could not be read");const note=limitNotes({truncated:{calendars:false,events:false,tasks:false,memories:false},limits:{sources:{shown:1,truncated:false,omitted_at_least:0},events:{shown:1,truncated:false,omitted_at_least:0},tasks:{shown:0,truncated:false,omitted_at_least:0},memories:{shown:0,truncated:false,omitted_at_least:0},unreadable_items:2}} as unknown as Briefing);expect(note).toEqual(["2 stored calendar items could not be read; the agenda may be incomplete."]);});
it("states how many are shown and the lower bound omitted, and falls back to the version 1 booleans",()=>{const limits={sources:{shown:25,truncated:true,omitted_at_least:1},events:{shown:100,truncated:true,omitted_at_least:20},tasks:{shown:0,truncated:false,omitted_at_least:0},memories:{shown:0,truncated:false,omitted_at_least:0},unreadable_items:0};expect(limitNotes({truncated:{},limits} as unknown as Briefing)).toEqual(["Showing 25 calendar sources; at least 1 more exist and are not shown.","Showing 100 calendar occurrences; at least 20 more exist and are not shown."]);expect(limitNotes({truncated:{calendars:false,events:true,tasks:false,memories:false}} as unknown as Briefing)).toEqual(["More events exist than this briefing can show."]);});
it("marks recurring, changed, multi-day and possible duplicate events without merging them",()=>{expect(eventMarks({recurring:true,exception:"modified",continues:true,days:["a","b"],possible_duplicate_of:["x"]} as unknown as AgendaEvent)).toBe("recurring; changed instance; continues across 2 days; possible duplicate of 1 other event (not merged)");expect(eventMarks({} as AgendaEvent)).toBe("");});
it("requests the one-day version 2 briefing from the overview",async()=>{const fetch=mock();await loadOverview(session,choice,new AbortController().signal);const call=(fetch.mock.calls as unknown as [string,RequestInit][]).find(([path])=>path.endsWith("/briefing"))!;expect(JSON.parse(call[1].body as string)).toMatchObject({horizon_days:1});});

// ---- Routine-derived agenda items (spec 092) -------------------------------------------------------
import { nextActionText, routineNote } from "./daily-overview";
import { type RoutineItem } from "./calendars-api";
const routine:RoutineItem={id,origin:"routine",routine_id:other,owner_id:owner,title:"Synthetic routine",local_date:choice.day,due_at:"2026-10-25T09:00:00+00:00",outcome:"created",task_id:id,task_status:"open"};
function withRoutines(rows:object[]=[routine],omitted=0,unreadable=0){const none={shown:0,truncated:false,omitted_at_least:0};return {...briefing(),needs_candidates:{items:[],truncated:false},next_actions:{items:[],truncated:false},schema_version:2,horizon_days:1,days:[{day:choice.day,start_at:"2026-10-25T00:00:00Z",end_at:"2026-10-26T00:00:00Z",events:0}],cancelled_count:0,limits:{sources:none,events:none,tasks:none,memories:none,unreadable_items:0,routines:{shown:rows.length,truncated:omitted>0,omitted_at_least:omitted},unreadable_routine_items:unreadable},routines:rows};}
const parsed=(value:unknown)=>parseBriefing(value,choice.scope,choice.day,choice.timezone);
// Calendar-derived needs and suggested next actions (spec 100).
it.each([["trusted",false],["untrusted",true]] as const)("words a %s busy-calendar candidate",(freshness,warns)=>{const text=needText({code:`calendar_overload_day:${id}`,rule:"calendar_overload_day",label:"candidate",confirmed:false,sources:[{type:"calendar_source",id}],freshness});expect(text).toContain("more than 6 events on one day");expect(text).toContain("applies to this whole calendar, on every day; it cannot be dismissed");expect(text.includes("freshness cannot be trusted")).toBe(warns);});
it("words both suggested next actions with their source",()=>{expect(nextActionText({action:"review_task",source:{type:"manual_task",id}})).toBe(`Review an overdue task: manual task ${id}.`);expect(nextActionText({action:"decide_approval",source:{type:"approval",id}})).toBe(`Decide a pending approval: approval ${id}.`);});
it("keeps routine items in their own section with limit and unreadable notes",()=>{const value=parsed(withRoutines([routine],3,1));expect(value.routines).toEqual([routine]);expect(value.events).toEqual([]);expect(limitNotes(value)).toEqual(["Showing 1 routine occurrences; at least 3 more exist and are not shown.","1 stored routine occurrence could not be read; the agenda may be incomplete."]);});
it.each([
 [{},/^Routine · 2026-10-25T09:00:00\+00:00 · Task open\.$/],
 [{task_status:"done"},/Task completed/],
 [{task_status:"cancelled"},/Task cancelled/],
 [{task_status:null},/Task no longer available/],
 [{outcome:"missed",task_id:null,task_status:null},/Missed; no task was created/],
 [{outcome:"dst_gap",due_at:null,task_id:null,task_status:null},/local time skipped.*Skipped/],
 [{outcome:"holiday",task_id:null,task_status:null},/Holiday; no task was created/],
 [{outcome:"holiday",due_at:null,task_id:null,task_status:null},/local time skipped.*Holiday/],
])("labels routine item %o",(change,expected)=>{const [row]=parsed(withRoutines([{...routine,...change}])).routines!;expect(routineNote(row)).toMatch(expected);});
it.each([{origin:"calendar"},{due_at:null},{due_at:"2026-10-27T09:00:00Z"},{outcome:"missed"},{task_status:"unknown"},{title:""}])("rejects malformed routine item %o",change=>{expect(()=>parsed(withRoutines([{...routine,...change}]))).toThrow();});
it.each(["member_a_private","household_shared"] as const)("withholds another owner's routine in the %s briefing",async scope=>{mock(path=>path.includes("calendars")?new Response(JSON.stringify({...withRoutines([{...routine,owner_id:other,title:"Forbidden routine marker"}]),scope})):undefined);const result=await loadOverview({...session,user:{...session.user,scopes:[scope]}},{...choice,scope},new AbortController().signal);expect(result.briefing).toEqual({state:"unavailable"});expect(JSON.stringify(result)).not.toContain("Forbidden routine marker");});
it("accepts the caller's own routine section",async()=>{mock(path=>path.includes("calendars")?new Response(JSON.stringify(withRoutines())):undefined);expect((await loadOverview(session,choice,new AbortController().signal)).briefing.state).toBe("available");});

// ---- Needs candidates (spec 090) -------------------------------------------------------------------
import { needText } from "./daily-overview";
import { parseBriefing } from "./calendars-api";
const docNeed={code:`document_review:${id}`,rule:"document_review" as const,label:"candidate" as const,confirmed:false as const,sources:[{type:"document",id}]};
const filingNeed={code:`filing_failed:${other}`,rule:"filing_failed" as const,label:"candidate" as const,confirmed:false as const,sources:[{type:"filing_execution",id:other},{type:"document",id}]};
function withNeeds(needs:unknown){return {...withRoutines([]),needs_candidates:needs};}
const parseNeeds=(needs:unknown)=>parseBriefing(withNeeds(needs),choice.scope,choice.day,choice.timezone);
it("keeps identifier-only candidates in server order and drops anything else",()=>{const result=parseNeeds({items:[{...docNeed,title:"Private payload"},filingNeed],truncated:true});expect(result.needs_candidates).toEqual({items:[docNeed,filingNeed],truncated:true});});
it.each([
 undefined,
 {items:[docNeed]},
 {items:[{...docNeed,confirmed:"true"}],truncated:false},
 {items:[{...docNeed,confirmed:null}],truncated:false},
 {items:[{...docNeed,confirmed:undefined}],truncated:false},
 {items:[{...docNeed,rule:"approval_pending",code:`approval_pending:${id}`}],truncated:false},
 {items:[{...docNeed,label:"confirmed"}],truncated:false},
 {items:[{...docNeed,rule:"inferred_need"}],truncated:false},
 {items:[{...docNeed,code:`document_review:${other}`}],truncated:false},
 {items:[{...docNeed,sources:[]}],truncated:false},
 {items:[{...docNeed,sources:[{type:"memory",id}]}],truncated:false},
 {items:[docNeed,docNeed],truncated:false},
 {items:[{...docNeed,rule:"task_due",code:`task_due:${id}`,sources:[{type:"manual_task",id}]}],truncated:false},
])("refuses missing or overstated candidates %#",needs=>{expect(()=>parseNeeds(needs)).toThrow();});
const overdueNeed={code:`task_overdue:${other}`,rule:"task_overdue" as const,label:"candidate" as const,confirmed:true,sources:[{type:"manual_task",id:other}]};
const approvalNeed={code:`approval_pending:${id}`,rule:"approval_pending" as const,label:"candidate" as const,confirmed:false,sources:[{type:"approval",id}]};
it("accepts overdue and approval candidates and a confirmed flag",()=>{expect(parseNeeds({items:[overdueNeed,approvalNeed],truncated:false}).needs_candidates?.items).toEqual([overdueNeed,approvalNeed]);});
it("words confirmed, overdue and approval candidates",()=>{expect(needText(overdueNeed)).toBe(`Confirmed candidate: An open task is overdue. Source: manual task ${other}.`);expect(needText(approvalNeed)).toBe(`Candidate, not confirmed: An approval is waiting for a decision. Source: approval ${id}.`);});
it("words every candidate as unconfirmed with its source references",()=>{expect(needText(docNeed)).toBe(`Candidate, not confirmed: A document is marked as not reviewed. Source: document ${id}.`);expect(needText(filingNeed)).toBe(`Candidate, not confirmed: A filing is recorded as failed. Source: filing execution ${other}, document ${id}.`);});

it("leaves routine limit notes out of the Calendar panel, which never shows routine items",()=>{const value=parsed(withRoutines([routine],3,1));expect(limitNotes(value,{routines:false})).toEqual([]);});
it.each([
 ["a duplicate item id",()=>({...withRoutines([routine,routine]),limits:{...withRoutines([routine,routine]).limits,routines:{shown:2,truncated:false,omitted_at_least:0}}})],
 ["a shown count that differs from the items",()=>({...withRoutines([routine]),limits:{...withRoutines([routine]).limits,routines:{shown:2,truncated:false,omitted_at_least:0}}})],
 ["a missing routine section",()=>{const {routines:_omitted,...rest}=withRoutines();return rest;}],
 ["a missing unreadable count",()=>{const v=withRoutines();const {unreadable_routine_items:_omitted,...limits}=v.limits;return {...v,limits};}],
])("refuses a version 2 briefing with %s",(_name,make)=>{expect(()=>parsed(make())).toThrow();});
