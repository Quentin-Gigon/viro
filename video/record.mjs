// Records footage of Golden Hour Ride for the trailer: the ride's own picture and sound, captured in headless Chrome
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
const b = await chromium.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: true,
  args: ['--use-angle=metal', '--enable-gpu', '--ignore-gpu-blocklist', '--autoplay-policy=no-user-gesture-required'] });

// A ghost to ride with: twelve minutes at a steady 34 km/h, so it starts beside you and slowly draws ahead.
const GHOST = { t: 'trailer', d: Array.from({ length: 720 }, (_, i) => i * 9.45) };

async function clip(name, secs, query, setup) {
  if (only.length && !only.includes(name)) return;
  try { fs.unlinkSync(OUT + name + '.webm'); } catch (e) {}
  const ctx = await b.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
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
  await p.exposeFunction('saveChunk', (b64) => { fs.appendFileSync(OUT + name + '.webm', Buffer.from(b64, 'base64')); });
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

// Every shot is ridden hard (450 W, already at speed) so the road flies by: the 3.2 km valley loop has its fastest,
// most open stretches at about 700 m (peaks ahead), 1400 m (the big peaks and cloud) and 2100 m (the dive into the valley).
const ride = (w, at) => `const r = window.ride; r.target = ${w}; r.power = ${w}; r.v = 12; ${at != null ? `r.s = ${at};` : ''}`;
const FAST = 450;
// 1. The dive into the valley, peaks ahead, in the golden light: the opening.
await clip('dive', 12, '', ride(FAST, 1900) + `ride.weather('golden', true);`);
// 2. Peaks ahead across the meadows.
await clip('peaks', 10, '', ride(FAST, 560) + `ride.weather('golden', true);`);
// 3. Over the brow and down into the valley at about 49 km/h, peaks ahead: the shot most like the video's "it's beautiful".
await clip('valley', 10, '', ride(FAST, 2060) + `ride.weather('golden', true);`);
// 4. Say "rain" and it rains: golden for two and a half seconds, then the weather turns inside the shot.
await clip('sayrain', 13, '', ride(FAST, 2500) + `ride.weather('golden', true); setTimeout(() => ride.say('make it rain'), 4000);`);
// 5. Mist, into the sun.
await clip('mist', 10, '', ride(FAST, 3050) + `ride.weather('mist', true);`);
// 6. Leckhampton: the real hill, in the evening light, under the old quarry (2780 m, found by stills along the loop).
await clip('leck', 12, '?course=leckhampton', ride(330, process.env.LECK_AT || 2780) + `ride.weather('golden', true);`);
// 7. Christmas: snow at dusk, a chalet with lit windows, and a sleigh going by.
await clip('xmas', 14, '?theme=christmas', ride(FAST) + `ride.weather('snow', true); setTimeout(() => ride.sleigh(), 2000);`);
// 8. The last light, for the closing words: the sun low over the meadow, mountains to the left.
await clip('end', 14, '', ride(300, 2950) + `ride.weather('golden', true);`);
await b.close();
