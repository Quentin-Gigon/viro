/**
 * How much of its full width and height the picture gets. Fewer pixels when the device cannot keep up, more again when
 * it can. Where fewer pixels do not help, because a power saver shows only 30 pictures a second or the processor is the
 * slow part, the picture gets its full size back.
 */
const LEAST = 0.5, WANTED = 1 / 60, SLOW = 0.0215, QUICK = 0.0172;

export function createPace() {
  let share = 1, usual = WANTED, time = 0, raised = 0, hiccups = 0, before = 0, useless = 0;
  const change = (to) => {
    share = to;
    usual = WANTED;
    time = 0;
  };
  /** dt: seconds since the last picture. Returns the share, from 0.5 to 1. */
  return (dt) => {
    // One long wait is a hiccup, for example while new land arrives. Many in a row are not.
    hiccups = dt < 0.09 ? 0 : hiccups + 1;
    if (hiccups && hiccups < 6) return share;
    usual += (dt - usual) * (1 - Math.exp(-dt / 0.5));
    time += dt;
    if (time < 1.6) return share;
    if (useless) {
      if (usual > useless * 1.3) useless = 0;
    } else if (usual > SLOW) {
      if (share === 1) before = usual;
      if (share > LEAST) change(Math.max(LEAST, share * Math.min(0.86, Math.max(0.6, Math.sqrt(WANTED / usual)))));
      else if (time < 3.2 && usual > before * 0.9) {
        useless = usual;
        change(1);
      }
    } else if (usual < QUICK && share < 1 && time > 20 && raised < 3) {
      raised++;
      change(Math.min(1, share / 0.86));
    }
    return share;
  };
}
