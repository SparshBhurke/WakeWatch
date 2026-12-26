'use strict';
const $=id=>document.getElementById(id);
const icons={
 upload:'M12 16V3M7 8l5-5 5 5M4 15v5h16v-5',
 file:'M5 3h10l4 4v14H5zM14 3v5h5M9 12h6m-6 4h6',
 pin:'M20 10C20 15 12 22 12 22S4 15 4 10a8 8 0 1 1 16 0 M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
 info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 11v5 M12 7v.5',
 download:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
 down:'m6 9 6 6 6-6',calendar:'M3 5h18v16H3z M3 10h18M8 3v4M16 3v4',
 sat:'m8 9 7 7 4-4-7-7z M14 7l5-5 3 3-5 5M10 11l-5 5 3 3 5-5M3 12a9 9 0 0 0 9 9 M7 12a5 5 0 0 0 5 5',
 layers:'m2 7 10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5',
 scan:'M3 8V4h5 M16 4h5v4 M21 16v4h-5M8 20H3v-4 M2 12h20',
 focus:'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0 M12 1v5M12 18v5M1 12h5M18 12h5M12 12h.1',
 fit:'M4 9V4h5 M15 4h5v5 M20 15v5h-5M9 20H4v-5',
 help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4 3c-1 .4-1 1.1-1 2M12 17h.1',
 right:'m9 6 6 6-6 6', left:'m15 6-6 6 6 6', x:'m6 6 12 12M6 18 18 6',
 image:'M3 4h18v16H3z M3 16l5-5 5 5 4-4 4 4 M16 8a1 1 0 1 0 2 0 1 1 0 1 0-2 0',
 vessel:'m12 2 8 19-8-4-8 4z',wave:'M2 7q2.5-3 5 0t5 0 5 0 5 0M2 12q2.5-3 5 0t5 0 5 0 5 0M2 17q2.5-3 5 0t5 0 5 0 5 0',
 boundary:'M4 8V4h4m8 0h4v4m0 8v4h-4m-8 0H4v-4M4 11v2m16-2v2M11 4h2m-2 16h2',
 compare:'M10 4H4v16h6M14 4h6v16h-6M12 2v20M5 10l4-4M5 16l4-4M7 20l2-2',
 slide:'m8 7-5 5 5 5m8-10 5 5-5 5', plus:'M5 12h14M12 5v14',minus:'M5 12h14',
 expand:'M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6',shrink:'M3 9h6V3m6 0v6h6M3 15h6v6m6 0v-6h6',
 map:'M2 5l6-3 8 3 6-3v17l-6 3-8-3-6 3z M8 2v17M16 5v17',
 search:'M17 10a7 7 0 1 0-14 0 7 7 0 0 0 14 0m-2 5 6 6',
 copy:'M9 8h12v13H9zM5 16H3V3h12v2',check:'m4 12 5 5L20 6',
 history:'M3 12a9 9 0 1 1 3 6.7M2 6v6h6M12 7v5l3 2',
 radio:'M12 10a2 2 0 1 1 0 4 2 2 0 1 1 0-4M8 8a5.7 5.7 0 0 0 0 8m8-8a5.7 5.7 0 0 1 0 8M5 5a10 10 0 0 0 0 14M19 5a10 10 0 0 1 0 14',
 length:'m3 15 12-12 6 6L9 21zM12 6l2 2M9 9l3 3M6 12l2 2',
 compass:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M16 8l-2 6-6 2 2-6z',
 link:'M9 8l3-3a5 5 0 0 1 7 7l-3 3M15 16l-3 3a5 5 0 0 1-7-7l3-3M8 16l8-8',
 arrow:'M5 12h14m-6-6 6 6-6 6'
};
const all = selector => [...document.querySelectorAll(selector)];
function make(tag, text = '', css = '') {
  const el = document.createElement(tag);
  el.className = css;
  el.textContent = text;
  return el;
}
function drawIcon(target, name) {
  target.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + icons[name] + '"/></svg>';
}
function icon(name) {
  const node = make('i');
  drawIcon(node, name);
  return node;
}
for (const el of all('[data-icon]')) drawIcon(el, el.dataset.icon);
const statusMap = {
  matched:['Matched','#62e6ae'], ambiguous:['Ambiguous','#ffbc63'],
  insufficient_data:['Limited data','#afc1d2'], potential_dark_vessel:['Candidate','#ff7788']
};
const count = n => String(n).padStart(2,'0');
const date = t => new Date(t.utc).toLocaleDateString('en-GB',{day:'2-digit',month:'short',year:'numeric',timeZone:'UTC'});
const coord = p => Math.abs(p[1]).toFixed(4)+'° '+(p[1]<0?'S':'N')+'  '+Math.abs(p[0]).toFixed(4)+'° '+(p[0]<0?'W':'E');
const format = (v,u='') => v == null ? 'Unavailable' : v + u;
const cap = v => v ? v[0].toUpperCase() + v.slice(1) : 'Unknown';
const percent = p => Math.round(p.wake_confidence * 100) + '%';
const ll = p => [p[1],p[0]];
const bounds = b => [[b[1],b[0]],[b[3],b[2]]];
const mobile = matchMedia('(max-width: 1040px)');
const map = L.map('map',{zoomControl:false,zoomSnap:.1,zoomDelta:.5,maxZoom:17,minZoom:9,
  maxBounds:[[33.72,-120.37],[34.52,-118.98]],attributionControl:false,zoomAnimation:false});
L.control.scale({position:'bottomright',imperial:false,maxWidth:92}).addTo(map);
L.control.attribution({prefix:false}).addAttribution('Copernicus Sentinel 2024 · NOAA · GSHHG · Leaflet').addTo(map);
const wakes = L.layerGroup(), ships = L.layerGroup();
let tiles = [], tile, result, sar, zone, active = -1, runID = 0, loading = false, view = 'analysis';
let archiveTile, uploadRequest, heat;
const regionalBounds = map.options.maxBounds;
const viewport = document.querySelector('.viewport');

function pairs(el, rows) {
  el.replaceChildren();
  for (const [key,value] of rows) el.append(make('dt',key),make('dd',value));
}
async function get(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    const msg = await response.json().catch(() => ({}));
    throw Error(typeof msg.detail === 'string' ? msg.detail : 'Service unavailable. Please retry.');
  }
  return response.json();
}
function notify(text = '', error = false) {
  $('job').hidden = !text;
  $('job').firstElementChild.textContent = text;
  $('job').classList.toggle('error',error);
  $('dismiss').hidden = !error;
}
$('dismiss').onclick = () => notify();

// Use the same controls in the desktop panels and mobile dialogs.
let drawerHome;
function panelState(id) {
  all('[data-panel]').forEach(b => b.setAttribute('aria-pressed', b.dataset.panel === id));
}
function closePanel() {
  const content = $('sheetContent').firstElementChild;
  if (content) drawerHome.replaceWith(content);
  if ($('sheet').open) $('sheet').close();
  panelState('map');
}
function openPanel(id, peek = false) {
  if (!mobile.matches || id === 'map') return closePanel();
  const panel = $(id);
  if (panel.parentElement !== $('sheetContent')) {
    closePanel();
    drawerHome = document.createComment(id);
    panel.replaceWith(drawerHome);
    $('sheetContent').append(panel);
    $('sheet').setAttribute('aria-label',panel.querySelector('h2').textContent);
    setPeek(peek);
    $('sheet').showModal();
    panelState(id);
  }
  $('sheetContent').scrollTop = 0;
}
all('[data-panel]').forEach(b => b.onclick = () => openPanel(b.dataset.panel));
$('sheet').addEventListener('close', () => {
  if (!$('sheet').open) closePanel();
});
mobile.addEventListener('change', closePanel);
let dragStart;
const grip = document.querySelector('.handle');
function setPeek(on) {
  $('sheet').classList.toggle('peek',on);
  $('sizePanel').hidden = !on && $('sheetContent').firstElementChild !== $('detections');
  $('sizePanel').setAttribute('aria-label',on ? 'Expand evidence' : 'Collapse evidence');
  $('sizePanel').setAttribute('aria-expanded',!on);
}
$('sizePanel').onclick = () => setPeek(!$('sheet').classList.contains('peek'));
grip.onpointerdown = e => {
  if (e.target.closest('button')) return;
  dragStart = e.clientY;
  grip.setPointerCapture(e.pointerId);
};
grip.onpointermove = e => {
  if (dragStart != null) $('sheet').style.translate = '0 ' + Math.max(0,e.clientY-dragStart) + 'px';
};
grip.onpointerup = grip.onpointercancel = e => {
  if (dragStart == null) return;
  const shift = e.clientY - dragStart;
  if (shift > 55) closePanel();
  if (shift < -38) setPeek(false);
  dragStart = null;
  $('sheet').style.translate = '';
};
for (const btn of all('[data-close]')) btn.onclick = () => btn.closest('dialog').close();
for (const dialog of all('dialog')) dialog.addEventListener('click', e => {
  if (e.target !== dialog) return;
  const r = dialog.getBoundingClientRect();
  if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) dialog.close();
});
$('help').onclick = () => $('methods').showModal();

// Keep the base raster in the tile pane. Clip only vector and marker panes
// so panning, zooming and dragging the comparison never resample the image.
function clipLayers() {
  if (!tile) return;
  const split = Number($('split').value);
  $('divider').style.setProperty('--split',split+'%');
  $('split').setAttribute('aria-valuetext',split+'% radar, '+(100-split)+'% analysis');
  const x = map.containerPointToLayerPoint([map.getSize().x * split/100,0]).x;
  const clip = view === 'compare' ? 'polygon('+x+'px -100000px,100000px -100000px,100000px 100000px,'+x+'px 100000px)' : '';
  for (const pane of ['overlayPane','markerPane','tooltipPane']) map.getPane(pane).style.clipPath = clip;
}
function layers() {
  if (!tile) return;
  const radarOnly = view === 'radar';
  for (const [name,layer] of Object.entries({SAR:sar,Heat:heat,Wake:wakes,AIS:ships,Zone:zone})) {
    const visible = radarOnly ? name === 'SAR' : $('show'+name).checked;
    if (layer) visible ? layer.addTo(map) : layer.removeFrom(map);
  }
  const hot = !!heat && !radarOnly && $('showHeat').checked;
  $('heatLegend').hidden = !hot;
  $('heatAction').textContent = hot ? 'Hide wake heatmap' : 'Show wake heatmap';
  $('heatAction').setAttribute('aria-pressed',String(hot));
  const value = Number($('opacity').value);
  sar.setOpacity(radarOnly ? 1 : value/100);
  $('opacity').disabled = !$('showSAR').checked;
  $('opacity').style.setProperty('--value',value+'%');
  $('opacityLabel').textContent = value+'%';
  clipLayers();
}
function setView(next) {
  view = next;
  map.closePopup();
  all('[data-view]').forEach(btn => btn.setAttribute('aria-pressed',btn.dataset.view === view));
  $('divider').hidden = view !== 'compare';
  viewport.dataset.view = view;
  if (view === 'compare') {
    $('showSAR').checked = true;
    $('opacity').value = 100;
    if (!['showWake','showAIS','showZone'].some(id => $(id).checked)) $('showWake').checked = true;
  }
  layers();
}
all('[data-view]').forEach(b => b.onclick = () => setView(b.dataset.view));
$('split').oninput = clipLayers;
const rail = document.querySelector('.rail');
function dragSplit(e) {
  const rect = viewport.getBoundingClientRect();
  $('split').value = Math.round(100 * (e.clientX-rect.left) / rect.width);
  clipLayers();
}
rail.onpointerdown = e => {rail.setPointerCapture(e.pointerId);dragSplit(e)};
rail.onpointermove = e => {if (rail.hasPointerCapture(e.pointerId)) dragSplit(e)};
$('reset').onclick = () => {
  all('#layers input[type=checkbox]').forEach(input => input.checked = input.id !== 'showHeat');
  $('opacity').value = 100;
  $('split').value = 40;
  setView('analysis');
  select(active);
};
for (const input of all('#layers input')) input.oninput = () => {
  if (view === 'radar' || (view === 'compare' && ['showSAR','opacity'].includes(input.id))) setView('analysis');
  else layers();
  if (input.id === 'showAIS') select(active);
};
let fitted = true;
function fit() {
  if (!tile) return;
  const size = map.getSize();
  const vertical = size.y < 420 ? 16 : size.y < 560 ? 44 : 63;
  const side = size.x < 580 ? 8 : 28;
  map.fitBounds(bounds(tile.bounds),{paddingTopLeft:[side,vertical+5],paddingBottomRight:[side,vertical],animate:false});
  fitted = true;
}
map.on('dragstart zoomstart',() => fitted = false);
map.on('move',clipLayers);
map.on('moveend', () => {
  const c = map.getCenter();
  $('coords').textContent = coord([c.lng,c.lat]);
  $('plus').disabled = map.getZoom() >= map.getMaxZoom();
  $('minus').disabled = map.getZoom() <= map.getMinZoom();
});
new ResizeObserver(() => {
  const shouldFit = fitted;
  map.invalidateSize({animate:false});
  if (shouldFit) fit();
  clipLayers();
}).observe(viewport);
$('fit').onclick = fit;
$('plus').onclick = () => map.zoomIn(.5);
$('minus').onclick = () => map.zoomOut(.5);
function expand(enabled) {
  document.body.classList.toggle('expanded',enabled);
  for (const outside of all('header,main>aside,.mobile-bar,.mobile-nav')) outside.inert = enabled;
  $('expand').setAttribute('aria-pressed',enabled);
  $('expand').title = enabled ? 'Exit expanded map' : 'Expand map';
  $('expand').setAttribute('aria-label',$('expand').title);
  drawIcon($('expand').firstElementChild,enabled?'shrink':'expand');
}
$('expand').onclick = () => expand(!document.body.classList.contains('expanded'));
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && !document.querySelector('dialog[open]')) expand(false);
});
$('position').onclick = async () => {
  const center = map.getCenter();
  const value = center.lat.toFixed(6)+', '+center.lng.toFixed(6);
  try {
    await navigator.clipboard.writeText(value);
    drawIcon($('position').lastElementChild,'check');
    setTimeout(() => drawIcon($('position').lastElementChild,'copy'),1600);
  } catch {
    window.prompt('Copy map center coordinates',value);
  }
};

// Group overlapping AIS symbols in screen space without changing the association data.
let positions = [];
function renderBoats(tracks) {
  positions = tracks;
  ships.clearLayers();
  const clusters = [];
  for (const a of tracks) {
    const xy = map.latLngToLayerPoint(ll(a.pos));
    const group = clusters.find(c => c.xy.distanceTo(xy) < 33);
    if (group) group.tracks.push(a);
    else clusters.push({xy,tracks:[a]});
  }
  for (const group of clusters) {
    if (group.tracks.length > 1) {
      const total = group.tracks.length;
      const extent = L.latLngBounds(group.tracks.map(t => ll(t.pos)));
      const cluster = L.marker(extent.getCenter(),{title:total+' AIS vessels',
        icon:L.divIcon({className:'cluster',html:String(total),iconSize:[33,33]})});
      if (map.getZoom() < map.getMaxZoom()) {
        cluster.on('click', () => map.setView(extent.getCenter(),Math.min(map.getZoom()+2,map.getMaxZoom())));
      } else {
        const list = make('div',total+' AIS vessels','popup group');
        for (const t of group.tracks) list.append(make('p',t.mmsi+' · '+format(t.speed,' kn')+' · '+format(t.length,' m')));
        cluster.bindPopup(list,{minWidth:205});
      }
      cluster.addTo(ships);
      continue;
    }
    const a = group.tracks[0];
    const symbol = make('div','','vessel');
    if (a.course == null) symbol.classList.add('unknown');
    else symbol.style.transform = 'rotate('+Number(a.course)+'deg)';
    const marker = L.marker(ll(a.pos),{icon:L.divIcon({className:'boat',html:symbol,iconSize:[32,32]}),
      title:'AIS '+a.mmsi, alt:'AIS vessel '+a.mmsi});
    const body = make('div','AIS · '+a.mmsi,'popup');
    const rows = make('dl');
    pairs(rows,[['Speed',format(a.speed,' kn')],['Course',format(a.course==null?null:Math.round(a.course),'°')],['Length',format(a.length,' m')]]);
    body.append(rows);
    marker.bindPopup(body,{minWidth:165,autoPanPadding:[48,68]}).addTo(ships);
  }
}
map.on('zoomend', () => {
  if (positions.length > 1) renderBoats(positions);
});
function inspect(p) {
  closePanel();
  $('showWake').checked = true;
  setView('analysis');
  map.setView(ll(p.origin),Math.max(15,map.getZoom()),{animate:false});
  fitted = false;
}
function detail() {
  const el = $('detail');
  el.replaceChildren();
  if (active < 0) {
    const empty = make('div','','sideblock empty');
    empty.append(icon('scan'),make('h3',result?'No wakes detected':'No results yet'));
    const q = result?.quality;
    const reason = q?.rejected?.origin
      ? 'A trail lacked a reliable vessel origin and enough independent evidence. Check the heatmap for possible streaks.'
      : q?.above_threshold===0 ? 'All pixel scores were below the model cutoff.'
      : 'No trail passed the model and geometry checks. Vessels may still be present.';
    empty.append(make('p',result?reason:'Run inference or load the saved result for this scene.'));
    if (result) {
      const total = result.ais.length;
      empty.append(make('p',result.ais_available ? total+' AIS position'+(total===1?'':'s')+' in the tile.' : 'AIS data unavailable for this acquisition.'));
      const browse = make('button','Browse scenes with wakes','outline');
      browse.onclick = () => openPicker(true);
      empty.append(browse);
    }
    el.append(empty);
    return;
  }
  const p = result.features[active].properties;
  const [label,color] = statusMap[p.classification];
  const metrics = make('div','','sideblock measure');
  const heading = make('h3','Wake measurements');
  const grid = make('div','','metric-grid');
  const directed = p.heading_deg != null;
  for (const [glyph,title,value] of [
    ['length','Visible length',p.wake_length_m.toLocaleString('en-US')+' m'],
    ['compass',directed?'Heading':'Axis',format(p.heading_deg ?? p.axis_deg,'°')]
  ]) {
    const metric = make('div'), name = make('span',title);
    name.prepend(icon(glyph));
    metric.append(name,make('strong',value));
    grid.append(metric);
  }
  const rows = make('dl');
  pairs(rows,[['Est. speed',format(p.speed_estimate_kn,' kn')],['Est. size',format(p.size_class)],
    ['Sanctuary',p.boundary_uncertain?'Near boundary':p.inside_sanctuary?'Inside':'Outside']]);
  const zoom = make('button','Inspect origin','inspect');
  zoom.prepend(icon('focus'));
  zoom.append(icon('arrow'));
  zoom.title = coord(p.origin);
  zoom.onclick = () => inspect(p);
  metrics.append(heading,grid,rows,zoom);

  const evidence = make('div','','sideblock evidence');
  evidence.style.setProperty('--status',color);
  const title = make('h3','AIS association');
  title.prepend(icon('radio'));
  const match = p.ais_match;
  const note = make('div','','reason');
  note.append(make('strong',match ? label+' · '+p.ais_distance_m+' m offset' : label),make('p',p.reason));
  const ais = make('dl');
  const items = match ? [['MMSI',match.mmsi],['Reported speed',format(match.speed,' kn')],['Reported length',format(match.length,' m')]]
    : [['Continuous tracks',p.nearby_tracks],['Historical days',p.history_days]];
  pairs(ais,[...items,['AIS coverage',cap(p.ais_coverage)]]);
  evidence.append(title,note,ais);
  el.append(metrics,evidence);
}
function select(idx, pan = false) {
  active = idx;
  wakes.clearLayers();
  [...$('results').children].forEach((el,i) => el.setAttribute('aria-pressed',i === idx));
  for (const [i,f] of (result?.features || []).entries()) {
    const p = f.properties, color = statusMap[p.classification][1];
    const chosen = i === idx;
    const polygon = L.geoJSON(f,{style:{color:'#67fff4',weight:chosen ? 2.6 : 1.9,
      fillOpacity:chosen ? .27 : .13,dashArray:chosen ? null : '5 3',className:'wake-outline'}});
    const pick = () => {
      select(i);
      if (mobile.matches) openPanel('detections',true);
      else {
        $('results').children[i].scrollIntoView({block:'nearest'});
        document.querySelector('.right').scrollTop = 0;
      }
    };
    polygon.on('click',pick).addTo(wakes);
    if (p.ais_match && $('showAIS').checked) {
      L.polyline([ll(p.origin),ll(p.ais_match.pos)],{weight:2.5,color,dashArray:'3 4',interactive:false}).addTo(wakes);
    }
    L.circleMarker(ll(p.origin),{radius:5,color:'#041822',weight:2,fill:true,fillColor:color,fillOpacity:1}).on('click',pick).addTo(wakes);
    const markerLabel = 'Wake '+count(i+1);
    const tag = make('div',markerLabel,'beacon'+(chosen?' selected':''));
    tag.style.setProperty('--dot',color);
    tag.prepend(make('span'));
    const flip = (p.origin[0]-tile.bounds[0])/(tile.bounds[2]-tile.bounds[0]) > .7;
    // Stagger callouts for paired wakes, including at the smallest overview zoom.
    const above = result.features.length > 1 && i === 0;
    const mapIcon = L.divIcon({className:'label-anchor'+(flip?' flip':'')+(above?' above':''),html:tag,iconSize:[88,32],
      iconAnchor:[flip?116:-28,above?54:-22]});
    L.marker(ll(p.origin),{title:markerLabel,alt:markerLabel,zIndexOffset:chosen?1200:500,icon:mapIcon})
      .on('click',pick).addTo(wakes);
    if (chosen && pan) map.panInside(ll(p.origin),{padding:[120,100],animate:false});
  }
  detail();
}
$('heatAction').onclick = () => {
  $('showHeat').checked = view === 'radar' || !$('showHeat').checked;
  setView(view === 'radar' ? 'analysis' : view);
  if (mobile.matches) closePanel();
};
function showQuality(data) {
  heat?.remove();
  heat = null;
  const q = data?.quality;
  $('heatControl').hidden = $('heatAction').hidden = !data?.heatmap;
  $('showHeat').checked = false;
  $('inputQuality').hidden = !q;
  $('modelName').textContent = q && q.reason !== 'dual' ? 'Mumbai VV v1' : 'U-Net v1';
  if (data?.heatmap) {
    heat = L.imageOverlay('data:image/webp;base64,'+data.heatmap,bounds(data.bounds),
      {className:'wake-heat',interactive:false,zIndex:0});
    delete data.heatmap;
  }
  layers();
  if (!q) return;
  const pct = fraction => (100*fraction).toFixed(2)+'%';
  const reasons = {missing_vh:'No usable VH',sparse_vh:'VH coverage below 90%',weak_vh:'VH below the training range',dual:'VV + VH'};
  $('bandMode').textContent = q.reason==='dual' ? 'Dual polarization · U-Net v1' : 'VV only · Experimental';
  $('qualitySummary').textContent = reasons[q.reason]+' · '+pct(q.analyzed_pixels/q.grid_pixels)+' of the grid analyzed.';
  const rows = [
    ['Product',({rtc:'Planetary RTC',auto:'Auto',copernicus:'Copernicus Raw',gee:'Earth Engine GRD'})[q.product]],
    ['Source VV usable',pct(q.vv_pixels/q.pixels)],
    ['Source VH usable',pct(q.vh_pixels/q.pixels)],
    ['Both bands usable',pct(q.paired_pixels/q.pixels)],
    ['VH below training floor',q.vh_below_floor_fraction == null ? 'N/A' : pct(q.vh_below_floor_fraction)],
    ['Grid excluded',pct(1-q.analyzed_pixels/q.grid_pixels)],
    ['VH median fills',q.vh_filled_pixels.toLocaleString()],
    ['Scaling',q.normalization==='dual_release'?'Release':'Window 1–99%'],
    ['Peak pixel score',q.peak_score.toFixed(3)],
    ['Cutoff',data.threshold.toFixed(2)],
    ['Pixels at cutoff or above',q.above_threshold.toLocaleString()]
  ];
  const reasonsRejected = {small:'Small patches',short:'Short trails',shape:'Broad patches',line:'No consistent line',
    origin:'Weak origin evidence',contrast:'Weak contrast',edge:'Origin off grid',polygon:'Invalid outline'};
  if (q.components != null) rows.push(['Connected patches',q.components]);
  for (const [key,n] of Object.entries(q.rejected||{})) rows.push([reasonsRejected[key]+' rejected',n]);
  $('qualityStats').replaceChildren(...rows.map(([key,value]) => {
    const row = make('div');
    row.append(make('span',key),make('b',value));
    return row;
  }),make('p','Scores are uncalibrated. Polygons also require a plausible trail shape.'));
}
function show(data) {
  result = data;
  showQuality(data);
  const features = data?.features || [];
  $('export').disabled = !data;
  $('mode').textContent = data?.mode === 'saved' ? 'Saved run' : data ? 'Live run' : 'No run';
  $('mobileTile').textContent = (data?.upload ? 'Upload' : 'Tile '+count(tiles.indexOf(tile)+1))+' · '+$('mode').textContent;
  $('uploadStatus').hidden = !data?.upload;
  if (data?.upload) {
    const tracks = data.upload;
    $('uploadStatus').textContent = (tracks.reports
      ? tracks.reports+' CSV '+(tracks.reports===1?'fix':'fixes')+' · '+tracks.in_view+' AIS '+(tracks.in_view===1?'position':'positions')+' in view.'
      : 'Radar only. No AIS file supplied.') + (data.grid && !data.grid.coast_mask ? ' Outside the pilot area, land is unmasked.' : '');
  }
  $('mode').classList.toggle('live',data?.mode === 'live');
  $('count').textContent = count(features.length);
  $('results').replaceChildren();
  features.forEach(({properties:p},i) => {
    const [status,color] = statusMap[p.classification];
    const b = make('button','','result');
    b.style.setProperty('--status',color);
    const line = make('span','','line');
    const label = make('span',status,'status');
    line.append(icon('wave'),make('strong','Wake '+count(i+1)),label);
    const score = make('span','','score');
    const track = make('span','','track');
    track.style.setProperty('--score',percent(p));
    score.append(make('span','Model score'),track,make('b',percent(p)));
    b.append(line,score);
    b.onclick = () => {
      $('showWake').checked = true;
      setView('analysis');
      select(i,true);
      if (mobile.matches) $('sheetContent').scrollTop = 0;
    };
    $('results').append(b);
  });
  if (data) renderBoats(data.ais);
  select(features.length ? 0 : -1);
  $('stats').replaceChildren();
  for (const [k,label] of [['all','Wakes'],['matched','Matched'],['ambiguous','Ambiguous'],['potential_dark_vessel','Candidates'],['insufficient_data','Limited']]) {
    const value = features.filter(f => k === 'all' || f.properties.classification === k).length;
    const stat = make('button');
    stat.disabled = !data || !value;
    stat.title = k === 'potential_dark_vessel' ? 'Candidate alerts are disabled pending validation' : label;
    stat.style.setProperty('--dot',statusMap[k]?.[1] || '#51e6db');
    stat.append(make('strong',data ? count(value) : '–'),make('span',label));
    stat.onclick = () => {
      const index = features.findIndex(f => k === 'all' || f.properties.classification === k);
      $('results').children[index].click();
      if (mobile.matches) openPanel('detections');
      else $('results').children[index].focus();
    };
    $('stats').append(stat);
  }
}

// Keep saved and live results distinct, and discard stale replies after navigation.
function setLoading(value) {
  loading = value;
  for (const id of ['infer','mobileRun']) {
    $(id).disabled = value;
    $(id).querySelector('span').textContent = value ? 'Analyzing…' : uploadRequest?.catalog_id ? 'Rematch AIS' : 'Run inference';
    $(id).classList.toggle('busy', value);
  }
  for (const id of ['choose','mobileChoose','prev','next','openUpload','returnCatalog']) $(id).disabled = value;
  $('saved').disabled = value || !tile.saved;
  $('saved').hidden = !tile.saved || result?.mode === 'saved' || !!uploadRequest;
}
async function saved() {
  const key = ++runID;
  try {
    const r = await get('/api/tiles/'+tile.id+'/saved');
    if (key === runID) {
      show(r);
      notify();
      $('saved').hidden = true;
    }
  } catch (e) {
    if (key === runID) notify(e.message,true);
  }
}
function displayTile(next) {
  tile = next;
  const custom = tile.id === 'upload';
  map.setMaxBounds(custom ? null : regionalBounds);
  $('locationType').textContent = custom ? 'Uploaded window' : 'Study area';
  $('locationName').textContent = custom ? 'Sentinel-1' : 'Channel Islands';
  $('locationInfo').textContent = custom ? coord(tile.center) : 'California, USA';
  $('returnCatalog').hidden = !uploadRequest;
  notify();
  renderBoats([]);
  $('thumb').src = tile.preview;
  $('date').textContent = $('mobileDate').textContent = date(tile);
  const number = 'Tile '+count(tiles.indexOf(tile)+1);
  $('tilenum').textContent = custom ? 'My GeoTIFF' : number+' of '+tiles.length;
  pairs($('metadata'),[['Satellite',custom?'Sentinel-1':'Sentinel-1A'],['Acquired',tile.utc.slice(11,19)+' UTC'],
    ['Orbit',cap(tile.orbit)],custom ? ['Analysis grid',tile.shape[1]+' × '+tile.shape[0]] : ['Incidence',format(tile.incidence_deg,'°')],['Pixel spacing','10 m']]);
  sar?.remove();
  sar = L.imageOverlay(tile.preview,bounds(tile.bounds),{pane:'tilePane',zIndex:4,className:'scene-raster'});
  fit();
  setView('analysis');
}
async function change(next, updateUrl = true) {
  if (loading) return;
  closePanel();
  const key = ++runID;
  archiveTile = next;
  uploadRequest = null;
  if (updateUrl) {
    const url = new URL(location.href);
    url.searchParams.set('tile',next.id);
    history.replaceState(null,'',url);
  }
  displayTile(next);
  show(null);
  setLoading(false);
  if (tile.saved) return saved();
  try {
    const data = await get('/api/tiles/'+tile.id+'/ais');
    if (key === runID) renderBoats(data.ais);
  } catch (e) {
    if (key === runID) notify(e.message,true);
  }
}
async function run(upload = null) {
  if (loading || !tile) return;
  closePanel();
  const key = ++runID, start = Date.now();
  setLoading(true);
  let phase = upload?.catalog_id ? 'Cross-checking AIS tracks' : 'Connecting to inference service';
  const tick = () => notify(phase+' · '+Math.floor((Date.now()-start)/1000)+' s');
  const timer = setInterval(tick,1000);
  const timeout = new AbortController();
  const limit = setTimeout(() => timeout.abort(),185000);
  tick();
  try {
    const job = await get(upload ? '/api/uploads' : '/api/infer',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify(upload ?? {tile_id:tile.id}),signal:timeout.signal});
    while (key === runID) {
      await new Promise(r => setTimeout(r,2000));
      const data = await get('/api/jobs/'+job.job_id,{signal:timeout.signal});
      if (data.stage === 'completed') {
        if (upload) {
          uploadRequest = upload;
          const fc = data.result;
          let next = archiveTile;
          if (upload.radar) {
            const [w,s,e,n] = fc.bounds;
            next = {id:'upload',utc:fc.utc,bounds:fc.bounds,center:[(w+e)/2,(s+n)/2],
              orbit:fc.grid.orbit,shape:fc.grid.shape,preview:'data:image/webp;base64,'+fc.preview};
            delete fc.preview;
          }
          history.replaceState(null,'',location.pathname);
          displayTile(next);
          $('reset').click();
        }
        show(data.result);
        setView('analysis');
        notify();
        if (upload && mobile.matches) openPanel('detections',true);
        return;
      }
      if (data.stage === 'failed') throw Error(data.error);
      phase = ({connecting:'Connecting to inference service',queued:upload?.radar ? 'Analyzing radar window' : 'Waiting for inference',analyzing:'Analyzing satellite imagery',matching:'Cross-checking AIS tracks'})[data.stage] || phase;
      tick();
    }
  } catch (e) {
    const message = timeout.signal.aborted ? 'Run timed out. Retry when ready.' : e.message;
    notify(upload ? 'Upload failed. '+message.replace('Retry or open a saved run.', 'Reopen Upload to retry.') : message,true);
  } finally {
    clearInterval(timer);
    clearTimeout(limit);
    setLoading(false);
  }
}
$('infer').onclick = $('mobileRun').onclick = () => run(uploadRequest);
$('returnCatalog').onclick = () => change(archiveTile);
$('saved').onclick = saved;
for (const [id,step] of [['prev',-1],['next',1]]) {
  $(id).onclick = () => change(tiles[(tiles.indexOf(archiveTile)+step+tiles.length)%tiles.length]);
}
function renderCatalog() {
  $('catalog').replaceChildren();
  const term = $('search').value.trim().toLowerCase();
  for (const [i,t] of tiles.entries()) {
    if ($('withWakes').checked && !t.saved_count) continue;
    if ($('orbit').value && t.orbit !== $('orbit').value) continue;
    const number = 'Tile '+count(i+1);
    if (![t.id,date(t),t.utc,number].join(' ').toLowerCase().includes(term)) continue;
    const b = make('button','',t === tile ? 'current' : ''), img = make('img');
    img.src = t.preview;
    img.alt = '';
    img.loading = 'lazy';
    const label = make('span',date(t));
    label.append(make('small',number+' · '+t.utc.slice(11,16)+' UTC'));
    label.append(make('small',t.saved_count ? t.saved_count+' saved '+(t.saved_count===1?'wake':'wakes') : cap(t.orbit),t.saved_count?'accent':''));
    b.append(img,label);
    if (t === tile) {
      b.append(icon('check'));
      b.setAttribute('aria-current','true');
    }
    b.onclick = () => {
      $('picker').close();
      change(t);
    };
    $('catalog').append(b);
  }
  const total = $('catalog').childElementCount;
  $('filtered').textContent = total+' of '+tiles.length+' scenes';
  if (!total) $('catalog').append(make('p','No scenes found. Try another date or clear the filters.','empty'));
}
function resetFilters(positives = false) {
  $('search').value = $('orbit').value = '';
  $('withWakes').checked = positives;
  renderCatalog();
}
function openPicker(positives = false) {
  if (loading || !tiles.length) return;
  closePanel();
  resetFilters(positives);
  $('picker').showModal();
  $('catalog').querySelector('.current')?.scrollIntoView({block:'nearest'});
}
$('choose').onclick = $('mobileChoose').onclick = () => openPicker();
for (const el of ['search','orbit','withWakes']) $(el).oninput = renderCatalog;
$('clearFilters').onclick = () => resetFilters();
$('export').onclick = () => {
  if (!result) return;
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/geo+json'}));
  a.download = 'wakewatch-'+tile.id+'-'+result.mode+'.geojson';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href),1000);
};
(async () => {
  const [data,boundary,chart] = await Promise.all([get('/api/tiles'),get('/api/sanctuary'),get('/preview/chart.json')]);
  tiles = data;
  L.imageOverlay('/preview/chart.webp',bounds(chart),{pane:'tilePane',zIndex:1}).addTo(map);
  zone = L.geoJSON(boundary,{style:{color:'#baadff',weight:2.2,dashArray:'8 6',fillOpacity:.045},interactive:false});
  $('api').textContent = 'API connected';
  $('api').classList.add('connected');
  const requested = new URLSearchParams(location.search).get('tile');
  await change(tiles.find(t => t.id === requested) || tiles.find(t => t.id === '20240811T14_0') || tiles[0],false);
})().catch(e => {
  $('api').textContent = 'Connection lost';
  $('api').classList.remove('connected');
  notify(e.message,true);
});
