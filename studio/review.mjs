import { esc, num } from './ui.mjs';
import { timeText } from './workouts.mjs';

// Keep both local extremes, including coasting zeros, and break the line at missing data.
export function trace(samples, field, ceiling, duration) {
  const stride = Math.max(1, Math.ceil(samples.length / 340));
  let path = '',
    previous = null;
  const add = (pt) => {
    if (!pt || pt === previous) return;
    const x = Math.min(600, (pt.t / duration) * 600),
      y = 100 - (pt[field] / ceiling) * 95;
    path += (previous ? 'L' : 'M') + x.toFixed(2) + ' ' + y.toFixed(2);
    previous = pt;
  };
  for (let i = 0; i < samples.length; i += stride) {
    let min, max;
    const flush = () => {
      if (!min) return;
      if (min.t < max.t) {
        add(min);
        add(max);
      } else {
        add(max);
        add(min);
      }
      min = max = null;
    };
    for (let j = i; j < Math.min(i + stride, samples.length); j++) {
      const s = samples[j];
      if (!Number.isFinite(s[field]) || (field === 'target' && s[field] === 0)) {
        flush();
        previous = null;
        continue;
      }
      if (!min || s[field] < min[field]) min = s;
      if (!max || s[field] > max[field]) max = s;
    }
    flush();
  }
  return path;
}

export function splits(samples) {
  const blocks = [];
  for (const s of samples) {
    if (s.block || blocks.length === 0)
      blocks.push({ name: s.block || 'Ride', start: s.t, seconds: 0, values: {}, count: {} });
    const b = blocks.at(-1);
    b.seconds++;
    for (const key of ['watts', 'target', 'rpm', 'hr']) {
      if (!Number.isFinite(s[key]) || (key === 'target' && !s[key])) continue;
      b.values[key] = (b.values[key] || 0) + s[key];
      b.count[key] = (b.count[key] || 0) + 1;
    }
  }
  return blocks.map((b) => ({
    name: b.name,
    seconds: b.seconds,
    start: b.start,
    ...Object.fromEntries(Object.keys(b.values).map((k) => [k, b.values[k] / b.count[k]])),
  }));
}
export function review(ride) {
  const samples = ride.samples;
  if (!samples || samples.length < 2) return '';
  const peak = samples.reduce((mx, s) => Math.max(mx, s.watts || 0, s.target || 0), 0);
  const ceiling = Math.max(50, Math.ceil(peak / 25) * 25);
  const actual = trace(samples, 'watts', ceiling, ride.elapsed);
  const target = trace(samples, 'target', ceiling, ride.elapsed);
  const blocks = splits(samples);
  const table =
    blocks.length > 1
      ? `<details class="split-detail"><summary>Step averages · ${blocks.length} blocks</summary>
    <div><table><thead><tr><th>Step</th><th>Time</th><th>Target</th><th>Watts</th><th>rpm</th><th>bpm</th></tr></thead>
    <tbody>${blocks.map((b) => '<tr><th scope="row">' + esc(b.name) + '</th><td>' + timeText(b.seconds) + '</td><td>' + num(b.target) + '</td><td>' + num(b.watts) + '</td><td>' + num(b.rpm) + '</td><td>' + num(b.hr) + '</td></tr>').join('')}</tbody></table></div></details>`
      : '';
  return `<div class="analysis">
    <div class="key"><b>Power</b>${target ? '<b>Target</b>' : ''}<span>${ceiling} W</span></div>
    <div class="power-graph"><svg viewBox="0 0 600 104" preserveAspectRatio="none" aria-label="Power during active ride time" role="img">
       <path d="M0 5H600M0 52.5H600M0 100H600" class="grid"/>
       <path d="${actual}" class="actual"/><path d="${target}" class="target"/>
       <path id="scrubMark" d="M0 2V102" transform="translate(600 0)" class="indicator" />
    </svg>
    <input id="scrub" type="range" min="0" max="${samples.length - 1}" value="${samples.length - 1}" step="1" aria-label="Inspect ride at time"></div>
    <output id="sampleReadout" for="scrub"></output>
    ${table}
  </div>`;
}

export function attachReview(ride) {
  const slider = document.getElementById('scrub');
  if (!slider) return;
  const mark = document.getElementById('scrubMark');
  const readout = document.getElementById('sampleReadout');
  slider.oninput = () => {
    const s = ride.samples[+slider.value];
    mark.setAttribute('transform', 'translate(' + Math.min(600, (600 * s.t) / ride.elapsed) + ' 0)');
    const label = [
      timeText(s.t),
      num(s.watts) + ' W' + (s.target ? ' / ' + num(s.target) + ' W' : ''),
      s.rpm != null ? num(s.rpm) + ' rpm' : null,
      s.hr != null ? num(s.hr) + ' bpm' : null,
    ]
      .filter(Boolean)
      .join(' · ');
    readout.textContent = label;
    slider.setAttribute('aria-valuetext', label);
  };
  slider.oninput();
}
