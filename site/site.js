(() => {
  const R = window.ROUTES;
  const $ = (id) => document.getElementById(id);
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;

  // sticky nav turns solid once you leave the hero
  const nav = document.querySelector('.nav');
  const onScroll = () => nav.classList.toggle('solid', scrollY > 60);
  addEventListener('scroll', onScroll, { passive: true });
  onScroll();

  // Published figures from the app's course cards; steepest grade is measured from the data.
  const META = {
    zurich:    { img: 'zurich',    alt: 'Illustration of the Zürich Lakefront course', up: 36 },
    buchenegg: { img: 'buchenegg', alt: 'Illustration of the Buchenegg climb',          up: 290 },
    alpine:    { img: 'alpine',    alt: 'Illustration of the Furka Pass',               up: 890 },
    leman:     { img: 'ride-leman',     alt: 'Riding between Lake Geneva and the terraced vineyards of Lavaux in Viro', up: 185 },
    lanzarote: { img: 'ride-lanzarote', alt: 'Riding along the cliffs in the north of Lanzarote in Viro', up: '2,480' },
    aurora:    { img: 'aurora',    alt: 'Illustration of the fictional Aurora Valley under the northern lights', up: 98,
                 km: 10.0, name: 'Aurora Valley',
                 desc: 'A fictional loop under the northern lights. It has no real road behind it, so it is a gentle place to test your setup.' }
  };

  const panel = $('roadpanel'), svg = $('profile'), dot = $('dot');
  let cur = null, raf = 0, auto = false;

  const steepest = (pts) => {
    let best = 0;
    for (let i = 0; i < pts.length; i++) {
      let j = i;
      while (j < pts.length && pts[j][0] - pts[i][0] < 0.1) j++;
      if (j >= pts.length) break;
      const g = (pts[j][1] - pts[i][1]) / ((pts[j][0] - pts[i][0]) * 1000) * 100;
      if (Math.abs(g) > Math.abs(best)) best = g;
    }
    return best;
  };
  const fmtG = (g) => (g > 0 ? '+' : g < 0 ? '−' : '') + Math.abs(g).toFixed(1);

  function draw(id) {
    const d = R[id], pts = d.pts;
    const lo = Math.min(...pts.map(p => p[1])), hi = Math.max(...pts.map(p => p[1]));
    const span = Math.max(hi - lo, 30); // keep gentle roads visibly gentle
    const mid = (hi + lo) / 2, y0 = mid - span / 2 - span * 0.06, y1 = mid + span / 2 + span * 0.06;
    const X = (km) => (km / d.km) * 800;
    const Y = (m) => 220 - ((m - y0) / (y1 - y0)) * 220;
    const line = pts.map((p, i) => (i ? 'L' : 'M') + X(p[0]).toFixed(1) + ' ' + Y(p[1]).toFixed(1)).join('');
    $('line').setAttribute('d', line);
    $('area').setAttribute('d', line + 'L800 220L0 220Z');
    cur = { d, pts, X, Y, lo, hi };
    $('pf-lo').textContent = Math.round(lo).toLocaleString('en') + ' m';
    $('pf-hi').textContent = Math.round(hi).toLocaleString('en') + ' m';
  }

  function at(km) {
    const { pts } = cur;
    let i = 1;
    while (i < pts.length - 1 && pts[i][0] < km) i++;
    const a = pts[i - 1], b = pts[i], t = b[0] === a[0] ? 0 : (km - a[0]) / (b[0] - a[0]);
    const ele = a[1] + (b[1] - a[1]) * t;
    let j = i; while (j < pts.length - 1 && pts[j][0] - a[0] < 0.1) j++;
    const k = Math.max(0, i - 1);
    const dx = (pts[j][0] - pts[k][0]) * 1000;
    const g = dx > 0 ? (pts[j][1] - pts[k][1]) / dx * 100 : 0;
    return { ele, g };
  }

  function place(km) {
    if (!cur) return;
    km = Math.max(0, Math.min(cur.d.km, km));
    const { ele, g } = at(km);
    const box = svg.getBoundingClientRect(), host = svg.parentElement.getBoundingClientRect();
    const px = box.left - host.left + (cur.X(km) / 800) * box.width;
    const py = box.top - host.top + (cur.Y(ele) / 220) * box.height;
    $('cursor').setAttribute('x1', cur.X(km)); $('cursor').setAttribute('x2', cur.X(km));
    dot.style.left = px + 'px'; dot.style.top = py + 'px';
    $('pf-now').textContent = km.toFixed(1) + ' km · ' + Math.round(ele).toLocaleString('en') + ' m · ' + fmtG(g) + '%';
  }

  function ride() {
    cancelAnimationFrame(raf);
    if (reduce || !cur) { place(cur ? cur.d.km * 0.35 : 0); return; }
    auto = true;
    const t0 = performance.now(), len = 9000;
    const step = (t) => {
      if (!auto) return;
      const f = Math.min(1, (t - t0) / len);
      place(cur.d.km * (f * f * (3 - 2 * f)));
      if (f < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
  }

  function show(id, go = true) {
    const m = META[id];
    document.querySelectorAll('.roadlist button').forEach(b => {
      const on = b.dataset.road === id;
      b.setAttribute('aria-selected', on);
      b.tabIndex = on ? 0 : -1;
    });
    panel.setAttribute('aria-labelledby', 'tab-' + id);
    const img = $('roadimg');
    img.style.opacity = 0;
    setTimeout(() => { img.src = 'img/' + m.img + '.webp'; img.alt = m.alt; img.style.opacity = 1; }, reduce ? 0 : 140);
    $('st-up').textContent = m.up;
    if (R[id]) {
      const d = R[id];
      panel.classList.remove('noprofile');
      $('st-km').textContent = d.km.toFixed(1);
      $('road-desc').textContent = d.desc;
      draw(id);
      const g = steepest(d.pts);
      $('st-max').textContent = fmtG(g);
      $('pf-now').textContent = 'Move over the profile to ride it';
      if (go) requestAnimationFrame(ride); else place(0);
    } else {
      auto = false; cur = null;
      panel.classList.add('noprofile');
      $('st-km').textContent = m.km.toFixed(1);
      $('st-max').textContent = '—';
      $('road-desc').textContent = m.desc;
    }
  }

  const tabs = [...document.querySelectorAll('.roadlist button')];
  tabs.forEach((b, i) => {
    b.addEventListener('click', () => show(b.dataset.road));
    b.addEventListener('keydown', (e) => {
      const k = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
      if (!k) return;
      e.preventDefault();
      const n = tabs[(i + k + tabs.length) % tabs.length];
      n.focus(); show(n.dataset.road);
    });
  });

  const scrub = (e) => {
    if (!cur) return;
    auto = false; cancelAnimationFrame(raf);
    const box = svg.getBoundingClientRect();
    place(((e.clientX - box.left) / box.width) * cur.d.km);
  };
  svg.addEventListener('pointermove', scrub);
  svg.addEventListener('pointerdown', scrub);
  addEventListener('resize', () => cur && place(parseFloat($('pf-now').textContent) || 0));

  // start the first ride when the picker scrolls into view
  show('zurich', false);
  if ('IntersectionObserver' in window) {
    const io = new IntersectionObserver((es) => {
      if (es[0].isIntersecting) { io.disconnect(); if (cur) ride(); }
    }, { threshold: 0.45 });
    io.observe(panel);
  }
})();

// Live hero: the real Viro app, running a fictional climb of the Furka Pass.
(() => {
  const box = document.getElementById('livebox'), frame = document.getElementById('liveframe');
  const play = document.getElementById('playlive'), badge = document.getElementById('badge');
  const btns = ['ctl-down', 'ctl-up', 'ctl-cam'].map((id) => document.getElementById(id));
  const gearOut = document.getElementById('ctl-gear');
  const SRC = 'app/?showcase=alpine&at=3500';
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const saver = navigator.connection && navigator.connection.saveData;
  const small = matchMedia('(max-width: 720px)').matches;
  let api = null, started = false;
  const off = (v) => btns.forEach((b) => (b.disabled = v));
  off(true);

  function load() {
    if (started) return;
    started = true;
    play.hidden = true;
    badge.textContent = 'Starting the demo…';
    frame.hidden = false;
    frame.src = SRC;
    const t0 = performance.now();
    const poll = setInterval(() => {
      let a = null;
      try { a = frame.contentWindow && frame.contentWindow.viroShowcase; } catch (e) {}
      if (a && a.ready()) {
        clearInterval(poll);
        api = a;
        setTimeout(() => { box.classList.add('live'); badge.textContent = 'Live demo'; badge.classList.add('on'); off(false); }, 700);
        watch();
      } else if (performance.now() - t0 > 40000) {
        clearInterval(poll);
        frame.hidden = true;
        badge.textContent = 'Screenshot';
        play.hidden = true;
      }
    }, 300);
  }

  function watch() {
    setInterval(() => {
      const s = api && api.state();
      if (s) gearOut.textContent = 'Gear ' + s.gear;
    }, 500);
    if ('IntersectionObserver' in window) {
      new IntersectionObserver((es) => {
        if (!api) return;
        es[0].isIntersecting ? api.resume() : api.suspend();
      }, { threshold: 0.15 }).observe(box);
    }
  }

  document.getElementById('ctl-down').addEventListener('click', () => api && api.shift(-1));
  document.getElementById('ctl-up').addEventListener('click', () => api && api.shift(1));
  document.getElementById('ctl-cam').addEventListener('click', () => api && api.camera());
  play.addEventListener('click', load);

  if (calm || saver || small) {
    badge.textContent = 'Screenshot';
    play.hidden = false;
  } else if ('requestIdleCallback' in window) {
    addEventListener('load', () => requestIdleCallback(load, { timeout: 1500 }));
  } else {
    addEventListener('load', () => setTimeout(load, 300));
  }
})();
