/* The page takes its colours from the air it reports. One severity colour (the same one as the
   AQI scale) tints the night background, the panels and every accent. Clean air is a clear
   green-blue night; the worse the air, the heavier the tint. Text keeps its own colours, and an
   accent is lightened until it is easy to read on the background it sits on. */
(function(){
'use strict';
const BASE={bg:[19,27,48],panel:[24,32,58],nav:[15,21,40]},CALM=[127,176,255];
const mix=(a,b,t)=>a.map((v,i)=>v+(b[i]-v)*t);
const lum=c=>{const l=c.map(v=>{v/=255;return v<=.04045?v/12.92:Math.pow((v+.055)/1.055,2.4)});return .2126*l[0]+.7152*l[1]+.0722*l[2]};
const contrast=(a,b)=>{const x=lum(a),y=lum(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
const css=c=>`rgb(${c.map(v=>Math.round(v)).join(',')})`;
// tinted, but no lighter than the colour it replaces, so nothing on it loses contrast
function tinted(base,rgb,share){
  let c=mix(base,rgb,share);const goal=lum(base);
  for(let i=0;i<60&&lum(c)>goal;i++)c=c.map(v=>v*.97);
  return c;
}
function themeFor(aqi,rgb){
  if(aqi==null)return {bg:BASE.bg,panel:BASE.panel,nav:BASE.nav,accent:CALM,soft:[207,224,255],glow:CALM,glowAlpha:.12};
  const severity=Math.min(1,Math.max(0,aqi/400)),share=.13+.36*severity;
  const bg=tinted(BASE.bg,rgb,share),glowAlpha=.13+.13*severity,lit=mix(bg,rgb,glowAlpha);
  let accent=rgb;
  for(let i=0;i<40&&contrast(accent,lit)<5.2;i++)accent=mix(accent,[255,255,255],.06);
  return {bg,panel:tinted(BASE.panel,rgb,share),nav:tinted(BASE.nav,rgb,share),accent,soft:mix(accent,[255,255,255],.62),glow:rgb,glowAlpha};
}
window.aqiThemeFor=themeFor;
window.accentCss=(aqi,rgb)=>css(themeFor(aqi,rgb).accent);
window.applyAqiTheme=function(aqi,rgb){
  const t=themeFor(aqi,rgb),root=document.documentElement.style;
  root.setProperty('--bg',css(t.bg));root.setProperty('--panel',css(t.panel));root.setProperty('--nav',css(t.nav));
  root.setProperty('--blueSolid',css(t.accent));root.setProperty('--blue',css(t.soft));
  return t;
};
})();
