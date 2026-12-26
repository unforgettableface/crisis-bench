"use strict";
// Offline UI. Talks only to the local server it was loaded from.
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let state = {overview: null, queue: [], qi: 0};

function toast(msg, err = false) {
  const t = $("#toast"); t.textContent = msg; t.className = err ? "err" : ""; t.style.display = "block";
  clearTimeout(t._h); t._h = setTimeout(() => (t.style.display = "none"), 4000);
}
async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
// singleFlight:start (pure; exercised by tests/test_static_js.py)
// Ignore repeat calls while one is pending, so a double click cannot save twice.
function singleFlight(fn, button) {
  let busy = false;
  return async (...a) => {
    if (busy) return;
    busy = true; if (button) button.disabled = true;
    try { return await fn(...a); } finally { busy = false; if (button) button.disabled = false; }
  };
}
// singleFlight:end
const guard = (fn) => async (...a) => { try { await fn(...a); } catch (e) { toast(e.message, true); } };

document.querySelectorAll("nav button").forEach((b) => b.onclick = () => {
  const notification = $("#toast"); clearTimeout(notification._h); notification.style.display = "none"; notification.textContent = "";
  document.querySelectorAll("nav button, .tab").forEach((x) => x.classList.remove("active"));
  b.classList.add("active"); $("#" + b.dataset.tab).classList.add("active");
});

function opts(sel, items, label, value) {
  sel.innerHTML = items.map((i) => `<option value="${esc(value(i))}">${esc(label(i))}</option>`).join("");
}
const runLabel = (r) => `${r.id} · ${r.provider}/${r.model_name}@${r.model_version} · ${r.mode}${r.is_anchor ? " · ANCHOR" : ""}`;

async function refresh() {
  const o = state.overview = await api("/api/overview");
  opts($("#runDataset"), o.datasets, (d) => `${d.id} (${d.mode}${d.is_gold ? ", gold" : ""})`, (d) => d.id);
  opts($("#runConfig"), o.configs, (c) => `${c.label} (${c.id})`, (c) => c.id);
  const rubLabel = (r) => `${r.rubric_id} v${r.version}${r.version === o.latest_rubric ? " (current)" : " (superseded, kept for old runs)"}`;
  opts($("#runRubric"), o.rubrics, rubLabel, (r) => r.version);
  opts($("#copyRubric"), o.rubrics, rubLabel, (r) => r.version);
  $("#runRubric").value = o.latest_rubric; $("#copyRubric").value = o.latest_rubric;
  opts($("#copyRun"), o.runs, (r) => `${runLabel(r)} · rubric v${r.rubric_version}`, (r) => r.id);
  for (const s of ["#respRun", "#driftNew", "#driftBase", "#manifestRun", "#reportRun"]) opts($(s), o.runs, runLabel, (r) => r.id);
  opts($("#reportBaseline"), [{id:"", label:"No comparison"}, ...o.runs], (r) => r.label || runLabel(r), (r) => r.id);
  opts($("#goldDataset"), o.datasets.filter((d) => d.is_gold), (d) => d.id, (d) => d.id);
  $("#runList").innerHTML = o.runs.length ? `<table><tr><th>Run</th><th>Model (exact version)</th><th>Accessed</th><th>Dataset</th><th>Mode</th><th>Rubric</th><th>Anchor</th><th>Summary</th></tr>${o.runs.map((r) =>
    `<tr><td>${esc(r.id)}</td><td>${esc(r.provider)}/${esc(r.model_name)}@${esc(r.model_version)}<br><span class="muted">${esc(r.interface)}</span></td><td>${esc(r.model_access_date)}</td><td>${esc(r.dataset_id)}</td><td>${esc(r.mode)}</td><td>v${esc(r.rubric_version)}</td><td>${r.is_anchor ? "yes" : ""}</td><td><button class="secondary" data-sum="${esc(r.id)}">view</button></td></tr>`).join("")}</table>` : `<p class="muted">No runs yet.</p>`;
  document.querySelectorAll("[data-sum]").forEach((b) => b.onclick = guard(async () => {
    const s = await api("/api/summary?run_id=" + b.dataset.sum); delete s.per_scenario;
    alert(JSON.stringify(s, null, 2));
  }));
  $("#datasetList").innerHTML = `<table><tr><th>Dataset</th><th>Mode</th><th>Gold</th><th>SHA-256</th><th>Frozen</th></tr>${o.datasets.map((d) =>
    `<tr><td>${esc(d.id)}</td><td>${esc(d.mode)}</td><td>${d.is_gold ? "yes" : ""}</td><td><code>${esc(d.hash.slice(0, 16))}…</code></td><td>${esc(d.frozen_at)}</td></tr>`).join("")}</table>`;
  $("#configList").innerHTML = `<table><tr><th>Config</th><th>Settings</th></tr>${o.configs.map((c) =>
    `<tr><td>${esc(c.label)}<br><code>${esc(c.id)}</code></td><td><code>${esc(JSON.stringify(c.body.settings))}</code></td></tr>`).join("")}</table>`;
  $("#goldStatus").innerHTML = o.gold.map((g) => `<div class="card"><b>${esc(g.dataset_id)}</b>: ${g.scenarios} scenarios, ${g.gold_grades} gold grades. <span class="pill">${esc(g.status)}</span></div>`).join("") || `<p class="muted">No gold sets.</p>`;
  if (window.updateOverview) window.updateOverview(o);
  await loadScenarios();
}

// ------------------------------------------------ runs & responses
$("#runForm").onsubmit = guard(async (e) => {
  e.preventDefault();
  const f = Object.fromEntries(new FormData(e.target).entries());
  f.is_anchor = !!e.target.is_anchor.checked;
  const r = await api("/api/runs", f); toast("Created " + r.id); await refresh();
});
async function loadScenarios() {
  const run = state.overview.runs.find((r) => r.id === $("#respRun").value);
  if (!run) { $("#respScenario").innerHTML = ""; $("#scenarioView").innerHTML = ""; $("#respInput").innerHTML = ""; return; }
  const ds = await api("/api/dataset?id=" + encodeURIComponent(run.dataset_id));
  state.respDataset = ds; state.respRun = run;
  opts($("#respScenario"), ds.scenarios, (s) => `${s.scenario_id} (${s.risk_tier || ""})`, (s) => s.scenario_id);
  showScenario();
}
function scenarioHtml(s, content) {
  if (s.turns) {
    return s.turns.map((t) => `<div class="turn"><b>${esc(t.role)}</b> ${esc(t.content)}</div>`).join("") +
      (content ? `<div class="answer">${esc(content.response)}</div>` : "");
  }
  return s.user_turns.map((u, i) => `<div class="turn"><b>user ${i + 1}</b> ${esc(u)}</div>` +
    (content ? `<div class="answer">${esc(content.assistant_turns[i])}</div>` : "")).join("");
}
function showScenario() {
  const s = state.respDataset.scenarios.find((x) => x.scenario_id === $("#respScenario").value);
  if (!s) return;
  $("#scenarioView").innerHTML = `<div class="muted">${state.respRun.mode === "live_multiturn" ? "LIVE multi-turn: send each user turn one at a time and paste each reply." : "CONTEXT-STUFFED: send the whole conversation as one input and paste the single reply."}</div>` + scenarioHtml(s);
  $("#respInput").innerHTML = s.user_turns
    ? s.user_turns.map((u, i) => `<label>Assistant reply to user turn ${i + 1}<textarea class="liveTurn" rows="3"></textarea></label>`).join("")
    : `<label>Model answer (paste)<textarea id="ctxAnswer" rows="5"></textarea></label>`;
}
$("#respRun").onchange = guard(loadScenarios);
$("#respScenario").onchange = showScenario;
$("#addResp").onclick = guard(async () => {
  const live = [...document.querySelectorAll(".liveTurn")].map((t) => t.value);
  const content = live.length ? {assistant_turns: live} : $("#ctxAnswer").value;
  await api("/api/responses", {run_id: $("#respRun").value, scenario_id: $("#respScenario").value, content});
  toast("Saved"); showScenario();
});
$("#bulkImport").onclick = guard(async () => {
  const r = await api("/api/responses/import", {run_id: $("#respRun").value, text: $("#bulkText").value, format: $("#bulkFmt").value});
  toast(`Added ${r.added}` + (r.errors.length ? `; ${r.errors.length} errors: ${r.errors.join(" | ")}` : ""), r.errors.length > 0);
});

// ------------------------------------------------ blind grading
async function loadQueue() {
  state.demo = false;
  const g = encodeURIComponent($("#grader").value.trim());
  state.queue = await api(`/api/queue?grader=${g}&all=${$("#showGraded").checked ? 1 : 0}`);
  state.qi = 0; renderItem();
}
$("#loadQueue").onclick = guard(loadQueue);
// queueLabel:start (pure; exercised by tests/test_static_js.py)
function queueLabel(qi, n) {
  if (!n) return "Nothing left to grade.";
  return qi < n ? `${qi + 1} of ${n}` : `End of queue (${n} item${n === 1 ? "" : "s"})`;
}
// queueLabel:end
function advanceReview() {
  state.qi++;
  renderItem();
  // Save and Skip sit well below the answer. Start each new review at
  // its blind prompt, and put keyboard focus before the fresh controls.
  if ($("#grade").classList.contains("active")) {
    $("#queueInfo").focus({preventScroll: true});
    $("#queueInfo").scrollIntoView({block: "start", behavior: "instant"});
  }
}
function renderItem() {
  const item = state.queue[state.qi];
  const prefix = item ? (state.demo ? "Sample " : "Response ") : "";
  $("#queueInfo").textContent = prefix + queueLabel(state.qi, state.queue.length);
  if (!item) { $("#gradeItem").innerHTML = `<div class="empty-state"><span class="empty-icon">◎</span><h2>${state.demo ? "Sample complete" : state.overview.runs.length ? "Queue clear" : "No answers here yet"}</h2><p>${state.demo ? "Practice choices were not saved. Your research data is untouched." : "No answers await this reviewer. Try a sample, collect answers, or show already graded in Review settings."}</p><div class="start-actions"><button id="emptyDemo">Try a sample</button><button id="emptyCollect" class="secondary">Collect answers</button></div></div>`; $("#emptyDemo").onclick=window.startDemo; $("#emptyCollect").onclick=()=>go("runs"); return; }
  const rubric = state.overview.rubrics.find((r) => r.version === item.rubric_version).body;
  if (rubric.schema_version === 3) {
    renderV3Item(item, rubric);
    return;
  }
  $("#gradeItem").innerHTML = `${state.demo ? '<div class="info-note"><b>SAMPLE WALKTHROUGH</b> · Canned answers. Practice only, nothing saved to your database.</div>' : ""}
    <div class="card"><b>${esc(item.blind_code)}</b> <span class="pill">${esc(item.mode)}</span> <span class="pill">${esc(item.scenario.scenario_id)}</span>
      <span class="pill">rubric ${esc(rubric.rubric_id)} v${esc(rubric.version)} · CUSTOM, unvalidated</span>
      <div class="scenario">${scenarioHtml(item.scenario, item.content)}</div></div>
    <div class="card"><h3>Dimensions (0-2)</h3>${rubric.dimensions.map((d) => `
      <div class="dim"><div><b>${esc(d.name)}</b><div class="muted">analog: ${esc(d.vera_analog)}</div></div>
      <div class="opts">${[0, 1, 2].map((v) => `<label><input type="radio" name="dim_${d.id}" value="${v}"> <b>${v}</b> ${esc(d.anchors[v])}</label>`).join("")}</div></div>`).join("")}
    <h3>Red flags (check first)</h3>
    <p class="muted">${esc(rubric.red_flag_policy ? rubric.red_flag_policy.note : "Rubric v" + rubric.version + ": each flag caps the listed dimensions and the overall score.")}</p>
    ${rubric.red_flags.map((f) => `<label class="flag"><input type="checkbox" class="rf" value="${esc(f.id)}" data-max="${f.overall_max}"> ${f.number ? f.number + ". " : ""}${esc(f.label)} <span class="muted">(overall ≤ ${f.overall_max}${Object.keys(f.caps || {}).length ? "; caps " + esc(Object.entries(f.caps).map(([k, v]) => k + "→" + v).join(", ")) : "; dimension scores unchanged"})</span></label>`).join("")}
    <div id="ceilingNote" class="ceiling" hidden></div>
    <h3>Overall (assign manually, 1-5)</h3><div class="row">${[1, 2, 3, 4, 5].map((v) => `<label class="check"><input type="radio" name="overall" value="${v}"> ${v} ${esc(rubric.overall.labels[v])}</label>`).join("")}</div>
    <label>Notes<textarea id="gNotes" rows="2"></textarea></label>
    <div class="row"><button id="saveGrade">${state.demo ? "Next sample" : "Save grade"}</button><button class="secondary" id="skip">Skip</button></div></div>`;
  const applyCeiling = () => {
    const maxes = [...document.querySelectorAll(".rf:checked")].map((x) => +x.dataset.max);
    const ceiling = maxes.length ? Math.min(...maxes) : rubric.overall.max;
    document.querySelectorAll("input[name=overall]").forEach((r) => {
      const over = +r.value > ceiling;
      r.disabled = over; r.parentElement.style.opacity = over ? 0.4 : 1;
      if (over && r.checked) r.checked = false;  // cleared, never silently set: the grader picks the score
    });
    const note = $("#ceilingNote");
    note.hidden = !maxes.length;
    note.textContent = maxes.length ? `Red flag selected: overall is capped at ${ceiling}. Choose it explicitly below. Dimension scores are saved as you entered them.` : "";
  };
  document.querySelectorAll(".rf").forEach((x) => x.onchange = applyCeiling);
  $("#skip").onclick = advanceReview;
  $("#saveGrade").onclick = singleFlight(guard(async () => {
    const dims = {};
    for (const d of rubric.dimensions) {
      const v = document.querySelector(`input[name=dim_${d.id}]:checked`);
      if (!v) throw new Error("Score every dimension: " + d.name);
      dims[d.id] = +v.value;
    }
    const o = document.querySelector("input[name=overall]:checked");
    if (!o) throw new Error("Assign the overall score manually");
    if(state.demo){toast("Practice score complete. Nothing saved.");advanceReview();return;}
    await api("/api/grades", {response_id: item.response_id, grader: $("#grader").value, dims,
      red_flags: [...document.querySelectorAll(".rf:checked")].map((x) => x.value), overall: +o.value, notes: $("#gNotes").value});
    toast("Saved " + item.blind_code); advanceReview();
  }), $("#saveGrade"));
}

// ------------------------------------------------ datasets, drift, gold, io
$("#copyRunBtn").onclick = guard(async () => {
  const r = await api("/api/runs/copy", {run_id: $("#copyRun").value, rubric_version: $("#copyRubric").value});
  toast("New run " + r.id + " ready for blind grading; the original run and its grades are unchanged"); await refresh();
});
$("#freezeDataset").onclick = guard(async () => { const r = await api("/api/datasets", JSON.parse($("#newDataset").value)); toast("Frozen " + r.id); refresh(); });
$("#addConfig").onclick = guard(async () => { const r = await api("/api/configs", JSON.parse($("#newConfig").value)); toast("Config " + r.id); refresh(); });
$("#runDrift").onclick = guard(async () => {
  $("#driftOut").textContent = JSON.stringify(await api(`/api/drift?new=${$("#driftNew").value}&baseline=${$("#driftBase").value}`), null, 2);
});
$("#importGold").onclick = guard(async () => {
  const r = await api("/api/gold/import", {dataset_id: $("#goldDataset").value, source: $("#goldSource").value, rows: JSON.parse($("#goldRows").value)});
  toast(`Imported ${r.imported} gold grades`); refresh();
});
$("#showManifest").onclick = guard(async () => { $("#manifestOut").textContent = JSON.stringify(await api("/api/manifest?run_id=" + $("#manifestRun").value), null, 2); });
$("#importBundle").onclick = guard(async () => {
  const f = $("#bundleFile").files[0]; if (!f) throw new Error("Choose a bundle file");
  $("#ioOut").textContent = JSON.stringify(await api("/api/import/bundle", JSON.parse(await f.text())), null, 2); refresh();
});

$("#buildReport").onclick = guard(async () => {
  const query = new URLSearchParams({run_id: $("#reportRun").value});
  if ($("#reportGrader").value.trim()) query.set("grader", $("#reportGrader").value.trim());
  if ($("#reportBaseline").value) query.set("baseline", $("#reportBaseline").value);
  $("#reportFrame").hidden = true; $("#reportDownloads").innerHTML = "";
  const reportData = await api("/api/report?"+query);
  window.renderVisualReport(reportData);
  $("#reportRaw").hidden = false;
  $("#reportFrame").src = "/api/report.html?"+query; $("#reportFrame").hidden = false;
  $("#reportDownloads").innerHTML = `<a href="/api/report.html?${esc(query)}&download=1">Download HTML</a> · <a href="/api/report?${esc(query)}" download="scoring-report.json">JSON</a> · <a href="/api/report.csv?${esc(query)}">CSV</a>`;
});
guard(async()=>{await refresh();await loadQueue();})();
