import { $, button, icon, tool, modal, close, toast, esc, download, mark, modes, km, num, SPAIN } from './ui.mjs';
import { Trainer, HeartStrap, bluetoothError, recall } from './bluetooth.mjs';
import { Bars } from './controls.mjs';
import { getCourses, ownCourse, parseGpx } from './routes.mjs';
import { library, locked, parseZwo, buildZwo, timeText, validateSteps } from './workouts.mjs';
import {
  api,
  readLocal,
  writeLocal,
  localRides,
  retryPending,
  upload,
  dropLocal,
  backup,
  localCourses,
  keepCourse,
  dropCourse,
} from './data.mjs';
import { summarize, canRecover, rampResult } from './session.mjs';
import { RideView } from './ride.mjs';
import { openRemote } from './remote.mjs';
import { Lobby, lobby } from './lobby.mjs';
import { viewForKey } from './camera.mjs';
import { actionForKey } from './actions.mjs';
import { showControls, heard } from './manual.mjs';
import { buildFit, buildTcx } from './export.mjs';
import { stravaReady, sendToStrava, connectStrava, disconnectStrava } from './strava.mjs';
import { loadAI, aiAction, aiSubmit } from './ai.mjs';
import * as ui from './home.mjs';

let active = null,
  stopRemote = null,
  reading = null,
  pairing = false,
  opening = false,
  refreshing = false,
  done = '', // how the last ride ended, for the phone, while its summary is open
  lastShift = 0;
const defaults = {
  ftp: 220,
  kg: 75,
  hills: 35,
  quality: 'auto',
  positions: true,
  voice: false,
  sounds: true,
  ghost: true,
  mirror: true,
  simulatedGears: false,
  autoResume: true,
};
const s = {
  page: 'home',
  courses: [],
  route: null,
  plan: null,
  mode: 'guided',
  local: [],
  agenda: null,
  settings: { ...defaults, ...readLocal('settings', {}) },
  custom: readLocal('workouts', []),
  offline: false,
  ai: null,
};
function updateDevice() {
  if (!s.agenda) return;
  if ($('sheet').open) ui.deviceStatus(s);
}
s.trainer = new Trainer(updateDevice, (reason) => {
  if (active && !active.run.demo) active.dropped();
  else if (!active && s.agenda) {
    paint();
    toast(reason);
  }
});
s.trainer.simulatedGears = !!s.settings.simulatedGears;
const say = (news) => {
  if (active) toast(news);
};
s.strap = new HeartStrap(updateDevice, say);
s.bars = new Bars(
  ({ button, action }) => {
    if (action === 'up' || action === 'down') {
      // Both shifters of one side, or a bouncing contact, are one shift.
      if (performance.now() - lastShift < 180) return;
      lastShift = performance.now();
    }
    heard(button, action);
    if (active && action) active.action(action).catch((error) => toast(error.message));
  },
  updateDevice,
  say,
);
function paint() {
  if (active || stopRemote || !s.agenda) return;
  ui.header(s);
  $('main').innerHTML =
    s.page === 'workouts' ? ui.workoutList(s) : s.page === 'history' ? ui.history(s) : ui.home(s);
}
function navigate(page = 'home') {
  stopRemote?.();
  stopRemote = null;
  close();
  s.page = page;
  if (location.pathname === '/remote') history.replaceState(null, '', '/');
  paint();
  window.scrollTo({ top: 0, behavior: 'instant' });
}
// The course chosen last. Once that is gone, the one that goes with the workout.
function courseFor(plan) {
  const last = readLocal('route', null);
  return s.courses.find((c) => c.key === last) || s.courses.find((c) => c.id === plan.route) || s.courses[0];
}
function setPlan(plan, keepRoute = false) {
  s.plan = plan;
  if (!keepRoute) s.route = courseFor(plan);
  s.mode = s.trainer.connected && !s.trainer.control ? 'observe' : plan.mode || 'guided';
}
function loadDefault() {
  const p = s.agenda.today;
  setPlan(p?.steps ? p : library(s.settings.ftp)[0]);
}
const getPlan = (id) => ui.workouts(s).find((p) => p.id === id);
function saveSettings(changes) {
  Object.assign(s.settings, changes);
  s.trainer.simulatedGears = s.settings.simulatedGears;
  writeLocal('settings', s.settings);
  if (s.plan.source === 'library') s.plan = getPlan(s.plan.id);
  paint();
}
function select(plan) {
  if (!plan) return;
  setPlan(plan, true);
  navigate();
}
function hasConflict() {
  if (s.offline) return 'Reconnect to check today’s plan before starting.';
  if (
    s.plan.source === 'coach' &&
    (s.plan.date !== s.agenda.date || s.plan.updated !== s.agenda.today?.updated)
  )
    return 'Your coach has updated today’s plan. Reload it first.';
  return '';
}
async function refresh(force = false, quiet = false) {
  if (active || refreshing) return;
  refreshing = true;
  try {
    const [incoming, local] = await Promise.all([api('agenda'), localRides().catch(() => [])]);
    if (active) return;
    const first = !s.agenda;
    const change =
      first || s.agenda.date !== incoming.date || s.agenda.today?.updated !== incoming.today?.updated;
    const changed =
      change ||
      s.offline ||
      JSON.stringify(s.agenda.history) !== JSON.stringify(incoming.history) ||
      JSON.stringify(s.agenda.upcoming) !== JSON.stringify(incoming.upcoming) ||
      s.local.length !== local.length;
    s.agenda = incoming;
    s.offline = false;
    s.local = local;
    if (first && !readLocal('settings', null) && incoming.linked && incoming.defaults) {
      s.settings = { ...s.settings, ...incoming.defaults };
    }
    if (change || force) loadDefault();
    if (changed || force) paint();
    if (!first && change && !quiet) toast('Your coach’s latest update is loaded.');
  } catch (e) {
    if (!s.agenda) {
      s.agenda = {
        date: new Date().toLocaleDateString('sv-SE', { timeZone: 'Europe/Zurich' }),
        today: null,
        history: [],
        upcoming: [],
        linked: false,
      };
      loadDefault();
    }
    s.offline = true;
    s.local = await localRides().catch(() => []);
    paint();
    if (!quiet) toast(e.status ? e.message : 'Coach connection unavailable. Check Tailscale. Previews still work.');
  } finally {
    refreshing = false;
  }
}
function recoveryPlan(ride) {
  if (!ride || s.offline || s.agenda.history.some((h) => h.id === ride.id))
    return;
  const p = getPlan(ride.workoutId);
  return canRecover(ride, p, s.agenda.date, s.settings) ? p : null;
}
async function recover(ride) {
  const p = recoveryPlan(ride);
  if (!p) {
    toast('This checkpoint no longer matches today’s session. Save it as a partial ride instead.');
    return;
  }
  if (!s.trainer.connected) await pair('trainer');
  if (!s.trainer.connected || active) return;
  close();
  setPlan(p, true);
  s.route = s.courses.find((c) => c.id === ride.route) || s.courses[0];
  s.mode = s.trainer.control ? ride.mode : 'observe';
  navigate();
  await start(false, ride);
}
async function start(demo, recovery = null) {
  if (active || opening) return;
  opening = true;
  try {
    if (!demo) {
      if (!s.trainer.connected) {
        await pair('beginPair');
        return;
      }
      const previous = s.plan;
      const [fresh, live, local] = await Promise.all([
        api('agenda', undefined, 4500),
        api('live', undefined, 4500),
        localRides().catch(() => []),
      ]);
      if (
        fresh.today?.updated !== s.agenda.today?.updated ||
        fresh.date !== s.agenda.date ||
        previous !== s.plan
      ) {
        s.agenda = fresh;
        loadDefault();
        paint();
        toast('The plan changed. Review the new session before starting.');
        return;
      }
      s.agenda = fresh;
      s.local = local;
      if (live && !live.demo) {
        toast('A trainer ride is still open. Finish there or wait a few seconds after closing it.');
        return;
      }
      const conflict = hasConflict();
      if (conflict) {
        paint();
        toast(conflict);
        return;
      }
      if (recovery) {
        const current = local.find((saved) => saved.id === recovery.id);
        if (!recoveryPlan(current) || current.endedAt !== recovery.endedAt) {
          navigate('history');
          toast('The recovery copy changed. Review it again.');
          return;
        }
      } else if (s.plan.source === 'coach') {
        const match = local.find(
          (saved) => saved.workoutId === s.plan.id && recoveryPlan(saved),
        );
        if (match) {
          await openSaved(match.id);
          toast('You started this session earlier. Resume that ride or save it first.', 7000);
          return;
        }
      }
      if (!s.trainer.control) s.mode = 'observe';
    }
    active = new RideView(s, demo, finished, recovery);
    await active.open();
  } catch (e) {
    active = null;
    document.body.classList.remove('riding');
    $('ride').hidden = true;
    $('site').hidden = false;
    toast(e.message || 'Could not start. Check the trainer and connection.');
  } finally {
    opening = false;
  }
}
async function finished(ride, released, discarded = false) {
  active = null;
  if (ride) {
    reading = ride;
    if (ride.source === 'trainer' && !ride.state) {
      const { samples, ...summary } = ride;
      s.agenda.history.unshift(summary);
    }
    ui.summaryPanel(ride, s.agenda.linked, true, false, s.settings.ftp);
    const test = rampResult(ride);
    done =
      ride.source === 'demo'
        ? 'Preview only. Nothing was saved.'
        : ride.state === 'unsaved'
          ? 'It could not be saved. Look at the rider screen before you close it.'
          : `${ride.state ? 'Kept on the rider screen until the server is back' : 'Saved'}: ${timeText(ride.elapsed)}, ${km(ride.distance)} km, ${num(ride.avgPower)} W.` +
            (test ? ` Your FTP comes out at ${test.ftp} W. Take it over on the rider screen.` : '');
  }
  paint();
  if (!released) toast('Resistance release unconfirmed. Stop pedalling and check the KICKR.', 9000);
  else if (!ride)
    toast(
      discarded
        ? 'Pairing test discarded. Your workout is still ready.'
        : 'Ride ended before recording pedal power.',
    );
  await refresh(false, true);
}
async function pair(which) {
  if (pairing) return;
  const other = which.startsWith('new'); // not the one chosen before
  const device = { bars: s.bars, newBars: s.bars, strap: s.strap, newStrap: s.strap }[which] || s.trainer;
  pairing = true;
  if (which === 'beginPair' && hasConflict()) {
    pairing = false;
    toast(hasConflict());
    return;
  }
  let startAfter = false;
  try {
    if (device.dev && !other) {
      await device.disconnect();
      if (device === s.trainer) s.mode = s.plan.mode;
    } else {
      if (!other) await recall(device); // Bluetooth may have been off when Viro opened
      const again = !other && device.known;
      const promise = again ? device.rejoin() : device.pair();
      const target = document.querySelector('[data-action="' + which + '"]');
      if (target) {
        target.disabled = true;
        target.textContent = again ? 'Reconnecting…' : 'Pairing…';
      }
      await promise;
      if (device === s.trainer) {
        if (!device.control) s.mode = 'observe';
        else if (s.mode === 'observe' && s.plan.mode !== 'observe') s.mode = s.plan.mode;
        startAfter = which === 'beginPair' && device.control && s.mode !== 'erg';
      }
    }
    if ($('sheet').open) ui.devicePanel(s);
    paint();
    if (device === s.trainer && device.connected && !device.control)
      toast('Power only. You can still ride and record with no resistance control.', 6500);
    else if (which === 'beginPair' && !startAfter) toast('Paired. Press Start ride when ready.');
  } catch (e) {
    paint();
    ui.devicePanel(s);
    toast(bluetoothError(e), 7200);
  } finally {
    pairing = false;
  }
  if (startAfter) await start(false);
}
function editorRow(step = { label: 'Steady', seconds: 300, from: 110, to: 110 }) {
  return `<div class="editor-row">
    <input aria-label="Step name" class="blockName" required maxlength="42" value="${esc(step.label)}">
    <input aria-label="Minutes" class="minutes" type="number" step="any" required min=".016" max="720" value="${+(step.seconds / 60).toFixed(3)}">
    <input aria-label="Start watts" class="start" type="number" min="30" max="800" required value="${step.from}">
    <input aria-label="End watts" class="end" type="number" min="30" max="800" required value="${step.to}">
    ${tool('removeRow', 'close', 'Remove step')}</div>`;
}
function editor(p) {
  modal(
    p ? 'Edit a copy' : 'Create workout',
    `<form id="builder">
    <label>Name<input name="title" required maxlength="70" value="${esc(p ? p.title + ' copy' : 'My ride')}"></label>
    <label>Riding cue<input maxlength="300" name="note" placeholder="An optional reminder" value="${esc(p?.note || '')}"></label>
    <p class="sub">Use equal watts for a steady block, different watts for a ramp. You can enter fractional minutes.</p>
    <div class="editor-labels"><span>Block</span><span>Min</span><span>From W</span><span>To W</span></div>
    <div id="rows">${p ? p.steps.map(editorRow).join('') : editorRow()}</div>
    <div class="row">${button('addStep', icon('plus') + 'Add step', 'soft')}${button('repeatSteps', 'Repeat all', 'soft')}</div>
    <button type="submit" class="primary">${icon('save')}Save workout</button>
   </form>`,
    'wide',
  );
}
function saveCustom(p) {
  const list = [p, ...s.custom];
  if (!writeLocal('workouts', list)) throw new Error('Storage full. Remove an old workout first.');
  s.custom = list;
  select(p);
}
function saveBuilder(form) {
  const data = new FormData(form);
  const steps = [...form.querySelectorAll('.editor-row')].map((row) => ({
    label: row.querySelector('.blockName').value.trim(),
    seconds: Math.round(+row.querySelector('.minutes').value * 60),
    from: +row.querySelector('.start').value,
    to: +row.querySelector('.end').value,
    cue: '',
  }));
  validateSteps(steps);
  saveCustom({
    id: crypto.randomUUID(),
    source: 'custom',
    route: s.route.id,
    title: data.get('title').trim() || 'My workout',
    note: data.get('note') || 'Use the gears to match your targets.',
    mode: 'guided',
    cap: 800,
    steps,
  });
}
function remotePage() {
  close();
  stopRemote?.();
  stopRemote = openRemote();
  history.replaceState(null, '', '/remote');
}
async function openSaved(id) {
  const local = s.local.find((r) => r.id === id);
  const data = local ? { ...local, ...summarize(local) } : await api('ride/' + id);
  if (data.source !== 'trainer') return;
  reading = data;
  ui.summaryPanel(
    data,
    s.agenda.linked,
    false,
    !!recoveryPlan(data) && !!navigator.bluetooth?.requestDevice,
    s.settings.ftp,
  );
}
async function feedback(form) {
  const data = new FormData(form);
  const values = {
    id: reading.id,
    rpe: data.get('rpe') ? +data.get('rpe') : null,
    note: data.get('note').trim(),
  };
  try {
    if (reading.state) await upload({ ...reading, ...values });
    else await api('feedback', values);
  } catch (e) {
    if (e.status && e.status < 500) throw e;
    const queued = { ...reading, ...values, state: 'queued' };
    await backup(queued, 'queued');
    s.local = [queued, ...s.local.filter((r) => r.id !== queued.id)];
    navigate('history');
    toast('Feedback is saved on this device. It will sync when you reconnect.', 6000);
    return;
  }
  close();
  await refresh(false, true);
  navigate('history');
  toast('Ride feedback saved.');
}
function about() {
  modal(
    'About Viro',
    `<div class="brand">${mark()}</div><p>A private cycling studio for your trainer. Pair in Viro Rider on Mac, the native iOS app, or Chrome or Edge on Mac. Your phone can also serve as a remote.</p>
   <h3>On the bike</h3><p>${button('controls', 'See what every handlebar button, key and phone button does', 'inline')}. If the ride pauses because you stopped pedalling, pedal again to carry on. Stop if anything hurts.</p>
   <h3>Data & accuracy</h3><p>Power comes from the trainer. Heart rate and cadence need sensor data. Speed, distance and ascent are virtual. Average power includes coasting. Target time counts readings within 10% or 10 W, whichever is larger.</p>
   <p>Your coach only suggests. Coach power and heart-rate limits are alerts, never locks: you always have the last say. Gear changes use Zwift virtual gears on trainers that support them, otherwise simulated resistance. Only trainer sessions are saved to your private server. GPX coordinates stay in this browser. If you connect your own AI, it gets your question and a summary of your recent rides when you ask it. Uploads to Garmin and Strava are manual. Preview never adds to training load.</p>
   <h3>Credits</h3><p>Built on Jamie Marsland’s Golden Hour Ride. Three.js, Barlow by Jeremy Tribby, surfaces, sky and plants from Poly Haven, the rider from MakeHuman. <a href="./credits.txt" target="_blank" rel="noopener">Licences and credits</a>.</p>
   <p>Roads © OpenStreetMap contributors via BRouter. Elevation and landscape ©swisstopo, and on Lanzarote: ${SPAIN}, landscape: Fuente: Gobierno de Canarias. <a href="./routes/SOURCES.md" target="_blank" rel="noopener">Course sources</a>.</p>`,
  );
}
// Positions for exports and Strava: on by default, switchable under Ride settings, and only
// for the public surveyed roads. Aurora Valley is invented, and an imported GPX keeps its
// coordinates in the browser, so those rides never carry a map.
const exportCourse = (ride) =>
  s.settings.positions ? s.courses.find((c) => c.id === ride.route && c.surveyed) : undefined;
function chooseRoute(key) {
  s.route = s.courses.find((c) => c.key === key);
  writeLocal('route', key);
  paint();
}
// An imported course stays on the home screen until the rider removes it.
async function addCourse(route) {
  s.courses = [...s.courses.filter((c) => c.key !== route.key), route];
  chooseRoute(route.key);
  navigate();
  ui.routeDetails(s);
  await keepCourse(route).catch(() =>
    toast('This browser could not save the course. It stays until you close the page.', 6500),
  );
}
// Before a ride the phone shows this home screen, and can choose and start there too. What it asks for goes through
// the same checks as a click here. Any refusal is a toast, which the phone shows as well.
const phone = new Lobby(
  (id) =>
    !active && !stopRemote && !document.hidden && !s.offline && s.agenda && s.settings.mirror && navigator.bluetooth?.requestDevice
      ? lobby(s, id, { message: $('toast').hidden ? '' : $('toast').textContent, busy: pairing || opening, done })
      : null,
  (action, pick) => {
    if (pairing || opening) return;
    if ($('sheet').open && $('sheet').querySelector('form[data-typed]')) {
      toast('Save or close what is open on the rider screen first.');
      return;
    }
    navigate();
    if (action === 'workout' && pick !== s.plan.id) select(getPlan(pick));
    if (action === 'course' && s.courses.some((c) => c.key === pick)) chooseRoute(pick);
    if (action === 'mode' && Object.hasOwn(modes, pick) && !locked(pick, s.plan, s.trainer)) {
      s.mode = pick;
      paint();
    }
    if (action === 'start') {
      // The same two buttons as on the home screen. Choosing a trainer for the first time takes a click here: the
      // browser insists.
      if (s.trainer.connected) start(false);
      else if (s.trainer.known) pair('beginPair');
      else toast('Connect the trainer on the rider screen first.');
    }
  },
);
async function act(a, id, el) {
  if (active) {
    await active.action(a);
    return;
  }
  // No await for any other button: some must do their work within the click.
  if (/^ai([A-Z]|$)/.test(a)) return aiAction(a, id, s, { paint, save: saveCustom });
  switch (a) {
    case 'close':
      close();
      break;
    case 'home':
    case 'history':
    case 'workouts':
      navigate(a);
      if (a === 'history') await refresh(false, true);
      break;
    case 'about':
      about();
      break;
    case 'devices':
      ui.devicePanel(s);
      break;
    case 'controls':
      showControls(s.bars);
      break;
    case 'settings':
      ui.settings(s);
      break;
    case 'useFtp':
      // The result of a ramp test. The summary stays open: a note may be half typed in it.
      saveSettings({ ftp: +id });
      el.replaceWith('In use now.');
      toast('FTP set to ' + id + ' W. The library workouts use it from now on.');
      break;
    case 'remote':
      if (s.agenda.app) (await import('./phone.mjs')).appPhonePanel(s);
      else if (!navigator.bluetooth?.requestDevice || matchMedia('(max-width: 700px)').matches) remotePage();
      else (await import('./phone.mjs')).phonePanel(s);
      break;
    case 'useRemote':
      remotePage();
      break;
    case 'refresh':
      await retryPending();
      await refresh(s.page === 'home');
      if (!s.offline) toast('Up to date.');
      break;
    case 'start':
      await start(false);
      break;
    case 'demo':
      await start(true);
      break;
    case 'trainer':
    case 'beginPair':
    case 'newTrainer':
    case 'bars':
    case 'newBars':
    case 'strap':
    case 'newStrap':
      await pair(a);
      break;
    case 'coach':
      loadDefault();
      paint();
      break;
    case 'details':
      ui.steps(s);
      break;
    case 'viewSteps':
      ui.steps(s, getPlan(id));
      break;
    case 'mode':
      ui.modePanel(s);
      break;
    case 'selectMode':
      s.mode = id;
      close();
      paint();
      break;
    case 'routeInfo':
      ui.routeDetails(s);
      break;
    case 'route': {
      const route = s.courses.find((c) => c.key === id);
      if (s.route === route) {
        ui.routeDetails(s);
        break;
      }
      chooseRoute(id);
      document.querySelector('.hero')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      break;
    }
    case 'selectWorkout':
      select(getPlan(id));
      break;
    case 'build':
      editor();
      break;
    case 'editWorkout':
      editor(getPlan(id));
      break;
    case 'removeWorkout':
      modal(
        'Remove workout?',
        `<p>Remove ${esc(getPlan(id).title)} from this browser?</p><div class="row">${button('confirmDelete', 'Remove', 'primary', 'data-id="' + esc(id) + '"') + button('close', 'Cancel', 'soft')}</div>`,
      );
      break;
    case 'confirmDelete':
      s.custom = s.custom.filter((c) => c.id !== id);
      writeLocal('workouts', s.custom);
      if (s.plan.id === id) loadDefault();
      close();
      paint();
      break;
    case 'removeCourse':
      modal(
        'Remove course?',
        `<p>Remove ${esc(s.courses.find((c) => c.key === id).name)} from this browser? Rides on it stay in your history.</p><div class="row">${button('dropCourse', 'Remove', 'primary', 'data-id="' + esc(id) + '"') + button('close', 'Cancel', 'soft')}</div>`,
      );
      break;
    case 'dropCourse':
      await dropCourse(id); // first, or a reload right after brings it back
      s.courses = s.courses.filter((c) => c.key !== id);
      if (s.route.key === id) s.route = courseFor(s.plan);
      close();
      paint();
      break;
    case 'removeRow':
      el.closest('.editor-row').remove();
      break;
    case 'addStep':
      $('rows').insertAdjacentHTML('beforeend', editorRow());
      break;
    case 'repeatSteps': {
      const rows = [...$('rows').children];
      if (rows.length > 250) throw new Error('Maximum 500 steps.');
      rows.forEach((e) => $('rows').append(e.cloneNode(true)));
      break;
    }
    case 'zwo':
      $('zwoFile').click();
      break;
    case 'gpx':
      $('gpxFile').click();
      break;
    case 'zwoExport': {
      const p = getPlan(id);
      download(buildZwo(p, s.settings.ftp), 'application/xml', p.title + '.zwo');
      break;
    }
    case 'showRide':
      await openSaved(id);
      break;
    case 'recover':
      await recover(reading);
      break;
    case 'doneToday':
      await openSaved(s.agenda.history.find((h) => h.workoutId === s.agenda.today.id).id);
      break;
    case 'fit':
    case 'tcx':
      if (reading?.source === 'trainer')
        download(
          (a === 'fit' ? buildFit : buildTcx)(reading, { course: exportCourse(reading) }),
          a === 'fit' ? 'application/octet-stream' : 'application/xml',
          'Viro ' + new Date(reading.startedAt).toISOString().slice(0, 10) + ' ' + reading.title + '.' + a,
        );
      break;
    case 'strava':
    case 'stravaAgain': {
      // No await before sendToStrava: its sign-in window must open within this click.
      const ride = reading;
      if (!ride || ride.source !== 'trainer' || !ride.samples?.length) break;
      const send = document.querySelector('[data-action="strava"]');
      if (send) send.disabled = true;
      try {
        const id = await sendToStrava(
          ride,
          exportCourse(ride),
          (text, activity) => {
            if (reading === ride) ui.stravaStatus(text, activity);
          },
          { again: a === 'stravaAgain' },
        );
        if (send && id && reading === ride) send.lastChild.textContent = 'On Strava';
        else if (send) send.disabled = false;
      } catch (e) {
        if (send) send.disabled = false;
        if (reading === ride)
          ui.stravaStatus(e.message || 'That did not work. You can still download the FIT file.', null, e.next || 'file');
      }
      break;
    }
    case 'stravaConnect':
      // Settings. No await before connectStrava: its window must open within this click.
      try {
        const who = await connectStrava();
        ui.stravaAccountLine(who ? 'Connected.' : '');
      } catch (e) {
        ui.stravaAccountLine(e.message);
      }
      break;
    case 'stravaDisconnect': {
      const revoked = await disconnectStrava();
      ui.stravaAccountLine(
        revoked
          ? 'Disconnected. Strava no longer lets Viro upload for you.'
          : 'Disconnected on this device. If Strava still lists Viro under My Apps, you can revoke it there.',
      );
      break;
    }
    case 'deleteRide':
      modal(
        'Delete this ride?',
        `<p>This removes ${esc(reading.title)} from your ride log and your coach’s history. Rides already on Strava stay there.</p><div class="row">${button('deleteConfirmed', 'Delete', 'primary') + button('close', 'Cancel', 'soft')}</div>`,
      );
      break;
    case 'deleteConfirmed':
      await api('ride/delete', { id: reading.id });
      await dropLocal(reading.id).catch(() => {});
      reading = null;
      close();
      await refresh(false, true);
      navigate('history');
      toast('Ride deleted.');
      break;
    case 'discardLocal':
      modal(
        'Discard local ride?',
        `<p>This removes the only local recovery copy of the ride.</p><div class="row">${button('discardConfirmed', 'Discard', 'primary') + button('close', 'Cancel', 'soft')}</div>`,
      );
      break;
    case 'discardConfirmed':
      await dropLocal(reading.id);
      close();
      await refresh(false, true);
      navigate('history');
      break;
  }
}
document.addEventListener('click', (e) => {
  const el = e.target.closest('[data-action]');
  if (el && !el.disabled) act(el.dataset.action, el.dataset.id, el).catch((e) => toast(e.message, 6000));
});
// Something typed and not saved yet. The phone must not throw it away.
$('sheet').addEventListener('input', (e) => {
  const form = e.target.closest('form');
  if (form) form.dataset.typed = '';
});
$('sheet').addEventListener('close', () => (done = ''));
$('sheet').addEventListener('click', (e) => {
  if (e.target === $('sheet')) {
    const box = e.target.getBoundingClientRect();
    if (e.clientX < box.left || e.clientX > box.right || e.clientY < box.top || e.clientY > box.bottom)
      close();
  }
});
document.addEventListener('submit', async (e) => {
  e.preventDefault();
  const form = e.target;
  const submit = form.querySelector('[type=submit]');
  if (submit) submit.disabled = true;
  try {
    if (form.id === 'settingsForm') {
      const data = new FormData(form),
        changes = { quality: data.get('quality') };
      for (const key of ['ftp', 'kg', 'hills']) changes[key] = +data.get(key);
      for (const key of ['sounds', 'voice', 'ghost', 'mirror', 'positions', 'simulatedGears', 'autoResume'])
        changes[key] = data.has(key);
      close();
      saveSettings(changes);
      toast('Settings saved on this device.');
    }
    if (form.id === 'builder') saveBuilder(form);
    if (form.id === 'feedbackForm') await feedback(form);
    if (form.id === 'aiKey' || form.id === 'aiAsk') await aiSubmit(form, s, { paint });
  } catch (error) {
    toast(error.message, 6500);
  } finally {
    if (submit) submit.disabled = false;
  }
});
for (const id of ['gpxFile', 'zwoFile']) {
  $(id).onchange = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      if (file.size > 5000000) throw new Error('Please choose a file under 5 MB.');
      const text = await file.text();
      if (id === 'zwoFile') saveCustom(parseZwo(text, s.settings.ftp));
      else await addCourse(parseGpx(text, file.name.replace(/\.gpx$/i, '')));
    } catch (e) {
      toast(e.message, 6500);
    } finally {
      e.target.value = '';
    }
  };
}
// What each key does is in actions.mjs. 1 to 5 pick a camera view.
document.addEventListener('keydown', (e) => {
  if (!active || e.metaKey || e.ctrlKey || e.altKey || e.repeat) return;
  if ($('sheet').open || ['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName)) return;
  // A button on the pause card that has the focus takes its own Space.
  if (e.key === ' ' && e.target.closest?.('.pause-card button')) return;
  const view = viewForKey(e.key),
    a = view ? 'view:' + view : actionForKey(e.key);
  if (!a) return;
  e.preventDefault();
  active.action(a).catch((error) => toast(error.message));
});
document.addEventListener('visibilitychange', () => {
  if (document.hidden) active?.interrupt(active.run.demo ? 'The preview was hidden.' : 'Viro was hidden.');
  else if (active) active.wake();
  else if (!stopRemote) refresh(false, true);
});
window.addEventListener('pagehide', () => (active ? active.leave() : phone.leave(true)));
window.addEventListener('beforeunload', (e) => {
  if (active && !active.run.demo && !active.stopped) {
    // Let the trainer go before the browser asks. A rider who stays carries on by pedalling.
    active.interrupt('You were about to leave Viro.');
    e.preventDefault();
    e.returnValue = '';
  }
});
window.addEventListener('online', async () => {
  if (!active) {
    await retryPending();
    await refresh(false, true);
  }
});
async function init() {
  const own = localCourses().then((list) => list.map(ownCourse));
  s.courses = [...(await getCourses()), ...(await own.catch(() => []))];
  stravaReady();
  await refresh();
  recall(s.trainer, s.strap, s.bars).then((any) => any && paint());
  if (location.pathname === '/remote') remotePage();
  if (s.local.length)
    retryPending().then((n) => {
      if (n) refresh(false, true);
    });
  setInterval(() => {
    if (!active && !stopRemote && !document.hidden && !$('sheet').open) refresh(false, true);
  }, 45000);
  const showcase = new URLSearchParams(location.search).get('showcase');
  if (showcase !== null) {
    // The website embeds a demo ride: no service worker, no coach, no Strava.
    import('./showcase.mjs').then((m) => m.run({ s, start, getActive: () => active, course: showcase }));
    return;
  }
  loadAI(s).then(() => s.ai && paint());
  setInterval(() => phone.pulse(), 1000);
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('./sw.js').catch(() => {});
}
init().catch((e) => {
  $('main').innerHTML =
    `<div class="empty"><h2>Could not load your ride</h2><p>${esc(e.message)}</p><a href="/">Try again</a></div>`;
});
