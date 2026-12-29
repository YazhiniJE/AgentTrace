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

function evidenceLink(id, text) {
  const link = el("a", "", text);
  link.href = "#" + id;
  return link;
}

function evidenceList(facts) {
  const target = byId("evidence");
  const names = {
    "run.json":"Task history", "logs.jsonl":"Event log", "metrics.json":"Measurements",
    "alerts.json":"Alert", "platform.json":"Service connections", "report.json":"Published report",
    "source.csv":"Original data", "source_manifest.json":"Source totals",
    "observations.json":"Service reading", "changes.json":"Recent change"
  };
  target.append(el("h2", "", "Evidence collected"));
  for (const item of report.evidence) {
    const row = disclosure(facts[item.id] || "View record");
    row.id = item.id;
    row.firstChild.prepend(el("span","kicker",names[item.source] || plain(item.source)));
    row.append(el("p","muted",item.source + " · Record " + item.record),
               el("pre","",JSON.stringify(item.data,null,2)));
    target.append(row);
  }
  if (!report.evidence.length) target.append(el("p","muted","No records were available."));
}

// Prefer specific measurements over generic task status. Keep every citation reachable.
function relatedFacts(item, facts, used) {
  const entries = [];
  const unique = new Set();
  for (const id of item.evidence_ids) {
    const fact = facts[id];
    if (!fact || unique.has(fact)) continue;
    unique.add(fact);
    const weight = /observations|source|manifest/.test(id) ? 0 : /config|metrics/.test(id) ? 1 : 2;
    entries.push({id, fact, rank: weight + (used.has(fact) ? 5 : 0)});
  }
  entries.sort((a,b) => a.rank - b.rank);
  if (entries.length) used.add(entries[0].fact);
  return entries;
}

function causeRow(item, facts, checking, used) {
  const row = el("article", "cause");
  const state = checking ? "pending" : item.status;
  const heading = el("div", "cause-heading");
  heading.append(el("h3", "", plain(item.hypothesis)), el("span", "badge " + state, verdicts[state] || "Uncertain"));
  row.append(heading);
  const reason = plain(item.reason);
  const records = relatedFacts(item, facts, used);
  const explain = !checking && reason && reason !== plain(item.hypothesis);
  if (explain && (state !== "supported" || !records.length)) row.append(el("p","reason",reason));
  if (records.length) {
    const [first, ...others] = records;
    const line = el("div", "fact");
    line.append(el("span", "kicker", "Evidence"));
    const content = el("div");
    const source = r => report ? evidenceLink(r.id, r.fact) : el("span", "", r.fact);
    content.append(source(first));
    const rationale = explain && state === "supported";
    if (others.length || rationale) {
      const more = disclosure(rationale ? "Why it’s supported" : "More evidence (" + others.length + ")");
      if (rationale) more.append(el("p","reason",reason));
      for (const other of others) more.append(source(other));
      content.append(more);
    }
    line.append(content);
    row.append(line);
  } else if (checking) {
    row.append(el("p", "muted", "Waiting for supporting evidence."));
  }
  return row;
}

function drawCauses(event) {
  const checking = ["proposals","candidates"].includes(event.stage);
  const expanded = new Set([...causes.querySelectorAll(".round article details[open]")]
    .map(node => node.closest("article").dataset.id));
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
    const row = causeRow(item, event.facts, checking || item.status === "pending", used);
    row.dataset.id = item.id;
    const details = row.querySelector("details");
    if (details && previous?.dataset.round === String(event.round) && expanded.has(item.id)) details.open = true;
    group.append(row);
  }
  byId("waiting").hidden = true;
  causes.prepend(group);
}

function standardCauses(facts) {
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
    causes.append(causeRow({...h, hypothesis, status}, facts, false, used));
  }
  if (alternatives.length) {
    const more = disclosure("Other checks (" + alternatives.length + ")");
    for (const h of alternatives) more.append(causeRow(h, facts, false, used));
    causes.append(more);
  }
}

function logStep(label, time) {
  if (steps.lastChild?.lastChild.textContent === label) return;
  const row = el("li");
  row.append(el("time","",time),el("span","",label));
  steps.append(row);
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
    const evidence = byId("evidence");
    evidence.replaceChildren(el("h2","","Evidence so far"));
    for (const fact of new Set(Object.values(event.facts))) evidence.append(el("p","fact",fact));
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
      if (event.stage === "failed") throw Error("Investigation failed");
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
  byId("elapsed").textContent = (report.usage.wall_seconds ?? "—") + " s";
  evidenceList(facts);
  const extra = result.querySelector("[data-activity]");
  if (extra) byId("extra").append(extra);
  if (ai) {
    ai.events.forEach(addStep);
    if (!ai.events.length) {
      standardCauses(facts);
      for (const item of report.trace) if(item.event === "tool_call") logStep(plain(item.tool),String(steps.children.length+1));
    }
    const classification = {real_incident:"Problem detected", technical_false_alarm:"False alarm",insufficient_evidence:"Not enough evidence"};
    if (report.model_classification && report.model_classification !== report.decision) {
      const finding = el("div","assessment");
      finding.append(el("b","","AI assessment"), el("span","",classification[report.model_classification] || "No conclusion"));
      finding.append(el("p","","The AI and the record checks disagree. A person should review this case."));
      result.querySelector("dl").after(finding);
    }
  } else {
    standardCauses(facts);
    for (const entry of report.trace) {
      if (entry.event === "tool_call") logStep(plain(entry.tool).replace(/^Read /,"Checked ")+" · "+({ok:"available", missing:"not provided"}[entry.status] || plain(entry.status)),String(steps.children.length+1).padStart(2,"0"));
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

async function investigate(revisionId = null) {
  if (busy) return;
  request?.abort();
  const current = request = new AbortController();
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
    const response = await fetch(revisionId ? "/approval/"+revisionId : "/level2/"+picker.value,{method:"POST",signal:current.signal,headers:{"X-Demo-Run":"ollama","Accept":"application/x-ndjson"}});
    if (!response.ok) throw Error(String(response.status));
    const ai = await readRun(response, current);
    if (current !== request) return;
    showResult(ai.html, ai.calls ? ai : null);
    showApproval(ai.package);
    view("remediation");
  } catch (error) {
    if (current !== request) return;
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
const richOption = el("option", "", "Case 15 · Configuration patch");
richOption.value = "15";
const group = picker.querySelector("optgroup");
group.label = "16 demo cases";
group.append(richOption);
const validationOption = el("option", "", "Case 16 · Validated SQL repair");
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
      other.open = false;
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
  parent.append(el("h3", "", title));
  const list = el("ul", "review-list");
  for (const item of items || []) list.append(el("li", "", item));
  if (!list.children.length) list.append(el("li", "muted", "None recorded"));
  parent.append(list);
}

function showApproval(pkg) {
  if (!pkg) return;
  approvalPackage = pkg;
  const total=(pkg.investigation.usage.wall_seconds||0)+(pkg.usage.remediation.wall_seconds||0);
  byId("elapsed").textContent=total.toFixed(2)+" s · agent stages";
  for (const button of views.slice(4)) button.hidden = false;
  const panel = byId("remediation"), approval = byId("approval");
  panel.replaceChildren(); approval.replaceChildren();
  const {recommendation:r, verification:v, risk, approval:a} = pkg;
  const banner = el("div", "remediation-banner");
  banner.append(el("span", "badge pending", "PROPOSED · NOT APPLIED"), el("h2", "", r.description),
                el("p", "", pkg.selection_reason));
  panel.append(banner);
  const stats = el("dl");
  for (const [label, value] of [["Action",plain(r.action_type)],["Technical status",plain(v.status)],["Risk",plain(risk.level)]]) {
    const group = el("div"); group.append(el("dt","",label),el("dd","",value)); stats.append(group);
  }
  panel.append(stats, el("h3","","Rationale"),el("p","",r.rationale || pkg.investigation.diagnosis.what_went_wrong), el("h3","","Target"), el("p","",[r.target.component,r.target.repository,r.target.path,r.target.revision].filter(Boolean).join(" / ") || "Unconfirmed"));
  if (!r.target.path && ["advisory_recovery","proposed_patch"].includes(r.action_type)) panel.append(el("p","muted","Exact file or setting requires resource-owner confirmation."));
  if (r.proposed_diff) panel.append(el("pre","",r.proposed_diff));
  const records = el("div","review-links");
  for (const id of r.evidence_ids) records.append(evidenceLink(id,id));
  panel.append(records);
  sectionList(panel,"Technical checks",v.checks.map(c => (c.passed ? "Passed — " : "Not passed — ")+c.check+". "+c.detail));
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
  } else panel.append(el("p","muted","Behavioral validation: "+plain(v.behavioral_validation)));
  if(risk.factors){
    const factors=el("p","muted",`${risk.factors.observed_failed_count} failed · ${risk.factors.observed_skipped_count} skipped · ${risk.factors.potential_downstream_count} potentially downstream. Downtime and business cost are ${risk.factors.downtime_estimate===null?"not established":"recorded"}.`);panel.append(factors);
  }
  sectionList(panel,"Risk and impact",risk.risks);
  sectionList(panel,"Recorded affected components",risk.observed_components);
  sectionList(panel,"Potential downstream impact",risk.potential_downstream);
  if(r.preconditions?.length) sectionList(panel,"Preconditions",r.preconditions);
  sectionList(panel,"Validation plan",v.validation_plan);
  panel.append(el("h3","","Rollback considerations"),el("p","",v.rollback));
  sectionList(panel,"Alternatives",pkg.alternatives.map(c => c.description+" — "+plain(c.verification.status)+(c.verification.counterfactual?` (${c.verification.counterfactual.candidate_passed}/${c.verification.counterfactual.total} tests)`:"")));
  for (const item of pkg.evidence.filter(row => ["remediation_targets.json","remediation_validation.json"].includes(row.source))) {
    if(byId(item.id)) continue;
    const detail = disclosure(item.source+" · "+(item.data.path||item.data.target_id)); detail.id=item.id;
    detail.append(el("pre","",JSON.stringify(item.data,null,2))); byId("evidence").append(detail);
  }
  approval.append(el("h2","","Engineer approval"),el("p","", "Review the proposed action and its risks. Approval records a decision only; the system makes no changes."));
  const card = el("div","review-card");
  card.append(el("span","badge "+(a.status === "approved" ? "supported" : "pending"),plain(a.status)),
              el("h3","","Package revision "+a.revision),el("p","",r.description),el("p","muted","Package digest "+a.digest));
  const decision = pkg.investigation.diagnosis;
  const overview=el("div","approval-overview");
  const validationText=v.counterfactual?`${v.counterfactual.candidate_passed}/${v.counterfactual.total} supplied acceptance cases passed in isolation` : "No measured behavioral validation available";
  for(const [label,value] of [["What broke",pkg.investigation.incident.affected_component||"Unknown"],["Why",decision.primary_root_cause||decision.what_went_wrong],["Proposed action",r.description],["Validation",validationText],["Action risk",plain(risk.level)+" — "+(risk.risks[0]||"Review impact")]]){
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
      const button=el("button",action==="approve"?"primary":"",label); button.type="button";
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
    const button=el("button","primary","Run further investigation"); button.onclick=()=>investigate(a.id); approval.append(button);
  }
  sectionList(approval,"Approval history",a.history.map(e=>`Revision ${e.revision} — ${plain(e.action)} by ${e.reviewer} — ${e.comment || "No comment"}`));
  const download=el("button","","Download approval JSON");download.dataset.file="approval";
  const human=el("a","","Open printable review");human.href="/approval/"+a.id+"/review";human.target="_blank";human.rel="noopener";
  const links=el("nav","review-actions");links.append(download,human);approval.append(links);
  const usage=pkg.usage.remediation;
  const summary=el("div","next");summary.append(el("h2","","Level 2 recommendation"),el("p","",r.description),el("p","muted",`${plain(a.status)} · ${plain(risk.level)} risk · ${plain(usage.mode)}`));
  const open=el("button","","Review recommendation");open.onclick=()=>view("remediation");summary.append(open);
  result.querySelector(".level2-summary")?.remove();summary.classList.add("level2-summary");result.querySelector(".card").append(summary);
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
    showResult(data.html,data.calls?data:null);showApproval(data.package);view("remediation");
  } catch { notice.textContent="Saved approval package unavailable."; }
}
