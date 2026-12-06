import { ChangeEvent, FormEvent, useEffect, useRef, useState, type InputHTMLAttributes } from "react";

type User = { id: string; email: string; name: string; role: string; institutionId?: string };
type Institution = { id: string; name: string; province: string; shortName: string; campuses: string[] };
type Recommendation = { id: string; institutionId: string; name: string; category: string; enrollment: number; baseCapacity: number; demand: number; demandSource: string; demandReportingPeriod: string | null; regionalDemandMean: number; regionalDemandStdDev: number; supplyDemandRatio: number | null; demandZ: number; recommendedCapacity: number; status: string; skillTags: string[]; skillDemandZ: number | null; matchedSkills: string[] };
type LaborSignal = { id: number; occupation: string; category: string; vacancies: number; monthlyGrowth: number; province: string; source: string; reportingPeriod: string; sourceUrl: string; sourceType: string; skillTags: string[] };
type EmploymentIndicator = { id: number; geography: string; occupationGroup: string; year: number; employedPersons: number; source: string; sourceUrl: string; unit: string };
type Alert = { id: string; studentId: string; severity: string; message: string; resolved: boolean };
type Intervention = { id: string; studentId: string; studentName: string; institutionId: string; alertId: string | null; type: string; notes: string; status: string; followUpDate: string | null; createdAt: string; createdBy: string };
type CapacityPlan = { id: string; programId: string; programName: string; institutionId: string; academicYear: string; term: string; proposedCapacity: number; approvedCapacity: number | null; status: string; rationale: string };
type TracerMatch = { graduateId: string; graduateName: string; graduateOccupation: string; candidates: Array<{ occupation: string; province: string; vacancies: number; source: string; matchType: string; matchedSkills: string[]; reviewRequired: boolean }> };
type DeliverableStatus = "Not started" | "In progress" | "Blocked" | "Submitted" | "Verified";
type ProjectDeliverable = { id: string; category: string; title: string; description: string; ownerRole: string; targetDate: string | null; status: DeliverableStatus; evidenceReference: string; notes: string; updatedAt: string; updatedBy: string };
type AnalyticsSettings = { demand_z_score_method: "population" | "sample"; skill_z_score_method: "population" | "sample"; capacity_demand_weight: number; capacity_min_adjustment: number; capacity_max_adjustment: number; placement_rate_floor: number; placement_rate_ceiling: number; placement_weight: number; reduce_intake_ratio: number; increase_intake_ratio: number };
const DELIVERABLE_STATUSES: DeliverableStatus[] = ["Not started", "In progress", "Blocked", "Submitted", "Verified"];
type Dashboard = {
  zScoreAnalytics: { formula: string; metric: string; comparisonGroup: string; populationSize: number; mean: number; standardDeviation: number; method: string };
  skillZScoreAnalytics: { formula: string; comparisonGroup: string; populationSize: number; mean: number; standardDeviation: number; method: string; skills: Array<{ skill: string; vacancies: number; zScore: number }> };
  vacancyDataQuality: { activeRecordCount: number; datedRecordCount: number; outOfRegionRecordCount: number; geographies: string[]; categories: string[]; sources: string[]; reportingPeriods: string[]; skillTaggedRecordCount: number; note: string };
  analyticsSettings: AnalyticsSettings;
  institutions: Institution[];
  graduates: Array<{ id: string; name: string; institutionId: string; programId: string; occupation: string; matched: boolean; skillTags: string[] }>;
  metrics: { institutions: number; programs: number; graduatePlacementRate: number; graduateMatchRate: number; atRiskStudents: number; openAlerts: number };
  recommendations: Recommendation[];
  laborSignals: LaborSignal[];
  alerts: Alert[];
};

const configuredApi = (import.meta as ImportMeta & { env: { VITE_API_URL?: string } }).env.VITE_API_URL || "";
const API = configuredApi && !configuredApi.startsWith("http") ? `https://${configuredApi}` : configuredApi;

class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
    this.name = "ApiError";
  }
}

function PasswordInput({ className = "", ...props }: Omit<InputHTMLAttributes<HTMLInputElement>, "type">) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="relative">
      <input {...props} type={visible ? "text" : "password"} className={`${className} pr-11`} />
      <button
        type="button"
        aria-label={visible ? "Hide password" : "Show password"}
        aria-pressed={visible}
        onClick={() => setVisible((current) => !current)}
        className="absolute inset-y-0 right-0 flex items-center px-3 text-slate-500 hover:text-slate-700"
      >
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-5 w-5">
          {visible ? (
            <>
              <path strokeLinecap="round" strokeLinejoin="round" d="M3 3l18 18M10.6 10.6a2 2 0 002.8 2.8" />
              <path strokeLinecap="round" strokeLinejoin="round" d="M9.9 5.2A10.8 10.8 0 0112 5c5.5 0 9 7 9 7a15.7 15.7 0 01-3 3.8M6.2 6.2C3.9 7.8 2 12 2 12s3.5 7 10 7a10.7 10.7 0 004.1-.8" />
            </>
          ) : (
            <>
              <path strokeLinecap="round" strokeLinejoin="round" d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z" />
              <circle cx="12" cy="12" r="3" />
            </>
          )}
        </svg>
      </button>
    </div>
  );
}

function TablePanel({ title, headers, rows }: { title: string; headers: string[]; rows: string[][] }) {
  return (
    <section className="overflow-hidden rounded-xl border border-slate-200 bg-white">
      {title && <div className="border-b border-slate-200 px-5 py-4"><h3 className="font-bold">{title}</h3></div>}
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs uppercase text-slate-500"><tr>{headers.map((h) => <th className="px-4 py-3" key={h}>{h}</th>)}</tr></thead>
          <tbody>{rows.map((row, i) => <tr className="border-t border-slate-100" key={i}>{row.map((cell, j) => <td className="px-4 py-3" key={j}>{cell}</td>)}</tr>)}</tbody>
        </table>
      </div>
    </section>
  );
}

function DashboardView({ dashboard, onScan, onResolve, showRetentionTools, pendingActions, actionLabel }: { dashboard: Dashboard; onScan: () => Promise<void>; onResolve: (id: string) => Promise<void>; showRetentionTools: boolean; pendingActions: Record<string, boolean>; actionLabel: (key: string, pendingLabel: string, idleLabel: string) => string }) {
  const metrics = [
    ["HEI Institutions", dashboard.metrics.institutions],
    ["Degree Programs", dashboard.metrics.programs],
    ["Graduate Placement", `${dashboard.metrics.graduatePlacementRate}%`],
    ["Degree Match", `${dashboard.metrics.graduateMatchRate}%`],
    ["At-Risk Students", dashboard.metrics.atRiskStudents],
    ["Open Alerts", dashboard.metrics.openAlerts],
  ];
  return (
    <>
      <div className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-6">
        {metrics.map(([label, value]) => <article key={String(label)} className="rounded-xl border border-slate-200 bg-white p-4"><span className="text-xs text-slate-500">{label}</span><strong className="mt-2 block text-2xl">{value}</strong></article>)}
      </div>
      <div className="mb-4 grid gap-4 xl:grid-cols-[1.5fr_1fr]">
        <TablePanel title="Enrollment recommendations" headers={["Program", "Supply/Demand", "Z-score", "Recommended", "Action"]} rows={dashboard.recommendations.map((row) => [row.name, row.supplyDemandRatio === null ? "Undefined (zero demand)" : String(row.supplyDemandRatio), String(row.demandZ), String(row.recommendedCapacity), row.status])} />
        <section className="rounded-xl border border-slate-200 bg-white"><div className="border-b border-slate-200 px-5 py-4"><h3 className="font-bold">Top labor signals</h3></div>{dashboard.laborSignals.slice(0, 5).map((signal) => <div key={signal.id} className="flex justify-between border-t border-slate-100 px-5 py-3"><div><strong className="text-sm">{signal.occupation}</strong><p className="text-xs text-slate-500">{signal.province}</p></div><strong className="text-emerald-600">{signal.vacancies}</strong></div>)}</section>
      </div>
      {showRetentionTools && <section className="overflow-hidden rounded-xl border border-slate-200 bg-white">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4"><h3 className="font-bold">Open retention alerts</h3><button disabled={!!pendingActions.retentionScan} onClick={onScan} className="rounded-lg border border-slate-200 px-3 py-2 text-sm font-bold disabled:opacity-60">{actionLabel("retentionScan", "Running scan…", "Run retention scan")}</button></div>
        <div className="divide-y divide-slate-100">{dashboard.alerts.filter((alert) => !alert.resolved).map((alert) => {const key = `resolve-${alert.id}`;return <div className="flex items-center justify-between gap-4 px-5 py-3 text-sm" key={alert.id}><div><strong>{alert.studentId}</strong><span className="ml-3 text-slate-500">{alert.severity}</span><p>{alert.message}</p></div><button disabled={!!pendingActions[key]} onClick={() => onResolve(alert.id)} className="rounded-lg border border-slate-200 px-3 py-2 disabled:opacity-60">{actionLabel(key, "Resolving…", "Resolve alert")}</button></div>;})}</div>
      </section>}
    </>
  );
}

function ZScoreView({ dashboard, canManage, onSaveSettings, pending, label }: { dashboard: Dashboard; canManage: boolean; onSaveSettings: (event: FormEvent<HTMLFormElement>) => Promise<void>; pending: boolean; label: (pendingLabel: string, idleLabel: string) => string }) {
  const { zScoreAnalytics: analytics, recommendations } = dashboard;
  const zLabel = (score: number) => score >= 1 ? "Above dataset mean" : score <= -1 ? "Below dataset mean" : "Near dataset mean";
  return (
    <div className="space-y-4">
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <p className="text-xs font-bold uppercase tracking-wider text-blue-600">Regional standardization</p>
        <h3 className="mt-1 text-lg font-bold">Program demand Z-score analytics</h3>
        <p className="mt-2 text-sm text-slate-600">Each program is compared against all currently configured NIR programs, including when viewing a single institution. These results represent the region only when participating institutions' data is complete and current.</p>
        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[["Formula", analytics.formula], ["Comparison group", analytics.comparisonGroup], ["Programs analyzed", String(analytics.populationSize)], ["Configured mean demand (μ)", String(analytics.mean)], ["Std. deviation (σ)", String(analytics.standardDeviation)], ["Calculation method", analytics.method]].map(([label, value]) => <div key={label} className="rounded-lg bg-slate-50 p-3"><span className="block text-xs text-slate-500">{label}</span><strong className="mt-1 block text-sm">{value}</strong></div>)}
        </div>
        <p className="mt-3 text-xs text-slate-500">Interpretation: positive scores indicate demand above the configured dataset mean; negative scores indicate below. A score of 0 is at the mean.</p>
      </section>
      <section className="rounded-xl border border-amber-200 bg-amber-50 p-5">
        <h3 className="font-bold">Vacancy input coverage</h3>
        <p className="mt-1 text-sm text-amber-900">{dashboard.vacancyDataQuality.note}</p>
        <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {[["Active dated NIR records",String(dashboard.vacancyDataQuality.activeRecordCount)],["NIR geographies represented",dashboard.vacancyDataQuality.geographies.join(", ") || "None"],["Reporting periods",dashboard.vacancyDataQuality.reportingPeriods.join(", ") || "None"],["Sources",dashboard.vacancyDataQuality.sources.join(", ") || "None"],["Categories",dashboard.vacancyDataQuality.categories.join(", ") || "None"],["Skill-tagged records",String(dashboard.vacancyDataQuality.skillTaggedRecordCount)],["Out-of-region dated rows excluded",String(dashboard.vacancyDataQuality.outOfRegionRecordCount)]].map(([label,value]) => <div key={label} className="rounded-lg bg-white p-3"><span className="block text-xs text-slate-500">{label}</span><strong className="mt-1 block text-sm">{value}</strong></div>)}
        </div>
      </section>
      {canManage && <form onSubmit={(event) => onSaveSettings(event).catch((error) => window.alert(error instanceof Error ? error.message : "Could not save analytics settings"))} className="space-y-3 rounded-xl border border-blue-200 bg-white p-5">
        <div><h3 className="font-bold">Adjust analytics and recommendation policy</h3><p className="mt-1 text-sm text-slate-600">Changes are saved in the system, audited, and applied to current dashboard values and future capacity proposals. Agree on production policy with NIR/CHED stakeholders before use.</p></div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <label className="text-sm">Program-demand standard deviation<select name="demand_z_score_method" defaultValue={dashboard.analyticsSettings.demand_z_score_method} className="mt-1 block w-full rounded border p-2"><option value="population">Population (divide by N)</option><option value="sample">Sample (divide by N−1)</option></select></label>
          <label className="text-sm">Skill-demand standard deviation<select name="skill_z_score_method" defaultValue={dashboard.analyticsSettings.skill_z_score_method} className="mt-1 block w-full rounded border p-2"><option value="population">Population (divide by N)</option><option value="sample">Sample (divide by N−1)</option></select></label>
          {[["capacity_demand_weight","Demand Z weight",0,1,0.01],["capacity_min_adjustment","Minimum capacity adjustment",-1,0,0.01],["capacity_max_adjustment","Maximum capacity adjustment",0,3,0.01],["placement_rate_floor","Minimum placement rate",0,1,0.01],["placement_rate_ceiling","Maximum placement rate",0,1,0.01],["placement_weight","Placement weight",0,1,0.01],["increase_intake_ratio","Increase intake below ratio",0.01,100,0.01],["reduce_intake_ratio","Reduce intake above ratio",0.01,100,0.01]].map(([name,label,min,max,step]) => <label key={String(name)} className="text-sm">{String(label)}<input name={String(name)} type="number" required min={Number(min)} max={Number(max)} step={Number(step)} defaultValue={dashboard.analyticsSettings[String(name) as keyof AnalyticsSettings] as number} className="mt-1 block w-full rounded border p-2" /></label>)}
        </div>
        <p className="text-xs text-slate-500">Formula: z = (x − mean) ÷ standard deviation. The selected standard-deviation method is shown above. If the comparison group has zero variance, the system returns Z = 0 because relative spread cannot be computed. Intake thresholds use graduates ÷ demand.</p>
        <button disabled={pending} className="rounded-lg bg-blue px-4 py-2 text-sm font-bold text-white disabled:opacity-60">{label("Saving analytics settings…", "Save analytics settings")}</button>
      </form>}
      <TablePanel title="Standardized demand by degree program" headers={["Program","Institution","Demand (x)","Configured mean (μ)","Difference (x−μ)","Z-score","Interpretation","Intake recommendation"]} rows={recommendations.map((row) => [row.name,row.institutionId.toUpperCase(),String(row.demand),String(row.regionalDemandMean),String(Number((row.demand-row.regionalDemandMean).toFixed(2))),row.demandZ.toFixed(2),zLabel(row.demandZ),`${row.recommendedCapacity} · ${row.status}`])} />
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <h3 className="font-bold">Skill-demand normalization</h3>
        <p className="mt-1 text-sm text-slate-600">{dashboard.skillZScoreAnalytics.method}. Scores use only skill tags explicitly supplied on NIR program and labor-signal records; unmapped programs remain unscored.</p>
        <div className="mt-3 grid gap-2 sm:grid-cols-3">
          {[["Matched skills", String(dashboard.skillZScoreAnalytics.populationSize)], ["Mean vacancies per skill", String(dashboard.skillZScoreAnalytics.mean)], ["Standard deviation", String(dashboard.skillZScoreAnalytics.standardDeviation)]].map(([label, value]) => <div key={label} className="rounded bg-slate-50 p-3"><span className="block text-xs text-slate-500">{label}</span><strong>{value}</strong></div>)}
        </div>
        <TablePanel title="" headers={["Skill","Vacancies","Skill Z-score"]} rows={dashboard.skillZScoreAnalytics.skills.map((skill) => [skill.skill,String(skill.vacancies),skill.zScore.toFixed(2)])} />
        <TablePanel title="" headers={["Program","Tags","Matched tags","Mean skill Z-score"]} rows={recommendations.map((row) => [row.name,row.skillTags.join(", ") || "No tags entered",row.matchedSkills.join(", ") || "No mapped labor skills",row.skillDemandZ === null ? "Not scored" : row.skillDemandZ.toFixed(2)])} />
      </section>
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <h3 className="mb-4 font-bold">Configured dataset demand position (Z-score scale)</h3>
        <div className="mb-2 flex justify-between text-xs text-slate-500"><span>−3σ lower demand</span><span>Mean (0)</span><span>+3σ higher demand</span></div>
        <div className="space-y-3">{recommendations.map((row) => {
          const position = Math.max(0, Math.min(100, ((row.demandZ + 3) / 6) * 100));
          return <div key={row.id} className="grid grid-cols-[minmax(120px,220px)_1fr_48px] items-center gap-3 text-sm">
            <span className="truncate">{row.name}</span>
            <div className="relative h-3 rounded-full bg-gradient-to-r from-amber-100 via-slate-100 to-blue-100"><span className="absolute top-[-3px] h-[18px] w-[3px] rounded bg-slate-400" style={{left:"50%"}}/><span className="absolute top-[-4px] h-5 w-2 -translate-x-1/2 rounded bg-blue-600" style={{left:`${position}%`}}/></div>
            <strong className="text-right">{row.demandZ.toFixed(2)}</strong>
          </div>;
        })}</div>
      </section>
    </div>
  );
}

function ProjectDeliverablesView({ deliverables, operations, dashboard, canManage, onCreate, onUpdate, pendingActions, actionLabel }: {
  deliverables: ProjectDeliverable[];
  operations: { institutions: Institution[]; integrations: Array<{ name: string; status: string; mode: string; configured: boolean; lastSyncedAt: string | null }>; compliance: Record<string, string>; dataReadiness: { institutionCount: number; institutionsWithPrograms: number; programCount: number; programsWithSkillTags: number; laborSignalCount: number; datedLaborSignalCount: number; demoLaborSignalCount: number; note: string } } | null;
  dashboard: Dashboard | null;
  canManage: boolean;
  onCreate: (event: FormEvent<HTMLFormElement>) => Promise<void>;
  onUpdate: (event: FormEvent<HTMLFormElement>, id: string) => Promise<void>;
  pendingActions: Record<string, boolean>;
  actionLabel: (key: string, pendingLabel: string, idleLabel: string) => string;
}) {
  const verifiedCount = deliverables.filter((item) => item.status === "Verified").length;
  const submittedCount = deliverables.filter((item) => item.status === "Submitted").length;
  const blockedCount = deliverables.filter((item) => item.status === "Blocked").length;
  const readiness = operations && dashboard ? (() => {
    const data = operations.dataReadiness;
    const labor = dashboard.vacancyDataQuality;
    return [
      { title: "Institution and program roster", value: `${data.institutionsWithPrograms}/${data.institutionCount} institutions have programs · ${data.programCount} programs configured`, detail: "Compare the institution, campus, and program list with the approved pilot roster; the system cannot infer which institutions are expected.", ready: data.institutionCount > 0 && data.institutionsWithPrograms === data.institutionCount, page: "Pilot Operations", deliverable: "Data readiness" },
      { title: "Program skill mapping", value: `${data.programsWithSkillTags}/${data.programCount} programs have skill tags`, detail: "Confirm tags against the agreed regional vocabulary before interpreting skill-demand scores.", ready: data.programCount > 0 && data.programsWithSkillTags === data.programCount, page: "Pilot Operations", deliverable: "Analytics and capacity policy" },
      { title: "Labor reporting periods and provenance", value: `${data.datedLaborSignalCount}/${data.laborSignalCount} dated records · ${labor.datedRecordCount} active dated NIR records`, detail: "Check reporting period, source, geography, and unit for each upload. A date or source label does not prove authorization.", ready: data.laborSignalCount > 0 && data.datedLaborSignalCount === data.laborSignalCount && labor.activeRecordCount > 0, page: "Labor Signals", deliverable: "Authorized labor-market feeds" },
      { title: "Demo data removed or excluded", value: `${data.demoLaborSignalCount} demo labor records remain`, detail: "Replace demonstration rows with authorized pilot inputs, or keep results explicitly labeled as demonstration data.", ready: data.demoLaborSignalCount === 0, page: "Labor Signals", deliverable: "Data readiness" },
      { title: "Labor-skill coverage", value: `${labor.skillTaggedRecordCount}/${labor.activeRecordCount} active records tagged`, detail: "Review occupation-to-skill mappings and leave unsupported programs unscored instead of inferring matches.", ready: labor.activeRecordCount > 0 && labor.skillTaggedRecordCount === labor.activeRecordCount, page: "Labor Signals", deliverable: "Analytics and capacity policy" },
      { title: "External feed operation", value: `${operations.integrations.filter((feed) => feed.configured && feed.lastSyncedAt).length}/${operations.integrations.length} feeds configured and synced`, detail: "Use only authorized endpoints; inspect last-sync results and counts in Pilot Operations.", ready: operations.integrations.length > 0 && operations.integrations.every((feed) => feed.configured && !!feed.lastSyncedAt), page: "Pilot Operations", deliverable: "Authorized labor-market feeds" },
      { title: "Human approval evidence", value: `${verifiedCount}/${deliverables.length} deliverables internally verified`, detail: "Attach evidence references for ethics, privacy, consent, and institutional data-sharing approvals. Internal status is not external approval.", ready: deliverables.some((item) => /ethics|data-sharing/i.test(`${item.category} ${item.title}`) && item.status === "Verified" && !!item.evidenceReference), page: "Proposal Delivery", deliverable: "Ethics and data-sharing" },
    ];
  })() : [];
  return (
    <div className="space-y-4">
      <section className="rounded-xl border border-blue-200 bg-white p-5">
        <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-bold uppercase tracking-wider text-blue-600">Pilot preparation</p><h3 className="mt-1 text-lg font-bold">Live readiness review</h3><p className="mt-1 max-w-3xl text-sm text-slate-600">These checks read current system records and surface gaps. “Check passed” means the mechanical check passed; it does not certify data accuracy, regional completeness, or external approval.</p></div><span className="rounded-full bg-amber-50 px-3 py-1 text-sm font-semibold text-amber-900">{readiness.filter((check) => !check.ready).length} items need review</span></div>
        {!operations || !dashboard ? <p className="mt-4 rounded-lg bg-slate-50 p-3 text-sm text-slate-600">Readiness data is not available yet. Refresh the workspace to load current records.</p> : <div className="mt-4 grid gap-3 lg:grid-cols-2">{readiness.map((check) => <article key={check.title} className={`rounded-lg border p-3 ${check.ready ? "border-emerald-200 bg-emerald-50/50" : "border-amber-200 bg-amber-50/50"}`}><div className="flex items-start justify-between gap-2"><h4 className="font-semibold">{check.title}</h4><span className={`shrink-0 rounded-full px-2 py-1 text-xs font-bold ${check.ready ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-900"}`}>{check.ready ? "Check passed" : "Needs review"}</span></div><p className="mt-1 text-sm font-medium text-slate-700">{check.value}</p><p className="mt-1 text-sm text-slate-600">{check.detail}</p><p className="mt-2 text-xs text-slate-500">Next: review {check.page} · track under “{check.deliverable}” below.</p></article>)}</div>}
        {operations && <p className="mt-3 rounded-lg bg-slate-50 p-3 text-xs text-slate-600">{operations.dataReadiness.note} Scores and proposals remain provisional until stakeholders verify the roster, definitions, source rights, and policy.</p>}
      </section>
      <section className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
        <h3 className="font-bold">Project tracking is not external approval</h3>
        <p className="mt-1">Statuses and evidence references are internal records only. “Verified” does not grant ethics, privacy, agency, or institutional approval. Record references only; do not enter student personal data or credentials.</p>
      </section>
      <div className="grid gap-3 sm:grid-cols-3">
        {[["Internally verified", verifiedCount], ["Submitted for review", submittedCount], ["Blocked", blockedCount]].map(([label, count]) => (
          <article key={String(label)} className="rounded-xl border border-slate-200 bg-white p-4">
            <span className="text-xs text-slate-500">{label}</span>
            <strong className="mt-2 block text-2xl">{count} / {deliverables.length}</strong>
          </article>
        ))}
      </div>
      {canManage && <form onSubmit={onCreate} className="grid gap-2 rounded-xl border border-slate-200 bg-white p-4 md:grid-cols-2">
        <h3 className="font-bold md:col-span-2">Add project deliverable</h3>
        <input name="category" required maxLength={100} placeholder="Category" className="rounded border p-2" />
        <input name="title" required maxLength={200} placeholder="Deliverable title" className="rounded border p-2" />
        <textarea name="description" required maxLength={4000} placeholder="What needs to be completed?" className="rounded border p-2 md:col-span-2" />
        <input name="owner_role" maxLength={100} placeholder="Responsible role or team" className="rounded border p-2" />
        <label className="text-sm text-slate-600">Target date<input name="target_date" type="date" className="mt-1 block w-full rounded border p-2" /></label>
        <button disabled={!!pendingActions.deliverableCreate} className="rounded-lg bg-blue px-4 py-2 font-bold text-white disabled:opacity-60 md:col-span-2">{actionLabel("deliverableCreate", "Adding deliverable…", "Add deliverable")}</button>
      </form>}
      {deliverables.length === 0 && <p className="rounded-xl border border-slate-200 bg-white p-5 text-sm text-slate-600">No project deliverables have been recorded.</p>}
      {deliverables.map((item) => <section key={`${item.id}-${item.updatedAt}`} className="rounded-xl border border-slate-200 bg-white p-4">
        <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
          <div><p className="text-xs font-bold uppercase tracking-wider text-blue-600">{item.category}</p><h3 className="mt-1 font-bold">{item.title}</h3><p className="mt-1 text-sm text-slate-600">{item.description}</p></div>
          <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold">{item.status}</span>
        </div>
        {!canManage ? <div className="grid gap-2 text-sm text-slate-600 sm:grid-cols-2">
          <p>Owner: {item.ownerRole || "Unassigned"} · Target: {item.targetDate || "Not scheduled"}</p>
          <p>Updated by {item.updatedBy} · {new Date(item.updatedAt).toLocaleDateString()}</p>
          {item.evidenceReference && <p className="sm:col-span-2">Evidence reference: {item.evidenceReference}</p>}
          {item.notes && <p className="sm:col-span-2">Notes: {item.notes}</p>}
        </div> : <form onSubmit={(event) => onUpdate(event, item.id)} className="grid gap-2 border-t border-slate-100 pt-3 md:grid-cols-2">
          <label className="text-xs text-slate-500">Status<select name="status" defaultValue={item.status} className="mt-1 block w-full rounded border p-2 text-sm">{DELIVERABLE_STATUSES.map((status) => <option key={status}>{status}</option>)}</select></label>
          <label className="text-xs text-slate-500">Target date<input name="target_date" type="date" defaultValue={item.targetDate || ""} className="mt-1 block w-full rounded border p-2 text-sm" /></label>
          <label className="text-xs text-slate-500">Owner<input name="owner_role" maxLength={100} defaultValue={item.ownerRole} className="mt-1 block w-full rounded border p-2 text-sm" /></label>
          <label className="text-xs text-slate-500">Evidence reference (required when submitted or verified)<input name="evidence_reference" maxLength={2000} defaultValue={item.evidenceReference} className="mt-1 block w-full rounded border p-2 text-sm" /></label>
          <label className="text-xs text-slate-500 md:col-span-2">Notes<textarea name="notes" maxLength={4000} defaultValue={item.notes} className="mt-1 block w-full rounded border p-2 text-sm" /></label>
          <p className="text-xs text-slate-500 md:col-span-2">Last updated by {item.updatedBy} · {new Date(item.updatedAt).toLocaleString()}</p>
          <button disabled={!!pendingActions[`deliverable-${item.id}`]} className="rounded-lg border border-blue-200 px-4 py-2 text-sm font-bold text-blue-700 disabled:opacity-60 md:col-span-2">{actionLabel(`deliverable-${item.id}`, "Saving progress…", "Save progress")}</button>
        </form>}
      </section>)}
    </div>
  );
}

export default function App() {
  const [token, setToken] = useState(localStorage.getItem("nirToken") || "");
  const [user, setUser] = useState<User | null>(JSON.parse(localStorage.getItem("nirUser") || "null"));
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [students, setStudents] = useState<Array<{ id: string; name: string; institutionId: string; yearLevel: number; gpa: number; attendance: number; milestones: number; status: string; notificationConsent: boolean }>>([]);
  const [operations, setOperations] = useState<{ institutions: Institution[]; integrations: Array<{ name: string; status: string; mode: string; configured: boolean; credentialConfigured: boolean | null; lastSyncedAt: string | null; lastSyncRecords: string | null }>; compliance: Record<string, string>; dataCounts: Record<string, number>; dataReadiness: { institutionCount: number; institutionsWithPrograms: number; programCount: number; programsWithSkillTags: number; laborSignalCount: number; datedLaborSignalCount: number; demoLaborSignalCount: number; note: string } } | null>(null);
  const [employmentIndicators, setEmploymentIndicators] = useState<EmploymentIndicator[]>([]);
  const [users, setUsers] = useState<Array<{id:string;email:string;name:string;role:string;institutionId:string|null}>>([]);
  const [audit, setAudit] = useState<Array<{ id: number; actor: string; role: string; action: string; details: string }>>([]);
  const [report, setReport] = useState<Record<string, unknown> | null>(null);
  const [capacityPlans, setCapacityPlans] = useState<CapacityPlan[]>([]);
  const [tracerMatches, setTracerMatches] = useState<TracerMatch[]>([]);
  const [projectDeliverables, setProjectDeliverables] = useState<ProjectDeliverable[]>([]);
  const [notifications, setNotifications] = useState<Array<{ id: string; studentId: string; channel: string; status: string; result: string; attemptCount: number; createdAt: string }>>([]);
  const [interventions, setInterventions] = useState<Intervention[]>([]);
  const [newUserRole, setNewUserRole] = useState("institution");
  const [newUserInstitution, setNewUserInstitution] = useState("");
  const [graduateEmployed, setGraduateEmployed] = useState(false);
  const [view, setView] = useState("Dashboard");
  const [loginError, setLoginError] = useState("");
  const [authView, setAuthView] = useState(() => { const hash = new URLSearchParams(window.location.hash.slice(1)); return hash.has("setup") ? "setup" : hash.has("reset") ? "reset" : "login"; });
  const [resetToken, setResetToken] = useState(() => { const hash = new URLSearchParams(window.location.hash.slice(1)); return hash.get("setup") || hash.get("reset") || ""; });
  const [authMessage, setAuthMessage] = useState("");
  const [authPending, setAuthPending] = useState(false);
  const [resetCooldownSeconds, setResetCooldownSeconds] = useState(0);
  const [actionError, setActionError] = useState("");
  const [actionSuccess, setActionSuccess] = useState("");
  const [pendingActions, setPendingActions] = useState<Record<string, boolean>>({});
  const pendingActionKeys = useRef(new Set<string>());
  const [capacityPlanMessage, setCapacityPlanMessage] = useState("");

  async function api(path: string, options: RequestInit = {}) {
    const response = await fetch(`${API}${path}`, {
      ...options,
      headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(options.headers || {}) },
    });
    const body = response.status === 204 ? null : await response.json();
    if (!response.ok) {
      if (response.status === 401 && token && path !== "/api/auth/login") logout();
      throw new ApiError(body?.detail || "Request failed", response.status);
    }
    return body;
  }

  async function refresh() {
    if (!token) return;
    try {
      const data = await api("/api/dashboard");
      setDashboard(data);
      if (user?.role === "admin" || user?.role === "institution") setStudents(await api("/api/students"));
      if (user?.role === "admin" || user?.role === "institution") setInterventions(await api("/api/interventions"));
      setOperations(await api("/api/operations"));
      setEmploymentIndicators(await api("/api/employment-indicators"));
      setReport(await api("/api/reports/summary"));
      setCapacityPlans(await api("/api/capacity/plans"));
      setTracerMatches(await api("/api/tracer/matches"));
      setProjectDeliverables(await api("/api/project-deliverables"));
      if (user?.role === "admin" || user?.role === "institution") setNotifications(await api("/api/notifications"));
      if (user?.role === "admin") {
        setAudit(await api("/api/audit"));
        setUsers(await api("/api/users"));
      }
    } catch (error) {
      console.error(error);
      showActionError(error);
    }
  }

  useEffect(() => { refresh(); }, [token, user?.role]);

  useEffect(() => {
    if (resetCooldownSeconds <= 0) return;
    const timer = window.setTimeout(() => setResetCooldownSeconds((seconds) => Math.max(0, seconds - 1)), 1000);
    return () => window.clearTimeout(timer);
  }, [resetCooldownSeconds]);

  async function runAction(key: string, pendingLabel: string, successMessage: string, action: () => Promise<unknown>) {
    if (pendingActionKeys.current.has(key)) return;
    pendingActionKeys.current.add(key);
    setPendingActions((current) => ({ ...current, [key]: true }));
    setActionError("");
    setActionSuccess(pendingLabel);
    try {
      const outcome = await action();
      if (outcome !== false) setActionSuccess(successMessage);
    } catch (error) {
      showActionError(error);
    } finally {
      pendingActionKeys.current.delete(key);
      setPendingActions((current) => ({ ...current, [key]: false }));
    }
  }

  function actionLabel(key: string, pendingLabel: string, idleLabel: string) {
    return pendingActions[key] ? pendingLabel : idleLabel;
  }

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (authPending) return;
    setAuthPending(true);
    setLoginError("");
    const form = new FormData(event.currentTarget);
    try {
      const body = await api("/api/auth/login", { method: "POST", body: JSON.stringify({ email: form.get("email"), password: form.get("password") }) });
      localStorage.setItem("nirToken", body.token);
      localStorage.setItem("nirUser", JSON.stringify(body.user));
      setToken(body.token);
      setUser(body.user);
    } catch (error) {
      setLoginError(error instanceof Error ? error.message : "Login failed");
    } finally {
      setAuthPending(false);
    }
  }

  async function requestPasswordReset(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (authPending) return;
    setAuthPending(true);
    setLoginError("");
    setAuthMessage("");
    const form = new FormData(event.currentTarget);
    try {
      const result = await api("/api/auth/password-reset/request", { method: "POST", body: JSON.stringify({ email: form.get("email") }) });
      setAuthMessage(result.message);
      setResetCooldownSeconds(Math.max(0, Number(result.retry_after_seconds) || 60));
    } catch (error) {
      setLoginError(error instanceof Error ? error.message : "Could not request a password reset");
    } finally {
      setAuthPending(false);
    }
  }

  async function confirmPasswordReset(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (authPending) return;
    setAuthPending(true);
    setLoginError("");
    const form = new FormData(event.currentTarget);
    const newPassword = String(form.get("new_password") || "");
    if (newPassword !== String(form.get("confirm_password") || "")) {
      setLoginError("The passwords do not match.");
      setAuthPending(false);
      return;
    }
    try {
      await api("/api/auth/password-reset/confirm", { method: "POST", body: JSON.stringify({ token: resetToken, new_password: newPassword }) });
      window.history.replaceState(null, "", `${window.location.pathname}${window.location.search}`);
      setResetToken("");
      setAuthView("login");
      setAuthMessage(authView === "setup" ? "Account activated. Sign in with your new password." : "Password reset. Sign in with your new password.");
    } catch (error) {
      setLoginError(error instanceof Error ? error.message : "Could not reset password");
    } finally {
      setAuthPending(false);
    }
  }

  async function runRetentionScan() {
    await api("/api/alerts/run", { method: "POST", body: "{}" });
    await refresh();
  }
  async function resolveAlert(id: string) {
    await api(`/api/alerts/${id}`, { method: "PATCH", body: JSON.stringify({ resolved: true }) });
    await refresh();
  }
  async function recordIntervention(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    await api("/api/interventions", { method: "POST", body: JSON.stringify({
      student_id: form.get("student_id"),
      alert_id: form.get("alert_id") || null,
      intervention_type: form.get("intervention_type"),
      notes: form.get("notes"),
      status: form.get("status"),
      follow_up_date: form.get("follow_up_date") || null,
    }) });
    formElement.reset();
    await refresh();
  }
  async function updateIntervention(id: string, updates: { status?: string; follow_up_date?: string | null }) {
    await api(`/api/interventions/${id}`, { method: "PATCH", body: JSON.stringify(updates) });
    await refresh();
  }
  async function addLaborSignal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    await api("/api/labor-signals", { method: "POST", body: JSON.stringify({ occupation: form.get("occupation"), category: form.get("category"), province: form.get("province"), source: form.get("source"), reporting_period: form.get("reporting_period"), source_url: form.get("source_url"), vacancies: Number(form.get("vacancies")), monthly_growth: Number(form.get("monthlyGrowth")), skill_tags: form.get("skill_tags") }) });
    formElement.reset();
    await refresh();
  }
  async function addStudent(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    await api("/api/students", { method: "POST", body: JSON.stringify({
      id: form.get("id"), name: form.get("name"),
      institution_id: form.get("institution_id"), program_id: form.get("program_id"),
      year_level: Number(form.get("year_level")), gpa: Number(form.get("gpa")),
      attendance: Number(form.get("attendance")), milestones: Number(form.get("milestones")),
      status: "Healthy",
      contact_email: form.get("contact_email") || null,
      contact_phone: form.get("contact_phone") || null,
      notification_consent: form.get("notification_consent") === "on",
    }) });
    formElement.reset();
    await refresh();
  }
  async function addGraduate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    await api("/api/graduates", { method: "POST", body: JSON.stringify({
      id: form.get("id"), name: form.get("name"),
      institution_id: form.get("institution_id"), program_id: form.get("program_id"),
      graduation_year: Number(form.get("graduation_year")),
      employed: form.get("employed") === "on", matched: form.get("matched") === "on",
      occupation: form.get("occupation"), skill_tags: form.get("skill_tags"),
    }) });
    formElement.reset();
    setGraduateEmployed(false);
    await refresh();
  }
  async function importCsv(kind: "students" | "graduates", event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const file = input.files?.[0];
    if (!file) return;
    try {
      const result = await api(`/api/import/${kind}`, { method: "POST", body: JSON.stringify({ csv: await file.text() }) });
      setActionSuccess(`${result.imported} ${kind} records imported.`);
      await refresh();
    } finally {
      input.value = "";
    }
  }
  async function importLaborSignalsCsv(event: ChangeEvent<HTMLInputElement>): Promise<boolean> {
    const input = event.currentTarget;
    const file = input.files?.[0];
    if (!file) return false;
    const confirmed = window.confirm("This CSV must be a complete snapshot for one source and one reporting period. It replaces that source's prior uploaded snapshot and removes previously uploaded rows omitted from the file. Manual and feed records are not removed. Continue?");
    if (!confirmed) {
      input.value = "";
      setActionSuccess("Vacancy snapshot import canceled. No data was changed.");
      return false;
    }
    try {
      const result = await api("/api/import/labor-signals", { method: "POST", body: JSON.stringify({ csv: await file.text() }) });
      setActionSuccess(`Vacancy snapshot saved: ${result.imported} inserted, ${result.updated} updated, ${result.removed} prior uploaded rows removed. Uploaded data is not independently verified.`);
      await refresh();
      return true;
    } finally {
      input.value = "";
    }
  }
  async function importEmploymentIndicatorsCsv(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const file = input.files?.[0];
    if (!file) return;
    try {
      const result = await api("/api/import/employment-indicators", { method: "POST", body: JSON.stringify({ csv: await file.text() }) });
      setActionSuccess(`Employment indicators saved: ${result.imported} inserted and ${result.updated} updated. Values were normalized to persons and excluded from vacancy Z-scores.`);
      await refresh();
    } finally {
      input.value = "";
    }
  }
  function downloadEmploymentIndicatorTemplate() {
    const blob = new Blob(["geography,occupation_group,year,value,unit,source,source_url\r\n"], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "psa-employment-indicators-template.csv";
    link.click();
    URL.revokeObjectURL(url);
  }
  function downloadLaborSignalTemplate() {
    const blob = new Blob(["occupation,category,vacancies,province,source,reporting_period,monthly_growth,skill_tags,source_url\r\n"], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "labor-signals-template.csv";
    link.click();
    URL.revokeObjectURL(url);
  }
  async function exportCsv(kind: "students" | "graduates") {
    const response = await fetch(`${API}/api/export/${kind}.csv`, { headers: { Authorization: `Bearer ${token}` } });
    if (!response.ok) throw new Error("CSV export failed");
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = `${kind}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  }
  async function syncFeed(provider: "dole" | "peso" | "deped" | "philjobnet" | "industry") {
    await api(`/api/integrations/sync/${provider}`, { method: "POST" });
    await refresh();
  }
  async function updateCompliance(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const update = Object.fromEntries(form.entries());
    await api("/api/compliance", { method: "PATCH", body: JSON.stringify(update) });
    await refresh();
  }
  async function saveAnalyticsSettings(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const settings: Record<string, FormDataEntryValue | number> = Object.fromEntries(form.entries());
    for (const key of Object.keys(settings)) {
      if (key !== "demand_z_score_method" && key !== "skill_z_score_method") settings[key] = Number(settings[key]);
    }
    await api("/api/analytics/settings", { method: "PATCH", body: JSON.stringify(settings) });
    await refresh();
    setActionSuccess("Analytics settings saved and applied.");
  }
  async function addInstitution(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    await api("/api/institutions", { method: "POST", body: JSON.stringify({
      id: form.get("id"), name: form.get("name"), province: form.get("province"),
      short_name: form.get("short_name"), campuses: String(form.get("campuses") || "").split(",").map((name) => name.trim()).filter(Boolean),
    }) });
    formElement.reset();
    await refresh();
  }
  async function addProgram(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    await api("/api/programs", { method: "POST", body: JSON.stringify({
      id: form.get("id"), institution_id: form.get("institution_id"), name: form.get("name"),
      category: form.get("category"), graduates: Number(form.get("graduates")), employed: Number(form.get("employed")),
      underemployed: Number(form.get("underemployed")), enrollment: Number(form.get("enrollment")),
      base_capacity: Number(form.get("base_capacity")), demand: Number(form.get("demand")), skill_tags: form.get("skill_tags"),
    }) });
    formElement.reset();
    await refresh();
  }
  async function addUser(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const role = String(form.get("role"));
    await api("/api/users", { method: "POST", body: JSON.stringify({
      email: form.get("email"), password: form.get("password"), name: form.get("name"),
      role, institution_id: role === "institution" ? form.get("institution_id") || null : null,
    }) });
    formElement.reset();
    setNewUserRole("institution");
    setNewUserInstitution("");
    await refresh();
  }
  async function updateAccountEmail(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const result = await api("/api/auth/email", { method: "PUT", body: JSON.stringify({ email: form.get("email"), current_password: form.get("current_password") }) });
    const updatedUser = { ...user!, email: result.email };
    localStorage.setItem("nirUser", JSON.stringify(updatedUser));
    setUser(updatedUser);
    formElement.reset();
    setActionSuccess("Account email updated. Use the new email address next time you sign in.");
    await refresh();
  }
  async function removeUser(id: string) {
    if (!window.confirm("Remove this account?")) return;
    await api(`/api/users/${id}`, { method: "DELETE" });
    await refresh();
  }
  async function generateCapacityPlan(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setActionError("");
    setCapacityPlanMessage("");
    const form = new FormData(event.currentTarget);
    const result: { created: number; updated: number; plans: CapacityPlan[] } = await api("/api/capacity/plans/generate", { method: "POST", body: JSON.stringify({ academic_year: form.get("academic_year"), term: form.get("term") }) });
    await refresh();
    setCapacityPlanMessage(result.created || result.updated
      ? `${result.created} new ${result.created === 1 ? "proposal" : "proposals"} created; ${result.updated} existing ${result.updated === 1 ? "proposal" : "proposals"} refreshed.`
      : result.plans.length
        ? "No changes made; all existing proposals for this term are already approved."
        : "No proposals were generated for this period.");
    document.getElementById("capacity-plans")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  async function approveCapacityPlan(plan: CapacityPlan) {
    await api(`/api/capacity/plans/${plan.id}`, { method: "PATCH", body: JSON.stringify({ approved_capacity: plan.proposedCapacity }) });
    await refresh();
  }
  async function retryNotifications() {
    await api("/api/notifications/retry", { method: "POST", body: "{}" });
    await refresh();
  }
  async function createProjectDeliverable(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    await api("/api/project-deliverables", { method: "POST", body: JSON.stringify({
      category: form.get("category"),
      title: form.get("title"),
      description: form.get("description"),
      owner_role: form.get("owner_role"),
      target_date: form.get("target_date") || null,
    }) });
    formElement.reset();
    await refresh();
  }
  async function updateProjectDeliverable(event: FormEvent<HTMLFormElement>, id: string) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    await api(`/api/project-deliverables/${id}`, { method: "PATCH", body: JSON.stringify({
      status: form.get("status"),
      target_date: form.get("target_date") || null,
      owner_role: form.get("owner_role"),
      evidence_reference: form.get("evidence_reference"),
      notes: form.get("notes"),
    }) });
    await refresh();
  }
  async function updateProgramSkills(event: FormEvent<HTMLFormElement>, programId: string) {
    event.preventDefault();
    setActionError("");
    setActionSuccess("");
    const form = new FormData(event.currentTarget);
    await api(`/api/programs/${programId}/skills`, { method: "PATCH", body: JSON.stringify({ skill_tags: form.get("skill_tags") }) });
    setActionSuccess("Program skill tags saved.");
    await refresh();
  }
  function showActionError(error: unknown) {
    setActionSuccess("");
    if (error instanceof ApiError && error.status === 401) {
      setActionError("");
      setLoginError(error.message);
      return;
    }
    setActionError(error instanceof Error ? error.message : "The requested action failed.");
  }
  function logout() {
    localStorage.removeItem("nirToken");
    localStorage.removeItem("nirUser");
    setToken("");
    setUser(null);
    setDashboard(null);
    setStudents([]);
    setOperations(null);
    setUsers([]);
    setAudit([]);
    setReport(null);
    setCapacityPlans([]);
    setTracerMatches([]);
    setProjectDeliverables([]);
    setNotifications([]);
    setInterventions([]);
    setView("Dashboard");
    setLoginError("");
    setActionError("");
    setActionSuccess("");
    setCapacityPlanMessage("");
  }
  function downloadReport() {
    if (!report) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "nir-pilot-summary-report.json";
    link.click();
    URL.revokeObjectURL(url);
  }
  function printCurrentSection() {
    setActionError("");
    setActionSuccess("Opening print dialog. Choose a printer or Save as PDF to continue.");
    window.print();
  }

  if (!token || !user) return (
    <main className="min-h-screen grid place-items-center bg-gradient-to-br from-blue-50 via-slate-50 to-emerald-50 p-4">
      <section className="w-full max-w-md rounded-2xl bg-white p-8 shadow-xl">
        <div className="mb-6 grid h-14 w-14 place-items-center rounded-xl bg-navy text-sm font-bold text-white">NIR</div>
        <p className="text-xs font-bold uppercase tracking-wider text-blue-600">Negros Island Region HEI Network</p>
        <h1 className="mt-2 text-3xl font-bold">Graduate Supply &amp; Demand</h1>
        {authView === "reset" || authView === "setup" ? <form onSubmit={confirmPasswordReset}>
          <h2 className="mt-6 font-bold">{authView === "setup" ? "Set up your account" : "Choose a new password"}</h2>
          {authView === "setup" && <p className="mt-2 text-sm text-slate-600">Choose a password for your NIR GSDS account. This setup link can be used once and expires in 48 hours.</p>}
          <label className="mt-4 block text-sm font-semibold text-slate-600">New password<PasswordInput name="new_password" autoComplete="new-password" minLength={12} maxLength={200} required className="mt-2 w-full rounded-lg border border-slate-200 px-3 py-3" /></label>
          <label className="mt-4 block text-sm font-semibold text-slate-600">Confirm new password<PasswordInput name="confirm_password" autoComplete="new-password" minLength={12} maxLength={200} required className="mt-2 w-full rounded-lg border border-slate-200 px-3 py-3" /></label>
          {loginError && <p className="mt-3 text-sm text-red-600">{loginError}</p>}
          <button disabled={authPending} className="mt-5 w-full rounded-lg bg-blue px-4 py-3 font-bold text-white disabled:cursor-wait disabled:opacity-70">{authPending ? "Resetting password…" : "Reset password"}</button>
        </form> : authView === "request-reset" ? <form onSubmit={requestPasswordReset}>
          <h2 className="mt-6 font-bold">Reset your password</h2>
          <p className="mt-2 text-sm text-slate-600">Enter your account email. If it matches an account and email delivery is configured, we’ll send a reset link.</p>
          <label className="mt-4 block text-sm font-semibold text-slate-600">Email<input name="email" type="email" autoComplete="email" required className="mt-2 w-full rounded-lg border border-slate-200 px-3 py-3" /></label>
          {authMessage && <p role="status" className="mt-3 text-sm text-emerald-700">{authMessage}</p>}
          {loginError && <p className="mt-3 text-sm text-red-600">{loginError}</p>}
          <button disabled={authPending || resetCooldownSeconds > 0} className="mt-5 w-full rounded-lg bg-blue px-4 py-3 font-bold text-white disabled:cursor-wait disabled:opacity-70">{authPending ? "Sending reset link…" : resetCooldownSeconds > 0 ? `Resend available in ${resetCooldownSeconds}s` : "Send reset link"}</button>
          <p className="mt-2 text-xs text-slate-500" role="status" aria-live="polite">{resetCooldownSeconds > 0 ? `For your security, you can request another link in ${resetCooldownSeconds} seconds. Check your inbox and spam folder.` : "Check your inbox and spam folder after requesting a link."}</p>
          <button type="button" disabled={authPending} onClick={() => { setAuthView("login"); setAuthMessage(""); setLoginError(""); }} className="mt-3 w-full text-sm text-blue-700 underline disabled:opacity-50">Back to sign in</button>
        </form> : <form onSubmit={login}>
          <label className="mt-6 block text-sm font-semibold text-slate-600">Email<input name="email" type="email" autoComplete="username" required className="mt-2 w-full rounded-lg border border-slate-200 px-3 py-3" /></label>
          <label className="mt-4 block text-sm font-semibold text-slate-600">Password<PasswordInput name="password" autoComplete="current-password" required className="mt-2 w-full rounded-lg border border-slate-200 px-3 py-3" /></label>
          {authMessage && <p role="status" className="mt-3 text-sm text-emerald-700">{authMessage}</p>}
          {loginError && <p className="mt-3 text-sm text-red-600">{loginError}</p>}
          <button disabled={authPending} className="mt-5 w-full rounded-lg bg-blue px-4 py-3 font-bold text-white disabled:cursor-wait disabled:opacity-70">{authPending ? "Signing in…" : "Sign in"}</button>
          <button type="button" onClick={() => { setAuthView("request-reset"); setAuthMessage(""); setLoginError(""); }} className="mt-4 w-full text-sm text-blue-700 underline">Forgot password?</button>
        </form>}
      </section>
    </main>
  );

  const nav = ["Dashboard", "Z-Score Analytics", "Enrollment Capacity", ...(user.role !== "analyst" ? ["Retention"] : []), "Graduate Tracer", "Labor Signals", "Proposal Delivery", "Pilot Operations", "Reports", ...(user.role === "admin" ? ["Audit Log"] : [])];
  return (
    <div className="min-h-screen bg-slate-100 md:grid md:grid-cols-[230px_1fr]">
      <aside className="bg-navy p-4 text-white md:flex md:min-h-screen md:flex-col">
        <div className="flex items-center gap-3 px-2 pb-7"><div className="grid h-11 w-11 place-items-center rounded-xl bg-blue text-xs font-bold">NIR</div><div><strong>GSDS</strong><p className="text-xs text-slate-400">Negros Island Region</p></div></div>
        <nav className="grid gap-1">{nav.map((item) => <button key={item} aria-current={view === item ? "page" : undefined} onClick={() => { setView(item); setActionError(""); setActionSuccess(`Opened ${item}.`); }} className={`rounded-lg px-3 py-3 text-left text-sm ${view === item ? "bg-slate-700" : "text-slate-300"}`}>{item}</button>)}</nav>
        <button onClick={logout} className="mt-6 rounded-lg border border-slate-600 px-3 py-2 text-sm md:mt-auto">Sign out</button>
      </aside>
      <main>
        <header className="flex h-20 items-center justify-between border-b border-slate-200 bg-white px-5 md:px-8"><div><p className="text-xs font-bold uppercase tracking-wider text-blue-600">Analytics workspace</p><h2 className="mt-1 text-xl font-bold">{view}</h2></div><div className="text-right"><strong className="block text-sm">{user.name}</strong><span className="text-xs text-slate-500">{user.role}</span></div></header>
        <div className="p-4 md:p-8">
          {actionSuccess && <div role="status" aria-live="polite" className={`mb-4 rounded-lg border px-4 py-3 text-sm ${Object.values(pendingActions).some(Boolean) ? "border-blue-200 bg-blue-50 text-blue-800" : "border-emerald-200 bg-emerald-50 text-emerald-700"}`}>{actionSuccess}</div>}
          {actionError && <div role="alert" className="mb-4 flex justify-between rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{actionError}<button aria-label="Dismiss error message" onClick={() => setActionError("")}>Dismiss</button></div>}
          {view === "Dashboard" && dashboard && <DashboardView dashboard={dashboard} onScan={() => runAction("retentionScan", "Running retention scan…", "Retention scan completed.", runRetentionScan)} onResolve={(id) => runAction(`resolve-${id}`, "Resolving alert…", "Alert resolved.", () => resolveAlert(id))} showRetentionTools={user.role !== "analyst"} pendingActions={pendingActions} actionLabel={actionLabel} />}
          {view === "Z-Score Analytics" && dashboard && <ZScoreView dashboard={dashboard} canManage={user.role === "admin"} onSaveSettings={(event) => runAction("analytics", "Saving analytics settings…", "Analytics settings saved and applied.", () => saveAnalyticsSettings(event))} pending={!!pendingActions.analytics} label={(pending, idle) => actionLabel("analytics", pending, idle)} />}
          {view === "Enrollment Capacity" && dashboard && <div className="space-y-4">
            {user.role === "admin" && <form onSubmit={(event) => runAction("generatePlans", "Generating proposals…", "Capacity proposal generation finished. Review the results below.", () => generateCapacityPlan(event))} className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-white p-4"><div><label className="block text-xs text-slate-500">Academic year</label><input name="academic_year" required pattern="[0-9]{4}-[0-9]{4}" placeholder="2026-2027" defaultValue="2026-2027" className="rounded border p-2"/></div><div><label className="block text-xs text-slate-500">Term</label><select name="term" className="rounded border p-2"><option>1st Semester</option><option>2nd Semester</option><option>Summer</option></select></div><button disabled={!!pendingActions.generatePlans} className="rounded-lg bg-blue px-4 py-2 font-bold text-white disabled:opacity-60">{actionLabel("generatePlans", "Generating proposals…", "Generate regional cap proposals")}</button></form>}
            <p className="rounded-lg border border-blue-200 bg-blue-50 p-4 text-sm text-blue-900">Demand uses category vacancy totals for a dated reporting period. When multiple periods exist, the system selects the latest consistent YYYY-MM month or YYYY-Qn quarter; ambiguous or placeholder periods and categories without labor signals use the manually entered program demand. These figures are planning inputs and do not change enrollment records automatically.</p>
            <TablePanel title="Program capacity analysis" headers={["Institution / Program","Enrollment","Base capacity","Demand","Demand source / period","Recommended","Demand Z-score","Skill Z-score","Action"]} rows={dashboard.recommendations.map((row) => [row.name,String(row.enrollment),String(row.baseCapacity),String(row.demand),`${row.demandSource}${row.demandReportingPeriod ? ` · ${row.demandReportingPeriod}` : ""}`,String(row.recommendedCapacity),String(row.demandZ),row.skillDemandZ === null ? "Not scored" : String(row.skillDemandZ),row.status])} />
            <div id="capacity-plans" className="scroll-mt-4">
              {capacityPlanMessage && <p role="status" className="mb-3 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">{capacityPlanMessage}</p>}
              <TablePanel title="Academic-term capacity plans" headers={["Program","Academic year","Term","Proposed","Approved","Status","Decision"]} rows={capacityPlans.map((plan) => [plan.programName,plan.academicYear,plan.term,String(plan.proposedCapacity),plan.approvedCapacity === null ? "—" : String(plan.approvedCapacity),plan.status,user.role === "admin" && plan.status !== "Approved" ? "Approve proposal" : "—"])} />
            </div>
            {user.role === "admin" && <div className="flex flex-wrap gap-2">{capacityPlans.filter((plan) => plan.status !== "Approved").map((plan) => <button key={plan.id} disabled={!!pendingActions[`approve-${plan.id}`]} onClick={() => runAction(`approve-${plan.id}`, "Approving capacity…", `${plan.programName} capacity proposal approved.`, () => approveCapacityPlan(plan))} className="rounded border border-blue-200 bg-white px-3 py-2 text-sm text-blue-700 disabled:opacity-60">{actionLabel(`approve-${plan.id}`, "Approving…", `Approve ${plan.programName} (${plan.proposedCapacity})`)}</button>)}</div>}
            {capacityPlans.length > 0 && <section className="rounded-xl border border-slate-200 bg-white p-4"><h3 className="mb-2 font-bold">Recommendation method and limits</h3><p className="text-sm text-slate-600">Proposals use regional program-demand Z-scores, graduate employment rate, and the documented bounded adjustment formula. Approval is an explicit administrator decision; this tool does not silently change registrar enrollment records. Review the rationale and validate policy thresholds with CHED/NIR stakeholders before adoption.</p>{capacityPlans.slice(0, 3).map((plan) => <p key={plan.id} className="mt-2 text-xs text-slate-500">{plan.programName}: {plan.rationale}</p>)}</section>}
          </div>}
          {view === "Retention" && dashboard && user.role !== "analyst" && <div className="space-y-4">
            <form onSubmit={(event) => runAction("addStudent", "Adding student record…", "Student record added.", () => addStudent(event))} className="grid gap-2 rounded-xl border border-slate-200 bg-white p-4 md:grid-cols-4">
              <input name="id" required placeholder="Student ID" className="rounded border p-2" /><input name="name" required placeholder="Full name" className="rounded border p-2" />
              {user.role === "admin" ? <select name="institution_id" required className="rounded border p-2"><option value="">Select institution</option>{dashboard.institutions.map((item) => <option key={item.id} value={item.id}>{item.shortName}</option>)}</select> : <input name="institution_id" type="hidden" value={user.institutionId || ""} readOnly />}
              <select name="program_id" required className="rounded border p-2"><option value="">Select program</option>{dashboard.recommendations.filter((item) => user.role === "admin" || item.institutionId === user.institutionId).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select>
              <input name="year_level" required type="number" min="1" max="8" placeholder="Year level" className="rounded border p-2" /><input name="gpa" required type="number" min="1" max="5" step="0.1" placeholder="GPA" className="rounded border p-2" /><input name="attendance" required type="number" min="0" max="100" placeholder="Attendance %" className="rounded border p-2" /><input name="milestones" required type="number" min="0" placeholder="Milestones completed" className="rounded border p-2" />
              <input name="contact_email" type="email" placeholder="Student email (optional)" className="rounded border p-2" /><input name="contact_phone" type="tel" placeholder="Student phone (optional)" className="rounded border p-2" /><label className="flex items-center gap-2 text-sm"><input name="notification_consent" type="checkbox" />Consented to SMS/email alerts</label>
              <button disabled={!!pendingActions.addStudent} className="rounded-lg bg-blue px-4 py-2 font-bold text-white disabled:opacity-60 md:col-span-4">{actionLabel("addStudent", "Adding student record…", "Add student record")}</button>
            </form>
            <div className="flex flex-wrap gap-3"><label className="rounded-lg border bg-white px-4 py-2 text-sm">{actionLabel("importStudents", "Importing students…", "Import students CSV")}<input disabled={!!pendingActions.importStudents} className="ml-2 max-w-48" type="file" accept=".csv,text/csv" onChange={(event) => runAction("importStudents", "Importing student records…", "Student import completed.", () => importCsv("students", event))} /></label><button disabled={!!pendingActions.exportStudents} onClick={() => runAction("exportStudents", "Preparing student CSV…", "Student CSV downloaded.", () => exportCsv("students"))} className="rounded-lg border bg-white px-4 py-2 text-sm disabled:opacity-60">{actionLabel("exportStudents", "Preparing student CSV…", "Export students CSV")}</button><button type="button" onClick={printCurrentSection} className="rounded-lg border bg-white px-4 py-2 text-sm">Print / Save PDF</button><button disabled={!!pendingActions.retentionScan} onClick={() => runAction("retentionScan", "Running retention scan…", "Retention scan completed.", runRetentionScan)} className="rounded-lg bg-blue px-4 py-2 text-sm font-bold text-white disabled:opacity-60">{actionLabel("retentionScan", "Running scan…", "Run retention scan")}</button></div>
            <div className="print-target"><TablePanel title="Retention monitoring" headers={["Student","Institution","Year","GPA","Attendance","Milestones","Status","Alert consent"]} rows={students.map((row) => [row.name,row.institutionId,String(row.yearLevel),String(row.gpa),`${row.attendance}%`,`${row.milestones}/5`,row.status,row.notificationConsent ? "Yes" : "No"])} /></div>
            <form onSubmit={(event) => runAction("saveIntervention", "Saving intervention…", "Intervention saved.", () => recordIntervention(event))} className="grid gap-2 rounded-xl border border-slate-200 bg-white p-4 md:grid-cols-3">
              <h3 className="font-bold md:col-span-3">Record student support intervention</h3>
              <select name="student_id" required className="rounded border p-2"><option value="">Select student</option>{students.map((student) => <option key={student.id} value={student.id}>{student.name} · {student.id}</option>)}</select>
              <input name="intervention_type" required minLength={2} maxLength={100} placeholder="Advising, tutoring, referral…" className="rounded border p-2" />
              <select name="status" className="rounded border p-2"><option>Planned</option><option>In progress</option><option>Completed</option><option>Referred</option></select>
              <input name="follow_up_date" type="date" className="rounded border p-2" aria-label="Follow-up date" />
              <textarea name="notes" maxLength={4000} placeholder="Brief action notes (avoid unnecessary sensitive details)" className="rounded border p-2 md:col-span-2" />
              <button disabled={!!pendingActions.saveIntervention} className="rounded-lg bg-blue px-4 py-2 font-bold text-white disabled:opacity-60 md:col-span-3">{actionLabel("saveIntervention", "Saving intervention…", "Save intervention")}</button>
            </form>
            <section className="space-y-2 print-target"><h3 className="font-bold">Intervention history</h3>{interventions.length === 0 ? <p className="rounded-lg border bg-white p-4 text-sm text-slate-500">No interventions recorded yet.</p> : interventions.map((row) => <article key={row.id} className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 md:grid-cols-[1fr_auto_auto]"><div><strong>{row.studentName} · {row.type}</strong><p className="mt-1 text-xs text-slate-500">{row.institutionId} · recorded by {row.createdBy} on {new Date(row.createdAt).toLocaleDateString()}</p>{row.notes && <p className="mt-2 text-sm text-slate-700">{row.notes}</p>}</div><label className="text-xs text-slate-500">Status<select value={row.status} onChange={(event) => updateIntervention(row.id, { status: event.target.value }).catch(showActionError)} className="mt-1 block rounded border p-2 text-sm"><option>Planned</option><option>In progress</option><option>Completed</option><option>Referred</option></select></label><label className="text-xs text-slate-500">Follow-up date<input type="date" value={row.followUpDate || ""} onChange={(event) => updateIntervention(row.id, { follow_up_date: event.target.value || null }).catch(showActionError)} className="mt-1 block rounded border p-2 text-sm" /></label></article>)}</section>
          </div>}
          {view === "Graduate Tracer" && dashboard && <div className="space-y-4"><div className="grid gap-4 md:grid-cols-3"><article className="rounded-xl border border-slate-200 bg-white p-5"><span className="text-sm text-slate-500">Employment rate</span><strong className="mt-2 block text-3xl">{dashboard.metrics.graduatePlacementRate}%</strong></article><article className="rounded-xl border border-slate-200 bg-white p-5"><span className="text-sm text-slate-500">Degree match</span><strong className="mt-2 block text-3xl">{dashboard.metrics.graduateMatchRate}%</strong></article></div>{user.role !== "analyst" && <form onSubmit={(event) => runAction("addGraduate", "Adding graduate record…", "Graduate record added.", () => addGraduate(event))} className="grid gap-2 rounded-xl border border-slate-200 bg-white p-4 md:grid-cols-4">
            <input name="id" required placeholder="Graduate record ID" className="rounded border p-2" /><input name="name" required placeholder="Graduate name" className="rounded border p-2" />
            {user.role === "admin" ? <select name="institution_id" required className="rounded border p-2"><option value="">Select institution</option>{dashboard.institutions.map((item) => <option key={item.id} value={item.id}>{item.shortName}</option>)}</select> : <input name="institution_id" type="hidden" value={user.institutionId || ""} readOnly />}
            <select name="program_id" required className="rounded border p-2"><option value="">Select program</option>{dashboard.recommendations.filter((item) => user.role === "admin" || item.institutionId === user.institutionId).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select>
            <input name="graduation_year" required type="number" min="1950" max="2100" placeholder="Graduation year" className="rounded border p-2" /><input name="occupation" required placeholder="Current occupation" className="rounded border p-2" /><input name="skill_tags" placeholder="Skills (comma separated)" className="rounded border p-2" /><label className="p-2"><input name="employed" type="checkbox" checked={graduateEmployed} onChange={(event) => setGraduateEmployed(event.target.checked)} className="mr-2"/>Employed</label><label className="p-2"><input name="matched" type="checkbox" disabled={!graduateEmployed} className="mr-2"/>Degree matched (employed only)</label>
            <button disabled={!!pendingActions.addGraduate} className="rounded-lg bg-blue px-4 py-2 font-bold text-white disabled:opacity-60 md:col-span-4">{actionLabel("addGraduate", "Adding graduate record…", "Add graduate record")}</button>
          </form>}<div className="flex flex-wrap gap-3">{user.role !== "analyst" && <label className="rounded-lg border bg-white px-4 py-2 text-sm">{actionLabel("importGraduates", "Importing graduates…", "Import graduates CSV")}<input disabled={!!pendingActions.importGraduates} className="ml-2 max-w-48" type="file" accept=".csv,text/csv" onChange={(event) => runAction("importGraduates", "Importing graduate records…", "Graduate import completed.", () => importCsv("graduates", event))} /></label>}<button disabled={!!pendingActions.exportGraduates} onClick={() => runAction("exportGraduates", "Preparing graduate CSV…", "Graduate CSV downloaded.", () => exportCsv("graduates"))} className="rounded-lg border bg-white px-4 py-2 text-sm disabled:opacity-60">{actionLabel("exportGraduates", "Preparing graduate CSV…", "Export graduates CSV")}</button><button type="button" onClick={printCurrentSection} className="rounded-lg border bg-white px-4 py-2 text-sm">Print / Save PDF</button></div><div className="print-target"><TablePanel title="Graduate outcomes" headers={["Graduate","Institution","Program","Occupation","Skills","Degree matched"]} rows={dashboard.graduates.map((row) => [row.name,row.institutionId,dashboard.recommendations.find((program) => program.id === row.programId)?.name || row.programId,row.occupation,row.skillTags.join(", ") || "—",row.matched ? "Yes" : "No"])} /></div><TablePanel title="Potential job-registry matches (review required)" headers={["Graduate","Reported occupation","Vacancy","Region","Match basis","Source"]} rows={tracerMatches.flatMap((row) => row.candidates.map((candidate) => [row.graduateName,row.graduateOccupation,candidate.occupation,`${candidate.province} · ${candidate.vacancies}`,candidate.matchType === "skills" ? candidate.matchedSkills.join(", ") : "Exact occupation",candidate.source]))} /></div>}
          {view === "Proposal Delivery" && <ProjectDeliverablesView deliverables={projectDeliverables} operations={operations} dashboard={dashboard} canManage={user.role === "admin"} onCreate={(event) => runAction("deliverableCreate", "Adding project deliverable…", "Project deliverable added.", () => createProjectDeliverable(event))} onUpdate={(event, id) => runAction(`deliverable-${id}`, "Saving deliverable progress…", "Deliverable progress saved.", () => updateProjectDeliverable(event, id))} pendingActions={pendingActions} actionLabel={actionLabel} />}
          {view === "Labor Signals" && dashboard && <div className="space-y-4">
            {(user.role === "admin" || user.role === "analyst") && <form onSubmit={(event) => runAction("addLaborSignal", "Adding labor signal…", "Labor signal added.", () => addLaborSignal(event))} className="grid gap-2 rounded-xl border border-slate-200 bg-white p-4 md:grid-cols-3 lg:grid-cols-5">{["occupation","category","province","source"].map((name) => <input key={name} name={name} required placeholder={name} className="rounded-lg border border-slate-200 px-3 py-2" />)}<input name="reporting_period" required placeholder="Reporting period (e.g. 2025-Q4)" className="rounded-lg border border-slate-200 px-3 py-2" /><input name="source_url" type="url" placeholder="Source URL (optional)" className="rounded-lg border border-slate-200 px-3 py-2" /><input name="skill_tags" placeholder="Skill tags (comma separated)" className="rounded-lg border border-slate-200 px-3 py-2" /><input name="vacancies" required min="0" type="number" placeholder="Vacancies" className="rounded-lg border border-slate-200 px-3 py-2" /><input name="monthlyGrowth" required type="number" step="0.1" placeholder="Growth %" className="rounded-lg border border-slate-200 px-3 py-2" /><button disabled={!!pendingActions.addLaborSignal} className="rounded-lg bg-blue px-4 py-2 font-bold text-white disabled:opacity-60 lg:col-span-5">{actionLabel("addLaborSignal", "Adding labor signal…", "Add signal")}</button></form>}
            {(user.role === "admin" || user.role === "analyst") && <section className="rounded-xl border border-slate-200 bg-white p-4"><h3 className="font-bold">Import NIR vacancy snapshot</h3><p className="my-2 text-sm text-slate-600">Use one complete snapshot per source and reporting period. Only Negros Occidental, Negros Oriental, Siquijor, Bacolod City, and Negros Island Region are accepted; national and out-of-region vacancy figures are rejected. Re-importing replaces that source's prior uploaded snapshot. Confirm source authorization, geography, units, and reporting period before import.</p><div className="flex flex-wrap gap-3"><label className="rounded-lg border bg-white px-4 py-2 text-sm">{actionLabel("importLabor", "Importing vacancy snapshot…", "Import vacancy CSV")}<input disabled={!!pendingActions.importLabor} className="ml-2 max-w-48" type="file" accept=".csv,text/csv" onChange={(event) => runAction("importLabor", "Validating and importing vacancy snapshot…", "Vacancy snapshot imported; review provenance and coverage.", () => importLaborSignalsCsv(event))} /></label><button onClick={() => { downloadLaborSignalTemplate(); setActionSuccess("Vacancy CSV template downloaded."); }} className="rounded-lg border bg-white px-4 py-2 text-sm">Download vacancy CSV template</button><button type="button" onClick={printCurrentSection} className="rounded-lg border bg-white px-4 py-2 text-sm">Print / Save PDF</button></div></section>}
            <div className="print-target"><TablePanel title="Labor demand signals" headers={["Occupation","Category","Province","Source","Reporting period","Provenance","Source URL","Vacancies","Growth","Skill tags"]} rows={dashboard.laborSignals.map((row) => [row.occupation,row.category,row.province,row.source,row.reportingPeriod,row.sourceType,row.sourceUrl || "—",String(row.vacancies),`${row.monthlyGrowth}%`,row.skillTags.join(", ") || "—"])} /></div>
          </div>}
          {view === "Pilot Operations" && operations && <div className="space-y-4">
            {user.role === "admin" && <div className="grid gap-4 lg:grid-cols-2">
              <form onSubmit={(event) => runAction("addInstitution", "Registering institution…", "Institution registered.", () => addInstitution(event))} className="grid gap-2 rounded-xl border border-slate-200 bg-white p-4"><h3 className="font-bold">Register NIR institution</h3><input name="id" required placeholder="Institution ID (e.g. newhei)" className="rounded border p-2"/><input name="name" required placeholder="Institution name" className="rounded border p-2"/><input name="short_name" required placeholder="Short name" className="rounded border p-2"/><input name="province" required placeholder="Province" className="rounded border p-2"/><input name="campuses" placeholder="Campuses, comma separated" className="rounded border p-2"/><button disabled={!!pendingActions.addInstitution} className="rounded-lg bg-blue px-4 py-2 font-bold text-white disabled:opacity-60">{actionLabel("addInstitution", "Registering institution…", "Add institution")}</button></form>
              <form onSubmit={(event) => runAction("addProgram", "Registering degree program…", "Degree program registered.", () => addProgram(event))} className="grid gap-2 rounded-xl border border-slate-200 bg-white p-4"><h3 className="font-bold">Register degree program</h3><input name="id" required placeholder="Program ID (e.g. bsxyz)" className="rounded border p-2"/><select name="institution_id" required className="rounded border p-2"><option value="">Select institution</option>{operations.institutions.map((item) => <option key={item.id} value={item.id}>{item.shortName}</option>)}</select><input name="name" required placeholder="Program name" className="rounded border p-2"/><input name="category" required placeholder="Field/category" className="rounded border p-2"/><input name="skill_tags" placeholder="Skill tags (comma separated)" className="rounded border p-2"/><div className="grid grid-cols-2 gap-2">{["graduates","employed","underemployed","enrollment","base_capacity","demand"].map((name) => <input key={name} name={name} required type="number" min="0" placeholder={name.replace("_"," ")} className="rounded border p-2"/>)}</div><button disabled={!!pendingActions.addProgram} className="rounded-lg bg-blue px-4 py-2 font-bold text-white disabled:opacity-60">{actionLabel("addProgram", "Registering program…", "Add program")}</button></form>
              <form onSubmit={(event) => runAction("addUser", "Creating account…", "Account created.", () => addUser(event))} className="grid gap-2 rounded-xl border border-slate-200 bg-white p-4">
                <h3 className="font-bold">Create pilot account</h3>
                <p className="text-xs text-slate-600">Registrar accounts must be assigned to one institution and are limited to its records. Analysts and regional administrators are not institution-scoped. Students and graduates are records, not login accounts. New users receive a one-time setup link by email to choose their own password; no temporary password is sent.</p>
                <input name="name" required minLength={2} placeholder="Full name" className="rounded border p-2"/>
                <input name="email" type="email" autoComplete="email" required placeholder="Email address" className="rounded border p-2"/>
                <select name="role" required value={newUserRole} onChange={(event) => { setNewUserRole(event.target.value); setNewUserInstitution(""); }} className="rounded border p-2">
                  <option value="institution">Institution registrar</option>
                  <option value="analyst">Labor analyst</option>
                  <option value="admin">Regional administrator</option>
                </select>
                <select name="institution_id" value={newUserInstitution} onChange={(event) => setNewUserInstitution(event.target.value)} required={newUserRole === "institution"} disabled={newUserRole !== "institution"} className="rounded border p-2 disabled:bg-slate-100 disabled:text-slate-500">
                  <option value="">{newUserRole === "institution" ? "Select institution (required)" : "No institution assignment"}</option>
                  {operations.institutions.map((item) => <option key={item.id} value={item.id}>{item.shortName}</option>)}
                </select>
                <button disabled={!!pendingActions.addUser} className="rounded-lg bg-blue px-4 py-2 font-bold text-white disabled:opacity-60">{actionLabel("addUser", "Creating account…", "Create account")}</button>
              </form>
            </div>}
            <section className="space-y-3 rounded-xl border border-amber-200 bg-white p-4">
              <div><h3 className="font-bold">NIR data readiness</h3><p className="mt-1 text-sm text-amber-800">{operations.dataReadiness.note}</p></div>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {[["Institutions with programs",`${operations.dataReadiness.institutionsWithPrograms} / ${operations.dataReadiness.institutionCount}`],["Programs with skill tags",`${operations.dataReadiness.programsWithSkillTags} / ${operations.dataReadiness.programCount}`],["Dated labor records",`${operations.dataReadiness.datedLaborSignalCount} / ${operations.dataReadiness.laborSignalCount}`],["Demo labor records",String(operations.dataReadiness.demoLaborSignalCount)]].map(([label,value]) => <article key={label} className="rounded-lg bg-slate-50 p-3"><span className="block text-xs text-slate-500">{label}</span><strong className="mt-1 block text-lg">{value}</strong></article>)}
              </div>
              <p className="text-xs text-slate-600">Verify the official HEI/program roster and labor-source permissions through Proposal Delivery before treating coverage as region-wide.</p>
            </section>
            <TablePanel title="HEI institutions and campuses" headers={["Institution","Province","Campuses"]} rows={operations.institutions.map((row) => [row.name,row.province,row.campuses.join(", ")])} />
            {user.role === "admin" && <section className="rounded-xl border border-slate-200 bg-white p-4"><h3 className="font-bold">Maintain NIR program skill tags</h3><p className="mb-3 text-xs text-slate-500">Use an agreed vocabulary; tags are matched exactly after case and separator normalization.</p><div className="space-y-2">{dashboard?.recommendations.map((program) => <form key={program.id} onSubmit={(event) => updateProgramSkills(event, program.id).catch(showActionError)} className="grid gap-2 sm:grid-cols-[1fr_2fr_auto]"><label className="self-center text-sm">{program.name}</label><input name="skill_tags" defaultValue={program.skillTags.join(", ")} placeholder="Comma-separated skill tags" className="rounded border p-2 text-sm"/><button type="submit" className="rounded border px-3 py-2 text-sm">Save tags</button></form>)}</div></section>}
            {(user.role === "admin" || user.role === "institution") && <section className="overflow-hidden rounded-xl border border-slate-200 bg-white"><div className="flex items-center justify-between border-b px-4 py-3"><h3 className="font-bold">Student alert deliveries</h3>{user.role === "admin" && <button disabled={!!pendingActions.retryNotifications} onClick={() => runAction("retryNotifications", "Retrying alert deliveries…", "Alert delivery retry finished. Review delivery statuses below.", retryNotifications)} className="rounded border px-3 py-1 text-sm disabled:opacity-60">{actionLabel("retryNotifications", "Retrying…", "Retry pending/failed")}</button>}</div><TablePanel title="" headers={["Student record","Channel","Status","Provider result","Attempts","Created"]} rows={notifications.map((item) => [item.studentId,item.channel,item.status,item.result,String(item.attemptCount),new Date(item.createdAt).toLocaleString()])} /></section>}
            <section className="rounded-xl border border-slate-200 bg-white p-4"><h3 className="mb-3 font-bold">Authorized external feeds</h3><p className="mb-3 text-xs text-slate-600">A configured endpoint is not proof of authorization or a successful sync. The system accepts HTTPS endpoints only, records the last successful sync, and never displays credential values here.</p><div className="grid gap-3 md:grid-cols-2">{operations.integrations.map((row) => {const provider = row.name.includes("DOLE") ? "dole" : row.name.includes("PESO") ? "peso" : row.name.includes("DepEd") ? "deped" : row.name.includes("PhilJobNet") ? "philjobnet" : row.name.includes("Industry") ? "industry" : null; const key = `sync-${provider}`; return <div key={row.name} className="rounded-lg border border-slate-100 p-3"><strong>{row.name}</strong><p className="text-sm text-slate-600">{row.status} · {row.mode}</p>{row.lastSyncedAt && <p className="text-xs text-slate-500">Records in last successful response: {row.lastSyncRecords}</p>}{provider && <p className="text-xs text-slate-500">Credential configured: {row.credentialConfigured ? "Yes" : "No / confirm public access"}</p>}{provider === "philjobnet" && <p className="mt-2 rounded bg-blue-50 p-2 text-xs text-blue-900">Requires a DOLE/PESO-authorized HTTPS feed returning a complete snapshot with source, reporting period, and actual openings per occupation. Public job-ad counts are not used as vacancy counts; stale omitted rows are removed after a valid complete sync.</p>}{user.role !== "institution" && provider && row.configured && <button disabled={!!pendingActions[key]} onClick={() => runAction(key, `Syncing ${provider} feed…`, `${provider.toUpperCase()} feed sync finished. Review last sync and record count above.`, () => syncFeed(provider))} className="mt-2 rounded border px-3 py-1 text-sm disabled:opacity-60">{actionLabel(key, `Syncing ${provider}…`, `Test sync ${provider}`)}</button>}</div>;})}</div></section>
            <section className="rounded-xl border border-blue-100 bg-blue-50 p-4"><h3 className="font-bold">Official PSA NIR statistical sources</h3><p className="mt-1 text-sm text-slate-700">These are official statistical references for regional labor-force indicators. They are not occupation-level vacancy feeds, so importing them as vacancies would distort the system’s demand Z-scores.</p><div className="mt-3 flex flex-wrap gap-3 text-sm"><a className="rounded border border-blue-200 bg-white px-3 py-2 text-blue-800 underline" href="https://rssonir.psa.gov.ph/statistics/lfs/stat-tables" target="_blank" rel="noreferrer">PSA NIR LFS statistical tables (includes 2024–2025 workbook)</a><a className="rounded border border-blue-200 bg-white px-3 py-2 text-blue-800 underline" href="https://openstat.psa.gov.ph/Database/Demographic-and-Social-Statistics/Labor-and-Employment" target="_blank" rel="noreferrer">PSA OpenSTAT labor data</a><a className="rounded border border-blue-200 bg-white px-3 py-2 text-blue-800 underline" href="https://openstat.psa.gov.ph/API-Documentation" target="_blank" rel="noreferrer">OpenSTAT API guide</a></div><p className="mt-3 text-xs text-slate-600">OpenSTAT requires selecting a specific table and generating its API query URL and request body. Confirm the selected table’s geography, period, units, and access terms before using it in an analysis.</p></section>
            <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4"><div><h3 className="font-bold">PSA employment indicators (separate from vacancies)</h3><p className="mt-1 text-sm text-slate-600">The system includes the PSA RSSO-NIR Annual 2025 Labor Force Survey’s published rounded estimate: approximately 2.07 million employed persons in the NIR, stored as an approximate regional total. This is employment stock, not job openings, and does not feed vacancy Z-scores. You can import occupation-level rows from OpenSTAT Table 11.9 or an approved PSA NIR LFS workbook; OpenSTAT Table 11.9 is in thousands and covers 2017–2023 regional categories, so do not treat its historic Region VI/VII data as a separately observed NIR.</p></div>{(user.role === "admin" || user.role === "analyst") && <div className="flex flex-wrap gap-3"><label className="rounded-lg border bg-white px-4 py-2 text-sm">{actionLabel("importEmployment", "Importing employment indicators…", "Import employment indicators CSV")}<input disabled={!!pendingActions.importEmployment} className="ml-2 max-w-48" type="file" accept=".csv,text/csv" onChange={(event) => runAction("importEmployment", "Validating and importing employment indicators…", "Employment indicators imported and normalized to persons.", () => importEmploymentIndicatorsCsv(event))} /></label><button onClick={() => { downloadEmploymentIndicatorTemplate(); setActionSuccess("Employment indicator CSV template downloaded."); }} className="rounded-lg border bg-white px-4 py-2 text-sm">Download import template</button></div>}<TablePanel title={`Stored observations (${employmentIndicators.length})`} headers={["Geography","Occupation group","Year","Employed persons","Unit","Source"]} rows={employmentIndicators.slice(0,50).map((row) => [row.geography,row.occupationGroup,String(row.year),Math.round(row.employedPersons).toLocaleString(),row.unit,row.source])} />{employmentIndicators.length > 50 && <p className="text-xs text-slate-500">Showing the 50 most recent observations. All {employmentIndicators.length} are stored.</p>}</section>
            {user.role === "admin" && <form onSubmit={(event) => runAction("compliance", "Saving compliance statuses…", "Compliance statuses saved.", () => updateCompliance(event))} className="rounded-xl border border-slate-200 bg-white p-4"><h3 className="mb-1 font-bold">Compliance checklist tracker</h3><p className="mb-3 text-xs text-amber-700">Status tracking only. Selecting “Approved” does not grant IRB, privacy, security, or agency approval.</p><div className="grid gap-3 sm:grid-cols-2">{Object.entries(operations.compliance).map(([key,value]) => <label key={key} className="text-sm">{key}<select name={key} defaultValue={value} className="mt-1 block w-full rounded border p-2">{["Pending","In progress","Approved","Prepared","Draft"].map((option) => <option key={option}>{option}</option>)}</select></label>)}</div><button disabled={!!pendingActions.compliance} className="mt-3 rounded-lg bg-blue px-4 py-2 font-bold text-white disabled:opacity-60">{actionLabel("compliance", "Saving statuses…", "Save compliance statuses")}</button></form>}
            <form onSubmit={(event) => runAction("accountEmail", "Updating sign-in email…", "Sign-in email updated. Use the new address next time you sign in.", () => updateAccountEmail(event))} className="rounded-xl border border-slate-200 bg-white p-4"><h3 className="mb-1 font-bold">Change my sign-in email</h3><p className="mb-3 text-xs text-slate-600">Confirm your current password. The new email must not belong to another account.</p><div className="grid gap-3 sm:grid-cols-2"><label className="text-sm">New email<input name="email" type="email" required defaultValue={user.email} className="mt-1 block w-full rounded border p-2"/></label><label className="text-sm">Current password<input name="current_password" type="password" required autoComplete="current-password" className="mt-1 block w-full rounded border p-2"/></label></div><button disabled={!!pendingActions.accountEmail} className="mt-3 rounded-lg bg-blue px-4 py-2 font-bold text-white disabled:opacity-60">{actionLabel("accountEmail", "Updating email…", "Update email")}</button></form>
            {user.role === "admin" && <section className="overflow-hidden rounded-xl border border-slate-200 bg-white"><div className="border-b px-4 py-3 font-bold">User accounts</div>{users.map((account) => {const key = `removeUser-${account.id}`;return <div key={account.id} className="flex items-center justify-between border-t px-4 py-3 text-sm"><div><strong>{account.name}</strong><span className="ml-2 text-slate-500">{account.email} · {account.role}{account.institutionId ? ` · ${account.institutionId}` : ""}</span></div>{account.id !== user.id && <button disabled={!!pendingActions[key]} onClick={() => runAction(key, "Removing account…", "Account removed.", () => removeUser(account.id))} className="rounded border border-red-200 px-3 py-1 text-red-700 disabled:opacity-60">{actionLabel(key, "Removing…", "Remove")}</button>}</div>;})}</section>}
          </div>}
          {view === "Reports" && report && <section id="report-print" className="print-target rounded-xl border border-slate-200 bg-white p-5"><div className="no-print mb-5 flex flex-wrap items-center justify-between gap-3"><h3 className="font-bold">Pilot summary report</h3><div className="flex flex-wrap gap-2"><button onClick={printCurrentSection} className="rounded-lg border border-slate-200 px-4 py-2 text-sm font-bold">Print / Save PDF</button><button disabled={!!pendingActions.downloadReport} onClick={() => runAction("downloadReport", "Preparing report JSON…", "Pilot report JSON downloaded.", async () => { downloadReport(); })} className="rounded-lg bg-blue px-4 py-2 text-sm font-bold text-white disabled:opacity-60">{actionLabel("downloadReport", "Preparing JSON…", "Download JSON")}</button></div></div><h3 className="mb-5 hidden text-xl font-bold print:block">Pilot summary report</h3><div className="report-grid grid gap-3 sm:grid-cols-3">{Object.entries(report).filter(([key]) => ["institutions","studentCount","graduateCount","employmentRate","matchRate","openAlerts","interventionCount","completedInterventions","projectDeliverableCount","projectDeliverablesSubmitted","projectDeliverablesVerified","projectDeliverablesBlocked"].includes(key)).map(([key,value]) => <article key={key} className="report-card rounded-lg bg-slate-50 p-4"><span className="text-xs text-slate-500">{key}</span><strong className="mt-2 block text-2xl">{String(value)}</strong></article>)}</div></section>}
          {view === "Audit Log" && <TablePanel title="System audit log" headers={["Actor","Role","Action","Details"]} rows={audit.map((row) => [row.actor,row.role,row.action,row.details])} />}
        </div>
      </main>
    </div>
  );
}
