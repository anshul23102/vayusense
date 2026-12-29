/* The week ahead: a scene of the city drawn from the forecast, hour by hour.
   Nothing here is decoration for its own sake. Rain falls as hard as the forecast says and
   leans with the wind, the sun follows that day's sunrise and sunset, heat bends the view,
   cold frosts its edges, and the worse the air forecast, the less of the skyline you can see.
   Uses $, esc, bandOf, textSafeColor, CITY, refreshToken, reduceMotion, weatherWeek and airWeek
   from the page. */
(function(){
'use strict';
const clamp=(v,a=0,b=1)=>Math.min(b,Math.max(a,v));
const mix=(a,b,t)=>a+(b-a)*t;
const mixRgb=(a,b,t)=>[mix(a[0],b[0],t),mix(a[1],b[1],t),mix(a[2],b[2],t)];
const rgb=(c,a=1)=>`rgba(${c[0]|0},${c[1]|0},${c[2]|0},${a})`;
const hex=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16));
const hoursOf=t=>t?Number(t.slice(0,2))+Number(t.slice(3,5))/60:null;

/* ---- from forecast to scene: plain numbers, no drawing ---------------------- */
const CLOUD={'clear sky':.04,'mostly clear':.16,'partly cloudy':.45,'overcast':.92};
function sceneFor(hour,day,aqi,clock){
  const rise=hoursOf(day.sunrise)??6.2, set=hoursOf(day.sunset)??18.2;
  const lit=clock>=rise&&clock<=set;
  // 0 at the horizon, 1 at noon, below 0 in the night
  const sun=lit?Math.sin(Math.PI*(clock-rise)/(set-rise))
    :-Math.min(1,Math.min(Math.abs(clock-rise),Math.abs(clock-set),Math.abs(clock+24-set),Math.abs(clock-24-rise))/2);
  const nightLen=24-(set-rise);
  const across=lit?(clock-rise)/(set-rise):((clock>set?clock-set:clock+24-set)/nightLen);
  const wet=hour.kind==='rain'||hour.kind==='storm', mm=hour.rain_mm||0;
  const from=(hour.wind_deg??270)*Math.PI/180;
  return {
    sun, across, day:clamp(sun*3+.35),
    cloud:CLOUD[hour.sky]??(wet||hour.kind==='snow'?.95:hour.kind==='fog'?.55:.4),
    rain:wet?clamp(.18+mm/7):mm>=.1?.15:0,
    storm:hour.kind==='storm'?1:0, snow:hour.kind==='snow'?clamp(.4+mm/4):0,
    fog:hour.kind==='fog'?1:0,
    heat:clamp(((hour.feels_c??hour.temp_c)-34)/8), cold:clamp((13-hour.temp_c)/9),
    haze:aqi==null?.12:clamp((aqi-40)/360,.03,1),
    wind:clamp((hour.wind_kmh||0)/40)*(-Math.sin(from)>=0?1:-1),
  };
}

/* ---- the scene -------------------------------------------------------------- */
function seeded(text){let s=2166136261;for(const c of text){s^=c.charCodeAt(0);s=Math.imul(s,16777619)}
  return ()=>{s=Math.imul(s^s>>>15,2246822507);s=Math.imul(s^s>>>13,3266489909);return((s^=s>>>16)>>>0)/4294967296}}

const cv=document.createElement('canvas'),ctx=cv.getContext('2d');
let W=0,H=0,skyline=[],drops=[],flakes=[],stars=[],frost=null,puff=null,cur=null,goal=null,tint=[150,142,128];
let flash=0,nextFlash=0,clouds=[],visible=false,raf=0,lastT=0,builtFor='';

function build(city){
  const rnd=seeded(city);
  skyline=[0,1,2].map(layer=>{
    const out=[];let x=-20;
    while(x<W+20){
      const w=mix(26,74,rnd())*(1+layer*.35), tall=rnd();
      const h=H*(mix(.10,.26,rnd())+(tall>.86?.12:0))*(1-layer*.13)+layer*4;
      const top=rnd()<.22&&w<46?'dome':rnd()<.2?'mast':'flat', windows=[];
      if(layer>0)for(let wy=10;wy<h-10;wy+=11)for(let wx=6;wx<w-7;wx+=9)if(rnd()<.34)windows.push([wx,wy,rnd()]);
      out.push({x,w,h,top,windows});x+=w+(rnd()<.3?rnd()*22:1);
    }
    return out;
  });
  drops=Array.from({length:420},()=>({x:Math.random(),y:Math.random(),z:mix(.45,1,Math.random())}));
  flakes=Array.from({length:160},()=>({x:Math.random(),y:Math.random(),z:mix(.4,1,Math.random()),p:Math.random()*6}));
  stars=Array.from({length:110},()=>({x:rnd(),y:rnd()*.6,r:mix(.4,1.2,rnd()),p:rnd()*6}));
  clouds=Array.from({length:13},(_,i)=>({x:rnd(),y:mix(-.04,.42,rnd()),s:mix(.45,1.35,rnd()),v:mix(.5,1,rnd()),n:i/13}));
  frost=frostSheet(rnd);
  builtFor=city+W+'x'+H;
}
function cloudPuff(){
  const c=document.createElement('canvas');c.width=420;c.height=170;const g=c.getContext('2d'),rnd=seeded('cloud');
  for(let i=0;i<46;i++){
    const a=rnd()*Math.PI*2,d=Math.sqrt(rnd()),x=210+Math.cos(a)*d*150,y=95+Math.sin(a)*d*38,r=mix(26,58,rnd());
    const f=g.createRadialGradient(x,y,0,x,y,r);f.addColorStop(0,'rgba(255,255,255,.16)');f.addColorStop(1,'rgba(255,255,255,0)');
    g.fillStyle=f;g.fillRect(x-r,y-r,r*2,r*2);
  }
  return c;
}
// ice grows inward from the edges as thin branching needles
function frostSheet(rnd){
  const c=document.createElement('canvas');c.width=W;c.height=H;const g=c.getContext('2d');g.strokeStyle='rgba(214,232,255,.5)';
  const needle=(x,y,a,len,d)=>{
    const x2=x+Math.cos(a)*len,y2=y+Math.sin(a)*len;
    g.globalAlpha=.75/(d+1);g.lineWidth=Math.max(.4,1.3-d*.4);g.beginPath();g.moveTo(x,y);g.lineTo(x2,y2);g.stroke();
    if(d<2)for(let i=1;i<6;i++){const t=i/6;for(const s of[-1,1])needle(mix(x,x2,t),mix(y,y2,t),a+s*1.05,len*.34*(1-t*.6),d+1)}
  };
  const n=Math.round(W/26);
  for(let i=0;i<n;i++){
    const side=rnd(),x=side<.5?(rnd()<.5?0:W):rnd()*W,y=side<.5?rnd()*H:(rnd()<.7?0:H);
    needle(x,y,Math.atan2(H/2-y,W/2-x)+(rnd()-.5)*1.1,mix(24,92,rnd()),0);
  }
  return c;
}
function size(){
  const box=cv.parentElement;if(!box)return;
  const w=box.clientWidth,h=box.clientHeight;if(!w||!h)return;
  const d=Math.min(1.5,devicePixelRatio||1);
  if(w!==W||h!==H){W=w;H=h;cv.width=W*d;cv.height=H*d;ctx.setTransform(d,0,0,d,0,0)}
}
const NIGHT=[[12,18,38],[27,39,70]], DAY=[[31,66,116],[104,141,180]], EDGE=[[44,46,88],[196,122,96]], GREY=[[44,54,74],[92,104,122]];

function draw(now){
  const s=cur,dt=Math.min(.05,(now-lastT)/1000||.016),still=reduceMotion;lastT=now;
  const dusk=clamp(1-Math.abs(s.sun)*2.6)*(1-s.cloud*.7);
  const sky=[0,1].map(i=>mixRgb(mixRgb(mixRgb(NIGHT[i],DAY[i],s.day),EDGE[i],dusk),
    mixRgb(NIGHT[i],GREY[i],s.day),clamp(s.cloud*.85-.1)));
  if(s.heat>0)sky[1]=mixRgb(sky[1],[206,150,96],s.heat*.45*s.day);
  const air=mixRgb(mixRgb([26,32,50],[158,156,152],s.day*.7),tint,.32);     // the colour of what hangs in the air
  let g=ctx.createLinearGradient(0,0,0,H);g.addColorStop(0,rgb(sky[0]));g.addColorStop(1,rgb(mixRgb(sky[1],air,s.haze*.6)));
  ctx.globalAlpha=1;ctx.fillStyle=g;ctx.fillRect(0,0,W,H);

  const clearNight=(1-s.day)*(1-s.cloud)*(1-s.haze*.85);
  if(clearNight>.03)for(const p of stars){
    ctx.globalAlpha=clearNight*(still?.7:.55+.35*Math.sin(now/900+p.p));ctx.fillStyle='#dfe9ff';
    ctx.beginPath();ctx.arc(p.x*W,p.y*H,p.r,0,7);ctx.fill()}

  // sun or moon, dimmed by cloud and by dirty air
  const up=s.sun>0,ox=mix(.1,.92,s.across)*W,oy=H*(.70-Math.sin(Math.PI*clamp(s.across))*.54);
  const seen=(1-s.cloud*.88)*(1-s.haze*.5),disc=up?mixRgb([255,176,112],[255,244,214],clamp(s.sun*2)):[222,232,252];
  const reach=up?H*(.55+s.heat*.35):H*.26;
  g=ctx.createRadialGradient(ox,oy,0,ox,oy,reach);g.addColorStop(0,rgb(disc,.55*seen));g.addColorStop(.25,rgb(disc,.17*seen));g.addColorStop(1,rgb(disc,0));
  ctx.globalAlpha=1;ctx.fillStyle=g;ctx.fillRect(ox-reach,oy-reach,reach*2,reach*2);
  ctx.globalAlpha=clamp(seen*1.3-.25);ctx.fillStyle=rgb(disc);ctx.beginPath();ctx.arc(ox,oy,up?20:13,0,7);ctx.fill();

  puff=puff||cloudPuff();
  for(const c of clouds){
    const a=clamp((s.cloud-c.n)*2.4);if(a<=0)continue;
    if(!still)c.x+=dt*(.004+Math.abs(s.wind)*.03)*c.v*(s.wind<0?-1:1);
    if(c.x>1.25)c.x=-.25;if(c.x<-.25)c.x=1.25;
    const w=W*.36*c.s+160,h=w*.42;ctx.globalAlpha=a*mix(.28,.8,s.day);
    ctx.drawImage(puff,c.x*W-w/2,c.y*H-h/4,w,h);
  }

  // three rows of buildings with the air between them
  skyline.forEach((row,i)=>{
    const near=i/2,hidden=clamp(s.haze*(1.12-near*.62)+s.fog*(1-near*.35)*.8+s.rain*.12,0,.97);
    const wall=mixRgb(mixRgb([13,19,38],[52,70,100],s.day*.8),[7,11,24],near);
    const base=H-(2-i)*H*.045;ctx.globalAlpha=1;ctx.fillStyle=rgb(mixRgb(wall,mixRgb(sky[1],air,.6),hidden));
    ctx.beginPath();
    for(const b of row){
      const y=base-b.h;ctx.rect(b.x,y,b.w,b.h+H*.1);
      if(b.top==='dome'){ctx.moveTo(b.x+b.w,y);ctx.arc(b.x+b.w/2,y,b.w/2,0,Math.PI,true)}
      if(b.top==='mast')ctx.rect(b.x+b.w/2-1,y-b.h*.3,2,b.h*.3);
    }
    ctx.fill();
    const lamps=(1-s.day)*(1-hidden);
    if(i&&lamps>.05)for(const b of row)for(const[wx,wy,n]of b.windows){
      ctx.globalAlpha=lamps*mix(.2,.8,n);ctx.fillStyle='#ffd9a0';ctx.fillRect(b.x+wx,base-b.h+wy,3,4)}
    const veil=s.haze*.34+s.fog*.4;
    if(veil>.02){g=ctx.createLinearGradient(0,H*.35,0,H);g.addColorStop(0,rgb(air,0));g.addColorStop(1,rgb(air,veil));
      ctx.globalAlpha=1;ctx.fillStyle=g;ctx.fillRect(0,H*.35,W,H*.65)}
  });

  if(s.fog>.02)for(let i=0;i<5;i++){
    const w=W*1.1,x=((i*.31+(still?0:now/90000*(1+i*.3)))%1.6-.4)*W;
    ctx.globalAlpha=s.fog*.5;ctx.drawImage(puff,x-w/2,H*(.42+i*.09),w,H*.34)}

  if(s.heat>.02&&!still){          // hot air bends what is behind it
    const top=Math.floor(H*.5),d=cv.width/W;ctx.globalAlpha=1;
    for(let y=top;y<H-3;y+=3){const deep=(y-top)/(H-top),off=Math.sin(y*.16+now/170)*s.heat*3.2*deep;
      ctx.drawImage(cv,0,y*d,cv.width,3*d,off,y,W,3)}
  }
  if(s.heat>.02){g=ctx.createLinearGradient(0,H,0,H*.3);g.addColorStop(0,`rgba(255,150,64,${.26*s.heat})`);g.addColorStop(1,'rgba(255,150,64,0)');
    ctx.globalAlpha=1;ctx.fillStyle=g;ctx.fillRect(0,0,W,H)}

  if(s.rain>.01){
    const n=Math.floor(drops.length*s.rain),lean=s.wind*.55;ctx.strokeStyle='#cfe0ff';ctx.lineCap='round';
    for(let i=0;i<n;i++){const p=drops[i],len=mix(9,24,s.rain)*p.z;
      if(!still){p.y+=dt*mix(1.1,1.9,s.rain)*p.z;p.x+=dt*lean*p.z}
      if(p.y>1){p.y=-.05;p.x=Math.random()*1.3-.15}if(p.x>1.15)p.x=-.15;if(p.x<-.15)p.x=1.15;
      const x=p.x*W,y=p.y*H;ctx.globalAlpha=.13+.3*p.z*p.z;ctx.lineWidth=p.z*1.25;
      ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x-lean*len,y-len);ctx.stroke();
      if(p.z>.86&&p.y>.93){ctx.globalAlpha=.3;ctx.lineWidth=.8;ctx.beginPath();ctx.ellipse(x,H-5,(p.y-.93)*90,(p.y-.93)*22,0,0,7);ctx.stroke()}
    }
  }
  if(s.snow>.01){ctx.fillStyle='#eef5ff';
    for(let i=0;i<flakes.length*s.snow;i++){const p=flakes[i];
      if(!still){p.y+=dt*.12*p.z;p.x+=dt*(s.wind*.1+Math.sin(now/1400+p.p)*.02)}
      if(p.y>1){p.y=-.03;p.x=Math.random()}
      ctx.globalAlpha=.75*p.z;ctx.beginPath();ctx.arc(p.x*W,p.y*H,p.z*2.3,0,7);ctx.fill()}}
  if(s.storm>.5&&!still){          // a soft glow in the cloud, far apart, never a strobe
    if(now>nextFlash){if(nextFlash)flash=1;nextFlash=now+7000+Math.random()*6000}
    if(flash>.01){g=ctx.createRadialGradient(W*.66,H*.12,0,W*.66,H*.12,W*.5);g.addColorStop(0,`rgba(214,226,255,${.34*flash})`);g.addColorStop(1,'rgba(214,226,255,0)');
      ctx.globalAlpha=1;ctx.fillStyle=g;ctx.fillRect(0,0,W,H);flash*=Math.pow(.04,dt)}}
  if(s.cold>.02&&frost){ctx.globalAlpha=s.cold*.9;ctx.drawImage(frost,0,0,W,H);
    g=ctx.createRadialGradient(W/2,H/2,H*.35,W/2,H/2,W*.62);g.addColorStop(0,'rgba(176,206,255,0)');g.addColorStop(1,`rgba(176,206,255,${.2*s.cold})`);
    ctx.globalAlpha=1;ctx.fillStyle=g;ctx.fillRect(0,0,W,H)}
  ctx.globalAlpha=1;
}

/* ---- the controls ----------------------------------------------------------- */
let DATA=null,AIR={},airComing=true,pos=0,shownHour=-1,shownDay=-1,playing=false,glide=null,tinted=null;
const dayAt=i=>DATA.days[Math.min(DATA.days.length-1,Math.floor(i/24))];
const airAt=d=>AIR[d.date]||null;
const clockWords=h=>`${h%12||12} ${h<12?'am':'pm'}`;
const dayWords=(d,i)=>i===0?'Today':i===1?'Tomorrow':new Date(d.date+'T00:00').toLocaleDateString('en-IN',{weekday:'long'});
const shortDate=d=>new Date(d+'T00:00').toLocaleDateString('en-IN',{day:'numeric',month:'short'});
const nowPos=()=>{const n=DATA.now;return Math.min(DATA.hours.length-1,Number(n.slice(11,13))+Number(n.slice(14,16))/60)};

function aim(jump){
  const i=Math.min(DATA.hours.length-1,Math.floor(pos)),d=dayAt(i),air=airAt(d);
  goal=sceneFor(DATA.hours[i],d,air?air.aqi:null,pos%24);
  tinted=air?hex(bandOf(air.aqi).color):[150,142,128];
  if(jump||!cur){cur={...goal};tint=tinted.slice()}
}
function ease(dt){
  const k=1-Math.pow(.02,dt);                            // about a second to settle
  for(const key in goal)cur[key]=(key==='sun'||key==='across'||key==='day')&&Math.abs(goal[key]-cur[key])>.6&&playing
    ?goal[key]:mix(cur[key],goal[key],k);
  tint=mixRgb(tint,tinted,k);
}
function frame(t){
  raf=0;if(!DATA||!visible||document.hidden)return;
  const dt=Math.min(.4,(t-lastT)/1000||.016);
  if(playing){pos+=dt*4.2;if(pos>=DATA.hours.length-1){pos=DATA.hours.length-1;setPlaying(false)}moved()}
  else if(glide!=null){pos=mix(pos,glide,1-Math.pow(.004,dt));if(Math.abs(pos-glide)<.05){pos=glide;glide=null}moved()}
  ease(dt);draw(t);raf=requestAnimationFrame(frame);
}
function wake(){
  if(!DATA||!cur||!W)return;
  if(reduceMotion){cur={...goal};tint=tinted.slice();draw(0);return}
  if(!raf&&visible&&!document.hidden){lastT=performance.now();raf=requestAnimationFrame(frame)}
}
function moved(){
  aim(false);
  const i=Math.floor(pos);
  const line=$('fcHead');if(line)line.style.left=(pos+.5)/DATA.hours.length*100+'%';
  if(i!==shownHour){shownHour=i;readout(i)}
  if(reduceMotion)wake();
}
function goTo(target){
  setPlaying(false);
  if(reduceMotion){pos=target;moved()}else{glide=target;wake()}
}
function setPlaying(on){
  playing=on;glide=null;const b=$('fcPlay');b.textContent=on?'Pause':'Play the week';b.setAttribute('aria-pressed',String(on));
  if(on){if(pos>=DATA.hours.length-2)pos=0;wake()}
}
const FACT=(name,value)=>value==null?'':`<div><dt>${name}</dt><dd>${value}</dd></div>`;
function readout(i){
  const h=DATA.hours[i],n=Math.min(DATA.days.length-1,Math.floor(i/24)),d=DATA.days[n],air=airAt(d),clock=Number(h.time.slice(11,13));
  $('fcWhen').textContent=`${dayWords(d,n)}, ${shortDate(d.date)}, ${clockWords(clock)}`;
  $('fcTemp').textContent=h.temp_c+'°';
  $('fcSky').textContent=h.sky[0].toUpperCase()+h.sky.slice(1)+(h.feels_c!=null&&Math.abs(h.feels_c-h.temp_c)>1?`, feels like ${h.feels_c}°`:'');
  const wet=h.rain_mm>=.1?`${h.rain_mm} mm`:'none expected';
  $('fcFacts').innerHTML=FACT('Rain this hour',wet)+FACT('Chance of rain',h.rain_chance_pct==null?null:h.rain_chance_pct+'%')
    +FACT('Wind',h.wind_kmh==null?null:h.wind_kmh+' km/h')+FACT('Humidity',h.humidity_pct==null?null:h.humidity_pct+'%')
    +FACT('UV index',h.uv);
  if(air){const b=bandOf(air.aqi);
    $('fcAir').innerHTML=`<span style="color:${textSafeColor(b.key,b.color)}">${air.aqi} ${esc(b.label)}</span><small>${air.live?'air quality index now':`air quality index, day forecast${air.low!=null?`, likely ${air.low} to ${air.high}`:''}`}</small>`;
  }else $('fcAir').innerHTML=airComing?'<small>Loading the air forecast…</small>'
    :'<span>Weather only</span><small>the air forecast does not reach this day yet</small>';
  const r=$('fcRange');r.value=i;r.setAttribute('aria-valuetext',`${$('fcWhen').textContent}: ${h.temp_c} degrees, ${h.sky}, rain ${wet}`);
  if(n!==shownDay){shownDay=n;document.querySelectorAll('.fcDay').forEach((b,k)=>b.setAttribute('aria-pressed',String(k===n)));
    const tab=$('fcDays').children[n],row=$('fcDays');
    if(tab&&row.scrollWidth>row.clientWidth)row.scrollTo({left:tab.offsetLeft-row.clientWidth/2+tab.offsetWidth/2,behavior:reduceMotion?'auto':'smooth'})}
}

function timeline(){
  const hs=DATA.hours,n=hs.length,w=1000,h=100,t=hs.map(x=>x.temp_c),lo=Math.min(...t),hi=Math.max(...t),x=i=>(i+.5)/n*w;
  const y=v=>62-(v-lo)/Math.max(1,hi-lo)*46;
  const nights=DATA.days.map((d,k)=>{const r=hoursOf(d.sunrise)??6.2,s=hoursOf(d.sunset)??18.2,a=k*24;
    return `<rect x="${a/n*w}" width="${r/n*w}" y="0" height="${h}"/><rect x="${(a+s)/n*w}" width="${(24-s)/n*w}" y="0" height="${h}"/>`}).join('');
  const rain=hs.map((q,i)=>q.rain_mm>=.1?`<rect x="${i/n*w+.6}" width="${w/n-1.2}" y="${h-clamp(q.rain_mm/8,.08)*34}" height="${clamp(q.rain_mm/8,.08)*34}"/>`:'').join('');
  const ends=DATA.days.slice(1).map((_,k)=>`<line x1="${(k+1)*24/n*w}" x2="${(k+1)*24/n*w}" y1="0" y2="${h}"/>`).join('');
  $('fcLine').innerHTML=`<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><g fill="rgba(6,10,25,.34)">${nights}</g>
    <g stroke="rgba(255,255,255,.11)" vector-effect="non-scaling-stroke">${ends}</g><g fill="#7fb0ff" fill-opacity=".75">${rain}</g>
    <path d="M${t.map((v,i)=>x(i).toFixed(1)+' '+y(v).toFixed(1)).join('L')}" fill="none" stroke="#f3f6fd" stroke-width="2" stroke-dasharray="5 4" vector-effect="non-scaling-stroke"/></svg>
    <span class="fcScale" style="top:${y(hi)}%">${hi}°</span><span class="fcScale" style="top:${y(lo)}%">${lo}°</span><i id="fcHead"></i>`;
}
function dayTabs(){
  const hi=Math.max(...DATA.days.map(d=>d.temp_max_c)),lo=Math.min(...DATA.days.map(d=>d.temp_min_c)),span=Math.max(1,hi-lo);
  $('fcDays').innerHTML=DATA.days.map((d,i)=>{
    const chance=d.rain_chance_pct!=null?`${d.rain_chance_pct}% chance`:'';
    const rain=[d.rain_mm>=.1?`${d.rain_mm} mm rain`:'No rain',chance].filter(Boolean).join(', ');
    return `<button type="button" class="fcDay" aria-pressed="false" data-day="${i}">
      <span class="d">${dayWords(d,i)}</span><span class="t"><b>${d.temp_max_c}°</b> ${d.temp_min_c}°</span>
      <span class="span" aria-hidden="true"><i style="left:${(d.temp_min_c-lo)/span*100}%;right:${(hi-d.temp_max_c)/span*100}%"></i></span>
      <span class="s">${esc(d.sky[0].toUpperCase()+d.sky.slice(1))}</span><span class="r">${rain}</span>
      <span class="a"></span></button>`}).join('');
}
// The air forecast comes after the weather, so it is filled in without redrawing the days.
function showAir(){
  document.querySelectorAll('#fcDays .a').forEach((el,i)=>{
    const air=airAt(DATA.days[i]),b=air&&bandOf(air.aqi);
    el.style.color=b?textSafeColor(b.key,b.color):'';
    el.textContent=b?`${air.aqi} ${b.label}`:airComing?'Air loading…':'Weather only';
  });
  $('fcWeek').textContent=weekWords();
  const reach=DATA.days.filter(d=>airAt(d)&&!airAt(d).live).map(d=>d.date).pop();
  $('fcNote').textContent=`Weather from Open-Meteo${DATA.source==='stored'?`, saved ${DATA.issued_at.replace('T',' ')} because the live service did not answer`:''}. `
    +(airComing?'':reach?`The air forecast reaches ${shortDate(reach)}: only days that passed a year-long test against simple guesses are shown. `:'There is no air forecast for these days. ')
    +'The haze over the skyline follows the air quality index. Later days are less certain.';
  shownHour=-1;moved();wake();
}
function weekWords(){
  const days=DATA.days,name=d=>dayWords(d,days.indexOf(d)).replace(/^T/,'t');
  const wettest=days.reduce((a,b)=>b.rain_mm>a.rain_mm?b:a),warm=days.reduce((a,b)=>b.temp_max_c>a.temp_max_c?b:a),cold=days.reduce((a,b)=>b.temp_min_c<a.temp_min_c?b:a);
  const aired=days.filter(d=>airAt(d)&&!airAt(d).live),best=aired.length>1?aired.reduce((a,b)=>airAt(b).aqi<airAt(a).aqi?b:a):null;
  return `${wettest.rain_mm>=1?`Wettest ${name(wettest)}, with about ${wettest.rain_mm} mm.`:'No day this week is expected to bring real rain.'} `
    +`Warmest ${name(warm)} at ${warm.temp_max_c}°, coldest night ${name(cold)} at ${cold.temp_min_c}°.`
    +(best?` Of the days the air forecast reaches, ${name(best)} looks cleanest, at ${airAt(best).aqi}.`:'');
}

const HINT='Drag along the line to move through the week, or choose a day.';
function waiting(){
  setPlaying(false);DATA=null;AIR={};airComing=true;ctx.clearRect(0,0,cv.width,cv.height);
  const box=$('forecast');box.dataset.state='wait';box.setAttribute('aria-busy','true');
  $('fcCity').textContent=CITY;$('fcHint').textContent=HINT;$('fcWhen').textContent='Loading the week ahead…';
  for(const id of ['fcTemp','fcSky','fcAir','fcFacts','fcWeek','fcNote'])$(id).textContent='';
}
function unavailable(){
  setPlaying(false);DATA=null;
  const box=$('forecast');box.dataset.state='off';box.removeAttribute('aria-busy');
  $('fcHint').textContent='The weather forecast could not be loaded. Please try again in a few minutes.';
}
// Three answers, each drawn when it comes: the weather, the index now, then the air forecast.
// live is the page's own request for the index now; the air forecast lets it go first.
window.renderForecast=async function(live){
  const mine=refreshToken,old=()=>mine!==refreshToken;
  if(!DATA||DATA.city!==CITY)waiting();
  const now=live.catch(()=>({})),air=now.then(()=>old()?{}:airWeek()).catch(()=>({}));
  try{
    const w=await weatherWeek();
    if(old())return;
    if(w.error||!w.hours){unavailable();return}
    const same=DATA&&DATA.city===w.city;DATA=w;
    const box=$('forecast');box.dataset.state='';
    $('fcCity').textContent=w.city;$('fcHint').textContent=HINT;shownDay=-1;
    dayTabs();timeline();$('fcRange').max=w.hours.length-1;
    size();if(builtFor!==w.city+W+'x'+H)build(w.city);
    if(!same)pos=nowPos();
    aim(!same);showAir();
    const a=await now,today=a.source==='live'&&a.aqi!==undefined?{aqi:a.aqi,live:true}:null;
    if(old())return;
    if(today){AIR[w.days[0].date]=today;showAir()}
    const o=await air;
    if(old())return;
    AIR={};airComing=false;
    if(o.index_now)AIR[w.days[0].date]={aqi:o.index_now.aqi,live:true};
    else if(today)AIR[w.days[0].date]=today;
    for(const d of o.outlook||[])AIR[d.date]={aqi:d.aqi,low:d.aqi_low,high:d.aqi_high};
    showAir();box.removeAttribute('aria-busy');   // the space kept for these words is let go
  }catch(e){if(!old())unavailable()}
};

window.setupForecast=function(){
  const stage=$('fcStage');stage.prepend(cv);cv.setAttribute('aria-hidden','true');
  $('fcPlay').onclick=()=>setPlaying(!playing);
  $('fcNow').onclick=()=>goTo(nowPos());
  $('fcAsk').onclick=()=>{const n=Math.min(DATA.days.length-1,Math.floor(pos/24)),d=dayWords(DATA.days[n],n);
    $('q').value=`What will ${n<2?d.toLowerCase():d} be like in ${CITY}, and is it a good day to be outdoors?`;
    $('ask').scrollIntoView({behavior:reduceMotion?'auto':'smooth'});$('q').focus({preventScroll:true})};
  $('fcRange').oninput=e=>{setPlaying(false);pos=Number(e.target.value);moved();wake()};
  $('fcDays').onclick=e=>{const b=e.target.closest('.fcDay');if(!b)return;const i=Number(b.dataset.day);goTo(i===0?nowPos():i*24+13)};
  new IntersectionObserver(es=>{visible=es[0].isIntersecting;if(visible)wake()}).observe(stage);
  document.addEventListener('visibilitychange',wake);
  if(reduceMotion)$('fcPlay').hidden=true;
  new ResizeObserver(()=>{if(!DATA)return;size();if(W&&builtFor!==DATA.city+W+'x'+H){build(DATA.city);wake()}}).observe(stage);
};
window.forecastScene=sceneFor;
})();
