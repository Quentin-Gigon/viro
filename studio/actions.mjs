// Everything a rider can do during a ride, listed once. The handlebars (controls.mjs), the keyboard (app.mjs), the
// phone remote (remote.mjs), the Controls screen and the table in the README all read this list, so they cannot
// drift apart. After a change here run `node tools/controls_table.mjs` to update the README.
// No imports: the phone remote loads this file too.

// Zwift Ride buttons by their bit in the button map. The two paddles are analogue; controls.mjs adds them as bits.
// The bits come from public open-source projects that agree with each other (QZ and BikeControl).
const RIDE_BITS = [
  [0x1, 'D-pad left'],
  [0x2, 'D-pad up'],
  [0x4, 'D-pad right'],
  [0x8, 'D-pad down'],
  [0x10, 'A'],
  [0x20, 'B'],
  [0x40, 'Y'],
  [0x80, 'Z'],
  [0x300, 'left shifters'],
  [0x3000, 'right shifters'],
  [0x10000, 'left paddle'],
  [0x20000, 'right paddle'],
  [0x4400, 'orange button'],
  [0x8800, 'on/off button'],
];

/**
 * id: what RideView.action() is given. does: the rider's words for it.
 * bars: Zwift Ride buttons, named as above. open: OpenBikeControl button ids. keys: KeyboardEvent.key, lower case.
 * phone: the label on the phone remote. twice: on the bars and the keyboard it takes a second press.
 */
export const ACTIONS = [
  {
    id: 'toggle',
    does: 'Pause the ride, or carry on',
    bars: ['A'],
    keys: [' '],
    phone: 'Pause ride · Resume ride',
  },
  {
    id: 'down',
    does: 'Shift easier (in ERG: 5 W less)',
    bars: ['left shifters', 'left paddle'],
    open: [0x02],
    keys: ['arrowleft', 'arrowdown', '-'],
    phone: '−',
  },
  {
    id: 'up',
    does: 'Shift harder (in ERG: 5 W more)',
    bars: ['right shifters', 'right paddle'],
    open: [0x01],
    keys: ['arrowright', 'arrowup', '+', '='],
    phone: '+',
  },
  { id: 'erg', does: 'Switch ERG on or off', bars: ['B'], open: [0x38], keys: ['e'], phone: 'ERG' },
  { id: 'less', does: 'Lower the target by 5 W', bars: ['D-pad down'], open: [0x31], keys: [','] },
  { id: 'more', does: 'Raise the target by 5 W', bars: ['D-pad up'], open: [0x30], keys: ['.'] },
  {
    id: 'skip',
    does: 'Go to the next workout step',
    bars: ['D-pad right'],
    open: [0x32],
    keys: ['n'],
    phone: 'Next step',
    twice: true,
  },
  { id: 'camera', does: 'Change the view', bars: ['Y'], open: [0x40], keys: ['c'], phone: 'Change view' },
  { id: 'view', does: 'Behind, rider’s eyes, side, front or drone view', keysText: '1 to 5' }, // camera.mjs
  {
    id: 'focus',
    does: 'Hide or show the panels',
    bars: ['Z'],
    open: [0x44],
    keys: ['h'],
    phone: 'Hide panels · Show panels',
  },
  { id: 'audio', does: 'Switch chimes and spoken cues on or off', bars: ['D-pad left'], keys: ['m'], phone: 'Cues' },
  {
    id: 'end',
    does: 'Finish and save',
    bars: ['orange button'],
    keys: ['q'],
    phone: 'Finish ride',
    twice: true,
  },
  { id: 'pause', does: 'Pause only', keys: ['escape'] },
  { id: 'fullscreen', does: 'Full screen', keys: ['f'] },
  { id: 'controls', does: 'Show this list', keys: ['?'] },
];
// OpenBikeControl has separate ids for pausing and carrying on.
const OPEN_PAUSE = 0x33,
  OPEN_RESUME = 0x34;
/** The OpenBikeControl ids Viro acts on, for the handlebars to show. Ten keeps the message within 20 bytes. */
export const OPEN_IDS = [...ACTIONS.flatMap((a) => a.open || []), OPEN_PAUSE, OPEN_RESUME].sort((a, b) => a - b);

/** Zwift Ride: the buttons behind newly pressed bits, each once, with what they do (null: Viro leaves it alone). */
export const ridePresses = (bits) =>
  RIDE_BITS.filter(([mask]) => bits & mask).map(([, button]) => ({
    button,
    action: ACTIONS.find((a) => a.bars?.includes(button))?.id ?? null,
  }));

/**
 * OpenBikeControl: what one message asks for. A single button may send several ids at once, so an app can pick the
 * one it knows. It still counts as one press: a shift already changes the target in ERG, so it outranks 0x30 and
 * 0x31, and a button that sends both pause and resume switches between them.
 */
export function openPresses(ids) {
  const found = new Set(ACTIONS.filter((a) => a.open?.some((id) => ids.includes(id))).map((a) => a.id));
  if (found.has('up') || found.has('down')) {
    found.delete('more');
    found.delete('less');
  }
  const pause = ids.includes(OPEN_PAUSE),
    resume = ids.includes(OPEN_RESUME);
  if (pause || resume) found.add(pause && resume ? 'toggle' : pause ? 'pause' : 'resume');
  if (!found.size) return ids.map((id) => ({ button: 'button ' + id, action: null }));
  return [...found].map((action) => ({ button: '', action }));
}

export const actionForKey = (key) => ACTIONS.find((a) => a.keys?.includes(key.toLowerCase()))?.id ?? null;
export const onPhone = (id) => ACTIONS.find((a) => a.id === id).phone;

const KEY_NAMES = {
  ' ': 'Space',
  escape: 'Esc',
  arrowleft: '←',
  arrowright: '→',
  arrowup: '↑',
  arrowdown: '↓',
  '-': '−',
};
const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);
const twice = (a, text) => (text && a.twice ? text + ', twice' : text);
/** The same list as rows of text, for the Controls screen and the README: { id, does, bars, keys, phone }. */
export const controlRows = () =>
  ACTIONS.map((a) => ({
    id: a.id,
    does: a.does,
    bars: twice(a, capital((a.bars || []).join(' or '))),
    // "=" is the unshifted "+" on many keyboards. Listing it would only confuse.
    keys: a.keysText
      ? [a.keysText]
      : (a.keys || []).filter((k) => k !== '=').map((k) => KEY_NAMES[k] || k.toUpperCase()),
    twice: !!a.twice,
    phone: a.phone || '',
  }));
