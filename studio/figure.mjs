/**
 * The rider and the bike in detail. tools/rider/build.py modelled them. This file reads them, moves them and lights them.
 * studio/rider.mjs shows its own simple rider until they have loaded, and where they cannot be loaded.
 */
import * as THREE from './vendor/three.module.js';
import { load, reader, unpack } from './survey/squares.mjs';

const { sin, cos, atan2, hypot, min, max, exp, tanh } = Math;

let asked = null;

/** The figure, read once for all scenes. */
export function loadFigure() {
  asked ||= read(new URL('./rider.bin', import.meta.url)).catch((error) => {
    asked = null;
    throw error;
  });
  return asked;
}

async function read(url) {
  const file = await load(url), { header } = file;
  if (header.format !== 1) throw Error('Unknown kind of rider');
  const parts = {};
  for (const [name, { points, faces }] of Object.entries(header.parts)) {
    const bytes = await unpack(file.block(name)), numbers = reader(bytes);
    const position = new Float32Array(3 * points), normal = new Int8Array(4 * points), look = new Uint8Array(4 * points);
    const fill = (array, step, at, width, scale = 1) => {
      const column = numbers.column(points, width);
      for (let i = 0; i < points; i++) array[step * i + at] = column[i] * scale;
    };
    for (let k = 0; k < 3; k++) fill(position, 3, k, 2, 1e-4);
    for (let k = 0; k < 3; k++) fill(normal, 4, k, 1);
    for (let k = 0; k < 2; k++) fill(look, 4, k, 1);
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(position, 3));
    g.setAttribute('normal', new THREE.BufferAttribute(normal, 4, true));
    g.setAttribute('look', new THREE.BufferAttribute(look, 4));
    if (name === 'bike' || name === 'rider') {
      const veil = [new Int8Array(4 * points), new Int8Array(4 * points), new Int8Array(4 * points)];
      for (let k = 0; k < 9; k++) fill(veil[k >> 2], 4, k & 3, 1);
      veil.forEach((array, k) => g.setAttribute(`veil${k}`, new THREE.BufferAttribute(array, 4, true)));
    }
    if (name === 'rider') {
      const bone = new Uint8Array(4 * points), weight = new Uint8Array(4 * points);
      fill(bone, 4, 0, 1);
      fill(bone, 4, 1, 1);
      fill(weight, 4, 0, 1);
      for (let i = 0; i < points; i++) weight[4 * i + 1] = 255 - weight[4 * i];
      g.setAttribute('skinIndex', new THREE.BufferAttribute(bone, 4));
      g.setAttribute('skinWeight', new THREE.BufferAttribute(weight, 4, true));
    }
    // Each corner says how far its point is from the next one that has not been used yet.
    const index = numbers.plain(3 * faces, 3);
    let next = 0;
    for (let i = 0; i < index.length; i++) {
      const point = next - ((index[i] << 8) >> 8);
      index[i] = point;
      if (point >= next) next = point + 1;
    }
    if (next > points || numbers.left()) throw Error('Invalid rider');
    g.setIndex(new THREE.BufferAttribute(points < 65536 ? new Uint16Array(index) : index, 1));
    g.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, 0.8, 0), 1.6);
    parts[name] = g;
  }
  return { header, parts };
}

const number = (v) => v.toFixed(4);

/**
 * Paint, cloth and skin in the scene's own sun and sky. shade: {glsl, uniforms}, where float sceneShade(vec3 world) is 1
 * in the full shade of a house or a tree. ghost: pale and see-through.
 */
export function figureMaterial({ header }, { shade, kit, ghost = false }) {
  const m = new THREE.MeshStandardMaterial({ transparent: ghost });
  if (ghost) m.emissive.set(kit).multiplyScalar(0.3);
  m.userData = { kit: { value: new THREE.Color(kit) }, sun: { value: new THREE.Vector3(0, 1, 0) } };
  const { paint, veil } = header;
  const table = `
const vec4 PAINT[${paint.length}]=vec4[](${paint.map((p) => `vec4(${[...p.colour, p.kit].map(number).join(',')})`).join(',')});
const vec2 FINISH[${paint.length}]=vec2[](${paint.map((p) => `vec2(${number(p.rough)},${number(p.metal)})`).join(',')});`;
  m.onBeforeCompile = (shader) => {
    shader.uniforms.kitColor = m.userData.kit;
    shader.uniforms.sunWay = m.userData.sun;
    if (shade) Object.assign(shader.uniforms, shade.uniforms);
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', `#include <common>
attribute vec4 look; // which paint, and how much open sky
attribute vec4 veil0,veil1,veil2; // which directions of light get there
uniform vec3 kitColor,sunWay;
varying vec3 riderWorld,riderColor;
varying vec4 riderLook;
${table}
float reaches(vec3 d){
  float v=.282095*veil0.x+.488603*(d.y*veil0.y+d.z*veil0.z+d.x*veil0.w)+1.092548*(d.x*d.y*veil1.x+d.y*d.z*veil1.y+d.x*d.z*veil1.w)
    +.315392*(3.*d.z*d.z-1.)*veil1.z+.546274*(d.x*d.x-d.y*d.y)*veil2.x;
  return smoothstep(.18,.82,v*${number(127 / veil)});
}`)
      .replace('#include <worldpos_vertex>', `#include <worldpos_vertex>
riderWorld=(modelMatrix*vec4(transformed,1.)).xyz;
int which=int(look.x+.5);
riderColor=mix(PAINT[which].rgb,PAINT[which].rgb*kitColor,PAINT[which].a);
${ghost ? 'riderColor=mix(riderColor,kitColor,.72);' : ''}
#ifdef USE_SKINNING
mat3 stands=mat3(skinMatrix);
#else
mat3 stands=mat3(modelMatrix);
#endif
riderLook=vec4(FINISH[which],look.y/255.,dot(veil0,veil0)>0.?reaches(normalize(transpose(stands)*sunWay)):1.);`);
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', `#include <common>
varying vec3 riderWorld,riderColor;
varying vec4 riderLook;
${shade ? shade.glsl : ''}`)
      .replace('#include <color_fragment>', 'diffuseColor.rgb*=riderColor;')
      .replace('#include <roughnessmap_fragment>', 'float roughnessFactor=riderLook.x;')
      .replace('#include <metalnessmap_fragment>', 'float metalnessFactor=riderLook.y;')
      .replace('#include <lights_fragment_begin>', `float riderSun=riderLook.w${shade ? '*(1.-sceneShade(riderWorld))' : ''};\n` + THREE.ShaderChunk.lights_fragment_begin
        .replace('getDirectionalLightInfo( directionalLight, directLight );', 'getDirectionalLightInfo( directionalLight, directLight );\n\t\tdirectLight.color *= riderSun;')
        + `
#if NUM_HEMI_LIGHTS > 0
{
  // Smooth things mirror the sky and the ground.
  vec3 back=inverseTransformDirection(reflect(-geometryViewDir,geometryNormal),viewMatrix);
  float soft=.10+.75*material.roughness;
  radiance+=RECIPROCAL_PI*mix(hemisphereLights[0].groundColor*.42,hemisphereLights[0].skyColor,smoothstep(-soft,soft,back.y));
}
#endif`)
      .replace('#include <aomap_fragment>', `reflectedLight.indirectDiffuse*=riderLook.z;
reflectedLight.indirectSpecular*=riderLook.z*mix(1.,.6,material.roughness);`)
      .replace('#include <opaque_fragment>', `// Bright spots stay bright without burning out.
vec3 burnt=max(outgoingLight-.6,0.);
outgoingLight=min(outgoingLight,.6)+.4*(1.-exp(-burnt/.4));
#include <opaque_fragment>`);
  };
  m.customProgramCacheKey = () => 'viro-figure' + (shade ? '-shade' : '') + (ghost ? '-ghost' : '');
  return m;
}

const along = (a, b) => atan2(b[2] - a[2], b[1] - a[1]); // direction from a to b in the bike's side plane

/** One rider made of the shared parts. add(geometry, skeleton) puts a mesh into the scene and returns it. */
export function createFigure({ header, parts }, add) {
  const bones = header.bones.map(() => new THREE.Bone()), [, chest, head] = bones;
  const root = new THREE.Group();
  const legs = Object.entries(header.legs).map(([side, at]) => {
    const [thigh, shin, foot] = ['thigh', 'shin', 'foot'].map((name) => bones[header.bones.indexOf(`${name}.${side}`)]);
    return {
      ...at, thigh, shin, foot, phase: side === 'R' ? 0 : Math.PI,
      upper: hypot(at.knee[1] - at.hip[1], at.knee[2] - at.hip[2]), lower: hypot(at.ankle[1] - at.knee[1], at.ankle[2] - at.knee[2]),
      up: along(at.hip, at.knee), down: along(at.knee, at.ankle),
    };
  });
  for (const b of bones) if (b !== head) root.add(b);
  chest.add(head);
  // Where each bone is in the figure as it was modelled.
  const joints = header.bones.map((name) => {
    const [part, side] = name.split('.'), leg = header.legs[side];
    return { still: [0, 0, 0], chest: header.back, head: header.neck, thigh: leg?.hip, shin: leg?.knee, foot: leg?.ankle }[part];
  });
  const skeleton = new THREE.Skeleton(bones, joints.map((p) => new THREE.Matrix4().makeTranslation(-p[0], -p[1], -p[2])));
  chest.position.set(...header.back);
  head.position.set(...header.neck.map((v, k) => v - header.back[k]));
  const meshes = { bike: add(parts.bike), rear: add(parts.wheel), front: add(parts.wheel), crank: add(parts.crank), rider: add(parts.rider, skeleton) };
  meshes.rear.position.set(...header.rear);
  meshes.front.position.set(...header.front);
  meshes.crank.position.set(...header.centre);
  for (const m of Object.values(meshes)) root.add(m);
  let looks = 0, sway = 0;

  /** crank and wheel in radians, turn as in rider.mjs, lean of the bike, rpm of the legs and seconds since last time. */
  function pose({ crank, wheel, turn, lean, rpm, dt }) {
    meshes.rear.rotation.x = meshes.front.rotation.x = -wheel;
    meshes.crank.rotation.x = -crank;
    for (const { hip, knee, ankle, spindle, thigh, shin, foot, phase, upper, lower, up, down } of legs) {
      const a = crank + phase;
      // The foot follows the pedal with a little ankling through the stroke.
      const tilt = -0.12 + 0.22 * sin(a + 0.6), c = cos(tilt), s = sin(tilt);
      const dy = ankle[1] - spindle[1], dz = ankle[2] - spindle[2];
      const y = header.centre[1] + header.crank * cos(a) + dy * c - dz * s, z = header.centre[2] - header.crank * sin(a) + dy * s + dz * c;
      const ey = y - hip[1], ez = z - hip[2], far = min(hypot(ey, ez), upper + lower - 1e-4);
      const share = (upper * upper - lower * lower + far * far) / (2 * far), out = Math.sqrt(max(0, upper * upper - share * share));
      // The knee points forward.
      const ky = hip[1] + (ey * share - ez * out) / far, kz = hip[2] + (ez * share + ey * out) / far;
      thigh.position.set(...hip);
      thigh.rotation.x = atan2(kz - hip[2], ky - hip[1]) - up;
      shin.position.set(knee[0], ky, kz);
      shin.rotation.x = atan2(z - kz, y - ky) - down;
      foot.position.set(ankle[0], y, z);
      foot.rotation.x = tilt;
    }
    // The shoulders rock a little with the pedals. The head looks into the bend and stays upright while the bike leans.
    const effort = min(1, rpm / 70);
    sway += (effort - sway) * (1 - exp(-dt * 3));
    looks += (-0.5 * tanh((turn || 0) * 13) - looks) * (1 - exp(-dt * 2.5));
    chest.rotation.set(0.006 * sway * sin(2 * crank + 0.7), 0.010 * sway * sin(crank + 0.4), 0.016 * sway * sin(crank));
    head.rotation.set(0.012 * sway * sin(2 * crank), looks, -0.45 * lean - 0.012 * sway * sin(crank), 'YXZ');
  }

  return {
    root, meshes, skeleton, pose,
    dispose() {
      root.removeFromParent();
      skeleton.dispose();
    },
  };
}
