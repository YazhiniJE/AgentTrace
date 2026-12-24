"use strict";

const byId = id => document.getElementById(id);
const picker = byId("case");
const run = byId("run");
const result = byId("result");
const notice = byId("notice");
const views = [...byId("views").querySelectorAll("button")];
const causes = byId("causes");
const steps = byId("steps");
let request, report, selectedView, lastLive, busy = false, showingAI = false;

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
  for (const id of ["result", "causes", "evidence", "steps", "extra"]) byId(id).replaceChildren();
  report = null;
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
  byId("controls").hidden = live;
  byId("ready").hidden = live;
  run.textContent = "Run";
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
    verified:event.retry ? "More evidence needed. Checking again." : "Evidence review complete"
  };
  if (event.hypotheses) drawCauses(event);
  if (!labels[stage]) return;
  if (stage !== "tool" && stage !== "blocked") {
    byId("stage").textContent = labels[stage] + (round > 1 ? " · Round " + round : "");
    const current = ["verifier","verified"].includes(stage) ? 2 : ["diagnostician","candidates"].includes(stage) ? 1 : 0;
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
  run.textContent = "Run";
  result.innerHTML = html;
  byId("mode").textContent = picker.value === "live" ? "Live monitor" : ai ? "Complete · Ollama · " + ai.model : "Complete";
  byId("waiting").hidden = true;
  view("result");
  if (!byId("package")) {
    byId("views").hidden = true;
    return;
  }
  report = JSON.parse(byId("package").content.textContent);
  const facts = JSON.parse(byId("facts").content.textContent);
  byId("elapsed").textContent = (report.usage.wall_seconds ?? "—") + " s";
  evidenceList(facts);
  const extra = result.querySelector("[data-activity]");
  if (extra) byId("extra").append(extra);
  if (ai) {
    ai.events.forEach(addStep);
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

async function investigate() {
  if (busy || picker.value === "live") return;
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
    const response = await fetch("/ollama/"+picker.value,{method:"POST",signal:current.signal,headers:{"X-Demo-Run":"ollama","Accept":"application/x-ndjson"}});
    if (!response.ok) throw Error(String(response.status));
    const ai = await readRun(response, current);
    if (current !== request) return;
    const stay = selectedView;
    if (ai.calls) {
      showResult(ai.html,ai);
      view(stay);
    } else {
      showResult(ai.html);
      notice.textContent = "No alert was found. No AI call was needed.";
    }
  } catch (error) {
    if (current !== request) return;
    resetWorkspace();
    byId("workspace").hidden = true;
    byId("ready").hidden = false;
    run.textContent = "Run";
    notice.textContent = error.message === "409" ? "Another investigation is running. Please wait." :
      "Investigation interrupted. Check that Ollama is running with qwen2.5:7b and try again.";
  } finally {
    clearInterval(timer);
    if (current === request) busy = false;
  }
}

picker.onchange = selectCase;
run.onclick = () => busy ? selectCase() : investigate();
const initial = new URLSearchParams(location.search).get("case");
picker.value = [...picker.options].find(o => o.value === initial || o.dataset.legacy === initial)?.value || "01";
selectCase();
setInterval(() => {
  if (picker.value === "live" && !document.hidden && !document.querySelector("details[open]")) loadMonitor();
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
  const data = file === "diagnosis" ? report : report[file];
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)], {type:"application/json"}));
  link.download = picker.value + (showingAI ? "-ollama-" : "-") + file + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href),10000);
});
