// The second screen: live numbers, gears, ERG, camera and pause for a ride running on another device.
import { $, icon, button, num, toast, mark } from './ui.mjs';
import { timeText } from './workouts.mjs';
import { api } from './data.mjs';

const READY = 'You’re connected. Start the ride in Viro and it shows up here.';
const text = (id, value) => {
  const el = $(id);
  if (el && el.textContent !== String(value)) el.textContent = value;
};
const waiting = (title, body) => {
  text('remoteWaitTitle', title);
  text('remoteWaitText', body);
};

// `alone` is the page a phone opens from the Viro app (remote.html): there is no home screen to go back to.
export function openRemote({ alone = false } = {}) {
  const main = $('main');
  $('header').hidden = true;
  main.innerHTML = `<section class="remote">
    <div class="row split"><div class="brand">${mark()}</div>${alone ? '' : button('home', icon('close') + 'Exit remote', 'soft')}</div>
    <div id="remoteWait" class="empty">${icon('phone', 42)}<h2 id="remoteWaitTitle">Waiting for your ride</h2><p id="remoteWaitText">${alone ? READY : 'Start riding on the Mac. Keep both devices on the same private connection with the phone remote enabled.'}</p></div>
    <div id="remoteNow" hidden>
      <div class="origin" id="remoteTitle"></div>
      <h1 id="remoteStep"></h1><div id="remoteStatus"></div>
      <div class="remote-watts"><b id="remoteWatts"></b> W <span id="remoteTarget"></span></div>
      <div class="remote-values"><span id="remoteHr"></span><span id="remoteRpm"></span><span id="remoteClock"></span></div>
      <div class="remote-actions"><button id="remDown" aria-label="Easier">${icon('minus', 48)}</button><div id="remoteGear"></div><button id="remUp" aria-label="Harder">${icon('plus', 48)}</button></div>
      <button id="remErg" class="soft" aria-pressed="false">ERG <b id="remErgState">off</b></button>
      <button id="remPause" class="primary">${icon('pause')} Pause ride</button>
      <button id="remCamera" class="soft">${icon('camera')} Change view</button>
      <p class="sub">Resume or finish on the rider screen.</p>
    </div>
  </section>`;
  let last,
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
  const press = async (a) => {
    if (!last) return;
    try {
      await api('press', { id: last.id, action: a }, 2500);
    } catch {
      toast('Command not delivered. Check the rider screen.');
    }
  };
  $('remDown').onclick = () => press('down');
  $('remUp').onclick = () => press('up');
  $('remPause').onclick = () => press('pause');
  $('remCamera').onclick = () => press('camera');
  $('remErg').onclick = () => press('erg');
  async function update() {
    if (closed || busy) return;
    busy = true;
    try {
      last = await api('live', undefined, 3000);
      if (alone) waiting('Waiting for your ride', READY);
    } catch (error) {
      last = null;
      if (alone && error.status === 403)
        waiting('Scan the code again', 'Viro was restarted, so this link is out of date. Choose Phone remote in Viro and scan the new code.');
      else if (alone)
        waiting('Viro is out of reach', 'Check that Viro is open and that both devices are on the same Wi-Fi. This page keeps trying.');
    } finally {
      busy = false;
    }
    if (closed) return;
    $('remoteNow').hidden = !last;
    $('remoteWait').hidden = !!last;
    if (!last) return;
    const v = last;
    text('remoteTitle', (v.demo ? 'Demo · ' : '') + v.course + ' · ' + v.title);
    text('remoteStep', v.step);
    text(
      'remoteStatus',
      v.phase !== 'active'
        ? v.phase === 'waiting'
          ? 'Pedal to start'
          : 'Paused'
        : v.warning || (v.remaining != null ? timeText(v.remaining) + ' left' : 'Free ride'),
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
    $('remErg').disabled = v.phase !== 'active';
    $('remDown').disabled = $('remUp').disabled = v.phase !== 'active' || v.mode === 'observe';
    $('remPause').disabled = $('remCamera').disabled = v.phase !== 'active';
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
