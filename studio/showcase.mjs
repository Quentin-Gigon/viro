// A demo ride for the website: a fictional rider on a real course, driven by the app itself.
// Loaded only when the page is opened with ?showcase=<course>. It never touches a trainer or any saved ride.
const css = `
body.showcase .cue,body.showcase .toast,body.showcase #toast,body.showcase .pause-screen,body.showcase #unfocus{display:none!important}
body.showcase [data-action="finish"],body.showcase [data-action="pause"],body.showcase [data-action="audio"],
body.showcase [data-action="fullscreen"],body.showcase [data-action="focus"],body.showcase #ergButton{display:none!important}
`;
export async function run({ s, start, getActive, course }) {
  document.body.classList.add('showcase');
  document.head.append(Object.assign(document.createElement('style'), { textContent: css }));
  const id = course || 'alpine';
  s.route = s.courses.find((c) => c.id === id) || s.courses[0];
  s.mode = 'terrain';
  // A fictional rider: 300 W FTP, so the gears land between about 170 and 280 W.
  s.settings = { ...s.settings, ftp: 300, kg: 72, hills: 60, sounds: false, voice: false, ghost: false, mirror: false };
  s.showcaseStart = +new URLSearchParams(location.search).get('at') || 0;
  await start(true);
  // A fictional heart rate: it follows power with a lag, so it climbs slowly after a harder gear.
  let hr = 128;
  const run = getActive()?.run;
  if (run) {
    run.fakeHr = (watts) => {
      const target = 78 + watts * 0.42 + 1.5 * Math.sin(run.elapsed / 7);
      hr += (target - hr) * 0.02;
      return Math.round(hr);
    };
  }
  let kept = null;
  const ride = () => getActive();
  const dom = (sel) => document.querySelector(sel);
  window.viroShowcase = {
    ready: () => !!ride()?.scene,
    shift: (d) => ride()?.shift(d),
    camera: () => dom('[data-action="camera"]')?.click(),
    // Stop drawing while the page is off screen, so the demo costs nothing.
    suspend() {
      const r = ride();
      if (r && r.run.phase === 'active') {
        kept = r.run.gear;
        r.pause('');
      }
    },
    async resume() {
      const r = ride();
      if (!r || r.run.phase !== 'paused') return;
      await r.resume();
      if (kept != null) r.run.gear = kept;
    },
    state() {
      const r = ride()?.run;
      if (!r) return null;
      return {
        watts: r.current?.watts ?? 0,
        speed: r.speed * 3.6,
        grade: r.position?.grade ?? 0,
        gear: r.gear,
        altitude: r.position?.altitude ?? 0,
      };
    },
  };
  window.parent?.postMessage({ viroShowcase: 'started' }, location.origin);
}
