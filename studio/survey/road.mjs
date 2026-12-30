/**
 * The road: a ribbon between the measured edges of the asphalt. Its colours come from the aerial photo, evened out,
 * the grain from close-up pictures. Lines are painted on as strips of their own, so that they stay sharp.
 */
import * as THREE from '../vendor/three.module.js';
import { common } from './light.mjs';
import { load, picture, reader, unpack } from './squares.mjs';

const PIECE = 80; // points of the road per mesh, about 120 m
const NEAR = 520, FAR = 1500; // metres from the rider: with paint, and as a plain ribbon
export const CROWN = 0.008; // the road falls this much to each side

/** Reads road.bin: the line of the road, its colours and what is painted on it. The pictures of a very long road take
 * much memory, so a small device gets them at half their size. */
export async function loadRoad(url, nodes, low = false) {
  const file = await load(url);
  const h = file.header;
  if (h.nodes !== nodes) throw Error('Road file does not fit the course');
  const size = low && h.columns * h.strips > 4096 ? [(h.columns * h.strips) / 2, h.tall / 2] : 0;
  const [trackBytes, kind, lineBytes, tone, light] = await Promise.all([
    unpack(file.block('track')), unpack(file.block('kind')), unpack(file.block('lines')), picture(file.block('tone'), size), picture(file.block('light'), size),
  ]);
  const read = reader(trackBytes);
  const track = new Float32Array(7 * nodes);
  for (let k = 0; k < 7; k++) {
    const column = read.column(nodes, 3);
    for (let i = 0; i < nodes; i++) track[7 * i + k] = column[i] / 100;
  }
  const line = reader(lineBytes);
  const first = line.column(h.lines, 4), rows = line.column(h.lines, 4), colour = line.column(h.lines, 1), width = line.column(h.lines, 1);
  const offsets = line.column(h.spots, 2);
  const lines = [];
  for (let i = 0, at = 0; i < h.lines; i++) {
    const count = Math.ceil(rows[i] / h.every) + 1;
    const spots = [];
    for (let k = 0; k < count; k++) spots.push((first[i] + Math.min(k * h.every, rows[i])) * h.row, offsets[at++] / 100);
    lines.push({ from: first[i] * h.row, to: (first[i] + rows[i]) * h.row, colour: colour[i], width: width[i] / 100, spots });
  }
  return { header: h, track, kind, tone, light, lines };
}

const vertex = `
in vec4 make;
out vec3 path;
out vec3 lane;
flat out float type;
void main(){
  path=(modelMatrix*vec4(position,1.)).xyz-cameraPosition;
  lane=make.xyz;
  type=make.w;
  gl_Position=projectionMatrix*(modelViewMatrix*vec4(position,1.));
}`;

const surface = (h) => `
uniform sampler2D tone,shade;
// Where a place on the road lies in its pictures, a metres to the right of the line and d metres along it.
vec2 onSheet(float a,float d){
  float strip=floor(d/${(h.tall * h.along).toFixed(1)});
  float x=clamp(a/${h.across.toFixed(3)}+${(h.columns / 2).toFixed(1)},1.,${(h.columns - 1).toFixed(1)});
  float y=clamp(d/${h.along.toFixed(3)}-strip*${h.tall.toFixed(1)},.5,${(h.tall - 0.5).toFixed(1)});
  return vec2((strip*${h.columns.toFixed(1)}+x)/${(h.columns * h.strips).toFixed(1)},y/${h.tall.toFixed(1)});
}
vec3 toneAt(float a,float d){return textureLod(tone,onSheet(a,d),0.).rgb;}
// Sun and sky that reach it. The picture knows them for the whole road: the sun past everything, the open sky, and the
// sun past the land alone. Near the rider the shadows of single branches take the place of its soft ones.
vec3 litRoad(vec3 n,float a,float d,vec3 path){
  vec3 s=textureLod(shade,onSheet(a,d),0.).rgb;
  vec2 p=past(path,vec3(0.,1.,0.));
  return lit(n,mix(s.r,p.x*s.b,p.y),.3+.7*s.g);
}
float hash(vec2 p){vec3 q=fract(vec3(mod(p,977.).xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
float noise(vec2 p){
  vec2 i=floor(p),f=fract(p);
  f*=f*(3.-2.*f);
  return mix(mix(hash(i),hash(i+vec2(1.,0.)),f.x),mix(hash(i+vec2(0.,1.)),hash(i+1.),f.x),f.y);
}`;

// lane: metres to the right of the line, metres along it, metres in from the nearer edge.
const fragment = (h, matter) => `${common}${matter.glsl}${surface(h)}
in vec3 path,lane;
flat in float type;
out vec4 colour;
void main(){
  float d=length(path),near=1.-smoothstep(40.,140.,d);
  // All pictures of the grain fit into 20 m.
  vec2 at=vec2(lane.x,mod(lane.y,20.));
  int kind=int(type+.5);
  vec3 g,r;
  float rough=.55;
  if(kind==1){g=grainOf(SETTS,at);r=reliefOf(SETTS,at);rough=1.;}
  else if(kind==2){g=grainOf(GRAVEL,at);r=reliefOf(GRAVEL,at);rough=.9;}
  else if(kind==3){g=grainOf(CONCRETE,at);r=reliefOf(CONCRETE,at);}
  else{
    g=grainOf(ASPHALT,at);r=reliefOf(ASPHALT,at);
    // Old asphalt has cracks here and there, never the same ones twice.
    float field=floor(lane.y/8.),chance=hash(vec2(field,5.));
    vec2 q=vec2((lane.x-(hash(vec2(field,7.))-.5)*4.)/(1.2+1.4*chance),(fract(lane.y/8.)-.5)*2.);
    float worn=(1.-smoothstep(.35,.95,length(q)))*smoothstep(.62,.80,chance);
    if(worn>0.){
      vec2 from=vec2(hash(vec2(field,11.)),hash(vec2(field,13.)))*4.;
      g=mix(g,grainOf(CRACKED,(chance>.8?at:at.yx)+from),worn*.75);
    }
  }
  // The edge wanders by some centimetres, except where the stones are set.
  float hand=lane.x>0.?31.:57.,cut=lane.z;
  if(kind!=1)cut+=((noise(vec2(hand,lane.y*1.1))-.5)*.11+(noise(vec2(hand+3.,lane.y*6.3))-.5)*.045-.02)*(kind==2?2.2:1.);
  float whole=clamp(cut/max(fwidth(lane.z),.0005)+.5,0.,1.);
  if(whole<=0.)discard;
  vec3 c=toneAt(lane.x,lane.y);
  float mean=dot(g,vec3(.333));
  c*=mix(1.,mean,mix(.35,1.,near))*mix(vec3(1.),g/max(mean,.05),.35);
  // Dust and grit gather along the edge.
  float dusty=(1.-smoothstep(0.,.55,lane.z))*(kind==1?.35:.6);
  c=mix(c,c*vec3(1.02,.94,.82)*(.75+.5*r.z),dusty);
  if(kind==1){
    // Grass and moss grow between the setts, least where the wheels run.
    float wild=textureLod(relief,vec3(lane.xy/vec2(9.,31.),float(ROCK)),3.).b*.6+textureLod(relief,vec3(lane.xy/vec2(2.3,3.7)+.3,float(SCREE)),3.).b*.4;
    float track=1.-smoothstep(.25,.6,abs(abs(lane.x)-.95)),rim=1.-smoothstep(.2,1.3,lane.z);
    // Only the joints are low, not the dips that the pattern would repeat every few metres.
    float deep=r.z-textureLod(relief,vec3(at/TILE[SETTS],float(SETTS)),6.).b,joint=smoothstep(-.06,-.30,deep)*near+.12*(1.-near);
    c*=mix(1.,mix(.40,1.14,smoothstep(-.32,.02,deep)),near);
    c=mix(c,vec3(.10,.125,.045),joint*clamp(smoothstep(.42,.68,wild)*(.55-.4*track)+rim*.6,0.,.8));
  }
  vec3 n=normalize(vec3(r.x*rough*near,1.,r.y*rough*near));
  vec3 light=c*litRoad(n,lane.x,lane.y,path);
  // Seen flat, the road mirrors some of the sky.
  vec3 v=-path/max(d,.01);
  float flat_=pow(1.-clamp(v.y,0.,1.),5.);
  light+=distance_(reflect(path/d,vec3(0.,1.,0.)))*flat_*.09;
  colour=vec4(show(through(light,path)),whole);
}`;

const lineVertex = `
in vec4 side;
in vec2 make;
uniform vec2 view;
out vec3 path;
out vec3 lane;
out float cover,type;
void main(){
  vec4 a=projectionMatrix*(modelViewMatrix*vec4(position,1.));
  vec3 across=vec3(side.x,0.,side.y)*side.z;
  vec4 b=projectionMatrix*(modelViewMatrix*vec4(position+across,1.));
  float k=1.;
  // Never thinner than a pixel. What is too wide is made paler in return.
  if(a.w>.6&&b.w>.6){
    float m=length((b.xy/b.w-a.xy/a.w)*view*.5);
    k=clamp(.62/max(m,.0001),1.,14.);
  }
  cover=1./k;
  vec3 p=position+across*k;
  path=(modelMatrix*vec4(p,1.)).xyz-cameraPosition;
  lane=vec3(side.w,make.x,sign(side.z));
  type=make.y;
  gl_Position=projectionMatrix*(modelViewMatrix*vec4(p,1.));
}`;

const lineFragment = (h, matter) => `${common}${matter.glsl}${surface(h)}
in vec3 path,lane;
in float cover,type;
out vec4 colour;
void main(){
  float d=length(path),near=1.-smoothstep(20.,90.,d);
  vec2 at=vec2(lane.x,mod(lane.y,20.));
  vec3 g=grainOf(ASPHALT,at),r=reliefOf(ASPHALT,at);
  vec3 road=toneAt(lane.x,lane.y)*dot(g,vec3(.333));
  vec3 paint=type>.5?vec3(.80,.52,.06):vec3(.74,.74,.71);
  paint*=mix(1.,.8+.4*r.z,near);
  // Stones stick out where tyres have worn the paint away.
  float worn=textureLod(relief,vec3(at/20.+.4,float(SCREE)),3.).b;
  float left_=mix(.86,smoothstep(.02,.22,r.z+.35-worn*.55),near);
  vec3 c=mix(road,paint,left_);
  vec3 n=normalize(vec3(r.x*.4*near,1.,r.y*.4*near));
  float edge=1.-smoothstep(.86,1.,abs(lane.z))*near*.6;
  colour=vec4(show(through(c*litRoad(n,lane.x,lane.y,path),path)),cover*edge);
}`;

/** How much light reaches the middle of the road: the sun past the land, the sun past everything and the open sky. */
function brightness(image, h) {
  const columns = 4, every = 4; // the picture made smaller: a value for every 2 m of road
  const canvas = document.createElement('canvas'), rows = h.tall / every;
  canvas.width = h.strips * columns;
  canvas.height = rows;
  const pen = canvas.getContext('2d', { willReadFrequently: true });
  pen.drawImage(image, 0, 0, canvas.width, rows);
  const pixels = pen.getImageData(0, 0, canvas.width, rows).data, last = Math.max(0, Math.floor(h.metres / h.along / every) - 1);
  const at = (i, c) => {
    const p = 4 * ((i % rows) * canvas.width + Math.floor(i / rows) * columns + 1);
    return (pixels[p + c] + pixels[p + 4 + c]) / 510;
  };
  return (d) => {
    const u = Math.min(last, Math.max(0, d / (h.along * every) - 0.5)), i = Math.floor(u), j = Math.min(last, i + 1), t = u - i;
    const [sun, sky, land] = [0, 1, 2].map((c) => at(i, c) * (1 - t) + at(j, c) * t);
    return { sun, sky, land };
  };
}

/** plan: the picture from above that tells the grass where not to grow. */
export function createRoad({ scene, field, data, uniforms, matter, renderer, low, plan }) {
  const { track, info } = field;
  const h = data.header;
  const lightAt = brightness(data.light, h);
  const [tone, shade] = [data.tone, data.light].map((image, k) => {
    const t = new THREE.Texture(image);
    t.flipY = false;
    if (!k) t.colorSpace = THREE.SRGBColorSpace;
    t.generateMipmaps = false;
    t.minFilter = THREE.LinearFilter;
    t.needsUpdate = true;
    renderer.initTexture(t);
    image.close();
    return t;
  });
  const view = new THREE.Vector2(1, 1);
  const own = { ...uniforms, ...matter.uniforms, tone: { value: tone }, shade: { value: shade }, view: { value: view } };
  const material = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3, uniforms: own, vertexShader: vertex, fragmentShader: fragment(h, matter), alphaToCoverage: true,
    polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -10,
  });
  const paint = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3, uniforms: own, vertexShader: lineVertex, fragmentShader: lineFragment(h, matter),
    transparent: true, depthWrite: false, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -30,
  });
  const end = info.nodes - 1, step = info.length / end;
  const root = new THREE.Group();
  root.name = 'Road';
  scene.add(root);

  const right = (i) => {
    const p = 7 * Math.max(0, i - 1), q = 7 * Math.min(end, i + 1);
    const dx = track[q] - track[p], dz = track[q + 2] - track[p + 2], m = Math.hypot(dx, dz) || 1;
    return [-dz / m, dx / m];
  };
  const kindAt = (d) => data.kind[Math.min(h.metres - 1, Math.max(0, Math.round(d)))] || 0;

  /** The middle of the road between two of its points: where it is, the way to the right, and how wide the road is on
   * each side. It bends evenly there, or hairpins would have corners. */
  function middle(u) {
    const i = Math.min(end - 1, Math.max(0, Math.floor(u))), t = Math.min(1, Math.max(0, u - i));
    const [a, b, c, e] = [i - 1, i, i + 1, i + 2].map((k) => 7 * Math.min(end, Math.max(0, k)));
    const bend = [0, 1, 2].map((k) => {
      const p = track[a + k], q = track[b + k], r = track[c + k], s = track[e + k];
      const one = (r - p) / 2, two = p - 2.5 * q + 2 * r - s / 2, three = 1.5 * (q - r) + (s - p) / 2;
      return [q + t * (one + t * (two + t * three)), one + t * (2 * two + 3 * t * three)];
    });
    const m = Math.hypot(bend[0][1], bend[2][1]) || 1;
    return {
      x: bend[0][0], y: bend[1][0], z: bend[2][0], rx: -bend[2][1] / m, rz: bend[0][1] / m,
      l: track[b + 4] + (track[c + 4] - track[b + 4]) * t, r: track[b + 5] + (track[c + 5] - track[b + 5]) * t,
    };
  }
  /** Points along a piece of the road, closer together where it bends. */
  function along(from, to) {
    const list = [];
    for (let i = from; i < to; i++) {
      const [ax, az] = right(i), [bx, bz] = right(i + 1);
      const parts = 1 + Math.min(5, Math.floor(Math.abs(Math.atan2(ax * bz - az * bx, ax * bx + az * bz)) / 0.035));
      for (let k = 0; k < parts; k++) list.push(i + k / parts);
    }
    return [...list, to];
  }

  function ribbon(from, to, skip) {
    const spots = [], make = [], index = [];
    const o = 7 * from, x0 = track[o], y0 = track[o + 1], z0 = track[o + 2];
    let nodes = [];
    if (skip === 1) nodes = along(from, to);
    else {
      for (let i = from; i < to; i += skip) nodes.push(i);
      nodes.push(to);
    }
    const wide = skip > 1 ? 3 : 7;
    nodes.forEach((u, row) => {
      const { x, y, z, rx, rz, l, r } = middle(u), d = u * step, kind = kindAt(d);
      const across = skip > 1 ? [-l, 0, r] : [-l - 0.32, -l - 0.12, -l * 0.6, 0, r * 0.6, r + 0.12, r + 0.32];
      across.forEach((a, k) => {
        const drop = wide === 7 && (k === 0 || k === 6) ? 0.16 : 0;
        spots.push(x - x0 + a * rx, y - y0 - CROWN * Math.abs(a) - drop, z - z0 + a * rz);
        make.push(a, d, Math.min(a + l, r - a), kind);
        if (row === nodes.length - 1 || k === wide - 1) return;
        const b = row * wide + k;
        index.push(b, b + 1, b + wide, b + wide, b + 1, b + wide + 1);
      });
    });
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(spots, 3));
    g.setAttribute('make', new THREE.Float32BufferAttribute(make, 4));
    g.setIndex(index);
    return placed(g, material, x0, y0, z0);
  }

  function placed(g, m, x, y, z) {
    g.computeBoundingSphere();
    const mesh = new THREE.Mesh(g, m);
    mesh.position.set(x, y, z);
    mesh.updateMatrix();
    mesh.updateMatrixWorld(true);
    mesh.matrixAutoUpdate = false;
    return mesh;
  }

  /** The place on the road surface, a metres to the right after d metres. */
  function onSurface(a, d) {
    const { x, y, z, rx, rz } = middle(d / step);
    return [x + a * rx, y - CROWN * Math.abs(a), z + a * rz, rx, rz];
  }

  function painted(from, to) {
    const a = from * step, b = to * step;
    const [x0, y0, z0] = onSurface(0, a);
    const spots = [], side = [], make = [], index = [], bends = along(from, to).map((u) => u * step);
    for (const line of byPiece.get(from) || []) {
      const s = line.spots, begin = spots.length / 3;
      const put = (d, at) => {
        const [x, y, z, rx, rz] = onSurface(at, d);
        for (const e of [-1, 1]) {
          spots.push(x - x0, y - y0 + 0.004, z - z0);
          side.push(rx, rz, (e * line.width) / 2, at + (e * line.width) / 2);
          make.push(d, line.colour);
        }
      };
      let last = null, next = 0;
      for (let k = 0; k < s.length; k += 2) {
        const d = s[k], at = s[k + 1];
        if (last && last[0] < a && d > a) put(a, last[1] + ((at - last[1]) * (a - last[0])) / (d - last[0]));
        for (; next < bends.length && bends[next] < d; next++) {
          const m = bends[next];
          if (last && m > Math.max(a, last[0]) + 0.05 && m < d - 0.05) put(m, last[1] + ((at - last[1]) * (m - last[0])) / (d - last[0]));
        }
        if (d >= a && d <= b) put(d, at);
        if (last && last[0] < b && d > b) put(b, last[1] + ((at - last[1]) * (b - last[0])) / (d - last[0]));
        last = [d, at];
      }
      for (let k = begin; k + 3 < spots.length / 3; k += 2) index.push(k, k + 1, k + 2, k + 2, k + 1, k + 3);
    }
    if (!index.length) return null;
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(spots, 3));
    g.setAttribute('side', new THREE.Float32BufferAttribute(side, 4));
    g.setAttribute('make', new THREE.Float32BufferAttribute(make, 2));
    g.setIndex(index);
    const mesh = placed(g, paint, x0, y0, z0);
    mesh.renderOrder = 5;
    return mesh;
  }

  // Which lines touch which piece.
  const byPiece = new Map();
  for (const line of data.lines) {
    if (line.colour === 2) continue; // kerb stones stand on the road and are built elsewhere
    for (let p = Math.floor(line.from / step / PIECE); p <= Math.floor(line.to / step / PIECE); p++) {
      const key = p * PIECE;
      if (!byPiece.has(key)) byPiece.set(key, []);
      byPiece.get(key).push(line);
    }
  }
  const pieces = [];
  for (let from = 0; from < end; from += PIECE) {
    const to = Math.min(from + PIECE, end), m = 7 * ((from + to) >> 1);
    pieces.push({ from, to, x: track[m], z: track[m + 2], level: 0, parts: [] });
  }
  const clear = (p) => {
    for (const m of p.parts) {
      m.removeFromParent();
      m.geometry.dispose();
    }
    p.parts = [];
  };

  return {
    root, onSurface,
    lines: data.lines,
    kindAt, lightAt,
    /** Keep the road ready round the rider. Builds two pieces a frame, or all of them before the first picture. */
    update(x, z, width, height, all = false) {
      view.set(width, height);
      let left = all ? Infinity : 2;
      for (const p of pieces) {
        const d = Math.hypot(p.x - x, p.z - z);
        const level = d < (p.level === 2 ? NEAR * 1.1 : NEAR) ? 2 : d < (p.level ? FAR * 1.1 : FAR) ? 1 : 0;
        if (level === p.level || (level && left <= 0)) continue;
        if (level) left--;
        clear(p);
        p.level = level;
        if (level === 2) p.parts = [ribbon(p.from, p.to, 1), painted(p.from, p.to)].filter(Boolean);
        else if (level === 1) p.parts = [ribbon(p.from, p.to, 4)];
        if (p.parts.length) root.add(...p.parts);
        if (level === 2 && plan) {
          const flat = p.parts[0].clone();
          flat.material = plan.road;
          p.parts.push(flat);
          plan.scene.add(flat);
          plan.touch();
        }
      }
    },
    dispose() {
      pieces.forEach(clear);
      material.dispose();
      paint.dispose();
      tone.dispose();
      shade.dispose();
      root.removeFromParent();
      void low;
    },
  };
}
