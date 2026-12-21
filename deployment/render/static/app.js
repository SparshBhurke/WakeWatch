'use strict';
const $=id=>document.getElementById(id);
const icons={
 pin:'M20 10C20 15 12 22 12 22S4 15 4 10a8 8 0 1 1 16 0 M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
 info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 11v5 M12 7v.5',
 download:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
 down:'m6 9 6 6 6-6',calendar:'M3 5h18v16H3z M3 10h18M8 3v4M16 3v4',
 sat:'m8 9 7 7 4-4-7-7z M14 7l5-5 3 3-5 5M10 11l-5 5 3 3 5-5M3 12a9 9 0 0 0 9 9 M7 12a5 5 0 0 0 5 5',
 layers:'m2 7 10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5',
 scan:'M3 8V4h5 M16 4h5v4 M21 16v4h-5M8 20H3v-4 M2 12h20',
 focus:'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0 M12 1v5M12 18v5M1 12h5M18 12h5M12 12h.1',
 fit:'M4 9V4h5 M15 4h5v5 M20 15v5h-5M9 20H4v-5'
};
for(const i of document.querySelectorAll('[data-icon]'))i.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+icons[i.dataset.icon]+'"/></svg>';
const statusMap={
 matched:['Matched','#5ee6ad'],ambiguous:['Ambiguous','#ffbd62'],
 insufficient_data:['Limited data','#99acc0'],potential_dark_vessel:['Review candidate','#ff7180']
};
const map=L.map('map',{zoomControl:false,zoomSnap:.1,zoomDelta:.5,maxZoom:17,minZoom:10,
 maxBounds:[[33.72,-120.37],[34.52,-118.98]],attributionControl:false});
L.control.zoom({position:'topright'}).addTo(map);
L.control.scale({position:'bottomright',imperial:false}).addTo(map);
L.control.attribution({prefix:false}).addAttribution('Copernicus Sentinel data 2024 · NOAA · GSHHG · Leaflet').addTo(map);
const wakes=L.layerGroup().addTo(map),ships=L.layerGroup().addTo(map);
const bounds=b=>[[b[1],b[0]],[b[3],b[2]]];
const ll=p=>[p[1],p[0]];
const count=n=>String(n).padStart(2,'0');
const date=t=>new Date(t.utc).toLocaleDateString('en-GB',{day:'2-digit',month:'short',year:'numeric',timeZone:'UTC'});
const coord=p=>p[1].toFixed(4)+'° N  '+Math.abs(p[0]).toFixed(4)+'° W';
const format=(v,u='')=>v==null?'Unavailable':v+u;
let tiles,tile,result,sar,zone,active=-1,runID=0,loading=false;
const inferLabel=$('infer').innerHTML;
function make(tag,text,css=''){
 const e=document.createElement(tag);e.className=css;e.textContent=text;return e;
}
function pairs(el,rows){
 el.replaceChildren();
 for(const [k,v] of rows)el.append(make('dt',k),make('dd',v));
}
async function get(path,opt){
 const r=await fetch(path,opt);
 if(!r.ok){
  const msg=await r.json().catch(()=>({}));
  throw new Error(typeof msg.detail==='string'?msg.detail:'Service unavailable. Please retry.');
 }
 return r.json();
}
function notify(text='',error=false){
 $('job').hidden=!text;$('job').textContent=text;$('job').classList.toggle('error',error);
}
function fit(){
 if(tile)map.fitBounds(bounds(tile.bounds),{paddingTopLeft:[32,64],paddingBottomRight:[32,100],animate:false});
}
function layers(){
 for(const [name,layer] of Object.entries({SAR:sar,Wake:wakes,AIS:ships,Zone:zone})){
  if(layer)$('show'+name).checked?layer.addTo(map):layer.removeFrom(map);
 }
 $('legend').hidden=!$('showZone').checked;
}
function renderBoats(tracks){
 ships.clearLayers();
 for(const a of tracks){
  const marker=L.marker(ll(a.pos),{icon:L.divIcon({className:'boat',html:'<div class="vessel" style="transform:rotate('+(Number(a.course)||0)+'deg)"></div>',iconSize:[16,20]}),title:'AIS '+a.mmsi});
  const body=make('div','AIS · '+a.mmsi);
  body.append(make('p',format(a.speed,' kn')+' · '+format(a.course==null?null:Math.round(a.course),'°')+' · '+format(a.length,' m')));
  marker.bindPopup(body).addTo(ships);
 }
}
function detail(){
 const el=$('detail');el.replaceChildren();
 if(active<0){
  el.append(make('span','Scene evidence','sectiontitle'),make('p',result?'No wake passed the model and geometry checks. Vessels can still be present.':'Run inference on this tile or inspect its saved result.'));
  if(result)el.append(make('p',result.ais.length+' AIS positions in view.'));
  return;
 }
 const p=result.features[active].properties;
 const [label,color]=statusMap[p.classification];
 el.append(make('span','Wake '+count(active+1)+'  /  Measurements','sectiontitle'));
 const rows=make('dl','');
 pairs(rows,[['Model score',Math.round(p.wake_confidence*100)+'%'],['Visible length',p.wake_length_m.toLocaleString('en-US')+' m'],
   [p.heading_deg==null?'Axis (undirected)':'Heading',format(p.heading_deg??p.axis_deg,'°')],['Est. speed',format(p.speed_estimate_kn,' kn')],['Est. size',format(p.size_class)],['Sanctuary',p.boundary_uncertain?'Near boundary':p.inside_sanctuary?'Inside':'Outside']]);
 el.append(rows);
 const box=make('div','','aisbox');box.style.setProperty('--status',color);
 box.append(make('strong','AIS · '+label),make('p',p.reason));
 if(p.ais_match)box.append(make('div',p.ais_match.mmsi+'  /  '+p.ais_distance_m+' m offset','data'));
 el.append(box);
 const info=make('dl','');
 const items=p.ais_match?[['Reported speed',format(p.ais_match.speed,' kn')],['Reported length',format(p.ais_match.length,' m')]]:[['Continuous tracks',p.nearby_tracks],['Historical days',p.history_days]];
 pairs(info,[...items,['AIS coverage',p.ais_coverage]]);
 el.append(info,make('p',coord(p.origin),'data'));
 const zoom=make('button','Inspect origin ↗','textbtn');
 zoom.onclick=()=>map.setView(ll(p.origin),15);
 el.append(zoom);
}
function select(idx,pan=false){
 active=idx;wakes.clearLayers();
 [...$('results').children].forEach((e,i)=>{e.classList.toggle('active',i===active);e.setAttribute('aria-pressed',i===active)});
 for(const [i,f] of (result?.features||[]).entries()){
  const p=f.properties, color=statusMap[p.classification][1];
  const poly=L.geoJSON(f,{style:{color:'#57fff6',weight:i===idx?2.6:1.6,fillOpacity:i===idx?.34:.16,dashArray:i===idx?null:'5 3'}});
  poly.on('click',()=>select(i)).addTo(wakes);
  L.circleMarker(ll(p.origin),{radius:4,color:'#08232e',weight:1.5,fill:true,fillColor:color,fillOpacity:1}).addTo(wakes);
  const marker=L.marker(ll(p.origin),{title:'Wake '+count(i+1),zIndexOffset:i===idx?1200:500,icon:L.divIcon({className:'',iconSize:[28,28],iconAnchor:[-9,-9],
    html:'<div class="beacon '+(i===idx?'selected':'')+'" style="--dot:'+color+'">'+count(i+1)+'</div>'})});
  marker.on('click',()=>select(i)).addTo(wakes);
  if(p.ais_match&&$('showAIS').checked)L.polyline([ll(p.origin),ll(p.ais_match.pos)],{weight:2,color,dashArray:'2 4'}).addTo(wakes);
  if(i===idx&&pan)map.panInside(ll(p.origin),{padding:[100,120]});
 }
 detail();
}
function show(data){
 result=data;
 const features=data?.features||[];
 $('export').disabled=!data;
 $('mode').textContent=data?.mode==='saved'?'Saved run':data?'Live run':'No run';
 $('count').textContent=count(features.length);
 $('results').replaceChildren();
 if(!features.length)$('results').append(make('div',data?'No wakes detected':'Awaiting inference','empty'));
 features.forEach(({properties:p},i)=>{
  const [status,color]=statusMap[p.classification];
  const b=make('button','','result'),line=make('div','','line');
  b.style.setProperty('--status',color);
  line.append(make('b','','dot'),make('strong','Wake '+count(i+1)),make('span',status,'status'));
  b.append(line,make('small',(p.wake_length_m/1000).toFixed(2)+' km  ·  '+Math.round(p.wake_confidence*100)+'% score'));
  b.onclick=()=>select(i,true);
  $('results').append(b);
 });
 if(data)renderBoats(data.ais);
 select(features.length?0:-1);
 $('stats').replaceChildren();
 for(const [k,label] of [['all','Wakes'],['matched','Matched'],['ambiguous','Ambiguous'],['potential_dark_vessel','Candidates'],['insufficient_data','Limited']]){
  const stat=make('div','');
  const value=make('strong',data?count(features.filter(f=>k==='all'||f.properties.classification===k).length):'–');
  value.style.color=statusMap[k]?.[1]||'white';stat.append(value,make('label',label));$('stats').append(stat);
 }
}
function setLoading(value){
 loading=value;$('infer').disabled=value;$('choose').disabled=value;
 $('infer').innerHTML=value?'Analyzing…':inferLabel;
 $('saved').disabled=value||!tile.saved;
}
async function saved(){
 const key=++runID;
 try{
  const r=await get('/api/tiles/'+tile.id+'/saved');
  if(key===runID){show(r);notify();$('saved').hidden=true}
 }catch(e){if(key===runID)notify(e.message,true)}
}
async function change(next,initial=false){
 if(loading)return;
 const key=++runID;
 tile=next;notify();ships.clearLayers();show(null);
 $('thumb').src=tile.preview;$('date').textContent=date(tile);
 $('tilenum').textContent='TILE '+count(tiles.indexOf(tile)+1);
 $('coords').textContent=coord(tile.center);
 pairs($('metadata'),[['Satellite','Sentinel-1A'],['Acquired',tile.utc.slice(11,19)+' UTC'],['Orbit',tile.orbit[0].toUpperCase()+tile.orbit.slice(1)],['Incidence',format(tile.incidence_deg,'°')],['Pixel spacing','10 m']]);
 sar?.remove();sar=L.imageOverlay(tile.preview,bounds(tile.bounds),{opacity:.94,zIndex:4});
 setLoading(false);$('saved').hidden=!tile.saved;
 fit();layers();
 if(initial&&tile.saved)return saved();
 try{
  const data=await get('/api/tiles/'+tile.id+'/ais');
  if(key===runID)renderBoats(data.ais);
 }catch(e){notify(e.message,true)}
}
async function run(){
 const key=++runID,start=Date.now();
 setLoading(true);$('saved').hidden=false;
 let phase='Connecting to inference service';
 const tick=()=>notify(phase+' · '+Math.floor((Date.now()-start)/1000)+' s');
 const timer=setInterval(tick,1000);tick();
 try{
  const job=await get('/api/infer',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({tile_id:tile.id})});
  while(key===runID){
   if(Date.now()-start>185000)throw Error('Run timed out. Retry or open the saved result.');
   await new Promise(r=>setTimeout(r,2000));
   const data=await get('/api/jobs/'+job.job_id);
   if(data.stage==='completed'){show(data.result);notify();return}
   if(data.stage==='failed')throw Error(data.error);
   phase=({connecting:'Connecting to inference service',queued:'GPU queue / analyzing radar',analyzing:'Analyzing satellite imagery',matching:'Cross-checking AIS tracks'})[data.stage]||phase;tick();
  }
 }catch(e){notify(e.message,true)}
 finally{clearInterval(timer);setLoading(false)}
}
$('infer').onclick=run;$('saved').onclick=saved;$('fit').onclick=fit;
$('help').onclick=()=>$('methods').showModal();
for(const btn of document.querySelectorAll('[data-close]'))btn.onclick=()=>btn.closest('dialog').close();
$('choose').onclick=()=>{
 $('catalog').replaceChildren();
 for(const [i,t] of tiles.entries()){
  const b=make('button','',t===tile?'current':''),img=make('img','');
  img.src=t.preview;img.alt='';img.loading='lazy';
  const label=make('div',date(t));
  label.append(make('small',t.utc.slice(11,16)+' UTC · Tile '+count(i+1)));
  if(t.saved_count)label.append(make('small',t.saved_count+' saved '+(t.saved_count===1?'wake':'wakes'),'accent'));
  b.append(img,label);b.onclick=()=>{$('picker').close();change(t)};
  $('catalog').append(b);
 }
 $('picker').showModal();
};
$('export').onclick=()=>{
 if(!result)return;
 const a=document.createElement('a');
 a.href=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/geo+json'}));
 a.download='wakewatch-'+tile.id+'-'+result.mode+'.geojson';a.click();
 setTimeout(()=>URL.revokeObjectURL(a.href),500);
};
for(const toggle of document.querySelectorAll('.layers input'))toggle.onchange=()=>{layers();select(active)};
map.on('mousemove',e=>$('coords').textContent=coord([e.latlng.lng,e.latlng.lat]));
map.on('mouseout',()=>{if(tile)$('coords').textContent=coord(tile.center)});
window.addEventListener('resize',()=>{map.invalidateSize();fit()});
(async()=>{
 const [data,boundary,chart]=await Promise.all([get('/api/tiles'),get('/api/sanctuary'),get('/preview/chart.json')]);
 tiles=data;
 L.imageOverlay('/preview/chart.webp',bounds(chart),{zIndex:1}).addTo(map);
 zone=L.geoJSON(boundary,{style:{color:'#b5a6ff',weight:2,dashArray:'8 6',fillOpacity:.055},interactive:false});
 const requested=new URLSearchParams(location.search).get('tile');
 await change(tiles.find(t=>t.id===requested)||tiles.find(t=>t.id==='20240811T14_0')||tiles[0],true);
})().catch(e=>{$('api').textContent='Connection lost';notify(e.message,true)});
