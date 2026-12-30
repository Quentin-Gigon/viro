/**
 * Shadows of what stands near the rider. The sun does not move and neither do trees and houses, so the picture from
 * the sun is only taken again when the rider has gone some way.
 */
import * as THREE from '../vendor/three.module.js';

const FAR = 420;

export function createShadow({ renderer, uniforms, low }) {
  const sun = uniforms.sun.value;
  const size = low ? 1024 : 2048, half = low ? 75 : 120, step = low ? 12 : 16;
  const casters = new THREE.Scene();
  casters.matrixWorldAutoUpdate = false;
  const target = new THREE.WebGLRenderTarget(size, size, { depthBuffer: true, generateMipmaps: false });
  const depth = new THREE.DepthTexture(size, size, THREE.UnsignedIntType);
  depth.compareFunction = THREE.LessEqualCompare;
  depth.minFilter = depth.magFilter = THREE.LinearFilter;
  target.depthTexture = depth;
  const eye = new THREE.OrthographicCamera(-half, half, half, -half, 10, 2 * FAR);
  const middle = new THREE.Vector3(), turn = new THREE.Matrix4(), back = new THREE.Matrix4();
  turn.lookAt(sun, new THREE.Vector3(), new THREE.Vector3(0, 1, 0));
  back.copy(turn).invert();
  const texel = (2 * half) / size;
  const shift = new THREE.Matrix4().set(0.5, 0, 0, 0.5, 0, 0.5, 0, 0.5, 0, 0, 0.5, 0.5, 0, 0, 0, 1);
  let last = null, stale = true;
  return {
    casters,
    /** Something new stands there. */
    touch() {
      stale = true;
    },
    /** Look at the place a little ahead of the rider. */
    update(x, y, z, ahead) {
      const px = x + ahead.x * half * 0.42, pz = z + ahead.z * half * 0.42;
      if (!stale && last && Math.hypot(px - last[0], y - last[1], pz - last[2]) < step) return;
      stale = false;
      last = [px, y, pz];
      // Whole texels, so that the edges of the shadows stay where they are.
      middle.set(px, y, pz).applyMatrix4(back);
      middle.x = Math.round(middle.x / texel) * texel;
      middle.y = Math.round(middle.y / texel) * texel;
      middle.applyMatrix4(turn);
      eye.position.copy(middle).addScaledVector(sun, FAR);
      eye.quaternion.setFromRotationMatrix(turn);
      eye.updateMatrixWorld(true);
      const before = renderer.getRenderTarget();
      renderer.setRenderTarget(target);
      renderer.clear();
      renderer.render(casters, eye);
      renderer.setRenderTarget(before);
      uniforms.castMap.value = depth;
      uniforms.castFrom.value.copy(shift).multiply(eye.projectionMatrix).multiply(eye.matrixWorldInverse);
      uniforms.castWide.value = half;
    },
    dispose() {
      uniforms.castMap.value = null;
      uniforms.castWide.value = 0;
      target.dispose();
      depth.dispose();
      casters.clear();
    },
  };
}
