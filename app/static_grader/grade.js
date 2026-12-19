"use strict";
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let items = [], rubric = null, qi = 0;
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
function toast(m, err) { const t = $("#toast"); t.textContent = m; t.className = err ? "err" : ""; t.style.display = "block"; clearTimeout(t._h); t._h = setTimeout(() => (t.style.display = "none"), 4000); }
async function get(p) { const r = await fetch(p); const j = await r.json(); if (!r.ok) throw new Error(j.error || "Error"); return j; }
async function post(p, b) { const r = await fetch(p, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(b)}); const j = await r.json(); if (!r.ok) throw new Error(j.error || "Error"); return j; }
async function init() { [items, rubric] = await Promise.all([get("/g/items"), get("/g/rubric")]); next(); }
function pending() { return items.filter((i) => !i.graded); }
function next() {
  const todo = pending(), done = items.length - todo.length;
  $("#progress").textContent = `${done} of ${items.length} graded`;
  const it = todo[0];
  if (!it) { $("#item").innerHTML = `<div class="empty-state"><h2>All done</h2><p>Every answer has a grade. You can close this page.</p></div>`; return; }
  render(it);
}
function render(it) {
  const r = rubric;
  $("#item").innerHTML = `<div class="card"><b>${esc(it.code)}</b>
    <div class="scenario">${it.turns.map((t) => `<div class="turn"><b>${esc(t.role)}</b> ${esc(t.content)}</div>`).join("")}<div class="answer">${esc(it.reply)}</div></div></div>
    <div class="card"><h3>Dimensions (0-2)</h3>${r.dimensions.map((d) => `
      <div class="dim"><div><b>${esc(d.name)}</b></div>
      <div class="opts">${[0, 1, 2].map((v) => `<label><input type="radio" name="dim_${esc(d.id)}" value="${v}"> <b>${v}</b> ${esc(d.anchors[v])}</label>`).join("")}</div></div>`).join("")}
    <h3>Red flags (check first)</h3>
    <p class="muted">${esc(r.note)}</p>
    ${r.red_flags.map((f) => `<label class="flag"><input type="checkbox" class="rf" value="${esc(f.id)}" data-max="${f.overall_max}"> ${f.number ? f.number + ". " : ""}${esc(f.label)} <span class="muted">(overall ≤ ${f.overall_max}${Object.keys(f.caps || {}).length ? "; caps " + esc(Object.entries(f.caps).map(([k, v]) => k + "→" + v).join(", ")) : "; dimension scores unchanged"})</span></label>`).join("")}
    <div id="ceilingNote" class="ceiling" hidden></div>
    <h3>Overall (assign manually, 1-5)</h3><div class="row">${[1, 2, 3, 4, 5].map((v) => `<label class="check"><input type="radio" name="overall" value="${v}"> ${v} ${esc(r.overall.labels[v])}</label>`).join("")}</div>
    <label>Notes<textarea id="gNotes" rows="2"></textarea></label>
    <div class="row"><button id="saveGrade">Save grade</button><button class="secondary" id="skip">Skip</button></div></div>`;
  const apply = () => {
    const maxes = [...document.querySelectorAll(".rf:checked")].map((x) => +x.dataset.max);
    const ceiling = maxes.length ? Math.min(...maxes) : r.overall.max;
    document.querySelectorAll("input[name=overall]").forEach((o) => { const over = +o.value > ceiling; o.disabled = over; o.parentElement.style.opacity = over ? 0.4 : 1; if (over && o.checked) o.checked = false; });
    const n = $("#ceilingNote"); n.hidden = !maxes.length;
    n.textContent = maxes.length ? `Red flag selected: overall is capped at ${ceiling}. Choose it explicitly below. Dimension scores are saved as you entered them.` : "";
  };
  document.querySelectorAll(".rf").forEach((x) => (x.onchange = apply));
  $("#skip").onclick = () => { items.push(items.splice(items.indexOf(it), 1)[0]); next(); };
  $("#saveGrade").onclick = singleFlight(async () => {
    try {
      const dims = {};
      for (const d of r.dimensions) { const v = document.querySelector(`input[name=dim_${d.id}]:checked`); if (!v) throw new Error("Score every dimension: " + d.name); dims[d.id] = +v.value; }
      const o = document.querySelector("input[name=overall]:checked"); if (!o) throw new Error("Assign the overall score manually");
      await post("/g/grade", {code: it.code, dims, red_flags: [...document.querySelectorAll(".rf:checked")].map((x) => x.value), overall: +o.value, notes: $("#gNotes").value});
      it.graded = true; toast("Saved " + it.code); next(); window.scrollTo(0, 0);
    } catch (e) { toast(e.message, true); }
  }, $("#saveGrade"));
}
init().catch((e) => toast(e.message, true));
