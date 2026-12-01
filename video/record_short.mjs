// Records upright (1080x1920) footage of the Atlantic Coast for the short (build_short.py). Same method as record.mjs: the ride's own picture and sound, captured in headless Chrome
// with the info hidden. Needs the local server on port 8793 (python3 -m http.server 8793). Writes WebM files to video/raw/.
//   node video/record.mjs            every clip
//   node video/record.mjs mist rain  just those
// Each clip loads the page afresh, so the ride's own weather plan never turns the weather mid-shot.
import { createRequire } from 'module';
import fs from 'fs';
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT || process.env.HOME + '/.npm/_npx/e41f203b7505f1fb/node_modules/playwright-core');
const OUT = decodeURIComponent(new URL('./raw/', import.meta.url).pathname);
fs.mkdirSync(OUT, { recursive: true });
const only = process.argv.slice(2);
const WIDE = !!process.env.WIDE, PRE = WIDE ? 'w-' : 'v-';      // WIDE=1 films the same shots in landscape (1920x1080), into raw/w-*.webm
const b = await chromium.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: true,
  args: ['--use-angle=metal', '--enable-gpu', '--ignore-gpu-blocklist', '--autoplay-policy=no-user-gesture-required'] });

// A ghost to ride with: twelve minutes at a steady 34 km/h, so it starts beside you and slowly draws ahead.
const GHOST = { t: 'trailer', d: Array.from({ length: 720 }, (_, i) => i * 9.45) };

async function clip(name, secs, query, setup) {
  if (only.length && !only.includes(name)) return;
  try { fs.unlinkSync(OUT + PRE + name + '.webm'); } catch (e) {}
  const ctx = await b.newContext({ viewport: WIDE ? { width: 1920, height: 1080 } : { width: 1080, height: 1920 }, deviceScaleFactor: 1 });
  await ctx.addInitScript(g => {
    try { localStorage.setItem('golden-hour-ride-welcomed', '1'); localStorage.setItem('golden-hour-ride-ghost-valley', g); } catch (e) {}
    // Everything the ride sends to the speakers is also sent to a recording stream.
    const connect = AudioNode.prototype.connect;
    AudioNode.prototype.connect = function (dest, ...rest) {
      const out = connect.call(this, dest, ...rest);
      if (dest instanceof AudioDestinationNode) { const ac = this.context; ac.__rec = ac.__rec || ac.createMediaStreamDestination(); connect.call(this, ac.__rec, ...rest); }
      return out;
    };
  }, JSON.stringify(GHOST));
  const p = await ctx.newPage();
  p.on('pageerror', e => console.log(name, 'page error', e.message));
  await p.exposeFunction('saveChunk', (b64) => { fs.appendFileSync(OUT + PRE + name + '.webm', Buffer.from(b64, 'base64')); });
  await p.goto('http://localhost:8793/' + query);
  await p.waitForFunction(() => window.ride && window.ride.built, null, { timeout: 120000 });
  await p.keyboard.press('h');                              // hide the info; a key press also starts the sound
  await p.waitForFunction(() => window.ride.audio().audio, null, { timeout: 10000 });
  await p.evaluate(setup);
  await p.waitForTimeout(1500);                             // let the ride settle at its new place and power
  const fps = await p.evaluate(async secs => {
    const ac = window.ride.audio().audio.ac, c = document.getElementById('c');
    const ms = new MediaStream([...c.captureStream(30).getVideoTracks(), ...ac.__rec.stream.getAudioTracks()]);
    const mr = new MediaRecorder(ms, { mimeType: 'video/webm;codecs=vp9,opus', videoBitsPerSecond: 16e6, audioBitsPerSecond: 192000 });
    let chain = Promise.resolve(), frames = 0, run = true;
    const count = () => { frames++; if (run) requestAnimationFrame(count); }; requestAnimationFrame(count);
    mr.ondataavailable = e => { if (!e.data.size) return; chain = chain.then(async () => { const u = new Uint8Array(await e.data.arrayBuffer()); let s = ''; for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000)); await window.saveChunk(btoa(s)); }); };
    const done = new Promise(r => { mr.onstop = r; });
    mr.start(1000); await new Promise(r => setTimeout(r, secs * 1000)); mr.stop(); run = false; await done; await chain;
    return Math.round(frames / secs);
  }, secs);
  console.log(name, secs + 's', 'ride fps', fps);
  await ctx.close();
}

const ride = (w, at) => `const r = window.ride; r.target = ${w}; r.power = ${w}; r.v = 9; r.s = ${at};`;
// 1. The start of the coast road: the last light under the storm, and the whole sky in the wet road.
await clip('open', 9, '?theme=coast', ride(280, 20));
// 2. Looking around: ride on, turn your head slowly out to sea, hold, and come slowly back to the road.
// The ride's own head turn is quick (it follows a thumb), which reads as a jerk on film. So here the head is moved by hand,
// eased in and out: out over 2.8 s (from 1.8 s into the recording), held 3.2 s, back over 2.8 s (done at 10.6 s).
await clip('look', 12.5, '?theme=coast', ride(260, 690) + `{ const g = r.gaze, T = performance.now(), Y = 72 * Math.PI / 180, P = 2 * Math.PI / 180, e = x => { x = Math.max(0, Math.min(1, x)); return x * x * x * (x * (x * 6 - 15) + 10); };
  g.held = true; const f = () => { const t = (performance.now() - T) / 1000 - 3.3, k = t < 6 ? e(t / 2.8) : 1 - e((t - 6) / 2.8); g.yaw = Y * k; g.pitch = P * k; if (t < 9) requestAnimationFrame(f); else { g.yaw = g.pitch = 0; g.held = false; } }; requestAnimationFrame(f); }`);
// 3. The storm: lightning twice.
await clip('storm', 10, '?theme=coast', ride(300, 2380) + `setTimeout(() => { r.portFlash = true; }, 2600); setTimeout(() => { r.portFlash = true; }, 7000);`);
// 4. The Four Seasons: the same stretch of lane in autumn, winter and spring, so the cut between them shows the year turning.
for (const season of ['autumn', 'winter', 'spring']) await clip(season, 7, '?season=' + season, ride(260, 420));
// 5. Christmas. First the lit trees: just after the start, turn slowly to the right, hold on them, and come back to the road
// (from 1 s into the recording: out over 2.6 s, held 3 s, back over 2.6 s, done at 9.2 s).
const pan = (deg, up, wait, out, hold) => `{ const g = r.gaze, T = performance.now(), Y = ${deg} * Math.PI / 180, P = ${up} * Math.PI / 180, e = x => { x = Math.max(0, Math.min(1, x)); return x * x * x * (x * (x * 6 - 15) + 10); };
  g.held = true; const f = () => { const t = (performance.now() - T) / 1000 - ${wait + 1.5}, k = t < ${out + hold} ? e(t / ${out}) : 1 - e((t - ${out + hold}) / ${out}); g.yaw = Y * k; g.pitch = P * k; if (t < ${2 * out + hold}) requestAnimationFrame(f); else { g.yaw = g.pitch = 0; g.held = false; } }; requestAnimationFrame(f); }`;
const snowRide = at => `const r = window.ride; r.target = 220; r.power = 220; r.v = 8; r.s = ${at};`;
await clip('xlook', 12, '?theme=christmas', snowRide(83) + `r.target = r.power = 70; r.v = 4;` + pan(-95, 0, 1, 2.6, 3.0));      // ridden slowly, so the two big lit trees (about 110 m in) stay in view through the hold
// 6. Father Christmas: he crosses the sky in about seven seconds, starting just as the recording does. The head follows him, gently, so he drifts across the frame
// and never leaves it: each frame the view is nudged to keep him near a point that itself slides from right of centre to left.
await clip('santa', 10, '?theme=christmas', snowRide(process.env.SANTA_AT || 170) + `setTimeout(() => ride.santa(1), 1300); { const g = r.gaze, T = performance.now() + 1300; let last = T; g.held = true;
  const f = () => { const now = performance.now(), dt = Math.min(0.05, (now - last) / 1000), t = (now - T) / 1000; last = now; const p = r.santaAt();
    if (p && p.z < 1) { const u = Math.max(0, Math.min(1, t / 7)), tx = 0.32 - 0.64 * u, ty = 0.3 + 0.2 * u, k = Math.min(1, dt * 2.2); g.yaw -= (p.x - tx) * 0.5 * k; g.pitch += (p.y - ty) * 0.3 * k; g.pitch = Math.max(-0.2, Math.min(0.6, g.pitch)); }
    if (t < 16) requestAnimationFrame(f); else g.held = false; }; requestAnimationFrame(f); }`);
await b.close();
