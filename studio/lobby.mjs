// Before a ride: the home screen as the phone sees it, and what the phone picks there. Once a ride is open RideView
// has the phone (ride.mjs). Nothing in this file talks to the trainer.
import { api } from './data.mjs';
import { km, modes, sec } from './ui.mjs';
import { locked, total } from './workouts.mjs';
import { coachAdvice } from './session.mjs';
import { range, workouts } from './home.mjs';

// Both servers refuse a home screen of 7000 characters. Python counts "ü" as the six of its escape, and puts a space
// after each comma and colon.
const MOST = 6900,
  OWN = 40;
const size = (value) => JSON.stringify(value).replace(/[^ -~]/g, '\\u0000').replace(/[,:]/g, '$& ').length;
const short = (text, most = 60) => String(text ?? '').slice(0, most);

/** Names to choose from and what is chosen now. The phone gets no history, no settings and no workout steps. */
export function lobby(s, id, { message = '', busy = false, done = '' } = {}) {
  const { trainer, plan, route } = s;
  const list = workouts(s)
    .filter((p, i) => ['coach', 'library'].includes(p.source) || i < OWN || p.id === plan.id)
    .map((p) => ({
      id: p.id,
      title: short(p.title),
      time: total(p) ? sec(total(p)) : '',
      from: ['coach', 'library'].includes(p.source) ? p.source : 'own',
    }));
  const courses = s.courses.map((c) => ({
    id: c.key,
    name: short(c.name),
    facts: km(c.length) + ' km, ' + Math.round(c.up) + ' m up',
  }));
  const value = {
    id,
    demo: false,
    phase: 'home',
    ready: trainer.connected,
    known: trainer.known, // it was chosen here before, so it needs no chooser and no tap on this screen
    trainer: short(trainer.name, 40),
    busy,
    message: short(message, 200),
    done: short(done, 200),
    advice: short(coachAdvice(s.agenda), 240),
    workout: plan.id,
    range: range(plan),
    course: route.key,
    mode: s.mode,
    modes: Object.keys(modes).filter((mode) => !locked(mode, plan, trainer)),
    courses,
    workouts: list,
  };
  // If it gets too long the rider's oldest own workouts make way, then the oldest imported courses. What is chosen
  // always stays.
  for (let i = list.length - 1; i >= 0 && size(value) > MOST; i--)
    if (list[i].from === 'own' && list[i].id !== plan.id) list.splice(i, 1);
  for (const c of s.courses)
    if (c.id === 'custom' && c.key !== route.key && size(value) > MOST)
      courses.splice(courses.findIndex(({ id }) => id === c.key), 1);
  return value;
}

/** Keeps the phone up to date, about once a second, and hands on what it asks for. */
export class Lobby {
  // look(id) is the screen above, or null while there is nothing here to follow. press(action, pick) acts on it.
  constructor(look, press) {
    this.look = look;
    this.press = press;
    this.id = 'home-' + crypto.randomUUID();
    this.key = null;
    this.ack = 0;
  }
  async pulse() {
    if (this.pulsing) return;
    const value = this.look(this.id);
    if (!value) return this.leave();
    this.pulsing = true;
    try {
      const packet = await api('live', { key: this.key, ack: this.ack, value }, 3000);
      if (packet.busy) return; // a ride somewhere, or another home screen with a trainer
      if (packet.key !== this.key) this.ack = 0; // a new key starts a new count, for example after a server restart
      this.key = packet.key;
      for (const { n, action, pick } of packet.commands) {
        if (n <= this.ack) continue;
        this.ack = n;
        if (this.look(this.id)) this.press(action, pick);
      }
    } catch {
      // Out of reach. The next pulse tries again.
    } finally {
      this.pulsing = false;
    }
  }
  /** There is nothing here to follow any more, so the phone should not go on showing it. last: as in api(). */
  async leave(last = false) {
    const key = this.key;
    this.key = null;
    if (key) await api('live', { key, close: true }, 2000, last).catch(() => {});
  }
}
