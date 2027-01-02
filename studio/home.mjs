import {
  $,
  icon,
  button,
  tool,
  esc,
  sec,
  km,
  mark,
  blocks,
  miniMap,
  profile,
  dateText,
  routeCredit,
  timestamp,
  modes,
  themes,
  modal,
  watts,
  num,
  summaryStats,
} from './ui.mjs';
import { surveyed } from './landscapes.mjs';
import { total, library, locked, timeText, RAMP } from './workouts.mjs';
import { coachAdvice, summarize, rampResult } from './session.mjs';
import { review, attachReview } from './review.mjs';
import { strava, sentActivity, activityUrl, stravaAccount, UPLOAD_PAGE, APPS_PAGE } from './strava.mjs';
import { aiCard, aiButton } from './ai.mjs';
export const picture = (r) => (r.id === 'custom' ? 'alpine' : r.id);
const about = (r) => esc(r.description) + (r.oneWay ? ' At the end you turn round and ride back.' : '');
const actions = (id) => 'data-id="' + esc(id) + '"';
// Only the rider's own courses can go.
const removal = (r) => (r.id === 'custom' ? ' · ' + button('removeCourse', 'Remove this course', 'inline', actions(r.key)) : '');
const btn = (act, text, iconName, style = 'soft', ex = '') =>
  button(act, (iconName ? icon(iconName) : '') + text, style, ex);
const tiny = (name, label) => '<span>' + icon(name, 16) + label + '</span>';
const detail = (key, value) => '<div><small>' + key + '</small><strong>' + value + '</strong></div>';
export const range = (p) => {
  const ds = p.steps?.filter((s) => !s.free).flatMap((s) => [s.from, s.to]) || [];
  const low = Math.min(...ds),
    high = Math.max(...ds);
  return ds.length ? (low === high ? '' : low + '–') + high + ' W' : 'Open effort';
};
const flag = () => '<span class="swiss" aria-hidden="true"></span>';
const recorded = (state) =>
  state.agenda.today?.id && state.agenda.history.find((h) => h.workoutId === state.agenda.today.id);
const partial = (r) => r?.planned && r.elapsed + 0.01 < r.planned;
const keyPill = (text, dot = '') => '<span class="pill ' + dot + '">' + text + '</span>';
export const workouts = (s) => [
  ...(s.agenda.today?.steps ? [s.agenda.today] : []),
  ...s.custom,
  ...library(s.settings.ftp),
];

export function header(s) {
  const { trainer } = s;
  const pair = trainer.connected;
  $('header').innerHTML = `<div class="wrap top">
    ${button('home', mark(), 'brand', 'aria-label="Viro home"')}
    <nav aria-label="Main">${[
      ['home', 'Ride'],
      ['workouts', 'Workouts'],
      ['history', 'History'],
    ]
      .map(([value, label]) =>
        button(value, label, 'tab', value === s.page ? 'aria-current="page"' : ''),
      )
      .join('')}</nav>
    <div class="top-tools">${button('devices', icon('bluetooth', 18) + '<span>' + (pair ? 'Connected' : 'Devices') + '</span><i class="dot"></i>', 'device-pill' + (pair ? ' ready' : ''), 'aria-label="Devices"')}
    ${tool('settings', 'settings', 'Ride settings')}</div>
  </div>`;
}
export function home(s) {
  const { agenda, trainer, plan: p, mode, route: r } = s;
  const coach = p.source === 'coach',
    today = agenda.today;
  // The coach suggests; the rider decides. Nothing here ever replaces the Start button.
  const advice = coachAdvice(agenda),
    duration = total(p),
    complete = recorded(s);
  const label = p.title;
  const note =
    coach && complete && partial(complete)
      ? 'You rode ' +
        timeText(complete.elapsed) +
        ' of ' +
        timeText(complete.planned) +
        '. Add a note for your coach about why you stopped.'
      : p.note;
  const status = coach ? 'Endurance Coach' : p.source === 'library' ? 'Workout library' : p.source === 'ai' ? 'Your AI coach' : 'Your workout';
  const paired = trainer.connected;
  const canPair = !!navigator.bluetooth?.requestDevice;
  const start = paired
    ? btn('start', 'Start ride', 'play', 'primary')
    : canPair
      ? btn('beginPair', trainer.known ? 'Reconnect trainer' : 'Connect trainer', 'bluetooth', 'primary')
      : btn('remote', 'Ride remote', 'phone', 'primary');
  const preview = btn('demo', 'Preview', 'play', 'textbutton');
  const viewDone = complete ? btn('doneToday', 'View today’s ride', 'check', 'textbutton') : '';
  const loadCoach = today?.steps && !coach ? btn('coach', 'Load coach ride', 'back', 'textbutton') : '';
  const extra = loadCoach ? btn('coach', 'Load today’s workout', 'back', 'textbutton') : '';
  const suggestion = advice
    ? '<div class="notice coach-advice">' + icon('bolt') + '<span>' + esc(advice) + '</span>' + (loadCoach ? button('coach', 'Load coach ride', 'inline') : '') + (today?.status === 'pending' ? button('refresh', 'Check for update', 'inline') : '') + '</div>'
    : '';
  return `<div class="eyebrow-row">
     <div class="date-row">${icon('calendar', 17)} <span>${dateText(agenda.date)}</span></div>
     ${s.offline ? keyPill('Offline · preview only', 'warning') : agenda.linked ? (agenda.today ? '<div class="synced"><b></b>Coach linked</div>' : btn('refresh', 'Check for coach update', 'refresh', 'tabular')) : ''}
    </div>
    ${s.local.length ? '<div class="notice">' + icon('save') + '<span>A ride is saved on this device.</span>' + button('history', 'Open history', 'inline') + '</div>' : ''}
    ${suggestion}
    ${!s.offline && agenda.linked && !agenda.today ? '<div class="notice">' + icon('calendar') + '<span>No coach session has arrived for today. The workout below is a manual choice.</span></div>' : ''}
    <section class="hero">
      <div class="art"><img fetchpriority="high" alt="Illustrated cyclist on the ${esc(r.name)} course" src="./art/${picture(r)}.webp">
      ${button('routeInfo', icon('map', 18) + '<span>' + esc(r.name) + '</span>' + icon('next', 14), 'map-label')}</div>
      <div class="brief">
       <div class="origin">${icon(coach ? 'bolt' : 'bike', 18)} <span>${esc(status)}</span></div>
       <h1 class="display ${label.length > 18 ? 'long' : ''}">${esc(label)}</h1>
       <div class="specs">${tiny('clock', duration ? sec(duration) : 'Open time')}${tiny('bolt', range(p))}${tiny('heart', p.hrLimit ? '&lt; ' + p.hrLimit + ' bpm' : p.cadence ? p.cadence.join('–') + ' rpm' : modes[mode])}</div>
       <p class="note">${esc(note)}</p>
       ${
         duration
           ? `<button type="button" class="step-preview" data-action="details" aria-label="View workout steps">${blocks(p)}
          <span class="preview-labels">${p.steps.length <= 3 ? p.steps.map((b) => '<span>' + sec(b.seconds) + ' ' + esc(b.label.toLowerCase()) + '</span>').join('') : '<span>' + p.steps.length + ' steps</span><span>View workout ' + icon('next', 13) + '</span>'}</span>
         </button>`
           : ''
       }
       <div class="cta">${s.offline ? preview : start + preview + viewDone}</div>
       ${!canPair ? '<small class="sub">Pair the KICKR in Chrome on your Mac. Use this screen as a remote.</small>' : ''}
      </div>
    </section>
    <div class="under-hero">
     <div class="row settings-bar">${btn('mode', modes[mode] + icon('down', 15), 'settings', 'tabular')}
       ${duration ? btn('details', 'Workout steps', 'chart', 'tabular') : ''}
       ${extra || btn('workouts', 'Change workout', 'refresh', 'tabular')}
     </div>
     ${btn('remote', 'Phone remote', 'phone', 'tabular')}
    </div>
    ${aiCard(s)}
    <div class="section-head"><h2>Choose your route</h2><div class="row">${btn('gpx', 'Import GPX', 'upload', 'textbutton')}</div></div>
    <div class="routes ${s.courses.length > 4 ? 'many' : ''}">${s.courses
      .map(
        (
          c,
        ) => `<button type="button" data-action="route" data-id="${c.key}" class="route-card" aria-pressed="${c === r}">
      <div class="thumb"><img src="./art/${picture(c)}-small.webp" alt="">
        ${themes[c.id] ? keyPill(themes[c.id], 'tag') : flag()}
        ${c === r ? '<i class="selected">' + icon('check', 16) + '</i>' : ''}
      </div>
      <div class="caption"><strong>${esc(c.name)}</strong><div class="facts">${tiny('route', km(c.length) + ' km')}${tiny('mountain', Math.round(c.up) + ' m')}</div></div>
    </button>`,
      )
      .join('')}</div>
    <div class="route-panel">
      <div>${miniMap(r)}</div>
      <div><h3>${esc(r.subtitle)}</h3><p>${about(r)}</p><small>${p.limited ? 'Coach suggests a flat road for this session. ' : ''}${routeCredit(r)}${removal(r)}</small></div>
      <div class="profile-cell">${profile(r)}<div class="facts"><span>${Math.round(r.low)} m low</span><span>${Math.round(r.peak)} m high</span></div></div>
    </div>
    ${agenda.upcoming?.length ? '<div class="section-head"><h2>From your coach</h2></div><div class="list">' + agenda.upcoming.map((u) => '<div class="line-item"><b>' + dateText(u.date, { weekday: 'short', day: 'numeric', month: 'short' }) + '</b><div>' + esc(u.title) + '<small>' + esc(u.note) + '</small></div><b>' + (u.steps ? sec(total(u)) : '') + '</b></div>').join('') + '</div>' : ''}
    <footer>Viro <span>·</span> Zürich, Switzerland <span>·</span> ${button('about', 'About & credits', 'inline')}</footer>`;
}
export function routeDetails(s) {
  const r = s.route;
  modal(
    r.name,
    `<img class="wide-art" src="./art/${picture(r)}-small.webp" alt="">
    <h3>${esc(r.subtitle)}</h3><p>${about(r)}</p>
    <div class="summary-metrics">${detail('Distance', km(r.length) + ' km')}${detail('Climbing', num(r.up) + ' m')}${detail('Max grade', r.maxSlope.toFixed(1) + '%')}</div>
    <div class="map-pair">${miniMap(r)}${profile(r)}</div>
    <p>${r.id === 'aurora' ? 'An imagined course.' : r.id === 'custom' ? 'The track and elevation come from your GPX.' : surveyed(r) ? 'The road, the elevation and the landscape come from survey data and aerial photos. Small things such as windows and plants are made up.' : 'The map and elevation use road data. The moving landscape is an illustration.'} ${s.mode === 'terrain' ? 'Hill feel is set to ' + s.settings.hills + '%.' : 'The slope changes your virtual speed. It does not change your resistance.'} </p>
    <small>${routeCredit(r)}${removal(r)}</small>`,
  );
}
export function steps(s, plan = s.plan) {
  const p = plan,
    coach = p.source === 'coach';
  modal(
    p.title,
    `<div class="specs">${tiny('clock', sec(total(p)))}${tiny('bolt', range(p))}${p.cadence ? tiny('bike', p.cadence.join('–') + ' rpm') : ''}</div>
    <p>${esc(p.note)}</p>${blocks(p)}
    <ol class="steps">${p.steps.map((step) => `<li><div><b>${esc(step.label)}</b><small>${esc(step.cue)}${step.cadence ? ' · ' + step.cadence + ' rpm' : ''}</small></div><b>${timeText(step.seconds)}</b><strong>${watts(step)}</strong></li>`).join('')}</ol>
    ${p.hrLimit ? '<p class="tip">Keep heart rate below ' + p.hrLimit + ' bpm. ' + (p.limited ? 'Coach suggests a flat road, without ERG.' : '') + '</p>' : ''}
    <div class="row">${btn('zwoExport', 'Download ZWO', 'download', 'soft', actions(p.id))}${!coach ? btn('editWorkout', 'Edit a copy', 'edit', 'soft', actions(p.id)) : ''}</div>
    <p class="sub">ZWO targets use an FTP of ${s.settings.ftp} W. ${coach ? 'Your in-app targets are fixed in watts.' : ''}</p>`,
  );
}
export function modePanel(s) {
  const p = s.plan;
  const modesList = [
    ['guided', 'Flat road', 'Use the on-screen gears. Follow the targets at your own pace.'],
    ['terrain', 'Terrain', 'Feel the road gradient and shift with the buttons or arrow keys.'],
    ['erg', 'ERG', 'The trainer holds each power target. Ease the target with the minus button.'],
    [
      'observe',
      'Sensors only',
      'Record power without controlling resistance. Use this if another app controls the trainer.',
    ],
  ];
  modal(
    'Trainer mode',
    modesList
      .map(([id, title, note]) => {
        const lock = locked(id, p, s.trainer);
        return button(
          'selectMode',
          '<div><b>' +
            title +
            '</b><small>' +
            note +
            '</small></div>' +
            (s.mode === id ? icon('check') : ''),
          'option',
          actions(id) + (lock ? ' disabled' : ''),
        );
      })
      .join('') +
      (p.limited ? '<p class="tip">Coach suggests a flat road, without ERG, for this ride. Every mode stays available.</p>' : ''),
  );
}
export function workoutList(s) {
  const list = workouts(s);
  return `<div class="section-head major"><h1>Workouts</h1><div class="row">${aiButton(s) + btn('zwo', 'Import ZWO', 'upload') + btn('build', 'Create workout', 'plus', 'primary')}</div></div>
   <p class="explain">Library targets use ${s.settings.ftp} W FTP. Coach sessions use prescribed watts. ${button('settings', 'Edit settings', 'inline')}</p>
   ${coachAdvice(s.agenda) ? '<div class="notice coach-advice">' + icon('bolt') + '<span>' + esc(coachAdvice(s.agenda)) + '</span></div>' : ''}
   <div class="workout-grid">${list
     .map(
       (p) => `<article class="workout-card">
      <div class="row split"><span class="origin">${p.source === 'coach' ? 'Endurance Coach' : p.source === 'library' ? 'Library' : p.source === 'import' ? 'Imported' : p.source === 'ai' ? 'Your AI coach' : 'Custom'}</span>
      ${s.custom.some((c) => c.id === p.id) ? button('removeWorkout', icon('trash', 17), 'tool', actions(p.id) + ' aria-label="Delete workout"') : ''}</div>
      <h3>${esc(p.title)}</h3><div class="specs">${tiny('clock', total(p) ? sec(total(p)) : 'Open time')}${tiny('bolt', range(p))}</div>
      <p>${esc(p.note)}</p>${total(p) ? blocks(p) : profile(s.route)}
      <div class="row split">${btn('selectWorkout', 'Load workout', 'arrow', 'soft', actions(p.id))}${total(p) ? button('viewSteps', 'Steps', 'textbutton', actions(p.id)) : ''}</div>
     </article>`,
     )
     .join('')}</div>`;
}
export function history(s) {
  const pending = s.local
    .filter((r) => !s.agenda.history.some((h) => h.id === r.id))
    .map((r) => ({ ...r, ...summarize(r) }));
  const rides = [...pending, ...s.agenda.history];
  const seven = s.agenda.history.filter((r) => r.startedAt > Date.now() - 7 * 86400000);
  const sum = (k) => seven.reduce((n, r) => n + r[k], 0);
  return `<div class="section-head major"><h1>Ride history</h1>${btn('refresh', 'Refresh', 'refresh')}</div>
    ${
      rides.length
        ? `<div class="history-top"><div class="origin">Last 7 days · indoor</div><div class="summary-metrics">
     ${detail('Rides', seven.length)}${detail('Ride time', timeText(sum('elapsed')))}${detail('Distance', km(sum('distance')) + ' km')}</div></div>
     <div class="list">${rides
       .map(
         (
           r,
         ) => `<button type="button" data-action="showRide" data-id="${esc(r.id)}" class="line-item ride-row">
       <img src="./art/${r.route === 'custom' ? 'alpine' : esc(r.route)}-small.webp" alt="">
       <div><b>${esc(r.title)}</b><small>${timestamp(r.startedAt)} · ${esc(r.courseName)} ${r.state ? '· On this device' : ''}</small></div>
       <div><b>${timeText(r.elapsed)}</b><small>${km(r.distance)} km · ${num(r.avgPower)} W</small></div>${icon('next')}</button>`,
       )
       .join('')}</div>`
        : `<div class="empty"><img src="./art/zurich-small.webp" alt=""><h2>Ready for your first ride</h2><p>Finished trainer rides appear here. Previews stay out of your training log.</p>${btn('home', 'Choose a ride', 'arrow', 'primary')}</div>`
    }`;
}
export function devicePanel(s) {
  const supported = !!navigator.bluetooth?.requestDevice;
  // A device chosen before needs no list. The rider can still choose another.
  const device = (act, item, kind, shape, reason, another) => {
    const on = item === s.trainer ? item.connected : !!item.dev;
    return `<div class="device-row">
    ${icon(shape, 24)}<div><b>${esc((on ? item.dev : item.last)?.name || kind)}</b><small id="${act}Info">${esc(reason)}</small></div>
    ${button(act, on ? 'Disconnect' : item.known ? 'Reconnect' : 'Pair', 'soft', supported ? '' : 'disabled')}</div>
   ${item.known ? btn('new' + act[0].toUpperCase() + act.slice(1), another, 'bluetooth', 'textbutton') : ''}`;
  };
  modal(
    'Devices',
    `${!supported ? '<div class="notice">This browser has no Web Bluetooth. Pair on Mac Chrome, then open the remote here.</div>' : ''}
   <p>Wake the KICKR by pedalling. Close Zwift, Wahoo and any other app connected to the trainer.</p>
   ${device('trainer', s.trainer, 'Smart trainer', 'bike', 'Power, cadence and resistance', 'Choose another trainer')}
   ${device('strap', s.strap, 'Heart rate', 'heart', 'Optional Bluetooth strap', 'Choose another strap')}
   ${device('bars', s.bars, 'Ride handlebars', 'bars', 'Optional · Zwift Ride or OpenBikeControl', 'Choose other handlebars')}
   <p class="sub">Handlebars shift, pause, switch ERG and more: ${button('controls', 'see what each button does', 'inline')}. Some handlebar firmware does not share button data. You can also use the screen, phone or keyboard. If a device drops during a ride, Viro reconnects it.</p>
   <div class="row split">${btn('remote', 'Phone remote', 'phone', 'textbutton')}${btn('close', 'Done', 'check', 'primary')}</div>`,
  );
  deviceStatus(s);
}
export function deviceStatus(s) {
  if ($('trainerInfo') && s.trainer.connected) {
    const v = s.trainer.read();
    $('trainerInfo').textContent =
      (s.trainer.control ? 'FTMS' : 'Power only') +
      (s.trainer.control ? ' · ' + s.trainer.gearing : '') +
      ' · ' +
      num(v.watts) +
      ' W · ' +
      num(v.rpm) +
      ' rpm';
  }
  if ($('strapInfo') && s.strap.dev) $('strapInfo').textContent = num(s.strap.read()) + ' bpm';
  if ($('barsInfo') && s.bars.ready) $('barsInfo').textContent = s.bars.status;
}
export function settings(s) {
  const v = s.settings;
  modal(
    'Ride settings',
    `<form id="settingsForm">
    <div class="inputs"><label>FTP (W)<input name="ftp" type="number" required min="50" max="600" value="${v.ftp}"></label>
    <label>Rider mass (kg)<input name="kg" type="number" required min="30" max="200" step=".1" value="${v.kg}"></label></div>
    <p class="sub">These local estimates set library targets and virtual speed. A coach workout uses fixed watts. Not sure of your FTP? ${button('selectWorkout', 'Take the ramp test', 'inline', actions(RAMP))}</p>
    <label>Hill feel <output id="hillValue">${v.hills}%</output><input type="range" name="hills" id="hillSlider" min="0" max="100" step="5" value="${v.hills}"></label>
    <label>Scenery<select name="quality">${[
      ['auto', 'Automatic'],
      ['high', 'Detailed 3D'],
      ['low', 'Light 3D'],
      ['map', 'Map and workout only'],
    ]
      .map(
        ([k, label]) =>
          '<option value="' + k + '" ' + (k === v.quality ? 'selected' : '') + '>' + label + '</option>',
      )
      .join('')}</select></label>
    ${[
      ['sounds', 'Interval chimes'],
      ['voice', 'Spoken cues'],
      ['ghost', 'Show your best ride on the course as a ghost'],
      ['autoResume', 'Carry on by pedalling after an automatic pause'],
      ['mirror', 'Allow phone remote'],
      ['positions', 'Add the course map to ride files and Strava'],
      ['simulatedGears', 'Simulated gears only. Ignore Zwift virtual shifting on the trainer.'],
    ]
      .map(
        ([k, label]) =>
          '<label class="check"><input name="' +
          k +
          '" type="checkbox" ' +
          (v[k] ? 'checked' : '') +
          '>' +
          label +
          '</label>',
      )
      .join('')}
    ${s.ai ? '<div class="row">' + aiButton(s) + '</div>' : ''}
    ${strava.ready ? '<div id="stravaAccount"></div>' : ''}
    <button class="primary" type="submit">${icon('check')}Save settings</button></form>`,
  );
  stravaAccountLine();
  $('hillSlider').oninput = (e) => ($('hillValue').textContent = e.target.value + '%');
}
// Send to Strava shows only when the server has a Strava app configured (see README).
const stravaButton = (ride) =>
  strava.ready && ride.source === 'trainer'
    ? btn('strava', sentActivity(ride.id) ? 'On Strava' : 'Send to Strava', 'upload', 'primary', sentActivity(ride.id) ? 'disabled' : '')
    : '';
const stravaLine = (ride) => {
  const id = strava.ready && sentActivity(ride.id);
  return `<p class="tip" id="stravaStatus" aria-live="polite"${id ? '' : ' hidden'}>${id ? 'This ride is on Strava. <a href="' + activityUrl(id) + '" target="_blank" rel="noopener">See it on Strava</a>' : ''}</p>`;
};
const link = (href, text) => {
  const a = document.createElement('a');
  a.href = href;
  a.target = '_blank';
  a.rel = 'noopener';
  a.textContent = text;
  return a;
};
const holder = (html) => {
  const t = document.createElement('template');
  t.innerHTML = html;
  return t.content;
};
/**
 * Show a Strava progress or result line on the open summary; activity adds a link. next, after a
 * refusal, offers the way on: 'connect' (sign in again), 'retry' (press Send again) or 'file'
 * (Download FIT, then Strava's upload page). Download FIT stays next to it in every case.
 */
export function stravaStatus(text, activity, next) {
  const el = $('stravaStatus');
  if (!el) return;
  el.hidden = !text;
  el.textContent = text || '';
  if (activity) el.append(' ', link(activityUrl(activity), 'See it on Strava'));
  if (next === 'connect') el.append(' ', holder(btn('stravaAgain', 'Connect Strava again', '', 'textbutton')));
  if (next === 'retry') {
    const send = document.querySelector('[data-action="strava"]');
    if (send && !send.disabled) send.lastChild.textContent = 'Try again';
  }
  if (next) el.append(' ', link(UPLOAD_PAGE, 'Strava upload page'));
}
/** Settings: who this browser is signed in to Strava as, with connect and disconnect. note is a result line. */
export function stravaAccountLine(note = '') {
  const el = $('stravaAccount');
  if (!el) return;
  const who = stravaAccount();
  el.innerHTML =
    '<p class="sub">' +
    (who
      ? 'Strava: connected' + (who.name ? ' as ' + esc(who.name) : '') + (who.canUpload ? '.' : ', but without permission to upload. Connect again and leave “Upload your activities” ticked.')
      : 'Strava: not connected on this device. Viro asks you to sign in the first time you send a ride.') +
    '</p>' +
    (note ? '<p class="tip" aria-live="polite">' + esc(note) + '</p>' : '') +
    '<div class="row">' +
    (who
      ? btn('stravaConnect', 'Connect again', '', 'soft') + btn('stravaDisconnect', 'Disconnect Strava', '', 'textbutton')
      : btn('stravaConnect', 'Connect Strava', '', 'soft')) +
    '</div>';
  if (who) el.lastChild.append(link(APPS_PAGE, 'Strava app permissions'));
}
// What a ramp test found, with a button that puts it to use. ftp is the setting now.
function testResult({ ftp: found, best, early, topped }, ftp) {
  const why = early
    ? 'That is a rough figure, because the first steps were already hard. Use it, then take the test again.'
    : topped
      ? 'You finished every step, so it is probably higher. Use this, then take the test again.'
      : '75% of your best minute, ' + best + ' W.';
  return `<div class="notice test-result">${icon('bolt')}<span><b>Your FTP comes out at ${found} W.</b> ${why} ${found === ftp ? 'It is what Viro uses already.' : 'Viro now uses ' + ftp + ' W.'}</span>
    ${found === ftp ? '' : button('useFtp', 'Use ' + found + ' W', 'primary', actions(found))}</div>`;
}
export function summaryPanel(ride, linked = false, justFinished = false, resumable = false, ftp = 0) {
  const demo = ride.source === 'demo',
    saved = !ride.state,
    test = demo ? null : rampResult(ride);
  const hasSamples = ride.samples?.length;
  const label = demo
    ? 'Preview complete'
    : justFinished
      ? test && !test.early
        ? 'Test complete'
        : partial(ride)
          ? 'Ride ended early'
          : 'Ride complete'
      : ride.title;
  const p = ride.planned && !test
    ? Math.min(partial(ride) ? 99 : 100, Math.round((ride.elapsed / ride.planned) * 100))
    : null;
  const feedback = `<form id="feedbackForm">
    <label>Effort · 1 to 10<input type="number" min="1" max="10" name="rpe" step="1" placeholder="Optional" value="${ride.rpe ?? ''}"></label>
    <label>How did it feel?<input maxlength="400" name="note" placeholder="Anything to remember for the next session?" value="${esc(ride.note)}"></label>
    <button class="primary" type="submit">${icon('check')}${saved ? 'Save feedback' : 'Save ride'}</button></form>`;
  modal(
    label,
    `<div class="origin">${esc(ride.courseName)} · ${esc(modes[ride.mode])}</div>
    <p class="tip">${demo ? 'Preview only. No ride was logged or sent to the coach.' : saved ? (linked ? 'Saved to your coach’s ride log.' : 'Saved to your ride log.') : ride.state === 'unsaved' ? 'Save failed. Download the FIT file before leaving this screen.' : ride.state === 'queued' ? 'Saved on this device. Sync will retry when the server is reachable.' : 'Recovered from this device. Review the ride and save it when ready.'}</p>
    ${resumable ? btn('recover', 'Resume interrupted ride', 'play', 'primary') : ''}
    ${test ? testResult(test, ftp) : ''}
    ${summaryStats(ride)}
    ${review(ride)}
    <p class="sub">${p != null ? p + '% of planned time · ' : ''}${ride.onTarget != null ? ride.onTarget + '% within target · ' : ''}${ride.workKj || 0} kJ · Virtual distance</p>
    ${!demo && hasSamples ? '<div class="row">' + stravaButton(ride) + btn('fit', 'Download FIT', 'download') + btn('tcx', 'TCX', 'download', 'textbutton') + '</div>' + stravaLine(ride) + feedback : btn('close', 'Back to rides', 'back', 'primary')}
    ${!saved ? btn('discardLocal', 'Discard local copy', 'trash', 'textbutton') : !demo ? btn('deleteRide', 'Delete ride', 'trash', 'textbutton') : ''}`,
    'wide',
  );
  attachReview(ride);
}
