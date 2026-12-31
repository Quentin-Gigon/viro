import test from 'node:test';
import assert from 'node:assert/strict';
import { createPrograms } from '../studio/programs.mjs';

globalThis.requestAnimationFrame ??= (next) => setTimeout(next, 10);
const pause = () => new Promise((next) => setTimeout(next, 10));

/** Stands in for Three.js and the graphics card. A program is ready once translate() has been called. */
function graphics() {
  const properties = new Map(), drawn = [], asked = [], canvas = new EventTarget();
  let target = null, ready = false;
  const renderer = {
    domElement: Object.assign(canvas, { style: { visibility: '' } }),
    getRenderTarget: () => target,
    setRenderTarget: (to) => (target = to),
    properties: { get: (m) => properties.get(m) || properties.set(m, {}).get(m) },
    renderBufferDirect: (camera, scene, geometry, material, object) => drawn.push(object.name),
    render(scene, camera) {
      for (const o of scene) renderer.renderBufferDirect(camera, scene, null, o.material, o, null);
    },
    compile(things) {
      things.traverse((o) => {
        asked.push(o.name + (target ? ' into ' + target : ''));
        renderer.properties.get(o.material).programs = new Map([[1, { isReady: () => ready }]]);
      });
    },
  };
  return { renderer, asked, translate: () => (ready = true), drawn: () => drawn.splice(0) };
}
const look = (vertexShader, more) => ({ isShaderMaterial: true, vertexShader, fragmentShader: '', defines: {}, side: 0, ...more });
const thing = (name, material = look(name)) => ({ name, material });

test('what has no program yet stays out of the picture instead of holding up the page', async () => {
  const card = graphics(), { draw } = createPrograms(card.renderer), scene = [thing('road'), thing('tree')];
  for (let k = 0; k < 3; k++) {
    assert.equal(draw(scene), false);
    assert.deepEqual(card.drawn(), []);
    await pause();
  }
  assert.deepEqual(card.asked, ['road', 'tree']); // once each, however many pictures are drawn meanwhile
});

test('new things come in one by one, once everything that was asked for is ready', async () => {
  const card = graphics(), { draw } = createPrograms(card.renderer), scene = [thing('road'), thing('tree'), thing('house')];
  draw(scene);
  draw(scene);
  card.translate();
  await pause();
  assert.equal(draw(scene), false);
  assert.deepEqual(card.drawn(), ['road']);
  // The other pictures of the same frame bring nothing new.
  assert.equal(draw(scene), false);
  assert.deepEqual(card.drawn(), ['road']);
  await pause();
  draw(scene);
  await pause();
  card.drawn();
  assert.equal(draw(scene), true);
  assert.deepEqual(card.drawn(), ['road', 'tree', 'house']);
});

test('the next square of land has the program of the first one', async () => {
  const card = graphics(), { draw } = createPrograms(card.renderer), scene = [thing('land 1', look('land'))];
  card.translate();
  draw(scene);
  await pause();
  assert.equal(draw(scene), true);
  scene.push(thing('land 2', look('land')), thing('lake', look('land', { defines: { WATER: 1 } })));
  card.drawn();
  assert.equal(draw(scene), false);
  assert.deepEqual(card.drawn(), ['land 1', 'land 2']);
});

test('a picture in a texture, and a body with bones, need programs of their own', async () => {
  const card = graphics(), { draw } = createPrograms(card.renderer), skin = look('skin'), scene = [thing('rider', skin)];
  card.translate();
  draw(scene);
  await pause();
  assert.equal(draw(scene), true);
  card.renderer.setRenderTarget('shadows');
  assert.equal(draw(scene), false);
  card.renderer.setRenderTarget(null);
  assert.equal(draw(scene), true);
  assert.deepEqual(card.asked, ['rider', 'rider into shadows']);
  assert.equal(draw([{ ...thing('figure', skin), isSkinnedMesh: true }]), false);
});

test('the first picture is rehearsed until nothing is missing, out of sight', async () => {
  const card = graphics(), { draw, rehearse, whole } = createPrograms(card.renderer), scene = [thing('road'), thing('tree')], { style } = card.renderer.domElement;
  const seen = [];
  setTimeout(card.translate, 40);
  await rehearse(() => {
    draw(scene);
    seen.push(style.visibility);
  });
  assert.ok(seen.length > 3 && seen.every((v) => v === 'hidden'));
  assert.equal(style.visibility, '');
  assert.equal(whole(() => draw(scene)), true);
});

test('when the graphics are taken away, the rehearsal ends and does not touch the canvas again', async () => {
  const card = graphics(), { draw, rehearse } = createPrograms(card.renderer), canvas = card.renderer.domElement;
  let tries = 0;
  const work = () => draw([thing('road')], tries++);
  setTimeout(() => canvas.dispatchEvent(new Event('webglcontextlost')), 40);
  await rehearse(work);
  assert.ok(tries > 1);
  assert.equal(canvas.style.visibility, '');
  const before = tries;
  await rehearse(work);
  assert.equal(tries, before);
});
