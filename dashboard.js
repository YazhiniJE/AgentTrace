"use strict";

const byId = id => document.getElementById(id);
const picker = byId("case");
const run = byId("run");
const result = byId("result");
const notice = byId("notice");
const views = [...byId("views").querySelectorAll("button")];
const causes = byId("causes");
const steps = byId("steps");
let request, report, approvalPackage, selectedView, lastLive, busy = false, showingAI = false;
let display = {};
const lastReview = byId("last-review");
for (const [id, label] of [["remediation", "Remediation"], ["approval", "Approval"]]) {
  const button = document.createElement("button");
  button.dataset.view = id;
  button.textContent = label;
  button.hidden = true;
  byId("views").append(button);
  views.push(button);
  const panel = document.createElement("div");
  panel.id = id;
  panel.hidden = true;
  byId("workspace").append(panel);
}

const verdicts = {
  supported: "Supported", weakened: "Less likely", ruled_out: "Ruled out",
  open: "Uncertain", pending: "Checking"
};

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}

function plain(value) {
  return String(value || "").replace(/\bE-[a-z_]+-\d+\b/gi, "the record")
    .replace(/\bbatch(?: ID)? ['"]?sample-\d+['"]?/gi, "This run")
    .replace(/\bbatch ID\b/gi, "run number")
    .replace(/\btile publishing\b/gi, "map publishing").replaceAll("_", " ")
    .replace(/\s+/g, " ").trim().replace(/^./, letter => letter.toUpperCase());
}

function disclosure(title) {
  const node = el("details");
  node.append(el("summary", "", title));
  return node;
}

function view(id) {
  selectedView = id;
  byId("waiting").hidden = id !== "causes" || !busy || !!causes.children.length;
  for (const button of views) {
    const active = button.dataset.view === id;
    button.setAttribute("aria-pressed", String(active));
    byId(button.dataset.view).hidden = !active;
  }
}

for (const button of views) {
  button.setAttribute("aria-controls", button.dataset.view);
  button.onclick = () => view(button.dataset.view);
}

function resetWorkspace() {
  for (const id of ["result", "causes", "evidence", "steps", "extra", "remediation", "approval"]) byId(id).replaceChildren();
  report = null;
  approvalPackage = null;
  display = {};
  for (const button of views.slice(4)) button.hidden = true;
  byId("stage").textContent = byId("elapsed").textContent = notice.textContent = "";
  byId("ready").hidden = true;
  byId("progress").hidden = true;
  byId("views").hidden = false;
  for (const button of views) button.disabled = false;
}

function selectCase() {
  request?.abort();
  request = null;
  busy = false;
  lastLive = null;
  showingAI = false;
  resetWorkspace();
  const live = picker.value === "live";
  byId("workspace").hidden = true;
  byId("controls").hidden = false;
  lastReview.hidden = live;
  byId("ready").hidden = live;
  run.textContent = live ? "Prepare approval" : "Run";
  history.replaceState(null, "", "/?case=" + picker.value);
  if (live) loadMonitor();
}

function evidenceLink(id) {
  const label = display.tags?.[id] || "Record";
  const link = el("a", "evidence-tag", label);
  link.href = "#" + id;
  link.title = label + " " + Number(id.split("-").at(-1));
  link.setAttribute("aria-label", link.title);
  return link;
}

function evidenceTags(ids) {
  const group = el("div", "review-links");
  for (const id of new Set(ids)) {
    if (byId(id)) group.append(evidenceLink(id));
  }
  return group;
}

function evidenceList(facts) {
  const target = byId("evidence");
  target.replaceChildren(el("h2", "", report ? "Evidence collected" : "Evidence so far"));
  const rows = report?.evidence || Object.keys(facts).map(id => ({id}));
  for (const item of rows) {
    const row = disclosure(facts[item.id] || "View record");
    row.id = item.id;
    row.firstChild.prepend(el("span","kicker",display.tags?.[item.id] || "Record"));
    if (item.data) {
      row.append(el("p","muted",item.source + " · Record " + item.record),
                 el("pre","",JSON.stringify(item.data,null,2)));
    }
    target.append(row);
  }
  if (!rows.length) target.append(el("p","muted","No records were available."));
}

function causeRow(item, checking, used) {
  const row = el("article", "cause");
  const state = checking ? "pending" : item.status;
  const heading = el("div", "cause-heading");
  const hypothesis = plain(item.hypothesis);
  heading.append(el("h3", "", hypothesis), el("span", "badge " + state, verdicts[state] || "Uncertain"));
  row.append(heading);
  const reason = plain(item.reason);
  if (!checking && reason && reason !== hypothesis && !used.has(reason)) {
    used.add(reason);
    row.append(el("p","reason",reason));
  }
  const tags = evidenceTags(item.evidence_ids);
  if (tags.children.length) row.append(tags);
  else if (checking) row.append(el("p", "muted", "Waiting for supporting evidence."));
  return row;
}

function drawCauses(event) {
  const checking = ["proposals","candidates"].includes(event.stage);
  const previous = causes.querySelector(".round");
  if (previous && previous.dataset.round !== String(event.round)) {
    const older = disclosure("Earlier review · Round " + previous.dataset.round);
    previous.replaceWith(older);
    older.append(previous);
    previous.classList.remove("round");
  } else {
    previous?.remove();
  }
  const group = el("div", "round");
  group.dataset.round = event.round;
  group.append(el("h2", "", event.round > 1 ? "Possible causes · Round " + event.round : "Possible causes"));
  const used = new Set();
  const items = event.hypotheses;
  if (!items.length) group.append(el("p", "muted", "No possible causes were returned."));
  for (const item of items) {
    const row = causeRow(item, checking || item.status === "pending", used);
    row.dataset.id = item.id;
    group.append(row);
  }
  byId("waiting").hidden = true;
  causes.prepend(group);
}

function standardCauses() {
  const items = report.hypotheses;
  // The baseline also tests generic alternatives, including unrelated
  // domains. Keep those in the export instead of presenting them as leads.
  const assessed = items.filter(h => h.status === "supported" && h.evidence_ids.length);
  const salesAlert = report.incident.signals.some(signal => signal.metric === "revenue_drop");
  const alternatives = items.filter(h => h.status === "weakened" && h.evidence_ids.length &&
    (h.id !== "demand" || salesAlert));
  const domains = {
    pipeline: "An earlier task did not finish",
    schema: "A change in the data format",
    sql: "An error combining or calculating records",
    cloud: "A problem with the cloud service",
    access: "An access or connection problem",
    infra: "A shortage of resources or a settings problem",
    dependency: "A problem with a connected service",
    quality: "Unexpected values in the data",
    code: "A software problem"
  };
  const used = new Set();
  causes.append(el("h2", "", "Possible causes"));
  if (!assessed.length) causes.append(el("p", "muted", items.length ? "No cause could be confirmed." : "There was no alert to investigate."));
  for (const h of assessed) {
    let hypothesis = h.hypothesis;
    if (h.id === "demand") hypothesis = "Lower sales explain the alert";
    else if (h.id.startsWith("measurement_") && domains[h.domain]) {
      hypothesis = domains[h.domain] + (h.component ? " · " + plain(h.component) : "");
    }
    const status = report.conflicts?.some(c => c.kind === "measurement" &&
      c.evidence_ids.some(id => h.evidence_ids.includes(id))) ? "open" : h.status;
    causes.append(causeRow({...h, hypothesis, status}, false, used));
  }
  if (alternatives.length) {
    const more = disclosure("Other checks (" + alternatives.length + ")");
    for (const h of alternatives) more.append(causeRow(h, false, used));
    causes.append(more);
  }
}

function logStep(label, time) {
  if (steps.lastChild?.lastChild.textContent === label) return;
  const row = el("li");
  row.append(el("time","",time),el("span","",label));
  steps.append(row);
}

function showRecordedSteps(trace) {
  const labels = {
    read_alerts: "Alerts", read_config: "Configuration", read_run: "Run history",
    read_logs: "Event log", read_observations: "Service readings", read_metrics: "Measurements",
    read_source: "Source data", read_manifest: "Source totals", read_report: "Published report",
    read_code: "Code snapshot", read_history: "Past incidents", read_changes: "Recent changes",
  };
  const results = {ok: "checked", missing: "not provided", out_of_scope: "outside the incident"};
  for (const entry of trace) {
    if (entry.event !== "tool_call") continue;
    const label = labels[entry.tool] || plain(entry.tool);
    logStep(label + " · " + (results[entry.status] || plain(entry.status)), String(steps.children.length + 1).padStart(2,"0"));
  }
}

function addStep(event) {
  const {count, round, stage} = event;
  if (stage === "generating") {
    const status = byId("stage");
    const label = event.phase === "hypotheses" ? "Ollama is proposing causes" : "Ollama is reviewing the evidence";
    if (status.textContent !== label && !status.dataset.finishing) status.textContent = label;
    // Trigger a brief flash only when new output has actually arrived.
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
      byId("signal").animate([{opacity:1},{opacity:0}], 320);
    }
    return;
  }
  if (!report && stage === "diagnostician" && Object.keys(event.facts || {}).length) {
    evidenceList(event.facts);
    views.find(button => button.dataset.view === "evidence").disabled = false;
    byId("waiting").textContent = Object.values(event.facts)[0];
  }
  if (stage === "reviews" && event.hypotheses.every(item => item.status !== "pending")) {
    byId("stage").dataset.finishing = "true";
    byId("stage").textContent = "Preparing the findings";
  } else if (stage !== "reviews") {
    delete byId("stage").dataset.finishing;
  }
  const labels = {
    starting:"Preparing this case", reading:"Reading the alert", investigator:"Collecting evidence",
    tool: "Checked " + plain(event.tool?.replace(/^(get|query)_/,"")).toLowerCase() + " · " + count + (count === 1 ? " record" : " records"),
    blocked:"A request was blocked by a safety check", quiet:"No alert found",
    diagnostician:"Looking for possible causes", candidates:"Possible causes identified",
    verifier:"Checking possible causes against " + count + " records",
    verified:event.retry ? "More evidence needed. Checking again." : "Evidence review complete",
    remediation_planning:"Planning remediation", target_inspection:"Inspecting remediation targets", change_inspection:"Checking recent changes", contract_inspection:"Reading acceptance tests", remediation_generation:"Generating candidate fixes", remediation_generated:"Candidate fixes generated", counterfactual_validation:"Running isolated behavioral checks", bounded_repair_search:"Searching minimal source edits",
    crt_validation:"Comparing schema repair candidates", fixrank_ranking:"Checking FixRank ranking",
    remediation_verification:"Verifying proposed actions", remediation_selected:"Recommendation selected",
    risk_assessment:"Assessing risk and impact", approval_ready:"Preparing approval package"
  };
  if (event.hypotheses) drawCauses(event);
  if (!labels[stage]) return;
  if (stage !== "tool" && stage !== "blocked") {
    byId("stage").textContent = labels[stage] + (round > 1 ? " · Round " + round : "");
    const current = ["approval_ready","risk_assessment"].includes(stage) ? 4 : /remediation|target_inspection|change_inspection|contract_inspection|counterfactual_validation|bounded_repair_search/.test(stage) ? 3 : ["verifier","verified"].includes(stage) ? 2 : ["diagnostician","candidates"].includes(stage) ? 1 : 0;
    [...byId("phases").children].forEach((phase,i) => {
      phase.className = i < current ? "done" : i === current ? "current" : "";
    });
  }
  logStep(labels[stage] + (stage === "verified" ? " Score " + event.score + "/100." : ""),event.elapsed+"s");
}

async function readRun(response, current) {
  const events = [];
  let pending = "";
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  while (true) {
    const {done, value} = await reader.read();
    if (current !== request) return;
    if (done) throw Error("Incomplete investigation");
    pending += value;
    const lines = pending.split("\n");
    pending = lines.pop();
    for (const line of lines) {
      const event = JSON.parse(line);
      if (event.stage === "failed") throw Error(event.message || "Investigation failed");
      if (event.stage === "complete") return {...event.result, events};
      if (!["generating","proposals","reviews"].includes(event.stage)) events.push(event);
      addStep(event);
    }
  }
}

function showResult(html, ai = null) {
  resetWorkspace();
  byId("workspace").hidden = false;
  showingAI = Boolean(ai);
  run.textContent = picker.value === "live" ? "Prepare approval" : "Run";
  result.innerHTML = html;
  byId("mode").textContent = picker.value === "live" ? "Live monitor" : ai ? "Complete · Ollama · " + ai.model : "Complete";
  byId("waiting").hidden = true;
  view("result");
  if (!byId("package")) {
    byId("views").hidden = true;
    return;
  }
  report = JSON.parse(byId("package").content.textContent);
  if (report.status === "timeout" || report.partial) {
    byId("mode").textContent = "Partial investigation · " + (ai?.model || "Review required");
    notice.textContent = "Investigation stopped at its time budget. Available evidence was retained and further investigation is required.";
  }
  const facts = JSON.parse(byId("facts").content.textContent);
  display = JSON.parse(byId("display").content.textContent);
  byId("review-recommendation")?.addEventListener("click", () => view("remediation"));
  byId("elapsed").textContent = (report.usage.wall_seconds ?? "—") + " s";
  evidenceList(facts);
  const extra = result.querySelector(".panels");
  extra.hidden = false;
  byId("extra").append(extra);
  if (ai?.events.length) {
    ai.events.forEach(addStep);
  } else {
    standardCauses();
    showRecordedSteps(report.trace);
  }
  if (ai) {
    const classification = {real_incident:"Problem detected", technical_false_alarm:"False alarm",insufficient_evidence:"Not enough evidence"};
    if (report.model_classification && report.model_classification !== report.decision) {
      const finding = el("div","assessment");
      finding.append(el("b","","AI assessment"), el("span","",classification[report.model_classification] || "No conclusion"));
      finding.append(el("p","","The AI and the record checks disagree. A person should review this case."));
      byId("extra").prepend(finding);
    }
  }
}

async function loadMonitor() {
  request?.abort();
  const current = request = new AbortController();
  try {
    const response = await fetch("/case/live", {signal:current.signal});
    if (!response.ok) throw Error();
    const html = await response.text();
    if (request !== current || html === lastLive) return;
    lastLive = html;
    showResult(html);
  } catch {
    if (current !== request) return;
    notice.textContent = "This result is unavailable. Please try again.";
    lastLive = null;
    byId("workspace").hidden = true;
  }
}

async function investigate(revisionId = null, supplied = null) {
  if (busy) return;
  request?.abort();
  const current = request = new AbortController();
  const previous = revisionId ? approvalPackage : null;
  const previousHtml = previous ? result.innerHTML + byId("extra").querySelector(".panels").outerHTML : null;
  busy = true;
  resetWorkspace();
  run.textContent = "Stop";
  byId("waiting").textContent = "Gathering records…";
  byId("workspace").hidden = byId("progress").hidden = byId("waiting").hidden = false;
  byId("mode").textContent = "Local AI · Ollama";
  for (const button of views) button.disabled = ["result","evidence"].includes(button.dataset.view);
  view("causes");
  byId("stage").textContent = "Starting investigation";
  [...byId("phases").children].forEach((e,i) => e.className = i ? "" : "current");
  const start = Date.now();
  const tick = () => {
    if (current === request) byId("elapsed").textContent = ((Date.now()-start)/1000).toFixed(1)+" s";
  };
  tick();
  const timer = setInterval(tick, 100);
  try {
    const options = {method:"POST",signal:current.signal,headers:{"X-Demo-Run":"ollama","Accept":"application/x-ndjson"}};
    if (supplied) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(supplied);
    }
    const response = await fetch(revisionId ? "/approval/"+revisionId : "/level2/"+picker.value, options);
    if (!response.ok) throw Error(String(response.status));
    const ai = await readRun(response, current);
    if (current !== request) return;
    showResult(ai.html, ai.calls ? ai : null);
    showApproval(ai.package);
    if (revisionId) view("remediation");
  } catch (error) {
    if (current !== request) return;
    if (previous) {
      showResult(previousHtml);
      showApproval(previous);
      view("approval");
      byId("review-error").textContent = error.message === "400" ? "Check the additional evidence and try again." :
        error.message === "409" ? "Review unavailable. Open the latest review and try again." : error.message;
      return;
    }
    resetWorkspace();
    byId("workspace").hidden = true;
    byId("ready").hidden = false;
    run.textContent = picker.value === "live" ? "Prepare approval" : "Run";
    notice.textContent = error.message === "409" ? "Another investigation is running. Please wait." :
      "Investigation interrupted. Check that Ollama is running with qwen2.5:7b and try again.";
  } finally {
    clearInterval(timer);
    if (current === request) busy = false;
  }
}

picker.onchange = selectCase;
run.onclick = () => busy ? selectCase() : investigate();
lastReview.onclick = openLastReview;
const richOption = el("option", "", "Case 15 · Config patch");
richOption.value = "15";
const group = picker.querySelector("optgroup");
group.label = "16 demo cases";
group.append(richOption);
const validationOption = el("option", "", "Case 16 · SQL repair");
validationOption.value = "16";
group.append(validationOption);
const initialParams = new URLSearchParams(location.search);
const initial = initialParams.get("case");
picker.value = [...picker.options].find(o => o.value === initial || o.dataset.legacy === initial)?.value || "01";
selectCase();
if(initialParams.get("review") === "latest") openLastReview();
setInterval(() => {
  if (picker.value === "live" && !busy && !approvalPackage && !document.hidden && !document.querySelector("details[open]")) loadMonitor();
},10000);

document.querySelector("main").addEventListener("click", event => {
  const citation = event.target.closest('a[href^="#"]');
  if (citation) {
    event.preventDefault();
    const record = document.getElementById(citation.hash.slice(1));
    if (!record) return;
    view("evidence");
    for (const other of byId("evidence").querySelectorAll("details")) {
      other.open = other === record;
      other.classList.toggle("highlight",other === record);
    }
    record.firstChild.focus({preventScroll:true});
    record.scrollIntoView({block:"center"});
    return;
  }
  const file = event.target.dataset.file;
  if (!file || !report) return;
  const data = file === "approval" ? approvalPackage : file === "diagnosis" ? report : report[file];
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)], {type:"application/json"}));
  link.download = picker.value + (showingAI ? "-ollama-" : "-") + file + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href),10000);
});

function sectionList(parent, title, items) {
  if (!items?.length) return;
  parent.append(el("h3", "", title));
  const list = el("ul", "review-list");
  for (const item of items) list.append(el("li", "", item));
  parent.append(list);
}

function followupCard(followup) {
  const card = el("section","review-card");
  card.append(el("h2","","Follow-up to revision "+followup.previous_revision),
              el("p","",followup.comment),el("strong","",followup.summary),
              el("p","",followup.sources));
  if (!followup.same_action) card.append(el("p","muted","Previous action · "+followup.previous_action));
  if (!followup.same_cause && followup.previous_cause) card.append(el("p","muted","Previous cause · "+followup.previous_cause));
  for (const check of followup.checks) {
    const line = el("p","",check.text+" ");
    for (const id of check.evidence_ids) line.append(evidenceLink(id),document.createTextNode(" "));
    card.append(line);
  }
  return card;
}

function showApproval(pkg) {
  if (!pkg) return;
  approvalPackage = pkg;
  const total=(pkg.investigation.usage.wall_seconds||0)+(pkg.usage.remediation.wall_seconds||0);
  byId("elapsed").textContent=total.toFixed(2)+" s";
  for (const button of views.slice(4)) button.hidden = false;
  const panel = byId("remediation"), approval = byId("approval");
  panel.replaceChildren(); approval.replaceChildren();
  const {recommendation:r, verification:v, risk, approval:a} = pkg;
  for (const item of pkg.evidence) {
    if(byId(item.id)) continue;
    const detail = disclosure(display.tags[item.id]+" · "+(item.data.path||item.data.target_id||item.record));
    detail.id=item.id;
    detail.append(el("pre","",JSON.stringify(item.data,null,2)));
    byId("evidence").append(detail);
  }
  let activity = byId("recommendation-activity");
  if (!activity) {
    activity = disclosure("Recommendation and review details");
    activity.id = "recommendation-activity";
    const technical = disclosure("Full package JSON");
    technical.append(el("pre"));
    activity.append(el("p","",display.method),technical);
    byId("extra").append(activity);
  }
  activity.querySelector("pre").textContent = JSON.stringify(pkg,null,2);
  if (pkg.followup) panel.append(followupCard(pkg.followup));
  const banner = el("div", "remediation-banner");
  banner.append(el("span", "badge pending", "PROPOSED · NOT APPLIED"),
                el("h2", "", result.querySelector(".next p").textContent), el("p", "", pkg.selection_reason));
  panel.append(banner);
  const stats = el("dl");
  for (const [label, value] of [["Action",plain(r.action_type)],["Verification",display.verification],["Risk",plain(risk.level)]]) {
    const group = el("div"); group.append(el("dt","",label),el("dd","",value)); stats.append(group);
  }
  panel.append(stats);
  const target = [r.target.component,r.target.repository,r.target.path,r.target.revision].filter(Boolean);
  if (target.length) panel.append(el("h3","","Target"), el("p","",target.join(" / ")));
  if (r.rationale && r.rationale !== pkg.investigation.diagnosis.primary_root_cause) {
    panel.append(el("h3","","Rationale"),el("p","",r.rationale));
  }
  if (r.proposed_diff) panel.append(el("pre","",r.proposed_diff));
  panel.append(evidenceTags(r.evidence_ids));
  sectionList(panel,"What remains unknown",display.gaps);
  sectionList(panel,"Technical checks",v.checks.map(c => (c.passed ? "Passed — " : "Not passed — ")+c.check+". "+c.detail));
  if (pkg.fixrank) {
    const rank = disclosure("FixRank · candidate ranking");
    rank.append(el("p","",pkg.fixrank.limitation));
    if (pkg.fixrank.rankings.length) {
      const options = [r,...pkg.alternatives];
      const list = el("ul","review-list");
      for (const row of pkg.fixrank.rankings) {
        const option = options.find(c=>c.id===row.candidate_id);
        list.append(el("li","",`${option?.description || plain(row.fix)} — model score ${row.model_score}/100`));
      }
      rank.append(list,evidenceTags(pkg.fixrank.evidence_ids));
    } else rank.append(el("p","muted",pkg.fixrank.reason));
    panel.append(rank);
  }
  if (pkg.crt) {
    const crt = disclosure("CRT · schema repair tests");
    if (pkg.crt.trials?.length) {
      const labels = {keep_original:"Original schema", add_empty_field:"Add an empty field", rename_field:"Rename the declared field"};
      const checks = {schema_matches:"Schema matches",rows_preserved:"Rows preserved",contract_valid:"Field checks passed",total_reconciles:"Source total reconciles"};
      crt.append(el("p","",pkg.crt.limitation));
      for (const trial of pkg.crt.trials) {
        const entry = el("article","validation-test");
        entry.append(el("h3","",labels[trial.fix]),el("span","badge "+(trial.status==="passed"?"supported":"weakened"),plain(trial.status)));
        if (trial.checks) sectionList(entry,"Checks",Object.entries(trial.checks).map(([key,passed])=>checks[key]+": "+(passed?"Pass":"Fail")));
        if (trial.reason) entry.append(el("p","muted",trial.reason));
        crt.append(entry);
      }
      crt.append(evidenceTags(pkg.crt.evidence_ids));
    } else crt.append(el("p","muted",pkg.crt.reason));
    panel.append(crt);
  }
  if (v.counterfactual) {
    const experiment=v.counterfactual;
    const proof=el("section","validation-proof");
    proof.append(el("span","badge "+(experiment.status==="passed"?"supported":"weakened"),experiment.status==="passed"?"MEASURED RECOVERY":"VALIDATION FAILED"),el("h2","","Isolated counterfactual validation"));
    const metrics=el("div","validation-metrics");
    for(const [name,passed] of [["Current behavior",experiment.baseline_passed],["Proposed behavior",experiment.candidate_passed]]){
      const cell=el("div","validation-metric");cell.append(el("span","kicker",name),el("strong","",passed+" / "+experiment.total),el("span","muted","acceptance cases passed"));
      const bar=el("progress");bar.max=experiment.total;bar.value=passed;cell.append(bar);metrics.append(cell);
    }
    proof.append(metrics,el("p","",experiment.limitation));
    const detail=disclosure("Compare test outputs");
    for(let i=0;i<experiment.total;i++){
      const a=experiment.baseline[i],b=experiment.candidate[i];
      const entry=el("article","validation-test");entry.append(el("h3","",`Case ${i+1} — ${b.passed?"passed":"failed"}`),el("pre","",JSON.stringify({expected:b.expected,current:a.actual??a.error,proposed:b.actual??b.error},null,2)));detail.append(entry);
    }
    proof.append(detail);panel.append(proof);
  }
  if(risk.factors){
    const factors=el("p","muted",`${risk.factors.observed_failed_count} failed · ${risk.factors.observed_skipped_count} skipped · ${risk.factors.potential_downstream_count} potentially downstream. Downtime and business cost are ${risk.factors.downtime_estimate===null?"not established":"recorded"}.`);panel.append(factors);
  }
  sectionList(panel,"Risk and impact",risk.risks);
  sectionList(panel,"Recorded affected components",risk.observed_components);
  sectionList(panel,"Potential downstream impact",risk.potential_downstream);
  if(r.preconditions?.length) sectionList(panel,"Preconditions",r.preconditions);
  sectionList(panel,"Validation plan",v.validation_plan.filter(step=>!display.gaps.includes(step)));
  panel.append(el("h3","","Rollback considerations"),el("p","",v.rollback));
  sectionList(panel,"Alternatives",pkg.alternatives.map((c,i) => c.description+" — "+display.alternatives[i]+(c.verification.counterfactual?` (${c.verification.counterfactual.candidate_passed}/${c.verification.counterfactual.total} tests)`:"")));
  approval.append(el("h2","","Engineer approval"),el("p","", "Review the proposed action and its risks. Approval records a decision only; the system makes no changes."));
  const card = el("div","review-card");
  card.append(el("span","badge "+(a.status === "approved" ? "supported" : "pending"),plain(a.status)),
              el("h3","","Package revision "+a.revision));
  const overview=el("div","approval-overview");
  const validationText=v.counterfactual?`${v.counterfactual.candidate_passed}/${v.counterfactual.total} supplied acceptance cases passed in isolation` :
    display.schema_checked ? "CRT schema mapping passed on captured data; pipeline behavior remains untested." : "No measured behavioral validation available";
  for(const [label,value] of [["What broke",pkg.investigation.incident.affected_component||"Unknown"],["Proposed action",result.querySelector(".next p").textContent],["Validation",validationText],["Action risk",plain(risk.level)+" — "+(risk.risks[0]||"Review impact")]]){
    const block=el("div");block.append(el("span","kicker",label),el("p","",value));overview.append(block);
  }
  card.append(overview);
  approval.append(card);
  if (a.status === "pending") {
    const form = el("form","review-form");
    const label = el("label","","Reviewer name"); const reviewer = el("input"); reviewer.required=true; reviewer.maxLength=100; reviewer.placeholder="Engineer name"; label.append(reviewer);
    const commentLabel = el("label","","Review comments"); const comment = el("textarea"); comment.maxLength=1000; comment.placeholder="Reason or evidence needed"; commentLabel.append(comment);
    const buttons=el("div","review-actions");
    for (const [action,label] of [["approve","Approve"],["reject","Reject"],["investigate","Request investigation"]]) {
      const button=el("button",action==="approve"?"primary approve":"",label); button.type="button";
      button.onclick=async()=>{
        if (!reviewer.reportValidity()) return;
        if(action!=="approve" && !comment.value.trim()){comment.required=true;comment.reportValidity();return;}
        for(const child of buttons.children) child.disabled=true;
        try {
          const response=await fetch("/approval/"+a.id+"/decision",{method:"POST",headers:{"X-Demo-Run":"ollama","Content-Type":"application/json"},body:JSON.stringify({revision:a.revision,digest:a.digest,action,reviewer:reviewer.value,comment:comment.value})});
          if(!response.ok) throw Error(response.status);
          const revised=await response.json(); if(approvalPackage?.approval.id !== a.id) return;
          showApproval(revised); view("approval");
        } catch { notice.textContent="Could not record the decision. Open the latest review and try again."; for(const child of buttons.children) child.disabled=false; }
      };
      buttons.append(button);
    }
    form.append(label,commentLabel,buttons); approval.append(form);
  } else if(a.status === "investigation_requested") {
    approval.append(el("p","","Review request · "+a.history.at(-1).comment));
    const message = el("p","muted");
    message.id = "review-error";
    message.setAttribute("role","alert");
    const button=el("button","primary","Run further investigation");
    const input=el("input");
    if (picker.value !== "live") {
      const extra = disclosure("Add evidence for this practice case");
      const label = el("label","","Additional JSON records");
      input.type="file"; input.accept=".json,application/json";
      label.append(input);
      const batch = pkg.investigation.evidence.find(r=>r.source==="run.json")?.data.batch_id;
      extra.append(el("p","","Include logs or observations for batch "+batch+" using the fields shown in Evidence. "+
        (picker.value==="16" ? "You can also add cases with input and expected rows. Three extra tests run automatically." : "")+
        " Use sanitized data only, up to 16 KB."),label);
      const sample = pkg.investigation.evidence.find(r=>r.source==="observations.json" || r.source==="logs.jsonl");
      const contract = pkg.evidence.find(r=>r.source==="remediation_validation.json");
      if (sample || contract) {
        const example = contract ? {cases: [contract.data.cases[0]]} :
          {[sample.source.split(".")[0]]: [sample.data]};
        const format = disclosure("Example format from this case");
        format.append(el("p","muted","Use a new record or test input. Duplicate entries are rejected."),
                      el("pre","",JSON.stringify(example,null,2)));
        extra.append(format);
      }
      approval.append(extra);
    } else {
      approval.append(el("p","muted","The agent will check the current records for this incident."));
    }
    button.onclick=async()=>{
      const file = input.files?.[0];
      let supplied = null;
      if (file) {
        if (file.size>16384) {message.textContent="Use a file up to 16 KB."; return;}
        try { supplied=JSON.parse(await file.text()); }
        catch { message.textContent="Choose a valid JSON file."; return; }
        if (!supplied || typeof supplied!=="object" || Array.isArray(supplied)) {
          message.textContent="Use a JSON object with logs, observations or cases."; return;
        }
      }
      if (approvalPackage?.approval.id===a.id) investigate(a.id,supplied);
    };
    approval.append(message,button);
  }
  sectionList(approval,"Approval history",a.history.map(e=>`Revision ${e.revision} — ${plain(e.action)} by ${e.reviewer} — ${e.comment || "No comment"}`));
  const download=el("button","","Download approval JSON");download.dataset.file="approval";
  const human=el("a","","Open printable review");human.href="/approval/"+a.id+"/review";human.target="_blank";human.rel="noopener";
  const links=el("nav","review-actions");links.append(download,human);approval.append(links);

}

async function openLastReview() {
  if(busy || picker.value === "live") return;
  const selected = picker.value;
  try {
    const response=await fetch("/level2/latest/"+selected);
    if(!response.ok) throw Error();
    const data=await response.json();
    if(picker.value!==selected || busy) return;
    if(!data){notice.textContent="No saved approval package for this case. Click Run to create one.";return;}
    showResult(data.html,data.calls?data:null);showApproval(data.package);
  } catch { notice.textContent="Saved approval package unavailable."; }
}
