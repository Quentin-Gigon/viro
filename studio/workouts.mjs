import { clamp } from './bluetooth.mjs';
export const timeText = (secs) => {
  secs = Math.max(0, Math.floor(secs || 0));
  const minutes = Math.floor(secs / 60);
  return (
    (minutes >= 60 ? Math.floor(minutes / 60) + ':' : '') +
    String(minutes % 60).padStart(2, '0') +
    ':' +
    String(secs % 60).padStart(2, '0')
  );
};
export const total = (p) => p?.steps?.reduce((sum, s) => sum + s.seconds, 0) || 0;
/** A mode that cannot work right now: ERG needs a target in every step, and any resistance needs trainer control. */
export const locked = (mode, plan, trainer) =>
  (mode === 'erg' && (!total(plan) || plan.steps.some((s) => s.free))) ||
  (mode !== 'observe' && trainer.connected && !trainer.control);
export const plannedWork = (p) =>
  p?.steps?.reduce((sum, s) => sum + (s.seconds * (s.from + s.to)) / 2, 0) || 0;
export function stepAt(plan, elapsed, bias = 0) {
  const steps = plan?.steps || [];
  let start = 0;
  for (let i = 0; i < steps.length; i++) {
    const s = steps[i],
      end = start + s.seconds;
    if (elapsed < end) {
      const progress = clamp((elapsed - start) / s.seconds, 0, 1);
      // The coach's ceiling holds for the plan as written. What the rider adds on top is up to the rider.
      const planned = Math.min(s.from + (s.to - s.from) * progress, plan.cap || 800);
      const watts = s.free ? null : Math.round(clamp(planned + bias, 30, 800));
      return {
        ...s,
        index: i,
        elapsed: elapsed - start,
        remaining: end - elapsed,
        progress,
        watts,
        next: steps[i + 1],
      };
    }
    start = end;
  }
  return null;
}
/** The ramp test in the library: the target rises every minute until the rider cannot hold it. */
export const RAMP = 'ramp';
/** FTP is taken as this share of the best minute of a ramp test. */
export const RAMP_SHARE = 0.75;
export function library(ftp = 220) {
  const step = (label, minutes, start, end = start, cue = '') => ({
    label,
    seconds: minutes * 60,
    from: Math.round(start * ftp),
    to: Math.round(end * ftp),
    cue,
  });
  const build = (id, title, note, steps, mode = 'guided', route = 'zurich') => ({
    id,
    source: 'library',
    title,
    note,
    mode,
    route,
    steps,
    cap: Math.ceil(Math.max(...steps.map((s) => Math.max(s.to, s.from)), ftp) * 1.18),
  });
  // From 46% of FTP in steps of 6%, so up to 190%: enough for an FTP that was set far too low.
  const ramp = [];
  for (let i = 0; i < 25; i++) {
    const watts = Math.max(30, Math.round(((46 + 6 * i) * ftp) / 100));
    if (watts > 800) break;
    const cue =
      watts < ftp
        ? 'Settle into a cadence you can keep up, about 85 to 95 rpm.'
        : 'Hold this minute for an FTP of ' + Math.round(watts * RAMP_SHARE) + ' W.';
    ramp.push({ label: 'Step ' + (i + 1), seconds: 60, from: watts, to: watts, cue, ramp: true });
  }
  return [
    build(
      'open',
      'Free ride',
      'Pick a road and ride at your own pace. Use the shifters or arrow keys to choose resistance.',
      [],
      'terrain',
    ),
    build(
      'recovery',
      'Easy spin',
      'A light spin on the flat. Keep your grip loose and your breathing easy.',
      [step('Warm-up', 4, 0.35, 0.5), step('Easy spin', 12, 0.5), step('Cool-down', 4, 0.5, 0.35)],
    ),
    build(
      'aerobic',
      'Lake endurance',
      'A conversational base ride with a smooth, steady middle.',
      [step('Warm-up', 8, 0.4, 0.6), step('Endurance', 30, 0.65), step('Cool-down', 7, 0.6, 0.4)],
      'guided',
      'zurich',
    ),
    build(
      'cadence',
      'Cadence changes',
      'Stay relaxed as leg speed changes. Keep power steady.',
      [
        step('Warm-up', 6, 0.35, 0.55),
        ...Array.from({ length: 4 }, () => [
          step('Quick legs', 2, 0.55, 0.55, 'Smooth circles at 95–100 rpm.'),
          step('Relax', 3, 0.55, 0.55, 'Ease back to 80–85 rpm.'),
        ]).flat(),
        step('Cool-down', 4, 0.55, 0.35),
      ],
      'guided',
      'aurora',
    ),
    build(
      'tempo',
      'Tempo pairs',
      'Two sustained efforts after a progressive warm-up. Choose only when ready for intensity.',
      [
        step('Warm-up', 10, 0.45, 0.68),
        step('Tempo 1', 10, 0.82),
        step('Recover', 5, 0.5),
        step('Tempo 2', 10, 0.82),
        step('Cool-down', 5, 0.55, 0.35),
      ],
      'guided',
      'buchenegg',
    ),
    build(
      'long',
      'Alpine base',
      'Steady aerobic work. Bring water, practise fuelling and keep the final block smooth.',
      [
        step('Warm-up', 10, 0.4, 0.6),
        step('Settle', 25, 0.62),
        step('Endurance', 30, 0.68),
        step('Cool-down', 10, 0.6, 0.4),
      ],
      'guided',
      'alpine',
    ),
    build(
      RAMP,
      'Ramp test',
      'Finds your FTP, which sets the targets of every library workout. The power goes up each minute until you cannot hold it, often after about 20 minutes. Then stop pedalling, and Viro moves on to the cool-down. It is an all-out effort: do it healthy and rested.',
      [
        step('Warm-up', 5, 0.35, 0.46, 'Spin easily. After this the power goes up every minute.'),
        ...ramp,
        step('Cool-down', 5, 0.45, 0.35, 'Test over. Spin easily now.'),
      ],
      'erg',
    ),
  ];
}
const xml = (str) =>
  String(str ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&apos;');
function parseXML(text) {
  if (text.length > 5_000_000 || /<!DOCTYPE|<!ENTITY/i.test(text))
    throw new Error('Only simple workout or route XML under 5 MB can be imported.');
  const doc = new DOMParser().parseFromString(text, 'application/xml');
  if (doc.querySelector('parsererror')) throw new Error('This XML file could not be read.');
  return doc;
}
export function validateSteps(steps) {
  if (!steps.length || steps.length > 500 || total({ steps }) > 43200)
    throw new Error('Choose 1–500 steps, at most 12 hours total.');
  for (const step of steps) {
    if (!Number.isInteger(step.seconds) || step.seconds < 1 || step.seconds > 43200)
      throw new Error('Each step needs a positive duration in seconds.');
    if (!step.free && ![step.from, step.to].every((n) => Number.isFinite(n) && n >= 30 && n <= 800))
      throw new Error('Step targets must be between 30 and 800 watts.');
  }
  return steps;
}
export function parseZwo(text, ftp) {
  const doc = parseXML(text),
    root = doc.querySelector('workout_file > workout');
  if (!root) throw new Error('Select a cycling .zwo workout.');
  const sport = doc.querySelector('sportType')?.textContent.trim().toLowerCase();
  if (sport && sport !== 'bike' && sport !== 'cycling')
    throw new Error('Only cycling workouts are supported.');
  const steps = [];
  for (const el of root.children) {
    const type = el.localName,
      attr = (k) => el.getAttribute(k),
      w = (k) => Math.round(Number(attr(k)) * ftp);
    const cue = [...el.querySelectorAll('textevent')]
      .filter((e) => !Number(e.getAttribute('timeoffset')))
      .map((e) => e.getAttribute('message'))
      .join(' ')
      .slice(0, 180);
    const add = (label, duration, from, to = from, free = false) => {
      const s = { label, seconds: Math.round(Number(attr(duration))), from, to, cue, free };
      if (Number(attr('Cadence')) > 0) s.cadence = clamp(+attr('Cadence'), 40, 150);
      steps.push(s);
      if (steps.length > 500) throw new Error('Too many steps.');
    };
    if (type === 'SteadyState')
      add(
        'Steady',
        'Duration',
        el.hasAttribute('Power') ? w('Power') : Math.round((w('PowerLow') + w('PowerHigh')) / 2),
      );
    else if (['Warmup', 'Cooldown', 'Ramp'].includes(type))
      add(
        type === 'Warmup' ? 'Warm-up' : type === 'Cooldown' ? 'Cool-down' : 'Ramp',
        'Duration',
        w('PowerLow'),
        w('PowerHigh'),
      );
    else if (type === 'IntervalsT') {
      const n = Number(attr('Repeat'));
      if (!Number.isInteger(n) || n < 1 || n > 250) throw new Error('Invalid interval count.');
      for (let i = 1; i <= n; i++) {
        add('Work ' + i, 'OnDuration', w('OnPower'));
        add('Recovery ' + i, 'OffDuration', w('OffPower'));
      }
    } else if (type === 'FreeRide') add('Free spin', 'Duration', 0, 0, true);
    else if (type !== 'textevent')
      throw new Error(
        'This workout uses an unsupported block (' + type + '). No partial ride was loaded.',
      );
  }
  return {
    id: crypto.randomUUID(),
    source: 'import',
    mode: 'guided',
    route: 'zurich',
    cap: 800,
    title: doc.querySelector('workout_file > name')?.textContent?.trim().slice(0, 70) || 'Imported ride',
    note:
      doc.querySelector('workout_file > description')?.textContent?.trim().slice(0, 400) ||
      'Loaded from ZWO.',
    steps: validateSteps(steps),
  };
}
export function buildZwo(plan, ftp) {
  validateSteps(plan.steps);
  if (!Number.isFinite(ftp) || ftp < 50 || ftp > 600) throw new Error('Set your FTP first.');
  const ratio = (w) => (w / ftp).toFixed(5);
  const blocks = plan.steps.map((s, i) => {
    const type = s.free
      ? 'FreeRide'
      : s.from === s.to
        ? 'SteadyState'
        : i === 0
          ? 'Warmup'
          : i === plan.steps.length - 1
            ? 'Cooldown'
            : 'Ramp';
    const targets = s.free
      ? 'FlatRoad="1"'
      : type === 'SteadyState'
        ? 'Power="' + ratio(s.from) + '"'
        : 'PowerLow="' + ratio(s.from) + '" PowerHigh="' + ratio(s.to) + '"';
    return (
      '    <' +
      type +
      ' Duration="' +
      s.seconds +
      '" ' +
      targets +
      (s.cadence ? ' Cadence="' + s.cadence + '"' : '') +
      '><textevent timeoffset="0" message="' +
      xml(s.cue || s.label) +
      '"/></' +
      type +
      '>'
    );
  });
  return (
    '<?xml version="1.0" encoding="UTF-8"?>\n<workout_file>\n  <author>Viro</author>\n  <name>' +
    xml(plan.title) +
    '</name>\n  <description>' +
    xml(plan.note) +
    '</description>\n  <sportType>bike</sportType>\n  <workout>\n' +
    blocks.join('\n') +
    '\n  </workout>\n</workout_file>\n'
  );
}
