'use strict';

const byId = id => document.getElementById(id);
const nav = byId('navigation');
const menu = document.querySelector('.menu');
const links = [...nav.querySelectorAll('a')];
const sections = links.map(link => document.querySelector(link.hash));

function openMenu(open) {
  menu.setAttribute('aria-expanded', String(open));
  nav.classList.toggle('open', open);
}
menu.addEventListener('click', () => openMenu(!nav.classList.contains('open')));
document.addEventListener('click', event => {
  if (!menu.contains(event.target)) openMenu(false);
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && nav.classList.contains('open')) {
    openMenu(false);
    menu.focus();
  }
});
function highlightSection() {
  const bottom = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2;
  const current = bottom ? sections.length - 1 :
    sections.findLastIndex(section => section.getBoundingClientRect().top <= window.innerHeight * 0.28);
  links.forEach((link, i) => {
    if (i === current) link.setAttribute('aria-current', 'location');
    else link.removeAttribute('aria-current');
  });
}
window.addEventListener('scroll', highlightSection, {passive: true});
window.addEventListener('resize', highlightSection);
highlightSection();

const dialog = byId('demo');
const video = dialog.querySelector('video');
byId('play').addEventListener('click', () => {
  dialog.showModal();
  // Native controls remain available if the browser blocks autoplay.
  video.play().catch(() => {});
});
dialog.querySelector('button').addEventListener('click', () => dialog.close());
dialog.addEventListener('click', event => {
  if (event.target === dialog) dialog.close();
});
dialog.addEventListener('close', () => {
  video.pause();
  video.currentTime = 0;
});

const scene = byId('scene');
const steps = document.querySelectorAll('.steps button');
const layers = ['Radar image', 'Wake segmentation', 'AIS match'];
steps.forEach((button, index) => button.addEventListener('click', () => {
  steps.forEach((step, i) => {
    step.setAttribute('aria-expanded', String(index === i));
    byId(step.getAttribute('aria-controls')).hidden = index !== i;
  });
  scene.dataset.step = index;
  byId('layer-name').textContent = scene.dataset.error && index ? 'Overlay unavailable' : layers[index];
  // In the stacked layout, bring the image into view while keeping the selected step visible.
  const overflow = scene.parentElement.getBoundingClientRect().bottom - innerHeight + 12;
  const room = button.getBoundingClientRect().top - byId('masthead').offsetHeight;
  if (matchMedia('(max-width: 920px)').matches && overflow > 0 && room > 0) {
    window.scrollBy(0, Math.min(overflow, room));
  }
}));

function svg(parent, tag, attributes) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  parent.appendChild(node);
  return node;
}

// The saved preview and the dashboard share a Web Mercator extent.
function drawScene([west, south, east, north], {geometry, properties}) {
  const mercator = lat => Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360));
  const top = mercator(north);
  const height = top - mercator(south);
  const project = ([lon, lat]) => [1000 * (lon - west) / (east - west), 1000 * (top - mercator(lat)) / height];
  const overlay = byId('geometry');
  const polygons = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates;
  for (const rings of polygons) {
    const d = rings.map(ring => 'M' + ring.map(project).join('L') + 'Z').join(' ');
    svg(overlay, 'path', {d, class: 'outline'});
  }
  function mark(parent, [cx, cy], color) {
    svg(parent, 'circle', {cx, cy, r:12, fill:'#051521'});
    svg(parent, 'circle', {cx, cy, r:5, fill:color, stroke:'none'});
  }
  function callout(parent, [x,y], label, offset, width) {
    const px = x + 82, py = y + offset;
    svg(parent, 'path', {d:'M' + x + ' ' + y + ' L' + (px-26) + ' ' + py + ' h26'});
    svg(parent, 'rect', {x:px, y:py-28, width, height:56, rx:9, fill:'#04141ff0', 'stroke-width':2});
    svg(parent, 'text', {x:px+18, y:py+9}).textContent = label;
  }
  const origin = project(properties.origin);
  const pos = project(properties.ais_match.pos);
  callout(svg(overlay, 'g', {class:'origin-label'}), origin, 'Wake origin', 78, 204);
  const ais = svg(overlay, 'g', {class:'ais'});
  svg(ais, 'path', {d:'M' + origin + ' L' + pos, 'stroke-dasharray':'3 3'});
  callout(ais, pos, 'AIS · ' + properties.ais_distance_m + ' m offset', -85, 310);
  mark(overlay, origin, '#51e6db');
  mark(ais, pos, '#76ff98');
}

async function loadScene() {
  const id = '20240811T14_0';
  const [catalog, result] = await Promise.all(['/api/tiles', '/api/tiles/' + id + '/saved'].map(async url => {
    const response = await fetch(url);
    if (!response.ok) throw new Error('Saved scene unavailable');
    return response.json();
  }));
  drawScene(catalog.find(tile => tile.id === id).bounds, result.features[0]);
}
loadScene().catch(() => {
  scene.dataset.error = 'true';
  byId('geometry').replaceChildren();
  if (scene.dataset.step !== '0') byId('layer-name').textContent = 'Overlay unavailable';
});

// Both scores use the same 62 held-out patches. The image viewer is always v2.
const scores = {
  v2: {values:[0.297, 0.240], hits:6, predictions:25},
  v1: {values:[0.010, 0.012], hits:2, predictions:167}
};
const models = document.querySelectorAll('.switch button');
models.forEach(button => button.addEventListener('click', () => {
  models.forEach(option => option.setAttribute('aria-pressed', String(button === option)));
  const {values, hits, predictions} = scores[button.dataset.model];
  document.querySelectorAll('.score').forEach((row, i) => {
    row.querySelector('strong').textContent = values[i].toFixed(3);
    row.querySelector('.track').style.setProperty('--value', values[i] * 100 + '%');
  });
  byId('interpret').textContent = 'Dice measures how closely the predicted pixels overlap the labeled wakes. Of ' +
    predictions + ' wakes predicted by ' + button.dataset.model + ', ' + hits + ' matched a labeled wake, giving ' +
    (values[1] * 100) + '% event precision.';
}));

const examples = [
  ['20230606T14_0', '06 Jun 2023', byId('case-note').textContent],
  ['20241010T01_0', '10 Oct 2024', 'The reference marks a faint wake. The model missed it and returned an empty mask.'],
  ['20230606T14_1', '06 Jun 2023', 'The model traced a line near a bright radar return. The review found no credible wake in this patch.']
];
const cases = document.querySelectorAll('.cases button');
cases.forEach((button, i) => button.addEventListener('click', () => {
  cases.forEach(option => option.setAttribute('aria-pressed', String(button === option)));
  const [id, date, note] = examples[i];
  const base = '/static/examples/' + id;
  document.querySelector('.chip').dataset.example = i;
  byId('sample').src = base + '.webp';
  byId('sample').alt = 'Sentinel-1 test patch, ' + date + ', ' + button.textContent;
  byId('mask').src = base + '.png';
  byId('example-date').textContent = date;
  byId('case-note').textContent = note;
}));
byId('show-labels').addEventListener('change', event => {
  byId('mask').hidden = !event.target.checked;
  document.querySelector('.legend').style.visibility = event.target.checked ? 'visible' : 'hidden';
});
