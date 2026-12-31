/**
 * Draws only with graphics programs that are ready.
 *
 * Every device translates a program for its own graphics card before it first draws with it, and keeps the result. For a
 * whole landscape that takes about ten seconds, and a page that draws too early stands still until it is done: the ride
 * clock, the buttons and the trainer with it. So new programs are translated beside the page here. What needs one stays
 * out of the picture until then.
 */
const LONGEST = 60000; // ms that a first picture may take

/** Materials with the same source share a program, so the thousandth square of land does not wait for anything. */
const sourceOf = (m) =>
  m.isShaderMaterial
    ? [m.vertexShader, m.fragmentShader, JSON.stringify(m.defines), m.transparent || m.side, m.alphaToCoverage, m.vertexColors, m.fog, m.lights].join('\n')
    : m.uuid;

export function createPrograms(renderer) {
  const direct = renderer.renderBufferDirect;
  const looks = new Map(), known = new WeakMap(); // by source, and by material
  let missed = [], waiting = [], left = 0, before = -Infinity, lost = false;
  // A program from before never gets ready, even when the graphics card comes back. Someone else then starts anew.
  renderer.domElement.addEventListener('webglcontextlost', () => (lost = true), { once: true });

  /** The same material needs another program for a body with bones, for many copies and for a picture in a texture. */
  const useOf = (object) => 1 << ((object.isSkinnedMesh ? 1 : 0) + (object.isInstancedMesh ? (object.instanceColor ? 4 : 2) : 0) + (renderer.getRenderTarget() ? 8 : 0));

  function lookOf(material) {
    let look = known.get(material);
    if (look) return look;
    const source = sourceOf(material);
    look = looks.get(source) || { ready: 0, asked: 0 };
    looks.set(source, look);
    known.set(material, look);
    return look;
  }

  renderer.renderBufferDirect = (camera, scene, geometry, material, object, group) => {
    const look = lookOf(material), use = useOf(object);
    // Three.js draws its own shadow maps without a scene.
    if (look.ready & use || !scene) return direct.call(renderer, camera, scene, geometry, material, object, group);
    left++;
    if (look.asked & use) return;
    look.asked |= use;
    // The material may be a stand-in that the object only has while this picture is drawn.
    missed.push({ look, use, material, camera, scene, target: renderer.getRenderTarget(), object: Object.create(object, { material: { value: material } }) });
  };

  /** Has the programs for what was left out translated. This only asks for them. */
  function ask() {
    const now = renderer.getRenderTarget();
    while (missed.length) {
      const { camera, scene, target } = missed[0], same = missed.filter((m) => m.scene === scene && m.target === target);
      renderer.setRenderTarget(target);
      renderer.compile({ traverse: (f) => same.forEach((m) => f(m.object)), traverseVisible() {} }, camera, scene);
      missed = missed.filter((m) => !same.includes(m));
      waiting.push(...same);
    }
    renderer.setRenderTarget(now);
  }

  const ready = ({ material }) => [...(renderer.properties.get(material).programs?.values() || [])].every((p) => p.isReady());

  /** Lets in one new thing, because the first picture of each takes a moment too. While other programs are still being
   * translated that moment would be a long one: the graphics card's own preparations queue up behind them. */
  function admit() {
    if (!waiting.every(ready)) return false;
    const { look, use } = waiting.shift();
    look.ready |= use;
    return true;
  }

  /** Does a piece of work, and returns whether everything it draws was ready to be drawn. */
  function whole(work) {
    const had = left;
    work();
    return left === had;
  }

  return {
    whole,
    /** Like the renderer's own render(), but returns whether the picture is whole. */
    draw(scene, camera) {
      if (missed.length) ask();
      const more = waiting.length > 0 && performance.now() - before > 8 && admit();
      const all = whole(() => renderer.render(scene, camera));
      if (more) before = performance.now();
      return all;
    },
    /** Repeats a piece of work until everything it draws is there. The canvas stays hidden meanwhile. */
    async rehearse(work) {
      const { style } = renderer.domElement, shown = style.visibility, until = performance.now() + LONGEST;
      style.visibility = 'hidden';
      try {
        while (!lost && performance.now() < until && !whole(work)) await new Promise(requestAnimationFrame);
      } finally {
        style.visibility = shown;
      }
    },
  };
}
