// The second screen: choose and start a ride on another device, then its live numbers and controls.
import { $, esc, icon, button, modes, num, toast, mark } from './ui.mjs';
import { timeText } from './workouts.mjs';
import { onPhone } from './actions.mjs';
import { api } from './data.mjs';

const READY =
  'You’re connected. Bring Viro to the front on the other screen. If this stays, check that “Allow phone remote” is on in its Ride settings.';
const OPEN =
  'Open Viro on the rider screen, then choose and start your ride here. Both devices need the same private connection, and “Allow phone remote” has to be on in Ride settings.';
const [PAUSE, RESUME] = onPhone('toggle').split(' · ');
const [HIDE, SHOW] = onPhone('focus').split(' · ');
const SKIP = onPhone('skip');
const text = (id, value) => {
  const el = $(id);
  if (el && el.textContent !== String(value)) el.textContent = value;
};
const waiting = (title, body) => {
  text('remoteWaitTitle', title);
  text('remoteWaitText', body);
};

const FROM = [
  ['coach', 'From your coach'],
  ['own', 'Your workouts'],
  ['library', 'Workout library'],
];
const options = (list) => list.map(([id, label]) => `<option value="${esc(id)}">${esc(label)}</option>`).join('');

/** Before a ride: the rider screen's choices, and a button to start. press(action, pick) sends one; false if it failed. */
function chooser(press) {
  const drawn = {}, // what each list was last built from
    picked = {}; // what was chosen here, until the rider screen has it or has had time to refuse
  let now,
    starting = 0;
  // A list is only rebuilt when it changed: doing it while the phone has it open would close it.
  const list = (id, html, value) => {
    if (drawn[id] !== html) $(id).innerHTML = drawn[id] = html;
    if ($(id).value !== value) $(id).value = value;
  };
  for (const [id, what] of [
    ['homeWorkout', 'workout'],
    ['homeCourse', 'course'],
    ['homeMode', 'mode'],
  ])
    $(id).onchange = async (e) => {
      const mine = (picked[what] = { id: e.target.value, until: Date.now() + 5000 });
      if (!(await press(what, mine.id)) && picked[what] === mine) delete picked[what];
    };
  $('homeStart').onclick = async () => {
    starting = Date.now() + 5000;
    draw({ ...now, message: '' }); // the tap shows at once; an old reason was about an earlier try
    if (!(await press('start'))) {
      starting = 0;
      draw(now);
    }
  };
  function draw(v) {
    now = v;
    const chosen = (what) => {
      if (picked[what] && (picked[what].id === v[what] || Date.now() > picked[what].until)) delete picked[what];
      return picked[what]?.id ?? v[what];
    };
    const workout = chosen('workout'),
      plan = v.workouts.find((p) => p.id === workout);
    // What the rider screen says always wins: it is the reason when a start did not happen.
    if (v.message) starting = 0;
    const busy = v.busy || starting > Date.now();
    text('homeTrainer', v.ready ? v.trainer + ' connected' : 'No trainer connected');
    text(
      'homeTitle',
      v.done ? 'Ride ended' : v.ready ? 'Choose your ride' : v.known ? 'Reconnect the trainer' : 'Connect the trainer',
    );
    text(
      'homeText',
      v.message ||
        v.done ||
        (v.ready
          ? v.advice
          : v.known
            ? 'Wake it by pedalling. Viro connects it again when you start.'
            : 'Do this once on the rider screen. Then you can choose and start your rides here.'),
    );
    $('homeText').hidden = !$('homeText').textContent;
    list(
      'homeWorkout',
      FROM.map(([from, label]) => {
        const some = v.workouts.filter((p) => p.from === from);
        return some.length
          ? `<optgroup label="${label}">${options(some.map((p) => [p.id, p.title + (p.time ? ' · ' + p.time : '')]))}</optgroup>`
          : '';
      }).join(''),
      workout,
    );
    text('homeAbout', workout === v.workout ? [plan?.time || 'Open time', v.range].join(' · ') : plan?.time || '');
    list('homeCourse', options(v.courses.map((c) => [c.id, c.name + ' · ' + c.facts])), chosen('course'));
    list('homeMode', options(v.modes.map((id) => [id, modes[id] || id])), chosen('mode'));
    $('homeStart').disabled = busy || (!v.ready && !v.known);
    text(
      'homeStartText',
      busy
        ? v.ready
          ? 'Starting…'
          : 'Connecting…'
        : v.ready || !v.known
          ? 'Start ride'
          : v.mode === 'erg'
            ? 'Reconnect trainer' // after a new link ERG waits for a second press, as on the rider screen
            : 'Reconnect and start',
    );
  }
  return draw;
}

// `alone` is the page a phone opens from the Viro app (remote.html): there is no home screen to go back to.
export function openRemote({ alone = false } = {}) {
  const main = $('main');
  const start = alone ? READY : OPEN;
  $('header').hidden = true;
  main.innerHTML = `<section class="remote">
    <div class="row split"><div class="brand">${mark()}</div>${alone ? '' : button('home', icon('close') + 'Exit remote', 'soft')}</div>
    <div id="remoteWait" class="empty">${icon('phone', 42)}<h2 id="remoteWaitTitle">Waiting for your ride</h2><p id="remoteWaitText">${start}</p></div>
    <div id="remoteHome" class="remote-home" hidden>
      <div class="origin" id="homeTrainer"></div>
      <h1 id="homeTitle"></h1><p id="homeText" role="status"></p>
      <label>Workout<select id="homeWorkout"></select><small id="homeAbout"></small></label>
      <label>Course<select id="homeCourse"></select></label>
      <label>Trainer mode<select id="homeMode"></select></label>
      <button id="homeStart" class="primary">${icon('play')} <span id="homeStartText">Start ride</span></button>
    </div>
    <div id="remoteNow" hidden>
      <div class="origin" id="remoteTitle"></div>
      <h1 id="remoteStep"></h1><div id="remoteStatus"></div>
      <div class="remote-watts"><b id="remoteWatts"></b> W <span id="remoteTarget"></span></div>
      <div class="remote-values"><span id="remoteHr"></span><span id="remoteRpm"></span><span id="remoteClock"></span></div>
      <div class="remote-actions"><button id="remDown" aria-label="Easier">${icon('minus', 48)}</button><div id="remoteGear"></div><button id="remUp" aria-label="Harder">${icon('plus', 48)}</button></div>
      <button id="remPause" class="primary">${icon('pause')} ${PAUSE}</button>
      <button id="remResume" class="primary" hidden>${icon('play')} ${RESUME}</button>
      <div id="remMore" class="remote-more">
        <button id="remErg" class="soft" aria-pressed="false">${onPhone('erg')} <b id="remErgState">off</b></button>
        <button id="remSkip" class="soft">${icon('skip')} <span id="remSkipText">${SKIP}</span></button>
        <button id="remCamera" class="soft">${icon('camera')} ${onPhone('camera')}</button>
        <button id="remPanels" class="soft">${icon('focus')} <span id="remPanelsText">${HIDE}</span></button>
        <button id="remCues" class="soft" aria-pressed="true">${icon('audio')} ${onPhone('audio')} <b id="remCuesState">on</b></button>
        <button id="remFinish" class="soft">${icon('stop')} ${onPhone('end')}</button>
      </div>
      <div id="remAsk" class="remote-ask" hidden>
        <p id="remAskText"></p>
        <button id="remFinishYes" class="primary"></button>
        <button id="remFinishNo" class="soft">Keep riding</button>
      </div>
    </div>
  </section>`;
  let last,
    path = 'screen',
    asking = false, // "Finish and save?" is open
    skipUntil = 0, // the first tap on Next step counts until then
    ended = -Infinity,
    busy = false,
    closed = false,
    lock;
  navigator.wakeLock
    ?.request('screen')
    .then((l) => {
      if (closed) l.release();
      else lock = l;
    })
    .catch(() => {});
  const press = async (action, pick) => {
    if (!last) return false;
    try {
      await api('press', { id: last.id, action, pick }, 2500);
      return true;
    } catch {
      toast('Command not delivered. Check the rider screen.');
      return false;
    }
  };
  const showHome = chooser(press);
  const riding = () => !!last && last.phase !== 'home';
  const buttons = {
    remDown: 'down',
    remUp: 'up',
    remPause: 'pause',
    remResume: 'resume',
    remErg: 'erg',
    remCamera: 'camera',
    remPanels: 'focus',
    remCues: 'audio',
  };
  for (const [id, a] of Object.entries(buttons)) $(id).onclick = () => press(a);
  // A tap in a pocket or a slip must not lose a step or end the ride: both ask here before anything is sent.
  $('remSkip').onclick = () => {
    const sure = skipUntil > Date.now();
    skipUntil = sure ? 0 : Date.now() + 3500;
    if (sure) press('skip');
    show();
  };
  const ask = (open) => {
    asking = open;
    show();
  };
  $('remFinish').onclick = () => ask(true);
  $('remFinishNo').onclick = () => ask(false);
  $('remFinishYes').onclick = () => {
    press('finish');
    ask(false);
  };
  async function update() {
    if (closed || busy) return;
    busy = true;
    try {
      const before = riding();
      last = await api(path, undefined, 3000);
      if (last || alone) waiting('Waiting for your ride', start);
      if (before && !last) ended = Date.now();
      if (!last && Date.now() - ended < 60000)
        waiting('Ride ended', 'The summary is on the rider screen. Your next ride shows up here.');
    } catch (error) {
      last = null;
      // A server that was not restarted since an update only knows rides.
      if (error.status === 404) path = 'live';
      if (alone && error.status === 403)
        waiting('Scan the code again', 'Viro was restarted, so this link is out of date. Choose Phone remote in Viro and scan the new code.');
      else if (alone)
        waiting('Viro is out of reach', 'Check that Viro is open and that both devices are on the same Wi-Fi. This page keeps trying.');
    } finally {
      busy = false;
    }
    if (!closed) show();
  }
  function show() {
    $('remoteNow').hidden = !riding();
    $('remoteHome').hidden = last?.phase !== 'home';
    $('remoteWait').hidden = !!last;
    if (!riding()) {
      asking = false;
      skipUntil = 0;
      if (last) showHome(last);
      return;
    }
    const v = last,
      active = v.phase === 'active',
      paused = v.phase === 'paused';
    text('remoteTitle', (v.demo ? 'Demo · ' : '') + v.course + ' · ' + v.title);
    text('remoteStep', v.step);
    text(
      'remoteStatus',
      active
        ? v.warning || (v.remaining != null ? timeText(v.remaining) + ' left' : 'Free ride')
        : paused
          ? v.message || 'Paused'
          : 'Pedal to start',
    );
    text('remoteWatts', num(v.watts));
    text('remoteTarget', v.target ? 'of ' + v.target + ' W' : '');
    text('remoteHr', num(v.hr) + ' bpm');
    text('remoteRpm', num(v.rpm) + ' rpm');
    text('remoteClock', timeText(v.elapsed));
    text(
      'remoteGear',
      v.mode === 'observe'
        ? 'Sensors'
        : v.adjust != null
          ? (v.erg ? 'ERG ' : 'Gear ') + v.adjust
          : v.mode === 'erg'
            ? v.bias + ' W'
            : 'Gear ' + v.gear,
    );
    $('remErg').hidden = v.canErg === false || v.mode === 'observe';
    $('remErg').setAttribute('aria-pressed', String(!!v.erg));
    text('remErgState', v.erg ? 'on' : 'off');
    $('remErg').disabled = !active;
    $('remDown').disabled = $('remUp').disabled = !active || v.mode === 'observe';
    $('remPause').hidden = paused || asking;
    $('remPause').disabled = !active;
    $('remResume').hidden = !paused || asking;
    // Not while the trainer is reconnecting. The status line says why.
    $('remResume').disabled = v.ready === false;
    // null: a ride without steps. false: the last step.
    $('remSkip').hidden = v.canSkip == null;
    $('remSkip').disabled = !active || !v.canSkip;
    if (!active || !v.canSkip) skipUntil = 0;
    text('remSkipText', skipUntil > Date.now() ? 'Tap again' : v.skip || SKIP);
    $('remCamera').disabled = $('remPanels').disabled = $('remCues').disabled = paused;
    text('remPanelsText', v.panels === false ? SHOW : HIDE);
    text('remCuesState', v.cues === false ? 'off' : 'on');
    $('remCues').setAttribute('aria-pressed', String(v.cues !== false));
    $('remMore').hidden = asking;
    $('remAsk').hidden = !asking;
    text('remAskText', v.demo ? 'End the preview? It will not be saved.' : 'Finish and save this ride?');
    text('remFinishYes', v.demo ? 'End preview' : 'Finish & save');
  }
  update();
  const timer = setInterval(update, 850);
  return () => {
    closed = true;
    clearInterval(timer);
    lock?.release().catch(() => {});
    $('header').hidden = false;
  };
}
