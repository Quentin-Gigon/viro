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
  liveCredit,
} from './ui.mjs';
import { timeText, total } from './workouts.mjs';
import { Session, summarize, MAX_WATTS } from './session.mjs';
import { RideMotion } from './motion.mjs';
import { locate, crest } from './routes.mjs';
import { api, backup, upload, dropLocal, readLocal, writeLocal } from './data.mjs';
import { normalView, nextView, viewLabel } from './camera.mjs';
import { bestRide } from './ghost.mjs';
import { bluetoothError, covered } from './bluetooth.mjs';
import { showControls } from './manual.mjs';

// How long a paused ride keeps asking a lost trainer to come back, before it leaves it for other apps.
const REJOIN_FOR = 600000;
const LET_GO = 'Viro could not confirm that the trainer let go. Stop pedalling';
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
            <div class="readout main"><span>Power <i id="wkg" title="For each kilogram of your weight in Ride settings"></i></span><b id="power">–</b> <small>W</small>
              <div id="targetRow">target <b id="target">–</b> W</div>
              <div class="effort"><i id="effortBar"></i><span></span></div>
            </div>
            ${metric('Heart rate', 'heart', 'bpm')}${metric('Cadence', 'cadence', 'rpm')}
            ${metric('Speed', 'speed', 'km/h')}${metric('Distance', 'distance', 'km')}${metric('Ascent', 'ascent', 'm')}
          </div>
          <div class="interval${run.planned >= 3600 ? ' long' : ''}">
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
        <div class="live-credit">${liveCredit(r)}</div>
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
    // The website's live demo starts partway up the climb instead of at the foot.
    if (demo && s.showcaseStart) {
      this.run.distance = s.showcaseStart;
      this.run.position = locate(this.run.route, s.showcaseStart);
    }
    this.motion = new RideMotion(this.run);
    this.guide = audioGuide(s.settings.sounds, s.settings.voice);
    this.ack = 0;
    this.stopped = false;
    this.lastBlock = -1;
    this.drawn = this.run.plan; // what the workout chart shows
    this.back = this.run.position.back; // on the way back of a one-way course
    this.lastBackup = this.run.elapsed;
    this.lastTrace = -1;
    this.spinAt = this.run.elapsed;
    this.lastWarning = '';
    this.releasing = Promise.resolve(true);
    this.confirming = false; // the "Finish ride?" question is open
    this.rejoining = null; // the current attempt to get a lost trainer back
    this.pausedAt = 0;
    this.pedalling = null; // since when the rider has been pedalling during an automatic pause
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
    this.s.strap.hold();
    this.s.bars.hold();
    this.draw();
    this.soundIcon();
    this.deckSize = new ResizeObserver(() => this.fit());
    for (const el of $('ride').querySelectorAll('.deck, .readouts, .interval, .ride-actions')) this.deckSize.observe(el);
    this.createView();
    this.wake();
    this.last = performance.now();
    this.armAt = this.last;
    this.loop = setInterval(() => this.tick(), 200);
    if (run.settings.mirror) {
      this.remote();
      this.relay = setInterval(() => this.remote(), 750);
    }
    // Every imported route is called "custom", so rides on those cannot be compared. Nor can a ride with itself.
    if (run.settings.ghost && run.route.id !== 'custom') {
      const others = this.s.agenda.history.filter((h) => h.id !== run.id);
      bestRide(run.route, others, (id) => api('ride/' + id))
        .then((ghost) => (this.ghost = ghost))
        .catch(() => {});
    }
  }
  /** One after the other: a landscape that is still loading would draw on the canvas of the next one. */
  createView() {
    const turn = this.closeView();
    return (this.opening = Promise.resolve(this.opening).then(() => this.openView(turn)));
  }
  async openView(turn) {
    if (this.stopped || turn !== this.viewTurn) return;
    const { settings, route } = this.run;
    const quality =
      settings.quality === 'auto'
        ? matchMedia('(max-width: 960px), (pointer: coarse)').matches
          ? 'low'
          : 'high'
        : settings.quality;
    const flat = () => {
      if (!this.stopped && turn === this.viewTurn) {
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
      if (this.stopped || turn !== this.viewTurn) return;
      const canvas = $('landscape');
      canvas.addEventListener(
        'webglcontextlost',
        (e) => {
          e.preventDefault();
          flat();
        },
        { once: true },
      );
      // Tablets take the graphics away from an app in the background, and give them back later.
      canvas.addEventListener('webglcontextrestored', () => this.restoreView(), { once: true });
      // Most courses ride through the surveyed terrain, roads, buildings and trees.
      // Anything else, or a landscape that does not load, keeps the drawn scenery.
      let scene = null;
      if (settings.scenery !== 'stylised') {
        try {
          const { openLandscape } = await import('./landscapes.mjs');
          scene = await openLandscape(canvas, { profile: route, quality, view: this.view });
        } catch (e) {
          console.warn('Surveyed scenery unavailable, using stylised view', e);
        }
      }
      if (this.stopped || turn !== this.viewTurn) {
        scene?.dispose();
        return;
      }
      this.scene =
        scene ||
        createScenery(canvas, {
          theme: route.id === 'custom' ? 'alpine' : route.scenery || route.id,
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
  /** Returns the number of the view that may be opened next. One that is still loading then stays away. */
  closeView() {
    this.resize?.disconnect();
    cancelAnimationFrame(this.raf);
    this.raf = null;
    this.scene?.dispose();
    this.scene = null;
    return (this.viewTurn = (this.viewTurn || 0) + 1);
  }
  /** Draw the view again after the browser took the graphics away. If that keeps happening, the map stays. */
  restoreView() {
    if (this.stopped || (this.restored = (this.restored || 0) + 1) > 5) return;
    $('ride').classList.remove('flat-view');
    this.createView();
  }
  // The controls and the numbers people ride to always fit. Ascent, distance and speed make way for them, in that order.
  fit() {
    const deck = $('ride').querySelector('.deck');
    if (!deck) return;
    const extra = [...deck.querySelectorAll('.readout')].slice(3);
    for (const el of extra) el.hidden = false;
    while (extra.length && deck.scrollWidth > deck.clientWidth + 1) extra.pop().hidden = true;
    // Messages go above the panel (ride.css). "Press again" must not hide the button.
    document.body.style.setProperty('--panel-top', Math.ceil(innerHeight - deck.getBoundingClientRect().top) + 'px');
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
      const whole = this.scene.render({
        distance,
        speed,
        grade,
        altitude,
        progress,
        time,
        view: this.view,
        cadence: this.run.current.rpm,
        coasting: !(this.run.current.watts > 0),
        ghost: this.ghost?.at(time),
        // A paused ride draws single frames, so camera changes cut.
        still: !this.run.active,
        reducedMotion: this.reduced.matches,
      });
      // Something new may still be on its way to the graphics card. It appears in a later frame.
      if (this.run.active || whole === false) this.requestFrame();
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
      if (r.isErg && ((r.current.rpm != null && r.current.rpm < 50) || r.current.watts <= 2)) {
        // Just after a start the ride cannot pause itself yet. Holding the last target against slow legs would
        // stall them, so go back to the light load and climb again. Before the first target, leave the road level.
        if (!(r.grace > 0) || !this.trainer.lastCmd) return;
        this.spinAt = r.elapsed;
      }
      const since = r.elapsed - (this.spinAt || 0);
      const top = Math.min(MAX_WATTS, Math.round(65 + since * 12));
      const watts = r.isErg ? Math.min(r.target || 60, top) : 60;
      await this.trainer.adjust({ pct: r.pct, watts, cap: MAX_WATTS, ratio: r.ratio, kg: r.settings.kg });
    } catch (e) {
      if (!this.stopped && r.active) {
        if (covered(e)) this.interrupt('Viro was hidden.');
        else {
          this.controlIssue = true;
          this.pause(bluetoothError(e));
        }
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
    if (r.phase === 'paused' && !this.finishing) {
      // The numbers stay live, so a rider who starts pedalling sees that the trainer hears it.
      if (!r.demo) {
        const v = this.trainer.read(now);
        r.current = { ...v, hr: this.s.strap.read(now) ?? v.hr };
        this.draw();
      }
      this.autoResume(now);
      text('linkHint', this.trainer.lost?.why || 'Close other apps that use the trainer, and wake it by pedalling.');
    }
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
      if (this.back !== r.position.back) {
        this.back = r.position.back;
        toast(this.back ? 'End of the course. You turn round and ride back.' : 'Back at the start. The next lap begins.', 4000);
      }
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
    text('wkg', (Number.isFinite(v.watts) ? (v.watts / r.settings.kg).toFixed(1) : '–') + ' W/kg');
    text('speed', (r.speed * 3.6).toFixed(1));
    text('distance', (r.distance / 1000).toFixed(2));
    text('rideTime', timeText(r.elapsed));
    text('stepLabel', step ? step.label : 'Free ride');
    $('targetRow').hidden = r.target == null;
    text('target', num(r.target));
    const slope = Math.round(r.grade * 10) / 10 || 0; // never "-0.0"
    text('grade', (slope > 0 ? '+' : '') + slope.toFixed(1) + '%');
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
    const top = crest(r.route, pos.meters, pos.back);
    text('climbLabel', top ? 'To the top' : 'Road ahead');
    text('crest', top ? km(top.meters) + ' km · ' + Math.round(top.rise) + ' m to go' : '');
    $('grade').classList.toggle('up', r.grade >= 3);
    const lap = pos.back ? 'Way back' : 'Lap ' + (pos.lap + 1);
    text('lap', lap);
    text('lapRemaining', km(pos.left) + ' km left');
    text('intervalLeft', step ? timeText(Math.ceil(step.remaining)) + ' left · ' + step.label : lap);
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
      // A skipped step, or the end of a ramp test, changes the rest of the ride.
      if (this.drawn !== r.plan) {
        this.drawn = r.plan;
        this.lastTrace = -1;
        $('ride').querySelector('.interval .blocks').outerHTML = blocks(r.plan, true);
        text('totalTime', ' / ' + timeText(total(r.plan)));
      }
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
    const best = this.ghost?.at(r.elapsed);
    for (const id of ['ghost', 'mapGhost', 'profileGhost']) $(id).toggleAttribute('hidden', !best);
    if (best) {
      const { mapX, mapY, progress } = locate(r.route, best.distance);
      $('mapGhost').setAttribute('cx', mapX);
      $('mapGhost').setAttribute('cy', mapY);
      $('profileGhost').setAttribute('transform', 'translate(' + progress * 500 + ' 0)');
      const gap = r.distance - best.distance,
        far = Math.abs(gap);
      const apart = far < 1000 ? Math.round(far) + ' m' : km(far) + ' km';
      text(
        'ghost',
        far < 2 ? 'Level with your best ride' : apart + (gap > 0 ? ' ahead of' : ' behind') + ' your best ride',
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
  // 5 W on the target. In ERG that is what shifting does already.
  nudge(dir) {
    const r = this.run;
    if (this.stopped || !r.active) return;
    if (r.isErg) return this.shift(dir);
    toast(r.nudge(dir) ? 'Target ' + r.target + ' W' : 'This ride has no target. Switch ERG on to set one.', 2200);
    this.draw();
  }
  // Why the ride cannot carry on yet, whatever the rider does. Empty when pedalling or Resume will work.
  get blocked() {
    if (this.run.demo) return '';
    if (this.releaseWarning) return LET_GO + '.';
    if (!this.trainer.connected)
      return this.rejoining ? 'Reconnecting to the trainer…' : 'Trainer disconnected. Pair it on the rider screen.';
    return document.hidden ? 'Viro is hidden on the rider screen. Open it to carry on.' : '';
  }
  // auto: the rider did not ask for this pause, so pedalling may end it (autoResume).
  pause(reason = 'Paused', auto = false) {
    if (this.stopped || this.finishing || this.run.done) return;
    const r = this.run;
    r.pause(reason, auto);
    close(); // the pause card comes before the list of controls
    this.pausedAt = performance.now();
    this.pedalling = null;
    this.motion.reset(r);
    this.requestFrame();
    if (!r.demo) {
      this.releasing = this.trainer.easy().then((ok) => {
        // A trainer that dropped cannot answer now. reconnect() eases it as soon as it is back.
        if (!ok && !this.trainer.lost && !this.stopped && r.phase === 'paused') {
          this.releaseWarning = true;
          text('releaseMessage', LET_GO + ' while Viro reconnects to ease it.');
          this.trainer.dev?.gatt.disconnect();
        }
        return ok;
      });
      backup(r.checkpoint(this.s.agenda.date)).catch(() => {});
    }
    this.pauseUI();
  }
  // Something other than the rider stops the ride. Say how to carry on.
  interrupt(reason) {
    const r = this.run;
    if (r.phase === 'paused') return;
    this.pause(reason + (r.carriesOn && !r.demo ? ' Pedal to carry on.' : ' Press Resume to carry on.'), true);
  }
  // Pedalling ends a pause the rider did not choose, so nobody has to climb off to reach a screen. It takes a
  // second of steady pedalling. A chosen pause, an open "Finish ride?" and anything unsafe wait for Resume.
  autoResume(now) {
    const r = this.run,
      v = this.trainer.read(now);
    const allowed = r.autoPaused && r.carriesOn && !r.demo && !this.confirming && !this.controlIssue && !this.blocked;
    // ERG paused for slow legs: wait until they spin again before it takes hold.
    const spinning = v.watts > 2 && v.rpm !== 0 && !(r.isErg && v.rpm != null && v.rpm < 50);
    if (!allowed || !spinning || this.trainer.lastPower <= this.pausedAt) {
      this.pedalling = null;
      return;
    }
    this.pedalling ??= now;
    if (now - this.pedalling < 1000 || now - this.pausedAt < 1500) return;
    this.pedalling = null;
    this.resume();
  }
  // The trainer's Bluetooth link went away. Pause, and keep asking the same trainer until it is back.
  dropped() {
    if (this.stopped || this.finishing || this.run.done) return;
    const r = this.run,
      asking = this.confirming;
    this.pause('Trainer disconnected.', r.phase !== 'paused' || r.autoPaused);
    if (asking) this.pauseUI(true);
    this.reconnect();
  }
  async reconnect() {
    if (this.rejoining || this.run.demo || !this.trainer.lost) return;
    const turn = (this.rejoining = {});
    this.pauseUI(this.confirming);
    const until = performance.now() + REJOIN_FOR;
    const back = await this.trainer.comeBack(() => !this.stopped && performance.now() < until);
    // The rider may have picked a trainer by hand meanwhile. Then this attempt has nothing more to say.
    if (this.stopped || this.rejoining !== turn) return;
    this.rejoining = null;
    if (back) this.returned('Trainer is back.');
    else this.pauseUI(this.confirming);
  }
  // Connected again, and eased if Viro had left it loaded. Nothing more is asked of it until the rider carries on.
  returned(news) {
    const r = this.run;
    if (!this.trainer.control) {
      r.mode = 'observe';
      news += ' It sends power only, so Viro cannot change its resistance.';
    }
    this.releaseWarning = this.controlIssue = false;
    this.releasing = Promise.resolve(true);
    this.pausedAt = performance.now();
    this.pedalling = null;
    r.endMessage = news + (r.autoPaused && r.carriesOn ? ' Pedal to carry on.' : ' Press Resume when you are ready.');
    this.pauseUI(this.confirming);
  }
  pauseUI(confirm = false) {
    const r = this.run;
    this.confirming = confirm;
    const away = !r.demo && !this.trainer.connected,
      asking = away && this.rejoining;
    const message = confirm
      ? r.demo
        ? 'This preview will not be saved.'
        : r.samples.length
          ? 'Save the work you’ve done, including a partial workout.'
          : 'You haven’t recorded any power yet.'
      : esc(r.endMessage) + (asking ? ' Viro keeps trying and tells you when it is back.' : '');
    const warning = this.releaseWarning
      ? LET_GO + (asking ? ' while Viro reconnects to ease it.' : ' and check it.')
      : away && this.trainer.lost?.held
        ? 'Until then it may hold its last resistance. If the pedals feel heavy, stop pedalling.'
        : '';
    const choices = confirm
      ? button('saveFinish', r.demo || !r.samples.length ? 'End ride' : 'Finish & save', 'primary') +
        button('cancelFinish', 'Keep riding', 'soft')
      : (away
          ? button('repair', asking ? 'Choose the trainer again' : 'Pair trainer', asking ? 'soft' : 'primary')
          : button('resume', icon('play') + (this.controlIssue ? 'Try again' : 'Resume'), 'primary') +
            (this.controlIssue ? button('observe', 'Use sensors only', 'soft') : '')) +
        button('finish', 'Finish ride', 'soft');
    // Hidden panels come back while paused, and hide again when the ride carries on.
    if ($('ride').classList.contains('clean')) this.clean = true;
    $('ride').classList.remove('clean');
    $('hold').hidden = false;
    $('hold').innerHTML = `<div class="pause-card glass">
      <div class="origin">${r.demo ? 'Preview' : esc(r.route.name)} · ${timeText(r.elapsed)}</div>
      <h2>${confirm ? 'Finish ride?' : asking ? 'Reconnecting…' : away ? 'Reconnect trainer' : 'Ride paused'}</h2>
      <p>${message}</p>
      <small id="releaseMessage">${warning}</small>
      <div class="row">${choices}</div>
      ${confirm && !r.demo && r.samples.length && r.elapsed < 60 ? button('discardTest', 'Discard short pairing test', 'textbutton short-test') : ''}
      ${!confirm && away ? '<p class="sub" id="linkHint"></p>' : ''}
      ${!confirm && !away ? '<p class="sub">' + (this.s.bars.ready ? 'On the handlebars, <b>A</b> carries on and the <b>orange button</b>, twice, finishes. ' : '') + button('controls', 'All controls', 'inline') + '</p>' : ''}
    </div>`;
  }
  async resume() {
    if (this.stopped || this.run.phase !== 'paused') return;
    if (this.controlIssue && this.trainer.connected) {
      // The trainer refused or ignored a command. A fresh link clears most of that: dropped() reconnects, eases
      // the trainer and hands the ride back. The rider has asked to carry on, so pedalling is enough after that.
      this.run.autoPaused = true;
      this.trainer.dev.gatt.disconnect();
      return;
    }
    const ok = await this.releasing;
    if (this.stopped || this.run.phase !== 'paused') return;
    if (!this.run.demo && (!ok || this.blocked)) {
      this.pauseUI();
      return;
    }
    close();
    this.spinAt = this.run.elapsed;
    this.run.arm();
    this.last = performance.now();
    this.armAt = this.last;
    this.confirming = false;
    $('hold').hidden = true;
    $('ride').classList.toggle('clean', !!this.clean);
    this.clean = false;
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
    this.deckSize?.disconnect();
    if (this.liveKey) api('live', { key: this.liveKey, close: true }, 2000).catch(() => {});
    this.wakeLock?.release().catch(() => {});
    this.guide.close();
    this.s.strap.free();
    this.s.bars.free();
    this.trainer.stopAsking();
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
  // Jump to the next workout step. A press from the bars, the keyboard or the screen has to be repeated.
  skip(sure = false) {
    const r = this.run;
    if (this.stopped || !r.active) return;
    if (!r.step?.next) {
      toast(r.step ? 'This is the last step.' : 'This ride has no steps.', 2200);
      return;
    }
    if (!sure && !(this.confirmSkip > performance.now())) {
      this.confirmSkip = performance.now() + 3500;
      toast(
        r.step.ramp
          ? 'Press again to end the test and cool down.'
          : 'Press again to go to the next step. No extra time will be logged.',
        3400,
      );
      return;
    }
    this.confirmSkip = 0;
    r.stepNext();
    this.draw();
  }
  // Finish from the bars or the keyboard. The first press only asks, so a stray one never stops the ride.
  async end() {
    if (this.confirmEnd > performance.now()) {
      await this.finish();
      return;
    }
    this.confirmEnd = performance.now() + 4000;
    toast(this.run.demo ? 'Press again to end the preview.' : 'Press again to finish and save the ride.', 3900);
  }
  // The page is going away. Ask the trainer to let go first and only then drop the link: closing it at once would
  // throw the release away and leave the trainer at its last resistance.
  leave() {
    if (!this.run.demo) {
      this.interrupt('Viro was closed.');
      this.trainer.disconnect().catch(() => {});
    }
    // The phone should not go on showing a ride that nobody hears its buttons for.
    if (this.liveKey) api('live', { key: this.liveKey, close: true }, 2000, true).catch(() => {});
  }
  async action(a) {
    const r = this.run;
    if (this.stopped) return;
    if (a === 'close') close();
    if (a === 'controls') showControls(this.s.bars);
    if (a === 'down' || a === 'up') this.shift(a === 'up' ? 1 : -1);
    if (a === 'less' || a === 'more') this.nudge(a === 'more' ? 1 : -1);
    if (a === 'erg') this.toggleErg();
    if (a === 'toggle') a = r.phase === 'paused' ? 'resume' : 'pause';
    if (a === 'pause' && r.phase !== 'paused') this.pause();
    if (a === 'finish') {
      if (r.phase !== 'paused') this.pause();
      this.pauseUI(true);
    }
    if (a === 'end') await this.end();
    if (a === 'resume' || a === 'cancelFinish') await this.resume();
    if (a === 'observe') {
      // Set first: if the release needs a new link, the ride comes back from it with sensors only.
      r.mode = 'observe';
      r.erg = null;
      if (!(await this.releasing) || !(await this.trainer.easy(true))) {
        this.releaseWarning = true;
        this.trainer.dev?.gatt.disconnect();
        this.pauseUI();
        return;
      }
      this.controlIssue = false;
      await this.resume();
    }
    if (a === 'repair') {
      // The rider picks a trainer by hand, the lost one or another. If that comes to nothing, go on asking.
      this.rejoining = null;
      this.trainer.stopAsking();
      try {
        await this.trainer.pair();
        if (this.trainer.connected && !this.stopped) this.returned('Trainer connected.');
      } catch (e) {
        if (this.stopped) return;
        r.endMessage = bluetoothError(e);
        this.pauseUI();
        this.reconnect();
      }
    }
    if (a === 'skip') this.skip();
    if (a === 'saveFinish') await this.finish();
    if (a === 'discardTest' && !r.demo && r.elapsed < 60 && r.phase === 'paused') {
      if (this.confirmDiscard > performance.now()) await this.finish(true);
      else {
        this.confirmDiscard = performance.now() + 4000;
        toast('Tap again to discard this short test. It will not be saved.', 3600);
      }
    }
    if (a === 'audio') {
      toast(this.guide.toggle() ? 'Cues off' : 'Cues on', 1300);
      this.soundIcon();
    }
    if (a === 'focus' && r.phase !== 'paused') $('ride').classList.toggle('clean');
    if (a === 'camera') this.setView(nextView(this.view));
    if (a.startsWith('view:')) this.setView(a.slice(5));
    if (a === 'fullscreen') {
      if (document.fullscreenElement) await document.exitFullscreen();
      else if (document.documentElement.requestFullscreen)
        await document.documentElement.requestFullscreen();
      else toast('Add Viro to your Home Screen for a larger view.');
    }
  }
  // A press on the phone. The server refuses what the phase it last heard of does not allow, but that can be a
  // second old. The phone has already asked the rider to confirm a skip or a finish.
  press(a) {
    const r = this.run;
    if (a === 'finish') return this.finish();
    if (['resume', 'camera', 'focus', 'audio'].includes(a)) return this.action(a);
    if (!r.active) return;
    if (a === 'pause') this.pause('Paused from your phone.');
    else if (a === 'skip') this.skip(true);
    else if (a === 'erg') this.toggleErg();
    else this.shift(a === 'up' ? 1 : -1);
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
            message: r.phase === 'paused' ? this.blocked || (this.confirming ? 'Finish ride?' : r.endMessage) : '',
            ready: !this.blocked,
            canSkip: r.planned ? !!r.step?.next : null, // null: this ride has no steps
            skip: r.step?.ramp ? 'End the test' : '', // instead of "Next step"
            panels: !$('ride').classList.contains('clean'),
            cues: !this.guide.muted,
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
      if (packet.key !== this.liveKey) this.ack = 0; // a new key starts a new count, for example after a server restart
      this.liveKey = packet.key;
      if (this.stopped) {
        await api('live', { key: this.liveKey, close: true }, 2000);
        return;
      }
      for (const c of packet.commands) {
        if (c.n <= this.ack || this.stopped) continue;
        this.ack = c.n;
        Promise.resolve(this.press(c.action)).catch((error) => toast(error.message));
      }
    } catch {
    } finally {
      this.pulsing = false;
    }
  }
}
