import { useEffect, useMemo, useState } from "react";
import type { Session } from "./api";
import { privateFirstScopes } from "./scope-preference";
import DiscoveryPanel from "./DiscoveryPanel";
import MemoryPanel from "./MemoryPanel";
import ContextPanel from "./ContextPanel";
import RemindersPanel from "./RemindersPanel";
import DocumentsPanel from "./DocumentsPanel";
import TasksPanel from "./TasksPanel";
import RoutinesPanel from "./RoutinesPanel";
import CalendarPanel from "./CalendarPanel";
import AnswersPanel from "./AnswersPanel";
import type { Document, DocumentIdentity } from "./documents-api";
import type { TaskScope } from "./tasks-api";
import InstallationPanel from "./InstallationPanel";
import DailyOverviewPanel from "./DailyOverviewPanel";
import type { Destination } from "./daily-overview";
import FinancePanel from "./FinancePanel";
import RecordSearchPanel from "./RecordSearchPanel";
import AttentionInboxPanel from "./AttentionInboxPanel";
import type { Open } from "./attention-inbox";
import type { SourceTarget } from "./record-search";
import ApprovalsPanel, { type ApprovalTarget } from "./ApprovalsPanel";
import OperationsPanel from "./OperationsPanel";
import WorkPanel from "./WorkPanel";
import CarePanel from "./CarePanel";
import CareModelPanel from "./CareModelPanel";
import { onSpoken, spokenText } from "./spoken";
import HomeDashboardPanel from "./HomeDashboardPanel";
import type { HomeTarget, SearchHandoff } from "./home-dashboard";

export default function RecordsWorkspace(props: { session: Session; onUnauthorized: () => void }) {
  const session = useMemo(() => ({ ...props.session, user: { ...props.session.user, scopes: privateFirstScopes(props.session.user.scopes) } }), [props.session]);
  const panelProps = { ...props, session };
  const [sourceTarget,setSourceTarget]=useState<SourceTarget|null>(null);
  const [documentTarget,setDocumentTarget]=useState<Document|null>(null);
  const [identityTarget,setIdentityTarget]=useState<DocumentIdentity|null>(null);
  const [reminderTarget,setReminderTarget]=useState<{scope:TaskScope;task_id:string}|null>(null);
  const [view, setView] = useState<"home" | "memory" | "discovery" | "context" | "work" | "tasks" | "reminders" | "documents" | "answers" | "calendar" | "routines" | "installation" | "overview" | "finance" | "operations" | "search" | "inbox" | "approvals" | "care" | "care-model">(() => spokenText() && session.user.scopes.includes("parents_child") ? "care" : "home");
  const [searchHandoff,setSearchHandoff]=useState<SearchHandoff|null>(null);
  const [approvalTarget,setApprovalTarget]=useState<ApprovalTarget|null>(null);
  const [destination,setDestination]=useState<Destination|null>(null);
  const mayCare=session.user.scopes.includes("parents_child");
  useEffect(()=>mayCare?onSpoken(()=>setView("care")):undefined,[mayCare]);
  function chooseView(next:typeof view){setSearchHandoff(null);setApprovalTarget(null);setIdentityTarget(null);setReminderTarget(null);setSourceTarget(null);setDocumentTarget(null);setDestination(null);setView(next);}
  function openOverviewTarget(target:Destination){setIdentityTarget(null);setReminderTarget(null);setSourceTarget(null);const scope=target.view==="calendar"?target.selection.scope:target.scope;if(!session.user.scopes.includes(scope))return;setDocumentTarget(target.view==="documents"?target.document??null:null);setDestination(target);setView(target.view);}
  function openSearchTarget(target:SourceTarget){if(!session.user.scopes.includes(target.scope))return;setSearchHandoff(null);setIdentityTarget(null);setReminderTarget(null);setDocumentTarget(null);setDestination(null);setSourceTarget(target);setView(target.kind==="task"?"tasks":"documents");}
  function openHomeTarget(target:HomeTarget){
    if(target.type==="destination")openOverviewTarget(target.destination);
    else if(target.view==="operations"&&!session.user.scopes.includes("technical_admin"))return;
    else chooseView(target.view);
  }
  // Home only prefills Search records; the person runs the search there.
  function openHomeSearch(handoff:SearchHandoff){if(!session.user.scopes.includes(handoff.scope))return;chooseView("search");setSearchHandoff(handoff);}
  function openInboxTarget(target:Open){
    if(target.type==="source")openSearchTarget(target.target);
    else if(target.type==="document"){if(!session.user.scopes.includes(target.target.scope))return;setSourceTarget(null);setDocumentTarget(null);setReminderTarget(null);setDestination(null);setIdentityTarget(target.target);setView("documents");}
    else if(target.type==="reminder"){if(!session.user.scopes.includes(target.scope))return;setSourceTarget(null);setDocumentTarget(null);setIdentityTarget(null);setDestination({view:"reminders",scope:target.scope});setReminderTarget({scope:target.scope,task_id:target.task_id});setView("reminders");}
    else if(target.type==="approval"){if(!session.user.scopes.includes(target.scope))return;setApprovalTarget({scope:target.scope,id:target.id});setView("approvals");}
    else openOverviewTarget(target.destination);
  }
  return <><nav aria-label="Local records" className="memory-actions records-nav"><button aria-pressed={view === "home"} onClick={()=>chooseView("home")}>Home</button>{session.user.scopes.some(scope=>["household_shared","member_a_private","member_b_private"].includes(scope))&&<button aria-pressed={view === "search"} onClick={()=>chooseView("search")}>Search records</button>}{session.user.scopes.includes("finance_private") && <button aria-pressed={view === "finance"} onClick={()=>chooseView("finance")}>Financial register</button>}{session.user.scopes.some(scope=>["household_shared","member_a_private","member_b_private"].includes(scope))&&<button aria-pressed={view === "inbox"} onClick={()=>chooseView("inbox")}>Attention inbox</button>}{session.user.scopes.some(scope=>["household_shared","member_a_private","member_b_private"].includes(scope))&&<button aria-pressed={view === "approvals"} onClick={()=>chooseView("approvals")}>Approvals</button>}<button aria-pressed={view === "overview"} onClick={()=>chooseView("overview")}>Daily overview</button>{session.user.scopes.includes("technical_admin") && <><button aria-pressed={view === "operations"} onClick={()=>chooseView("operations")}>Operations overview</button><button aria-pressed={view === "installation"} onClick={()=>chooseView("installation")}>Installation setup</button><button aria-pressed={view === "care-model"} onClick={()=>chooseView("care-model")}>AI model settings</button></>}<button aria-pressed={view === "routines"} onClick={()=>chooseView("routines")}>Recurring routines</button><button aria-pressed={view === "calendar"} onClick={()=>chooseView("calendar")}>Calendar and briefing</button><button aria-pressed={view === "documents"} onClick={() => chooseView("documents")}>Documents</button><button aria-pressed={view === "answers"} onClick={()=>chooseView("answers")}>Document answers</button><button aria-pressed={view === "reminders"} onClick={() => chooseView("reminders")}>My reminders</button><button aria-pressed={view === "tasks"} onClick={() => chooseView("tasks")}>Tasks and agenda</button>{session.user.scopes.includes("parents_child") && <button aria-pressed={view === "care"} onClick={() => chooseView("care")}>Childcare journal</button>}<button aria-pressed={view === "memory"} onClick={() => chooseView("memory")}>Memory</button><button aria-pressed={view === "discovery"} onClick={() => chooseView("discovery")}>Discovery</button><button aria-pressed={view === "context"} onClick={() => chooseView("context")}>Context preview</button><button aria-pressed={view === "work"} onClick={() => chooseView("work")}>Work Companion</button></nav>
    <p className="hint">Switching views discards unsaved drafts and reloads current records.</p>
    {view === "home" ? <HomeDashboardPanel {...panelProps} onOpen={openHomeTarget} onSearch={openHomeSearch} /> : view === "approvals" ? <ApprovalsPanel {...panelProps} target={approvalTarget??undefined} /> : view === "inbox" ? <AttentionInboxPanel {...panelProps} onOpen={openInboxTarget} onSearch={()=>chooseView("search")} /> : view === "search" ? <RecordSearchPanel {...panelProps} onOpen={openSearchTarget} initialQuery={searchHandoff?.query} initialScope={searchHandoff?.scope} /> : view === "operations" ? <OperationsPanel {...panelProps} /> : view === "finance" ? <FinancePanel {...panelProps} /> : view === "overview" ? <DailyOverviewPanel {...panelProps} onOpen={openOverviewTarget} /> : view === "installation" ? <InstallationPanel {...panelProps} /> : view === "routines" ? <RoutinesPanel {...panelProps} /> : view === "calendar" ? <CalendarPanel {...panelProps} initialScope={destination?.view==="calendar"?destination.selection.scope:undefined} initialDay={destination?.view==="calendar"?destination.selection.day:undefined} initialTimezone={destination?.view==="calendar"?destination.selection.timezone:undefined} /> : view === "answers" ? <AnswersPanel {...panelProps} onOpenSource={document=>{setSourceTarget(null);setDestination(null);setDocumentTarget(document);setView("documents");}} /> : view === "documents" ? <DocumentsPanel {...panelProps} initialSourceTarget={sourceTarget?.kind==="document"?sourceTarget:undefined} initialIdentity={identityTarget??undefined} initialDocument={documentTarget??undefined} initialScope={destination?.view==="documents"?destination.scope:undefined} /> : view === "reminders" ? <RemindersPanel {...panelProps} initialScope={destination?.view==="reminders"?destination.scope:undefined} showAllInitially={destination?.view==="reminders"} selectedTaskId={reminderTarget?.task_id} /> : view === "tasks" ? <TasksPanel {...panelProps} initialSourceTarget={sourceTarget?.kind==="task"?sourceTarget:undefined} initialScope={destination?.view==="tasks"?destination.scope:undefined} /> : view === "care" ? <CarePanel {...panelProps} /> : view === "care-model" ? <CareModelPanel {...panelProps} /> : view === "memory" ? <MemoryPanel {...panelProps} /> : view === "discovery" ? <DiscoveryPanel {...panelProps} /> : view === "context" ? <ContextPanel {...panelProps} /> : <WorkPanel {...panelProps} />}</>;
}
