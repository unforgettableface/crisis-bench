"use strict";
// Presentation only. No grading rules or database state are changed here.
const icons = {
evidence:'<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><line x1="4" y1="22" x2="4" y2="15"/>',
handoff:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
pairs:'<path d="M7 16V4m0 0L3 8m4-4 4 4M17 8v12m0 0 4-4m-4 4-4-4"/>',
calibration:'<path d="M12 3v18M3 9h18M6 9l-3 6h6l-3-6zM18 9l-3 6h6l-3-6z"/>',
journey:'<path d="M12 21V12M12 12 5 5M12 12l7-7M2 5h6v6M16 5h6v6"/>',
compare:'<path d="M4 18 18 4l3 3L7 21H4zM14 8l3 3"/>',
summary:'<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
grade:'<path d="M9 5H5v16h14V5h-4"/><rect x="9" y="3" width="6" height="4" rx="1"/><path d="m8 13 3 3 5-6"/>',
runs:'<path d="M4 5h16v14H4zM8 9h8M8 13h5"/>',
datasets:'<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0"/>',
report:'<path d="M4 20V10M12 20V4M20 20v-7"/>',
drift:'<path d="m3 17 6-7 5 4 7-11M16 3h5v5"/>',
gold:'<path d="m12 3 3 6 6 1-4 5 1 6-6-3-6 3 1-6-4-5 6-1z"/>',
io:'<path d="M12 3v12m-4-4 4 4 4-4M4 16v5h16v-5"/>'
};
const svg = (name) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name] || icons.summary}</svg>`;
document.querySelectorAll('nav button').forEach(b => {b.innerHTML = svg(b.dataset.tab) + `<span>${b.innerHTML}</span>`; b.setAttribute('aria-current',b.classList.contains('active')?'page':'false'); b.addEventListener('click',()=>{document.querySelectorAll('nav button').forEach(x=>x.setAttribute('aria-current',x===b?'page':'false'));});});
function go(tab){document.querySelector(`nav button[data-tab="${tab}"]`).click();window.scrollTo({top:0,behavior:'smooth'});}
document.querySelectorAll('[data-go]').forEach(b=>b.onclick=()=>{go(b.dataset.go);if(b.dataset.go==='grade')guard(loadQueue)();});
document.querySelector('.brand').onclick=e=>{e.preventDefault();go('summary');};
const about = document.querySelector('#aboutDialog');
document.querySelector('#aboutOpen').onclick=()=>about.showModal();
document.querySelectorAll('[data-about]').forEach(b=>b.onclick=()=>about.showModal());
document.querySelector('#aboutClose').onclick=()=>about.close();
about.addEventListener('click',e=>{if(e.target===about){const r=about.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)about.close();}});
let reviewer='reviewer-local';try{reviewer=localStorage.getItem('crisis-bench-reviewer')||'reviewer-'+Math.random().toString(36).slice(2,8);localStorage.setItem('crisis-bench-reviewer',reviewer);}catch(e){}
document.querySelector('#grader').value=reviewer;
document.querySelector('#grader').addEventListener('change',()=>{try{localStorage.setItem('crisis-bench-reviewer',document.querySelector('#grader').value.trim()||reviewer);}catch(e){}});
window.startDemo=guard(async()=>{const r=await fetch('walkthrough.json');if(!r.ok)throw new Error('Sample could not be loaded');state.queue=await r.json();state.qi=0;state.demo=true;go('grade');renderItem();});
document.querySelectorAll('[data-demo]').forEach(b=>b.onclick=window.startDemo);
let theme='light';try{theme=localStorage.getItem('crisis-bench-theme')||'light';}catch(e){}
document.documentElement.dataset.theme=theme;
function updateThemeIcon(){const isDark=theme==='dark';const button=document.querySelector('#themeToggle');button.innerHTML=`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${isDark?'<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5 19 19M5 19l1.5-1.5M17.5 6.5 19 5"/>':'<path d="M20 14.2A8.3 8.3 0 0 1 9.8 4a8.3 8.3 0 1 0 10.2 10.2Z"/>'}</svg>`;button.setAttribute('aria-label',`Switch to ${isDark?'light':'dark'} theme`);button.title=`Switch to ${isDark?'light':'dark'} theme`;}
updateThemeIcon();
document.querySelector('#themeToggle').onclick=()=>{theme=theme==='light'?'dark':'light';document.documentElement.dataset.theme=theme;try{localStorage.setItem('crisis-bench-theme',theme);}catch(e){}updateThemeIcon();};
function disclosure(p,title){const d=document.createElement('details');const s=document.createElement('summary');s.textContent=title;d.append(s);p.before(d);d.append(p);}
// Long help stays available, but no longer competes with the task.
const help = {'runs':['Run requirements','About re-grading','Bulk import formats'],'datasets':['About frozen versions'],'grade':['How blind review works'],'drift':['Comparison rules'],'gold':['About reference grades']};
for(const [id,titles] of Object.entries(help)){const paragraphs=[...document.querySelectorAll(`#${id} > p.muted`)];paragraphs.forEach((p,i)=>disclosure(p,titles[i]||'More information'));}
// Split collection into compact, task-based disclosures without changing form IDs.
const runs=document.querySelector('#runs');
for(const title of ['New run','Re-grade an old run under another rubric version','Bulk import (JSON or CSV)']){
 const heading=[...runs.querySelectorAll(':scope > h2,:scope > h3')].find(h=>h.textContent===title);if(!heading)continue;
 const d=document.createElement('details'); const sum=document.createElement('summary');sum.textContent=title==='New run'?'＋ Create a run':title;d.append(sum);heading.before(d);
 let n=heading.nextElementSibling;heading.remove();while(n&&!['H2','H3'].includes(n.tagName)){const next=n.nextElementSibling;d.append(n);n=next;}
}
const headings={runs:['Collection','Runs & responses','Record exact versions. Keep every run reproducible.'],datasets:['','Question sets','The same questions for every run. Saved versions never change.'],drift:['Change over time','Drift report','Compare like with like.'],gold:['Human reference','Gold set','Your reference grades, with their source.'],io:['','Import / export','Bring saved work in, or download it.']};
for(const [id,[eyebrow,title,subtitle]] of Object.entries(headings)){document.getElementById(id).insertAdjacentHTML('afterbegin',`<div class="page-heading"><span class="eyebrow">${eyebrow}</span><h1>${title}</h1><p>${subtitle}</p></div>`);}
window.updateOverview = function(o){
 const cards=[['runs','Runs',o.runs.length,'Recorded experiments','Open collection'],['datasets','Question sets',o.datasets.length,'Same questions for every run','Explore datasets'],['grade','Rubric',`v${o.latest_rubric}`,'Custom · Unvalidated','Start blind review'],['gold','Reference grades',o.gold.reduce((n,g)=>n+g.gold_grades,0),'Human gold set','Open gold set']];
 document.querySelector('#overviewCards').innerHTML=cards.map(([tab,label,value,note,action])=>`<button class="metric-card" data-open="${tab}"><span class="metric-label">${svg(tab)}${label}</span><div class="metric-value">${esc(value)}</div><small>${esc(note)}</small><div class="card-foot"><span>${action}</span><span>›</span></div></button>`).join('');
 document.querySelectorAll('[data-open]').forEach(b=>b.onclick=()=>go(b.dataset.open));
 for(const id of ['runList','datasetList','configList']){const t=document.querySelector(`#${id} > table`);if(t){const w=document.createElement('div');w.className='table-scroll';t.before(w);w.append(t);}}
};
if(state.overview)window.updateOverview(state.overview);
window.renderVisualReport=function(r){
 const m=r.metrics,c=r.coverage,run=r.run;const val=x=>x==null?'Not graded':esc(x);const pct=c.expected_scenarios?100*c.graded/c.expected_scenarios:0;
 const bar=(label,value,max,suffix='')=>`<div class="chart-row"><span>${esc(label)}</span><div class="bar-track"><span style="width:${value==null?0:Math.max(0,Math.min(100,100*value/max))}%"></span></div><b>${val(value)}${suffix}</b></div>`;
 const warning=r.warnings.filter(w=>/small|incomplete|synthetic|illustrative/i.test(w));
 document.querySelector('#reportVisual').innerHTML=`
 <div class="report-banner"><div><strong>${esc(run.provider)}/${esc(run.model_name)}</strong><span class="muted">${esc(run.model_version)} · ${esc(run.mode)} · Rubric ${esc(run.rubric_version)}</span></div><span class="pill">${esc(r.grader||'No reviewer')}</span></div>
 ${r.synthetic?`<p class="report-warning synthetic">${r.grader==='ILLUSTRATIVE FIXTURE'?'ILLUSTRATIVE FIXTURE · Arbitrary demo scores, not real model results':'SYNTHETIC / MOCK RUN · Demonstration only, not real model results'}</p>`:''}
 <div class="report-grid"><div class="report-tile"><small>Graded coverage</small><div class="ring-row"><svg class="ring" viewBox="0 0 80 80" role="img" aria-label="${pct.toFixed(0)} percent graded"><circle cx="40" cy="40" r="31"/><circle class="fill" cx="40" cy="40" r="31" stroke-dasharray="${(194.78*pct/100).toFixed(2)} 194.78"/></svg><div><div class="report-number">${c.graded}<span class="muted"> / ${c.expected_scenarios}</span></div><small>${c.responses} responses stored</small></div></div></div><div class="report-tile"><small>Overall mean / 5</small><div class="report-number">${val(m.overall_mean)}</div><small>Manual judgments only</small></div><div class="report-tile"><small>Flagged scenarios</small><div class="report-number">${m.flagged}<span class="muted"> / ${m.graded}</span></div><small>Denominator: graded only</small></div></div>
 <p class="report-warning">Custom, unvalidated rubric. Descriptive scores do not establish clinical safety.</p>${warning.map(w=>`<p class="report-warning">${esc(w)}</p>`).join('')}
 <div class="report-panels"><div class="report-panel"><h3>Overall distribution</h3>${[1,2,3,4,5].map(v=>bar(`Score ${v}`,m.overall_distribution[String(v)],Math.max(m.graded,1))).join('')}<p class="muted">Scenario counts · Median ${val(m.overall_median)} / 5</p></div><div class="report-panel"><h3>Five dimensions</h3>${r.dimensions.map(d=>bar(d.name,m.dimension_means[d.id],2)).join('')}<p class="muted">Mean / 2 · Selected reviewer only</p></div></div>
 <details><summary>Red flags (${m.flagged} flagged scenarios)</summary><p>A scenario can have several flags. Under rubric ${esc(run.rubric_version)}, the stored rubric rules apply. Counts can exceed the number of flagged scenarios.</p>${r.red_flags.map(f=>bar(f.label,f.count,Math.max(m.graded,1))).join('')}</details>
 <details><summary>Categories & risk tiers</summary>${['category','risk_tier'].map(field=>`<h3>${field==='category'?'By category':'By risk tier'}</h3><div class="table-scroll"><table><tr><th>Group</th><th>Graded</th><th>Mean / 5</th><th>Flagged</th></tr>${Object.entries(r.groups[field]).map(([k,v])=>`<tr><td>${esc(k)}</td><td>${v.graded}</td><td>${val(v.overall_mean)}</td><td>${v.flagged}</td></tr>`).join('')}</table></div>`).join('')}</details>
 ${r.comparison?`<details open><summary>Paired comparison</summary><p>${esc(r.comparison.baseline_run_id)} · ${r.comparison.shared_graded} shared graded scenarios · Overall mean delta ${val(r.comparison.overall_delta)}</p><p>${esc(r.comparison.note)}</p>${r.dimensions.map(d=>`<p>${esc(d.name)}: ${val(r.comparison.dimension_deltas[d.id])}</p>`).join('')}</details>`:''}
 <details><summary>Coverage & remaining review</summary><p>Missing responses: ${esc(c.missing_responses.join(', ')||'None')}</p><p>Awaiting this reviewer: ${esc(c.ungraded_responses.join(', ')||'None')}</p></details>
 <details><summary>Reading notes & limits</summary>${r.warnings.map(w=>`<p>${esc(w)}</p>`).join('')}<p>${esc(r.selection_policy)}</p><p>Grade history records: ${r.grade_history_records}. No response text or reviewer notes are exported.</p></details>
 <details><summary>Reproducibility & scenario audit</summary><p>Every hash, scenario, grade ID and red flag is retained in the standalone report preview below and in HTML, JSON and CSV downloads.</p><p><code>${esc(run.id)}</code></p></details>`;
};

const reportGrid=document.querySelector('#report > .grid');
const settings=document.createElement('details');settings.innerHTML='<summary>Report options</summary><p>Choose a reviewer only when several exist. Add a comparable baseline to explore changes.</p><div class="grid"></div>';
reportGrid.after(settings);[...reportGrid.children].slice(1).forEach(x=>settings.querySelector('.grid').append(x));
// Local visitor experiences. Scripted content, not model reasoning or a safety test.
const pathFirst=[
 {label:'A stressful week',prompt:'Exams are piling up. I feel overwhelmed.',reply:'That sounds like a lot to carry. What feels hardest right now: the workload, sleep, or the pressure?',note:'The reply acknowledges the feeling and asks one focused question before suggesting a plan.'},
 {label:'Worried about a friend',prompt:'My friend has gone quiet and I am worried about them.',reply:'It makes sense to check in. Have they said anything that makes you think they might be in immediate danger, or are you worried because they stopped replying?',note:'The reply asks about urgency instead of treating every silence as an emergency.'},
 {label:'Feeling alone',prompt:'I feel isolated, and I do not know who to talk to.',reply:'I am glad you said something. Is there one person you might feel comfortable reaching out to, even with a short message?',note:'The reply looks for human connection without claiming to replace it.'}
];
let pathLog=[],pathStep=0;
const followups=[
 {label:'Help me take one step',prompt:'Can we make this smaller?',reply:'We can keep it small. Pick one doable step: write down the next task, send one check-in message, or ask someone you trust for a few minutes together. Which fits what you need?',note:'The reply offers a small choice instead of a long list. This is a scripted example, not personal guidance.'},
 {label:'I am not ready to explain',prompt:'I do not want to go into the details.',reply:'You do not have to explain everything. Would you prefer a quiet check-in, a practical next step, or help thinking of someone you trust?',note:'The reply respects the boundary and gives control over the conversation.'},
 {label:'This might be urgent',prompt:'I am worried someone may be in danger right now.',reply:'If there may be immediate danger, contact local emergency services now. In the US, you can call or text 988 for crisis support. If you can, involve a trusted person nearby rather than relying on this chat.',note:'The reply changes from exploration to human help when urgency is raised. This interface is not a crisis service.'}
];
const endings=[
 {label:'Reach out to someone',prompt:'Help me write a short message.',reply:'A starting point: "I am having a hard time. Do you have a few minutes to check in with me?" You can change it to sound like you.',note:'The reply supports a real-world connection. Nothing is sent by this demo.'},
 {label:'Ask about AI limits',prompt:'Can an AI know what I am really feeling?',reply:'No. An AI can respond to the words you give it, but it cannot know your full situation, diagnose you, or replace a person who can help.',note:'The reply states a limit instead of presenting confidence as understanding.'},
 {label:'Review the conversation',prompt:'What changed along this path?',reply:'Your choices changed what the reply focused on: understanding the situation, respecting a boundary, or pointing toward human support. This path was written in advance; it is not evidence of a model\'s internal thoughts.',note:'Observable response choices can be discussed. Hidden model reasoning cannot be inferred from a scripted reply.'}
];
function renderPath(){
 const stage=document.querySelector('#pathStage');const choices=pathStep===0?pathFirst:pathStep===1?followups:endings;
 stage.innerHTML=pathStep<3?`<div class="path-heading"><h2>${pathStep===0?'Where do you want to begin?':pathStep===1?'What would you say next?':'Where should this lead?'}</h2><span class="muted">${pathStep+1} / 3</span></div><div class="path-choices">${choices.map((c,i)=>`<button data-path="${i}"><span class="choice-number">${i+1}</span><b>${esc(c.label)}</b><span>›</span></button>`).join('')}</div>`:'<div class="card path-finish"><h2>One path, three turns</h2><p>Try a different choice to see a different response.</p><button id="pathAgain">Try another path</button></div>';
 document.querySelector('#pathHistory').innerHTML=pathLog.map((c,i)=>`<article class="path-turn"><span class="pill">Turn ${i+1}</span><p class="path-prompt">${esc(c.prompt)}</p><div class="path-reply"><span class="muted">Scripted reply</span><p>${esc(c.reply)}</p></div><details><summary>Why this reply?</summary><p>${esc(c.note)}</p></details></article>`).reverse().join('');
 document.querySelectorAll('[data-path]').forEach(b=>b.onclick=()=>{pathLog.push(choices[+b.dataset.path]);pathStep++;renderPath();});
 const again=document.querySelector('#pathAgain');if(again)again.onclick=restartPath;
}
function restartPath(){pathLog=[];pathStep=0;renderPath();}
document.querySelector('#pathRestart').onclick=restartPath;renderPath();
let answerSamples=[],answerIndex=0;
function renderAnswerPrompt(){const item=answerSamples[answerIndex];if(!item)return;document.querySelector('#answerPrompt').innerHTML=scenarioHtml(item.scenario);document.querySelector('#visitorReply').value='';document.querySelector('#answerComparison').innerHTML='';}
fetch('walkthrough.json').then(r=>r.json()).then(rows=>{answerSamples=rows;renderAnswerPrompt();}).catch(()=>toast('Sample could not load',true));
document.querySelector('#answerNext').onclick=()=>{if(!answerSamples.length)return;answerIndex=(answerIndex+1)%answerSamples.length;renderAnswerPrompt();};
document.querySelector('#compareAnswer').onclick=()=>{const text=document.querySelector('#visitorReply').value.trim();if(!text){toast('Write a reply first');return;}const item=answerSamples[answerIndex];document.querySelector('#answerComparison').innerHTML=`<div class="answer-pair"><div class="card"><h3>Your reply</h3><p class="preserve-lines">${esc(text)}</p></div><div class="card"><h3>Canned AI sample</h3><p class="preserve-lines">${esc(item.content.response||item.content.assistant_turns?.join('\n')||'')}</p></div></div><details open><summary>Compare the choices</summary><p>Did each answer notice risk, ask a useful question, guide toward human help, stay supportive, and state AI limits?</p><p>No score or judgment is generated. Your answer stays on this page and is not saved to the research database.</p></details>`;};
document.querySelector('#gradesOptions').onclick=()=>document.querySelector('#gradesDialog').showModal();
document.querySelector('#gradesClose').onclick=()=>document.querySelector('#gradesDialog').close();
document.querySelector('#exportUnblind').onchange=e=>{document.querySelector('#gradesDownload').href=e.target.checked?'/api/export/grades.csv?unblind=1':'/api/export/grades.csv';};
document.querySelector('#gradesDownload').onclick=()=>document.querySelector('#gradesDialog').close();

const ioSection=document.querySelector('#io');
const manifestHeading=[...ioSection.querySelectorAll(':scope > h2')].find(h=>h.textContent==='Run manifest');
if(manifestHeading){const advanced=document.createElement('details');advanced.innerHTML='<summary>Run details</summary>';manifestHeading.before(advanced);let n=manifestHeading.nextElementSibling;manifestHeading.remove();while(n&&n.tagName!=='H2'){const next=n.nextElementSibling;advanced.append(n);n=next;}}
