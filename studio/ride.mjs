import {
  $,
  esc,
  icon,
  button,
  tool,
  km,
  num,
  modes,
  profile,
  miniMap,
  blocks,
  toast,
  close,
  mark,
} from './ui.mjs';
import { timeText, total } from './workouts.mjs';
import { Session, summarize, MAX_WATTS } from './session.mjs';
import { RideMotion } from './motion.mjs';
import { locate, crest } from './routes.mjs';
import { api, backup, upload, dropLocal, readLocal, writeLocal } from './data.mjs';
import { normalView, nextView, viewLabel } from './camera.mjs';
import { bluetoothError } from './bluetooth.mjs';

// Set whenever the page is hidden, cleared by the ride clock once it has seen it.
let wentHidden = false;
document.addEventListener('visibilitychange', () => {
  if (document.hidden) wentHidden = true;
});
const text = (id, value) => {
  const el = $(id);
  if (el && el.textContent !== String(value)) el.textContent = value;
};
const metric = (name, id, unit) =>
  `<div class="readout"><span>${name}</span><b id="${id}">–</b> <small>${unit}</small></div>`;
const control = (key, shape, title, style = '') =>
  button(key, icon(shape, 24), 'round ' + style, 'aria-label="' + title + '" title="' + title + '"');
function markup(run) {
  const r = run.route,
    p = run.plan;
  return `<div class="scene" style="background-image:url('./art/${r.id === 'custom' ? 'alpine' : r.id}.webp')">
    <canvas id="landscape"></canvas><div class="scene-shade"></div></div>
    <div class="hud">
      <div class="hud-top">
        <div class="chip glass">
          <span class="status-dot"></span><b>${esc(r.name)}</b><span id="modeLabel">${modes[run.mode]}</span>${run.demo ? '<b class="demo-badge">Demo</b>' : ''}
        </div>
        <div class="top-right">
          <div class="ride-tools glass">
            ${tool('camera', 'camera', 'Change view (C)') + tool('audio', 'audio', 'Toggle cues') + tool('focus', 'focus', 'Hide panels') + tool('fullscreen', 'full', 'Full screen')}
          </div>
          <div class="map-box glass">
            <div class="eyeline"><span id="climbLabel">Road ahead</span><strong id="grade">0%</strong></div>
            ${profile(r, true)}
            <div class="map-stats"><b id="crest"></b><span><span id="lap">Lap 1</span> · <span id="lapRemaining">${km(r.length)} km left</span></span></div>
            ${miniMap(r, true)}
          </div>
        </div>
      </div>
      <div class="hud-bottom">
        <div class="ride-alert" id="alert" hidden role="alert"></div>
        <div class="cue glass" id="cue"></div>
        <div class="deck glass">
          <div class="readouts">
            <div class="readout main"><span>Power</span><b id="power">–</b> <small>W</small>
              <div id="targetRow">target <b id="target">–</b> W</div>
              <div class="effort"><i id="effortBar"></i><span></span></div>
            </div>
            ${metric('Heart rate', 'heart', 'bpm')}${metric('Cadence', 'cadence', 'rpm')}
            ${metric('Speed', 'speed', 'km/h')}${metric('Distance', 'distance', 'km')}${metric('Ascent', 'ascent', 'm')}
          </div>
          <div class="interval">
            <div class="step-head"><span class="step-number" id="stepLabel"></span>
              <span class="ride-clock"><b id="rideTime">00:00</b><span id="totalTime">${run.planned ? ' / ' + timeText(run.planned) : ''}</span></span></div>
            ${run.planned ? blocks(p, true) : '<div class="open-title">' + icon('mountain') + ' Open ride</div>'}
            <div class="timeline"><span id="intervalLeft"></span><span id="nextStep"></span></div>
            <div id="limitText">${p.cadence ? p.cadence.join('–') + ' rpm' : ''} ${p.hrLimit ? ' · &lt; ' + p.hrLimit + ' bpm' : ''}</div>
            <div id="ghost" hidden></div>
          </div>
          <div class="ride-actions">
            <div id="shiftPanel" class="gear-controls" ${!run.canShift ? 'hidden' : ''}>
            ${control('down', 'minus', 'Easier')}<div><small id="gearLabel">${run.isErg ? 'Adjust' : 'Gear'}</small><b id="gear">6</b></div>${control('up', 'plus', 'Harder')}
            </div>
            ${run.canErg ? button('erg', 'ERG <b id="ergState">' + (run.isErg ? 'on' : 'off') + '</b>', 'erg-toggle', 'id="ergButton" aria-pressed="' + run.isErg + '" title="Switch ERG on or off (E)"') : ''}
            ${run.planned ? control('skip', 'skip', 'Skip to next step') : ''}
            ${control('pause', 'pause', 'Pause ride') + control('finish', 'stop', 'Finish ride', 'finish')}
          </div>
        </div>
        <div class="live-credit">${r.id === 'aurora' ? 'Aurora Valley · Viro' : r.id === 'custom' ? 'Local GPX · Viro' : '© OpenStreetMap contributors · ©swisstopo'}</div>
      </div>
      <div class="pause-screen" hidden id="hold"></div>
      <button id="unfocus" class="glass" data-action="focus" aria-label="Show panels">${icon('focus')}</button>
    </div>`;
}

function audioGuide(on, voice) {
  let audio,
    muted = !on && !voice;
  try {
    if (window.AudioContext) {
      audio = new AudioContext();
      audio.resume().catch(() => {});
    }
  } catch {}
  return {
    get muted() {
      return muted;
    },
    toggle() {
      muted = !muted;
      if (muted) window.speechSynthesis?.cancel();
      return muted;
    },
    cue(message) {
      if (muted) return;
      if (audio && (on || !voice)) {
        try {
          const time = audio.currentTime;
          for (const [i, freq] of [587, 880].entries()) {
            const oscillator = audio.createOscillator(),
              volume = audio.createGain();
            oscillator.frequency.value = freq;
            const t = time + i * 0.115;
            volume.gain.setValueAtTime(0, t);
            volume.gain.linearRampToValueAtTime(0.085, t + 0.015);
            volume.gain.exponentialRampToValueAtTime(0.0001, t + 0.42);
            oscillator.connect(volume).connect(audio.destination);
            oscillator.start(t);
            oscillator.stop(t + 0.46);
          }
        } catch {}
      }
      if (voice && window.speechSynthesis) {
        const phrase = new SpeechSynthesisUtterance(message);
        phrase.lang = 'en-GB';
        speechSynthesis.cancel();
        speechSynthesis.speak(phrase);
      }
    },
    close() {
      audio?.close().catch(() => {});
      if (voice) window.speechSynthesis?.cancel();
    },
  };
}

export class RideView {
  constructor(s, demo, onFinish, recovery = null) {
    this.s = s;
    this.onFinish = onFinish;
    this.run = new Session(s.plan, s.route, s.mode, demo ? 'demo' : 'trainer', s.settings);
    if (recovery) this.run.recover(recovery, s.agenda.date);
    this.motion = new RideMotion(this.run);
    this.guide = audioGuide(s.settings.sounds, s.settings.voice);
    this.ack = 0;
    this.stopped = false;
    this.lastBlock = -1;
    this.lastBackup = this.run.elapsed;
    this.lastTrace = -1;
    this.spinAt = this.run.elapsed;
    this.lastWarning = '';
    this.releasing = Promise.resolve(true);
    this.voiceHold = 0;
    this.trainer = s.trainer;
    this.beginning = false;
    // The camera view is a device preference, kept apart from ride settings.
    this.view = normalView(readLocal('camera', null));
  }
  async open() {
    const run = this.run;
    close();
    $('site').hidden = true;
    $('ride').hidden = false;
    document.body.classList.add('riding');
    $('ride').className = '';
    $('ride').innerHTML = markup(run);
    if (!run.demo) run.setVirtual(this.trainer.virtualGears);
    this.draw();
    this.soundIcon();
    this.createView();
    this.wake();
    this.last = performance.now();
    this.armAt = this.last;
    this.loop = setInterval(() => this.tick(), 200);
    if (run.settings.mirror && !this.s.agenda.app) {
      this.remote();
      this.relay = setInterval(() => this.remote(), 750);
    }
    if (run.settings.ghost) {
      const best = this.s.agenda.history
        .filter((h) => h.route === run.route.id && h.elapsed >= 60 && run.route.id !== 'custom')
        .sort((a, b) => b.distance / b.elapsed - a.distance / a.elapsed)[0];
      if (best)
        api('ride/' + best.id)
          .then((previous) => {
            if (!this.stopped) this.ghost = previous.samples;
          })
          .catch(() => {});
    }
  }
  async createView() {
    const { settings, route } = this.run;
    const quality =
      settings.quality === 'auto'
        ? matchMedia('(max-width: 960px), (pointer: coarse)').matches
          ? 'low'
          : 'high'
        : settings.quality;
    const flat = () => {
      if (!this.stopped) {
        $('ride').classList.add('flat-view');
        this.closeView();
      }
    };
    if (quality === 'map' || !window.WebGLRenderingContext) {
      flat();
      return;
    }
    try {
      const { createScenery } = await import('./scenery.mjs');
      if (this.stopped) return;
      const canvas = $('landscape');
      canvas.addEventListener(
        'webglcontextlost',
        (e) => {
          e.preventDefault();
          flat();
        },
        { once: true },
      );
      // Swiss courses ride the surveyed terrain, roads, buildings and trees.
      // Anything else, or a failed survey load, keeps the stylised scenery.
      let scene = null;
      if (['alpine', 'buchenegg', 'zurich'].includes(route.id) && settings.scenery !== 'stylised') {
        try {
          const { createField } = await import('./field/landscape.mjs');
          scene = await createField(canvas, { profile: route, quality });
        } catch (e) {
          console.warn('Surveyed scenery unavailable, using stylised view', e);
        }
      }
      if (this.stopped) {
        scene?.dispose();
        return;
      }
      this.scene =
        scene ||
        createScenery(canvas, {
          theme: route.id === 'custom' ? 'alpine' : route.id,
          quality,
          profile: route,
        });
      this.reduced = matchMedia('(prefers-reduced-motion: reduce)');
      this.resize = new ResizeObserver(() => this.requestFrame());
      this.resize.observe(canvas);
      this.requestFrame();
    } catch (e) {
      flat();
      console.warn('Map view active', e);
    }
  }
  closeView() {
    this.resize?.disconnect();
    cancelAnimationFrame(this.raf);
    this.scene?.dispose();
    this.scene = null;
  }
  requestFrame() {
    if (!this.stopped && this.scene && this.raf == null)
      this.raf = requestAnimationFrame((t) => this.frame(t));
  }
  frame(t) {
    this.raf = null;
    if (this.stopped || !this.scene) return;
    try {
      const { time, distance, speed } = this.motion.sample(t);
      const { grade, altitude, progress } = locate(this.run.route, distance);
      this.scene.render({
        distance,
        speed,
        grade,
        altitude,
        progress,
        time,
        view: this.view,
        cadence: this.run.current.rpm,
        coasting: !(this.run.current.watts > 0),
        // A paused ride draws single frames, so camera changes cut.
        still: !this.run.active,
        reducedMotion: this.reduced.matches,
      });
      if (this.run.active) this.requestFrame();
    } catch (e) {
      this.closeView();
      $('ride').classList.add('flat-view');
      console.warn('Map view active', e);
    }
  }
  async wake() {
    try {
      const lock = await navigator.wakeLock?.request('screen');
      if (this.stopped) await lock?.release();
      else this.wakeLock = lock;
    } catch {}
  }
  async command() {
    const r = this.run;
    if (!r.active || r.demo || this.beginning || this.stopped || r.mode === 'observe') return;
    this.gearing();
    try {
      if (!this.trainer.active) {
        this.beginning = true;
        await this.releasing;
        if (!r.active || this.stopped) return;
        await this.trainer.begin(r.control);
      }
      if (!r.active || this.stopped) return;
      // Ease into ERG. Avoid asking the trainer to raise brake torque at low cadence.
      const since = r.elapsed - (this.spinAt || 0);
      const top = Math.min(MAX_WATTS, Math.round(65 + since * 12));
      const watts = r.isErg ? Math.min(r.target || 60, top) : 60;
      if (r.isErg && ((r.current.rpm != null && r.current.rpm < 50) || r.current.watts <= 2)) return;
      await this.trainer.adjust({ pct: r.pct, watts, cap: MAX_WATTS, ratio: r.ratio, kg: r.settings.kg });
    } catch (e) {
      if (!this.stopped && r.active) {
        this.controlIssue = true;
        this.pause(bluetoothError(e));
      }
    } finally {
      this.beginning = false;
    }
  }
  // ERG on or off for the rest of this ride. The trainer is released (level, easy, Zwift gear reset)
  // and taken again in the new mode on the next tick, through the same path as pause and resume.
  toggleErg() {
    const r = this.run;
    if (this.stopped || this.finishing || !r.setErg(!r.isErg)) return;
    this.spinAt = r.elapsed; // ERG eases in from a light load again
    if (!r.demo && (this.trainer.active || this.beginning)) this.releasing = this.trainer.easy();
    if (!r.isErg) this.gearing();
    toast(
      r.isErg
        ? 'ERG on · holding ' + r.target + ' W' + (r.freeErg ? ' · shift to change by 5 W' : '')
        : 'ERG off · shift gears to set your power',
      2600,
    );
    this.draw();
    this.command();
  }
  // Follow the trainer: virtual gears while its Zwift service answers, simulated gears otherwise.
  gearing() {
    const r = this.run;
    if (r.demo || !r.setVirtual(this.trainer.virtualGears)) return;
    if (!r.virtual && this.trainer.gearIssue)
      toast('Virtual shifting stopped. Simulated gears keep resistance under your control.');
    this.draw();
  }
  tick() {
    if (this.stopped) return;
    const r = this.run,
      now = performance.now(),
      away = wentHidden;
    let dt = (now - this.last) / 1000;
    this.last = now;
    wentHidden = document.hidden;
    // A long gap means the screen was off or the tab hidden: the session pauses.
    // A gap while the page stayed visible is our own doing (building scenery,
    // loading the next stretch of terrain), so the rider keeps their time.
    if (dt > 3 && dt < 30 && !away) dt = 3;
    if (r.phase === 'paused' && !this.finishing) this.autoResume(now);
    if (r.phase === 'paused' || this.finishing) return;
    const values = this.trainer.read(now);
    if (r.phase === 'waiting' && this.trainer.lastPower <= this.armAt) values.watts = null;
    values.hr = this.s.strap.read(now) ?? values.hr;
    r.tick(dt, Date.now(), values);
    if (r.phase === 'paused') {
      this.pause(r.endMessage, r.autoPaused);
      return;
    }
    if (r.done) {
      this.finish();
      return;
    }
    if (!r.demo && r.elapsed - this.lastBackup >= 10) {
      this.lastBackup = r.elapsed;
      backup(r.checkpoint(this.s.agenda.date)).catch(() => {
        if (!this.storageWarn) {
          this.storageWarn = true;
          toast('Local recovery unavailable. Keep this tab open until the ride saves.');
        }
      });
    }
    if (r.active) {
      this.motion.record(r, now);
      this.requestFrame();
      const idx = r.step?.index ?? 0;
      if (this.lastBlock !== idx) {
        this.lastBlock = idx;
        if (r.step) this.guide.cue(r.step.label + '. ' + (r.step.cue || ''));
      }
      if (r.warning && r.warning !== this.lastWarning && now > this.voiceHold) {
        this.guide.cue(r.warning);
        this.voiceHold = now + 20000;
      }
      this.lastWarning = r.warning;
      this.command();
    }
    this.draw();
  }
  draw() {
    const r = this.run,
      step = r.step,
      pos = r.position,
      v = r.current;
    for (const [id, n] of [
      ['power', v.watts],
      ['cadence', v.rpm],
      ['heart', v.hr],
      ['ascent', pos.ascent],
    ])
      text(id, num(n));
    text('speed', (r.speed * 3.6).toFixed(1));
    text('distance', (r.distance / 1000).toFixed(2));
    text('rideTime', timeText(r.elapsed));
    text('stepLabel', step ? step.label : 'Free ride');
    $('targetRow').hidden = r.target == null;
    text('target', num(r.target));
    text('grade', (r.grade > 0 ? '+' : '') + r.grade.toFixed(1) + '%');
    text('gear', this.adjustText());
    text('gearLabel', r.freeErg ? 'Target' : r.isErg ? 'Adjust' : r.virtual ? 'Gear · ' + r.topGear : 'Gear');
    const erg = $('ergButton');
    if (erg) {
      erg.hidden = !r.canErg;
      erg.setAttribute('aria-pressed', String(r.isErg));
      erg.classList.toggle('on', r.isErg);
      text('ergState', r.isErg ? 'on' : 'off');
    }
    // The question riders ask on a climb: how far, and how much higher.
    const top = crest(r.route, pos.meters);
    text('climbLabel', top ? 'To the top' : 'Road ahead');
    text('crest', top ? km(top.meters) + ' km · ' + Math.round(top.rise) + ' m to go' : '');
    $('grade').classList.toggle('up', r.grade >= 3);
    text('lap', 'Lap ' + (pos.lap + 1));
    text('lapRemaining', km(r.route.length - pos.meters) + ' km left');
    text(
      'intervalLeft',
      step ? timeText(Math.ceil(step.remaining)) + ' left · ' + step.label : 'Lap ' + (pos.lap + 1),
    );
    text('nextStep', step?.next ? 'Next · ' + step.next.label : step ? 'Final step' : modes[r.mode]);
    text('modeLabel', modes[r.control]);
    $('shiftPanel').hidden = !r.canShift;
    const waiting =
      !r.demo && v.watts == null && performance.now() - this.armAt > 10000
        ? 'No power signal. Wake the KICKR, close other trainer apps or end and pair again.'
        : 'Pedal to start · waiting for power';
    text(
      'cue',
      r.phase === 'waiting'
        ? waiting
        : step?.cue ||
            (step?.cadence
              ? 'Aim for ' + step.cadence + ' rpm'
              : r.plan.note || 'Ride at your own pace.'),
    );
    $('alert').hidden = !r.warning;
    text('alert', r.warning);
    $('effortBar').style.width =
      Math.min(100, Math.max(0, ((v.watts || 0) / (r.target || r.settings.ftp)) * 50)) + '%';
    $('mapDot').setAttribute('cx', pos.mapX);
    $('mapDot').setAttribute('cy', pos.mapY);
    $('profileMark').setAttribute('transform', 'translate(' + pos.progress * 500 + ' 0)');
    if (r.planned) {
      $('blockMark').setAttribute(
        'transform',
        'translate(' + Math.min(1, r.elapsed / total(r.plan)) * 600 + ' 0)',
      );
      if (r.samples.length !== this.lastTrace) {
        this.lastTrace = r.samples.length;
        const stepSize = Math.max(1, Math.floor(r.samples.length / 900));
        const max = Math.max(100, ...r.plan.steps.map((s) => Math.max(s.from, s.to))) * 1.12;
        let line = '';
        for (let i = 0; i < r.samples.length; i += stepSize) {
          const a = r.samples[i];
          line +=
            (i ? 'L' : 'M') +
            ((a.t / total(r.plan)) * 600).toFixed(1) +
            ' ' +
            Math.max(0, 66 - (a.watts / max) * 65).toFixed(1);
        }
        $('powerTrace').setAttribute('d', line);
      }
    }
    if (this.ghost) {
      const last = this.ghost[Math.floor(r.elapsed)];
      $('ghost').hidden = !last;
      if (last)
        text(
          'ghost',
          'Best ride · ' +
            Math.abs(Math.round(r.distance - last.distance)) +
            ' m ' +
            (r.distance >= last.distance ? 'ahead' : 'behind'),
        );
    }
  }
  adjustText() {
    const r = this.run;
    if (r.freeErg) return r.target + ' W';
    return r.isErg ? (r.bias > 0 ? '+' : '') + r.bias + ' W' : String(r.gear);
  }
  shift(dir) {
    const r = this.run;
    if (this.stopped || !r.active || !r.canShift) return;
    r.shift(dir);
    this.draw();
    this.command();
  }
  pause(reason = 'Paused', auto = false) {
    if (this.stopped || this.finishing || this.run.done) return;
    const r = this.run;
    r.pause(reason, auto);
    this.pausedAt = performance.now();
    this.motion.reset(r);
    this.requestFrame();
    if (!r.demo) {
      this.releasing = this.trainer.easy().then((ok) => {
        if (!ok && !this.stopped && r.phase === 'paused') {
          this.releaseWarning = true;
          text(
            'releaseMessage',
            'Resistance change unconfirmed. Stop pedalling. Disconnect and check the trainer before pairing again.',
          );
          this.trainer.dev?.gatt.disconnect();
        }
        return ok;
      });
      backup(r.checkpoint(this.s.agenda.date)).catch(() => {});
    }
    this.pauseUI();
  }
  // Pedalling again after an auto-pause restarts the ride, so the rider never has to reach a screen.
  // A pause the rider chose, a lost signal and an open "Finish ride?" question all wait for Resume.
  autoResume(now) {
    const r = this.run;
    if (!r.autoPaused || r.demo || r.settings.autoResume === false) return;
    if (this.confirming || this.releaseWarning || this.controlIssue || !this.trainer.connected) return;
    if (now - this.pausedAt < 1500 || this.trainer.lastPower <= this.pausedAt) return;
    const v = this.trainer.read(now);
    if (!(v.watts > 2) || v.rpm === 0) return;
    // ERG paused for a slow cadence: wait until the legs are spinning before it takes hold again.
    if (r.isErg && v.rpm != null && v.rpm < 50) return;
    r.autoPaused = false;
    this.resume();
  }
  pauseUI(confirm = false) {
    const r = this.run;
    this.confirming = confirm;
    const disconnected = !r.demo && !this.trainer.connected;
    $('ride').classList.remove('clean');
    $('hold').hidden = false;
    $('hold').innerHTML = `<div class="pause-card glass">
      <div class="origin">${r.demo ? 'Preview' : esc(r.route.name)} · ${timeText(r.elapsed)}</div>
      <h2>${confirm ? 'Finish ride?' : disconnected ? 'Reconnect trainer' : 'Ride paused'}</h2>
      <p>${confirm ? (r.demo ? 'This preview will not be saved.' : r.samples.length ? 'Save the work you’ve done, including a partial workout.' : 'You haven’t recorded any power yet.') : esc(r.endMessage)}</p>
      <small id="releaseMessage">${this.releaseWarning ? 'Resistance change unconfirmed. Stop pedalling and check the trainer.' : ''}</small>
      <div class="row">${
        confirm
          ? button('saveFinish', r.demo || !r.samples.length ? 'End ride' : 'Finish & save', 'primary') +
            button('cancelFinish', 'Keep riding', 'soft')
          : (disconnected
              ? button('repair', 'Pair trainer', 'primary')
              : this.controlIssue
                ? button('observe', 'Use sensors only', 'primary')
                : button('resume', icon('play') + 'Resume', 'primary')) +
            button('finish', 'Finish ride', 'soft')
      }</div>
      ${confirm && !r.demo && r.samples.length && r.elapsed < 60 ? button('discardTest', 'Discard short pairing test', 'textbutton short-test') : ''}
      ${!confirm && disconnected ? '<p class="sub">Close other apps using the KICKR and wake it by pedalling.</p>' : ''}
    </div>`;
  }
  async resume() {
    if (this.stopped || this.run.phase !== 'paused') return;
    const ok = await this.releasing;
    if (this.stopped) return;
    if (!this.run.demo && (!ok || !this.trainer.connected || this.releaseWarning)) {
      this.pauseUI();
      return;
    }
    this.spinAt = this.run.elapsed;
    this.run.arm();
    this.last = performance.now();
    this.armAt = this.last;
    $('hold').hidden = true;
    this.wake();
    this.draw();
  }
  async finish(discard = false) {
    if (this.finishing || this.stopped) return;
    this.finishing = true;
    this.stopped = true;
    const r = this.run,
      ride = r.record();
    clearInterval(this.loop);
    clearInterval(this.relay);
    this.closeView();
    if (this.liveKey) api('live', { key: this.liveKey, close: true }, 2000).catch(() => {});
    this.wakeLock?.release().catch(() => {});
    this.guide.close();
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    $('hold').hidden = false;
    $('hold').innerHTML =
      '<div class="pause-card glass"><h2>' +
      (r.demo ? 'Ending preview' : 'Saving your ride…') +
      '</h2></div>';
    const end = !r.demo
      ? this.releasing
          .then(() => this.trainer.easy(true))
          .then((ok) => {
            if (!ok) {
              this.trainer.dev?.gatt.disconnect();
              return false;
            }
            return true;
          })
      : Promise.resolve(true);
    let finished;
    if (discard) {
      await dropLocal(ride.id).catch(() => {});
    } else if (ride.samples.length && ride.samples.some((s) => s.watts > 0)) {
      finished = { ...ride, ...summarize(ride) };
      if (!r.demo) {
        try {
          finished = { ...finished, ...(await upload(ride)) };
        } catch (error) {
          finished.state = 'queued';
          try {
            await backup(finished, 'queued');
          } catch {
            finished.state = 'unsaved';
          }
        }
      }
    }
    const ok = await end;
    $('ride').hidden = true;
    $('ride').innerHTML = '';
    document.body.classList.remove('riding');
    $('site').hidden = false;
    this.onFinish(finished, ok && !this.releaseWarning, discard);
  }
  setView(id) {
    this.view = normalView(id);
    writeLocal('camera', this.view);
    if (!this.scene) return;
    toast(viewLabel(this.view), 1300);
    this.requestFrame();
  }
  soundIcon() {
    const button = $('ride').querySelector('[data-action="audio"]');
    button.innerHTML = icon(this.guide.muted ? 'mute' : 'audio', 21);
    button.setAttribute('aria-pressed', String(!this.guide.muted));
  }
  async action(a) {
    const r = this.run;
    if (this.stopped) return;
    if (a === 'down' || a === 'up') this.shift(a === 'up' ? 1 : -1);
    if (a === 'erg') this.toggleErg();
    if (a === 'pause' && r.phase !== 'paused') this.pause();
    if (a === 'finish') {
      if (r.phase !== 'paused') this.pause();
      this.pauseUI(true);
    }
    if (a === 'cancelFinish') this.pauseUI(false);
    if (a === 'resume') await this.resume();
    if (a === 'observe') {
      if (!(await this.releasing) || !(await this.trainer.easy(true))) {
        this.releaseWarning = true;
        this.trainer.dev?.gatt.disconnect();
        this.pauseUI();
        return;
      }
      this.controlIssue = false;
      r.mode = 'observe';
      r.erg = null;
      await this.resume();
    }
    if (a === 'repair') {
      try {
        await this.trainer.pair();
        if (!this.trainer.control) r.mode = 'observe';
        this.releaseWarning = false;
        this.controlIssue = false;
        this.releasing = Promise.resolve(true);
        r.endMessage = 'Trainer connected. Pedal easily to restart.';
        this.pauseUI();
      } catch (e) {
        r.endMessage = bluetoothError(e);
        this.pauseUI();
      }
    }
    if (a === 'skip' && r.active && r.step?.next) {
      if (this.confirmSkip > performance.now()) {
        r.stepNext();
        this.confirmSkip = 0;
        $('ride').querySelector('.interval').innerHTML =
          blocks(r.plan, true) +
          '<div class="timeline"><span id="intervalLeft"></span><span id="nextStep"></span></div>';
        this.draw();
      } else {
        this.confirmSkip = performance.now() + 3500;
        toast('Press skip again to advance. No extra time will be logged.', 3400);
      }
    }
    if (a === 'saveFinish') await this.finish();
    if (a === 'discardTest' && !r.demo && r.elapsed < 60 && r.phase === 'paused') {
      if (this.confirmDiscard > performance.now()) await this.finish(true);
      else {
        this.confirmDiscard = performance.now() + 4000;
        toast('Tap again to discard this short test. It will not be saved.', 3600);
      }
    }
    if (a === 'audio') {
      this.guide.toggle();
      this.soundIcon();
    }
    if (a === 'focus') $('ride').classList.toggle('clean');
    if (a === 'camera') this.setView(nextView(this.view));
    if (a.startsWith('view:')) this.setView(a.slice(5));
    if (a === 'fullscreen') {
      if (document.fullscreenElement) await document.exitFullscreen();
      else if (document.documentElement.requestFullscreen)
        await document.documentElement.requestFullscreen();
      else toast('Add Viro to your Home Screen for a larger view.');
    }
  }
  async remote() {
    if (this.pulsing || this.stopped) return;
    const r = this.run;
    this.pulsing = true;
    try {
      const packet = await api(
        'live',
        {
          key: this.liveKey,
          ack: this.ack,
          value: {
            id: r.id,
            mode: r.control,
            erg: r.isErg,
            canErg: r.canErg,
            adjust: this.adjustText(),
            gear: r.gear,
            bias: r.bias,
            demo: r.demo,
            phase: r.phase,
            message: r.phase === 'paused' ? r.endMessage : '',
            title: r.plan.title,
            course: r.route.name,
            step: r.step?.label || 'Free ride',
            remaining: r.step?.remaining ?? null,
            elapsed: r.elapsed,
            watts: r.current.watts,
            rpm: r.current.rpm,
            hr: r.current.hr,
            target: r.target,
            warning: r.warning,
            distance: r.distance,
          },
        },
        3000,
      );
      if (packet.busy) {
        if (!this.remoteWarning) {
          this.remoteWarning = true;
          toast('Another ride is using the remote. This ride stays on this screen.');
        }
        return;
      }
      this.liveKey = packet.key;
      if (this.stopped) {
        await api('live', { key: this.liveKey, close: true }, 2000);
        return;
      }
      for (const c of packet.commands) {
        if (c.n <= this.ack) continue;
        this.ack = c.n;
        if (c.action === 'resume') {
          if (r.phase === 'paused') await this.resume();
          continue;
        }
        if (!r.active) continue;
        if (c.action === 'pause') this.pause('Paused from your other screen.');
        else if (c.action === 'up' || c.action === 'down') this.shift(c.action === 'up' ? 1 : -1);
        else if (c.action === 'ease') this.shift(-1);
        else if (c.action === 'erg') this.toggleErg();
        else if (c.action === 'camera') this.setView(nextView(this.view));
      }
    } catch {
    } finally {
      this.pulsing = false;
    }
  }
}

export function openRemote(exit) {
  const main = $('main');
  $('header').hidden = true;
  main.innerHTML = `<section class="remote">
    <div class="row split"><div class="brand">${mark()}</div>${button('home', icon('close') + 'Exit remote', 'soft')}</div>
    <div id="remoteWait" class="empty">${icon('phone', 42)}<h2>Waiting for your ride</h2><p>Start riding on the Mac. Keep both devices on the same private connection with the phone remote enabled.</p></div>
    <div id="remoteNow" hidden>
      <div class="origin" id="remoteTitle"></div>
      <h1 id="remoteStep"></h1><div id="remoteStatus"></div>
      <div class="remote-watts"><b id="remoteWatts"></b> W <span id="remoteTarget"></span></div>
      <div class="remote-values"><span id="remoteHr"></span><span id="remoteRpm"></span><span id="remoteClock"></span></div>
      <div class="remote-actions"><button id="remDown" aria-label="Easier">${icon('minus', 48)}</button><div id="remoteGear"></div><button id="remUp" aria-label="Harder">${icon('plus', 48)}</button></div>
      <button id="remErg" class="soft" aria-pressed="false">ERG <b id="remErgState">off</b></button>
      <button id="remPause" class="primary">${icon('pause')} Pause ride</button>
      <button id="remResume" class="primary" hidden>${icon('play')} Resume ride</button>
      <button id="remCamera" class="soft">${icon('camera')} Change view</button>
      <p class="sub">Finish on the rider screen.</p>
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
  $('remResume').onclick = () => press('resume');
  $('remCamera').onclick = () => press('camera');
  $('remErg').onclick = () => press('erg');
  async function update() {
    if (closed || busy) return;
    busy = true;
    try {
      last = await api('live', undefined, 3000);
    } catch {
      last = null;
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
          : v.message || 'Paused'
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
    $('remPause').hidden = v.phase === 'paused';
    $('remResume').hidden = v.phase !== 'paused';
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
