import { timeText, total } from './workouts.mjs';
export const $ = (id) => document.getElementById(id);
export const esc = (v) =>
  String(v ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
export const sec = (s) =>
  s >= 3600
    ? Math.floor(s / 3600) +
      ' h' +
      (Math.round((s % 3600) / 60) ? ' ' + Math.round((s % 3600) / 60) + ' min' : '')
    : s >= 60
      ? Math.round(s / 60) + ' min'
      : Math.round(s) + ' s';
export const km = (m) => (m / 1000).toFixed(m < 1000 ? 2 : 1);
export const num = (x) => (Number.isFinite(x) ? Math.round(x) : '–');
export const modes = { guided: 'Flat road', erg: 'ERG', terrain: 'Terrain', observe: 'Sensors only' };
// What a course's picture says in its corner. The others have a Swiss cross.
export const themes = { aurora: 'Fantasy', custom: 'Your GPX', lanzarote: 'Canary Islands' };
const paths = {
  bluetooth: 'm7 7 10 10-5 5V2l5 5L7 17',
  clock: 'M22 12A10 10 0 1 1 2 12a10 10 0 0 1 20 0ZM12 6v6l4 2',
  bolt: 'M13 2 4 14h7l-1 8L20 9h-7Z',
  arrow: 'M3 12h17m-7-7 7 7-7 7',
  back: 'M21 12H4m7-7-7 7 7 7',
  down: 'm6 9 6 6 6-6',
  up: 'm6 15 6-6 6 6',
  next: 'm9 5 7 7-7 7',
  close: 'M5 5l14 14M19 5 5 19',
  check: 'm4 12 5 5L20 6',
  heart:
    'M20.8 4.9a5.5 5.5 0 0 0-7.8 0l-1 1-1-1a5.5 5.5 0 0 0-7.8 7.8l1 1L12 21l7.8-7.3 1-1a5.5 5.5 0 0 0 0-7.8Z',
  mountain: 'M1 20 9 5l6 10 3-6 5 11ZM6 11l3 2 2-2 3 2',
  map: 'm3 5 6-2 6 2 6-2v16l-6 2-6-2-6 2Zm6-2v16m6-14v16',
  route:
    'M7 6a2.5 2.5 0 1 0-5 0 2.5 2.5 0 1 0 5 0Zm0 0h10a3 3 0 0 1 0 6H7a3 3 0 0 0 0 6h10m5 0a2.5 2.5 0 1 0-5 0 2.5 2.5 0 1 0 5 0Z',
  bike: 'M10 16a4 4 0 1 1-8 0 4 4 0 1 1 8 0Zm12 0a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM6 16l4-8h6l2 8M8 8h4m1-4h3l1 4',
  play: 'M6 4.5v15L19 12Z',
  pause: 'M7 5h3v14H7zM15 5h3v14h-3Z',
  stop: 'M5 5h14v14H5Z',
  skip: 'm4 5 11 7-11 7ZM19 5v14',
  minus: 'M4 12h16',
  plus: 'M4 12h16M12 4v16',
  phone: 'M7 2h10q2 0 2 2v16q0 2-2 2H7q-2 0-2-2V4q0-2 2-2Zm4 17h2',
  screen: 'M3 4h18v13H3zM7 21h10m-5 0v-4',
  full: 'M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6',
  audio: 'M3 9h4l5-5v16l-5-5H3Zm13 0a5 5 0 0 1 0 6m3-10a10 10 0 0 1 0 14',
  mute: 'M3 9h4l5-5v16l-5-5H3Zm13 0 6 6m0-6-6 6',
  settings:
    'M3 6h5m5 0h8M3 12h10m5 0h3M3 18h3m5 0h10M13 6a2.5 2.5 0 1 0-5 0 2.5 2.5 0 1 0 5 0Zm5 6a2.5 2.5 0 1 0-5 0 2.5 2.5 0 1 0 5 0Zm-7 6a2.5 2.5 0 1 0-5 0 2.5 2.5 0 1 0 5 0Z',
  bars: 'M3 5h5v5h8V5h5m-9 5v10M6 5l-2 8m14-8 2 8M4 13h3m13 0h-3',
  download: 'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  upload: 'M12 16V4m-5 5 5-5 5 5M4 15v5h16v-5',
  flag: 'M5 22V3c5-4 9 4 15 0v11c-6 4-10-4-15 0',
  trash: 'M3 6h18M9 6V3h6v3m4 0-1 15H6L5 6m5 4v7m4-7v7',
  info: 'M22 12A10 10 0 1 1 2 12a10 10 0 0 1 20 0ZM12 11v6M12 7v.25',
  calendar: 'M3 5h18v16H3ZM3 10h18M8 3v4m8-4v4',
  chart: 'M4 20v-7h4v7m0-11h4v11m0-15h4v15m0-9h4v9',
  compass: 'M22 12A10 10 0 1 1 2 12a10 10 0 0 1 20 0Zm-6-4-2 6-6 2 2-6Z',
  refresh: 'M21 5v6h-6M3 19v-6h6M4 9a8 8 0 0 1 14-3l3 5M3 13l3 5a8 8 0 0 0 14-3',
  edit: 'm3 16 13-13 5 5-13 13H3ZM13 6l5 5',
  save: 'M4 3h12l5 5v13H4ZM8 3v6h8V3M8 21v-8h9v8',
  focus: 'M8 7h8v10H8ZM3 8V3h5m8 0h5v5M3 16v5h5m8 0h5v-5',
  camera: 'M3 7h4l2-3h6l2 3h4v13H3Zm12.5 6a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0Z',
};
export const icon = (name, size = 19) =>
  '<svg aria-hidden="true" width="' +
  size +
  '" height="' +
  size +
  '" viewBox="0 0 24 24" fill="' +
  (['play', 'pause', 'stop'].includes(name) ? 'currentColor' : 'none') +
  '" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="' +
  paths[name] +
  '"/></svg>';
export const button = (a, label, cls = '', extra = '') =>
  '<button type="button" class="' +
  cls +
  '" data-action="' +
  a +
  '" ' +
  extra +
  '>' +
  label +
  '</button>';
export const tool = (a, shape, title, cls = '') =>
  button(
    a,
    icon(shape, 21),
    'tool ' + cls,
    'title="' + esc(title) + '" aria-label="' + esc(title) + '"',
  );
export const mark = () =>
  '<img class="mark" src="./mark.svg" alt=""><span class="wordmark">Viro</span>';
// Spain asks for exactly this sentence (routes/SOURCES.md): the first product gives the profile, the second the landscape.
export const SPAIN = 'Obra derivada de MDT05-cob1 2008-2015 y MDT02-cob2 2015-2021 CC-BY 4.0 scne.es';
const CANARY = 'Gobierno de Canarias';
const link = (url, text) => '<a target="_blank" rel="noopener" href="' + url + '">' + text + '</a>';
export function routeCredit(r) {
  if (r.id === 'aurora' || r.id === 'custom') return esc(r.source);
  return (
    'Roads © ' +
    link('https://www.openstreetmap.org/copyright', 'OpenStreetMap contributors') +
    ' (ODbL) via BRouter · ' +
    (r.id === 'lanzarote'
      ? 'Elevation: ' +
        link('https://www.scne.es/', SPAIN) +
        ' · Landscape: Fuente: ' +
        link('https://datos.canarias.es/', CANARY)
      : 'Elevation and landscape: © ' + link('https://www.swisstopo.admin.ch/en/height-model-swissalti3d', 'swisstopo')) +
    ' · ' +
    link('./credits.txt', 'Credits')
  );
}
// The same on the ride screen, in short.
export const liveCredit = (r) =>
  r.id === 'aurora'
    ? 'Aurora Valley · Viro'
    : r.id === 'custom'
      ? 'Local GPX · Viro'
      : '© OpenStreetMap contributors · ' + (r.id === 'lanzarote' ? SPAIN + ' · Fuente: ' + CANARY : '©swisstopo');
export function profile(r, interactive = false) {
  return (
    '<svg class="profile" viewBox="0 0 500 57" preserveAspectRatio="none" aria-label="Elevation profile" role="img"><path fill="currentColor" opacity=".17" d="' +
    r.heights +
    ' L500 57H0Z"/><path fill="none" stroke="currentColor" vector-effect="non-scaling-stroke" stroke-width="1.8" d="' +
    r.heights +
    '"/>' +
    (interactive ? '<path id="profileGhost" d="M0 0V57" hidden/><path id="profileMark" stroke="#ff6436" stroke-width="4" d="M0 0V57"/>' : '') +
    '</svg>'
  );
}
/** The course from above. Real roads lie on an aerial picture that covers the same box (tools/survey/maps.py). */
export function miniMap(r, interactive = false) {
  const line = (color, width) =>
    '<path d="' + r.path + '" stroke="' + color + '" stroke-width="' + width + '" fill="none" stroke-linecap="round" stroke-linejoin="round"/>';
  const photo = r.surveyed;
  return (
    '<svg class="course-map' +
    (photo ? ' photo' : '') +
    '" viewBox="0 0 240 140" aria-label="Course ' +
    (photo ? 'on an aerial photo' : 'shape') +
    '" role="img">' +
    (photo ? '<image href="./art/map-' + r.id + '.webp" width="240" height="140"/>' + line('#0d1f26', 5.2) + line('#fff', 2.8) : line('currentColor', 5)) +
    '<circle fill="#fff" stroke="' +
    (photo ? '#0d1f26' : 'currentColor') +
    '" stroke-width="' +
    (photo ? 2.4 : 4) +
    '" r="' +
    (photo ? 5 : 6) +
    '" cx="' +
    r.map[0][0] +
    '" cy="' +
    r.map[0][1] +
    '"/>' +
    (interactive ? '<circle id="mapGhost" r="6" hidden/><circle id="mapDot" r="7" stroke="white" stroke-width="3" fill="#ff562b"/>' : '') +
    '</svg>'
  );
}
export function blocks(p, live = false) {
  const seconds = total(p);
  if (!seconds) return '';
  const max = Math.max(100, ...p.steps.map((s) => Math.max(s.from, s.to))) * 1.12;
  let q = 0;
  const shapes = p.steps
    .map((s, i) => {
      const x = (q / seconds) * 600;
      q += s.seconds;
      const end = (q / seconds) * 600,
        w = end - x,
        gap = Math.min(live ? 1.5 : 3, w * 0.12);
      const y = (v) => 66 - Math.max(5, (v / max) * 65);
      const fill = s.free
        ? '#78a6b5'
        : s.to > s.from
          ? '#ff9a56'
          : s.to < s.from
            ? '#64bfc2'
            : s.from / max > 0.74
              ? '#ee522d'
              : '#328f9c';
      return (
        '<path d="M' +
        x +
        ' 66V' +
        y(s.from) +
        'L' +
        (end - gap) +
        ' ' +
        y(s.to) +
        'V66Z" fill="' +
        fill +
        '"><title>' +
        esc(s.label) +
        ' · ' +
        sec(s.seconds) +
        ' · ' +
        watts(s) +
        '</title></path>'
      );
    })
    .join('');
  return (
    '<svg class="blocks" viewBox="0 0 600 68" preserveAspectRatio="none" aria-label="Workout intensity by time" role="img">' +
    shapes +
    (live
      ? '<path id="powerTrace" fill="none" stroke="#fff" vector-effect="non-scaling-stroke" stroke-width="1.5"/><path id="blockMark" stroke="#fff" stroke-width="3" d="M0 0V68"/>'
      : '') +
    '</svg>'
  );
}
export const watts = (s) =>
  s.free ? 'Free' : s.from === s.to ? s.from + ' W' : s.from + ' → ' + s.to + ' W';
export function modal(title, content, cls = '') {
  const el = $('sheet');
  if (el.contains($('toast'))) document.body.append($('toast'));
  el.className = cls;
  el.innerHTML =
    '<div class="dialog-head"><h2 id="dialogTitle">' +
    esc(title) +
    '</h2>' +
    tool('close', 'close', 'Close') +
    '</div><div class="dialog-body">' +
    content +
    '</div>';
  if (!el.open) el.showModal();
  el.scrollTop = 0;
}
export const close = () => {
  if ($('sheet').open) $('sheet').close();
};
let toastTimer;
export function toast(text, ms = 4200) {
  const t = $('toast');
  if ($('sheet').open) $('sheet').append(t);
  else document.body.append(t);
  clearTimeout(toastTimer);
  t.hidden = false;
  t.textContent = text;
  toastTimer = setTimeout(() => {
    t.hidden = true;
  }, ms);
}
export function download(data, type, name) {
  const blob = new Blob([data], { type }),
    a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name.replace(/[^\p{L}0-9._ -]/gu, '-');
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
}
export const dateText = (day, opts = { weekday: 'long', day: 'numeric', month: 'long' }) =>
  new Date(day + 'T12:00:00').toLocaleDateString('en-GB', opts);
export const timestamp = (ts) =>
  new Date(ts).toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
export const summaryStats = (s) =>
  '<div class="summary-metrics">' +
  [
    [timeText(s.elapsed), 'Ride time'],
    [km(s.distance) + ' km', 'Distance'],
    [num(s.avgPower) + ' W', 'Avg power'],
    [num(s.np) + ' W', 'Normalised'],
    [num(s.avgHr) + ' bpm', 'Avg heart rate'],
    [num(s.avgRpm) + ' rpm', 'Avg cadence'],
  ]
    .map(([v, k]) => '<div><small>' + k + '</small><b>' + v + '</b></div>')
    .join('') +
  '</div>';
