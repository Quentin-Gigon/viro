// The one list of controls that the handlebars, keyboard, phone, Controls screen and README share.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { ACTIONS, OPEN_IDS, ridePresses, openPresses, actionForKey, onPhone, controlRows } from '../studio/actions.mjs';
import { Bars, buttonBits } from '../studio/controls.mjs';
import { viewForKey } from '../studio/camera.mjs';
import { withTable } from '../tools/controls_table.mjs';

const data = (...b) => new DataView(Uint8Array.from(b).buffer);
// What the handlebars send for one held button: a map of 16 bits with a 0 for each one that is down.
const held = (bit) => {
  const map = 0xffff & ~bit;
  return data(0x23, 8, (map & 127) | 128, ((map >> 7) & 127) | 128, map >> 14);
};
const heldButton = (bit) => ridePresses(buttonBits(held(bit)));

test('no button, key or id does two things', () => {
  for (const field of ['id', 'bars', 'open', 'keys']) {
    const all = ACTIONS.flatMap((a) => a[field] ?? []);
    assert.equal(new Set(all).size, all.length, field);
  }
  // 1 to 5 belong to the camera views.
  for (const a of ACTIONS) for (const key of a.keys || []) assert.equal(viewForKey(key), null, key);
});
test('every Zwift Ride button has the meaning the manual gives it', () => {
  const meaning = {
    0x0001: 'audio', // D-pad left
    0x0002: 'more', // D-pad up
    0x0004: 'skip', // D-pad right
    0x0008: 'less', // D-pad down
    0x0010: 'toggle', // A
    0x0020: 'erg', // B
    0x0040: 'camera', // Y
    0x0080: 'focus', // Z
    0x0100: 'down', // left shifters
    0x0200: 'down',
    0x0400: 'end', // left orange button
    0x0800: null, // left on/off button
    0x1000: 'up', // right shifters
    0x2000: 'up',
    0x4000: 'end', // right orange button
    0x8000: null, // right on/off button
  };
  assert.equal(Object.keys(meaning).length, 16);
  for (const [bit, action] of Object.entries(meaning))
    assert.deepEqual(heldButton(+bit).map((p) => p.action), [action], '0x' + (+bit).toString(16));
  assert.deepEqual(ridePresses(0x10000), [{ button: 'left paddle', action: 'down' }]);
  assert.deepEqual(ridePresses(0x20000), [{ button: 'right paddle', action: 'up' }]);
  // Both shifters on one side are one shift.
  assert.equal(heldButton(0x3000).length, 1);
  assert.deepEqual(ridePresses(0), []);
});
test('buttons that end or skip something ask twice, the others act at once', () => {
  assert.deepEqual(ACTIONS.filter((a) => a.twice).map((a) => a.id), ['skip', 'end']);
  // The easiest button to hit pauses or carries on. It never ends a ride.
  assert.deepEqual(heldButton(0x10), [{ button: 'A', action: 'toggle' }]);
});
test('OpenBikeControl: one press is one action, however many ids it sends', () => {
  const actions = (...ids) => openPresses(ids).map((p) => p.action);
  assert.deepEqual(actions(0x01), ['up']);
  assert.deepEqual(actions(0x02), ['down']);
  assert.deepEqual(actions(0x01, 0x30), ['up']);
  assert.deepEqual(actions(0x02, 0x31), ['down']);
  assert.deepEqual(actions(0x30), ['more']);
  assert.deepEqual(actions(0x33), ['pause']);
  assert.deepEqual(actions(0x34), ['resume']);
  assert.deepEqual(actions(0x33, 0x34), ['toggle']);
  assert.deepEqual(actions(0x14), [null]); // left alone, but shown on the Controls screen
  assert.deepEqual(actions(), []);
});
test('the ids Viro announces fit one Bluetooth message', () => {
  // Header, message id and version, "viro" and "1" with their lengths, the count, then the ids.
  assert.ok(2 + 5 + 2 + 1 + OPEN_IDS.length <= 20, String(OPEN_IDS.length));
  assert.deepEqual(OPEN_IDS, [...OPEN_IDS].sort((a, b) => a - b));
});
test('handlebars report a new press only when the button goes down', () => {
  const presses = [];
  const bars = new Bars((p) => presses.push(p.action));
  for (const m of [held(0x10), held(0x10), held(0x30), held(0)]) bars.read(m);
  assert.deepEqual(presses, ['toggle', 'erg']); // B went down while A was still held
  bars.readOpen(data(1, 0x33, 1, 0x34, 1));
  bars.readOpen(data(1, 0x33, 1, 0x34, 1));
  bars.readOpen(data(1, 0x33, 0, 0x34, 0));
  bars.readOpen(data(1, 0x33, 1, 0x34, 1));
  assert.deepEqual(presses.slice(2), ['toggle', 'toggle']);
});
test('keys, phone labels and the manual come from the same list', () => {
  assert.equal(actionForKey(' '), 'toggle');
  assert.equal(actionForKey('ArrowUp'), 'up');
  assert.equal(actionForKey('E'), 'erg');
  assert.equal(actionForKey('?'), 'controls');
  assert.equal(actionForKey('x'), null);
  assert.equal(onPhone('skip'), 'Next step');
  const rows = controlRows();
  assert.equal(rows.length, ACTIONS.length);
  assert.deepEqual(rows.find((r) => r.id === 'end'), {
    id: 'end',
    does: 'Finish and save',
    bars: 'Orange button, twice',
    keys: ['Q'],
    twice: true,
    phone: 'Finish ride',
  });
  for (const r of rows) assert.ok(r.bars || r.keys.length || r.phone, r.id);
});
const read = (path) => readFileSync(new URL('../' + path, import.meta.url), 'utf8');
test('the README shows the same controls', () => {
  assert.equal(read('README.md'), withTable(read('README.md')), 'run node tools/controls_table.mjs');
});
test('the app serves a phone every file the remote loads', () => {
  const served = new Set(
    read('ios/Ride/PhoneRemote.swift').match(/pages: Set<String> = \[([\s\S]*?)\]/)[1].match(/"\/[^"]+"/g).map((p) => p.slice(2, -1)),
  );
  const needed = new Set(['remote.html']);
  for (const file of needed) {
    if (/\.(mjs|html)$/.test(file))
      for (const [, path] of read('studio/' + file).matchAll(/(?:from |import\(|import |src=|href=)['"]\.\/([^'"]+)['"]/g))
        if (!/\.md$|-$/.test(path)) needed.add(path); // ui.mjs links to the course sources and maps, which the remote never shows
  }
  assert.ok(needed.has('actions.mjs'));
  assert.deepEqual([...needed].filter((file) => !served.has(file)), []);
});
