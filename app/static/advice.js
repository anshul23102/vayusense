/* Advice for one person's situation. The server's rules decide it (POST /api/advice); this draws
   the choices and the answer. Nothing chosen or typed here is stored. */
(function(){
'use strict';
const PICK={who:[],doing:'walk',day:'now',other:null};
const LIMIT=45000;      // the server gives up on the AI after 20 seconds, so this is a lost connection
let turn=0,options=null,drawn=false;
let typedFor=null;      // the city whose typed request is being read or whose answer is on screen
let reading=false,putOff=false;   // a typed request is under way; general advice is still owed after it
let general=false;                // general advice was asked for and has not arrived
const el=id=>document.getElementById(id);
const safe=t=>String(t).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const source=s=>{
  const name=safe(s.title)+(s.page?`, page ${s.page}`:'');
  return /^https:/.test(s.url||'')?`<a href="${safe(s.url)}" target="_blank" rel="noopener">${name}</a>`:name;
};
const steps=list=>`<ul class="advSteps">${list.map(s=>`<li>${safe(s.text)}<span class="advSrc">${source(s.source)}</span></li>`).join('')}</ul>`;

function drawChoices(days){
  if(!options)return;
  const held=document.activeElement&&document.activeElement.dataset&&document.activeElement.dataset.adv;
  const chip=(kind,key,label,on)=>`<button type="button" class="advChip" data-adv="${kind}:${key}" aria-pressed="${on}">${safe(label)}</button>`;
  const people=part=>options.people.filter(p=>p.part===part).map(p=>chip('who',p.key,p.label,PICK.who.includes(p.key))).join('');
  const other=PICK.who.includes('other')?chip('who','other',PICK.other||'Another condition',true):'';
  const group=(name,inner)=>`<fieldset><legend>${name}</legend><div class="advChips">${inner}</div></fieldset>`;
  el('advPick').innerHTML=group('Who is it for?',people('Age'))+group('Any of these?',people('Health')+other)
    +group('What is the plan?',options.plans.map(p=>chip('doing',p.key,p.label,PICK.doing===p.key)).join(''))
    +(days.length>1?group('When?',chip('day','now','Now',PICK.day==='now')+chip('day','tomorrow','Tomorrow',PICK.day==='tomorrow')):'');
  if(held){const again=el('advPick').querySelector(`[data-adv="${held}"]`);if(again)again.focus();}
}
function air(d){
  const a=d.air,r=a.advice.raised_by,color=textSafeColor(a.category.key,a.category.color);
  const when=d.day==='tomorrow'?`${safe(d.city)} tomorrow is forecast at`:a.source==='live'?`${safe(d.city)} now is at`:`${safe(d.city)}'s latest daily reading is`;
  const range=a.range?`, likely ${a.range[0]} to ${a.range[1]}`:'';
  const raised=r?` ${pollutantLabel(r.pollutant)} is ${r.times_who} times WHO's 24-hour guideline, so this is the stricter advice for ${safe(a.advice.label.toLowerCase())} air.`:'';
  return `<p class="advAir">${when} AQI ${a.aqi}, <b style="color:${color}">${safe(a.category.label)}</b>${range}.${raised}</p>`;
}
function say(words){drawn=false;el('advOut').innerHTML=`<p class="advAir">${safe(words)}</p>`;}
function ready(){el('advOut').classList.remove('busy');el('advGo').disabled=false;el('advGo').textContent='Get advice';}
function draw(d,typed,lost){
  drawn=true;
  if(d.urgent){
    el('advOut').innerHTML=`<div class="advUrgent" role="alert"><h3>${safe(d.headline)}</h3>This sounds like it may be an emergency. <a href="tel:112">Call 112</a> now, or go to the nearest hospital. Do not wait for advice from this page.</div>`;
    return;
  }
  const read=lost?'<p class="advWhy">Your words could not be read, so this is general advice. Choose from the buttons, or try again.</p>':!typed?'':d.read_by==='nothing'?`<p class="advWhy">Nothing in those words matched a person or a plan, so this is general advice. Choose from the buttons to fit it to you.</p>`
    :d.read_by==='words'?`<p class="advWhy">The AI did not answer, so your words were matched by a simple word list. Check that the right buttons are lit.</p>`
    :`<p class="advWhy">The lit buttons show what was understood. Change any that are wrong.</p>`;
  const note=d.note.length?`<div class="advNote"><b>AI note on your situation</b>${d.note.map(safe).join(' ')}</div>`:'';
  el('advOut').innerHTML=`<h3>${safe(d.headline)}</h3>${air(d)}${read}${d.why.map(w=>`<p class="advWhy">${safe(w)}</p>`).join('')}${note}
    ${d.steps.length?`<h4>What to do</h4>${steps(d.steps)}`:''}
    ${d.signs.length?`<h4>When to get help</h4>${steps(d.signs)}`:''}
    <p class="advWhy">${safe(d.emergency)} This is general advice and does not replace your doctor's.</p>`;
}
async function load(text,lost){
  const mine=++turn,out=el('advOut'),go=el('advGo'),city=CITY;
  const stop=new AbortController(),timer=setTimeout(()=>stop.abort(),LIMIT);
  typedFor=text?city:null;reading=!!text;putOff=!!text&&(putOff||general);general=!text;
  if(text&&!drawn)say('Reading your situation. This can take about 20 seconds.');
  let failed='';
  out.classList.add('busy');go.disabled=!!text;go.textContent=text?'Reading':'Get advice';
  try{
    const r=await fetch('/api/advice',{method:'POST',signal:stop.signal,headers:{'Content-Type':'application/json'},
      body:JSON.stringify({city,who:text?[]:PICK.who,doing:PICK.doing,day:PICK.day,text:text||''})});
    const d=await r.json();
    if(mine!==turn||city!==CITY)return;
    if(!r.ok){failed=typeof d.error==='string'?d.error:'That could not be read. Try a shorter description.';return;}
    Object.assign(PICK,{who:d.who,doing:d.doing,day:d.day});if(text)PICK.other=d.other;
    options=d.options;drawChoices(d.days);draw(d,!!text,lost);
    if(text&&matchMedia('(max-width:860px)').matches)out.scrollIntoView({behavior:reduceMotion?'auto':'smooth',block:'start'});   // the answer is below the buttons there
  }catch(e){
    failed='The advice could not be loaded. Check your connection and try again.';
  }finally{
    clearTimeout(timer);
    if(mine===turn){
      const owed=putOff;
      reading=putOff=general=false;ready();
      if(failed){typedFor=null;say(failed);if(owed)load('',true);}
    }
  }
}
el('advPick').addEventListener('click',e=>{
  const b=e.target.closest('[data-adv]');if(!b)return;
  const [kind,key]=b.dataset.adv.split(':');
  if(kind==='who')PICK.who=PICK.who.includes(key)?PICK.who.filter(k=>k!==key):[...PICK.who,key];
  else PICK[kind]=key;
  b.setAttribute('aria-pressed',kind!=='who'||PICK.who.includes(key));
  load();
});
el('advForm').addEventListener('submit',e=>{e.preventDefault();const t=el('advText').value.trim();if(t)load(t);});
// A new reading or another pollutant asks for general advice again. It must not replace what
// someone typed for this city: that request waits for its own answer, and the answer stays.
window.loadAdvice=()=>{if(typedFor===CITY){putOff=reading;return;}load();};
window.adviceWaiting=(words='Waiting for the latest reading\u2026')=>{if(typedFor===CITY)return;turn++;typedFor=null;reading=putOff=general=false;say(words);ready();};
})();
