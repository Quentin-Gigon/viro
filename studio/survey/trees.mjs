/**
 * Every tree and bush where it really stands. tools/survey/plants.py grew the plants and photographed them from all
 * sides. A tree far away is such a picture. Close to the rider the same tree is put together from its boughs.
 */
import * as THREE from '../vendor/three.module.js';
import { common, SUN } from './light.mjs';
import { load, picture, reader, unpack } from './squares.mjs';

const decode = (bytes) => new Float32Array(bytes.buffer, bytes.byteOffset, bytes.byteLength / 4);

/** The trees of a square from its file: place, height, half width, plant, colour, sun and sky low and high up. */
export function readTrees(bytes, count, side) {
  const spot = new Float32Array(4 * count), look = new Uint8Array(4 * count), tint = new Uint8Array(4 * count);
  const two = (k, i) => bytes[2 * k * count + i] | (bytes[(2 * k + 1) * count + i] << 8);
  const one = (k, i) => bytes[(6 + k) * count + i];
  if (bytes.length !== 14 * count) throw Error('Invalid list of trees');
  for (let i = 0; i < count; i++) {
    spot.set([(two(0, i) / 65535) * side, two(2, i) / 10, (two(1, i) / 65535) * side, one(0, i) * 0.2], 4 * i);
    look.set([one(1, i), one(2, i), one(6, i), one(7, i)], 4 * i);
    tint.set([one(3, i), one(4, i), one(5, i), (i * 97) & 255], 4 * i);
  }
  return { count, spot, look, tint };
}

// Bark of each sort of tree: spruce brown, larch reddish, the others grey.
const bark = ({ name }) => (name.startsWith('spruce') ? [0.115, 0.092, 0.074] : name.startsWith('larch') ? [0.15, 0.108, 0.08] : name.startsWith('bush') ? [0.12, 0.105, 0.08] : [0.17, 0.158, 0.138]);

const shared = (plants) => `
const int PLANTS=${plants.length};
const vec3 STEM[PLANTS]=vec3[](${plants.map((p) => `vec3(${bark(p).join(',')})`).join(',')});
const vec2 SIZE[PLANTS]=vec2[](${plants.map((p) => `vec2(${p.wide.toFixed(3)},${p.tall.toFixed(3)})`).join(',')});
const bool SMALL[PLANTS]=bool[](${plants.map((p) => p.mesh?.length === 1).join(',')}); // a picture as soon as it is not near
const vec2 FINE[PLANTS]=vec2[](${plants.map((p) => (/spruce|larch/.test(p.name) ? 'vec2(4.5,13.)' : 'vec2(7.,8.5)')).join(',')}); // leaves per metre across and up
const vec3 HUE[PLANTS]=vec3[](${plants.map((p) => `vec3(${p.tint.map((v) => v.toFixed(3)).join(',')})`).join(',')});
in vec4 spot;  // foot and height
in vec4 look;  // half width in 5 cm, plant, sun and sky at the lower part, and at the upper part
in vec4 tint;
uniform float edge,seconds;
uniform vec2 swing; // the plants turn so that the sun in their pictures comes from where it stands
vec3 swung(vec3 v){return vec3(v.x*swing.x+v.z*swing.y,v.y,v.z*swing.x-v.x*swing.y);}
vec3 unswung(vec3 v){return vec3(v.x*swing.x-v.z*swing.y,v.y,v.z*swing.x+v.x*swing.y);}
vec2 parts(float two){float sky=floor(two/16.);return vec2(two-16.*sky,sky)/15.;}
vec3 tinted(int p){return exp2((tint.rgb*255.-128.)/64.);}
`;

// Direct sun, open sky and what the ground throws back, on a leaf with known shares of each.
export const leafLight = `
vec3 onLeaf(float sunny,float open){return direct*(sunny/sun.y)+skylight*sqrt(open)*mix(open,1.,.42)+(direct+skylight)*vec3(.042,.050,.026);}
// The wax on a leaf throws back some light in its own colour. Without it, leaves in the shade are far too green.
vec3 gleam(float sunny,float open){return skylight*open*.022+direct*sunny*.012;}
`;

// How much of a pixel a leaf covers. Where many leaves share one pixel, a random part of them is drawn, and the choice
// stays with the leaf while the camera moves (hashed alpha, Wyman and McGuire 2017). wide: texels across the picture.
export const leafCover = `
float chance(vec3 p){return fract(sin(dot(floor(p),vec3(12.9898,78.233,37.719)))*43758.5453);}
float leafCover(float a,vec2 at,float own,float wide){
  a=max(0.,(a-.1)/.9); // a packed picture is never quite empty
  float step_=max(length(dFdx(at)),length(dFdy(at))),texels=step_*wide;
  float crisp=clamp((a-.45)/max(fwidth(a),.05)+.5,0.,1.);
  float many=smoothstep(.7,2.6,texels);
  if(many<=0.)return crisp;
  float size=log2(1./max(step_,1e-6)),f=fract(size),fine=exp2(floor(size));
  float x=mix(chance(vec3(at*fine,own)),chance(vec3(at*fine*2.,own+7.)),f);
  float e=max(min(f,1.-f),.001);
  float t=x<1.-e?(x<e?x*x/(2.*e*(1.-e)):(x-.5*e)/(1.-e)):1.-(1.-x)*(1.-x)/(2.*e*(1.-e));
#ifdef SHAPE
  const float luck=.5; // thin twigs against the sky would be a cloud of dots
#else
  const float luck=.96;
#endif
  return mix(crisp,clamp(a*1.12+(.5-t)*luck,0.,1.),many);
}
float soft(vec3 p){
  vec2 i=floor(p.xy),f=fract(p.xy);f=f*f*(3.-2.*f);
  return mix(mix(chance(vec3(i,p.z)),chance(vec3(i+vec2(1.,0.),p.z)),f.x),mix(chance(vec3(i+vec2(0.,1.),p.z)),chance(vec3(i+1.,p.z)),f.x),f.y);
}
// Sun and sky vary from leaf to leaf: what gets a third of the sun has every third leaf in the light.
vec2 flecks(vec2 light,vec2 at,float own,float cells){
  float fine=1.-smoothstep(.45,1.3,cells*max(length(dFdx(at)),length(dFdy(at))));
  if(fine<=0.)return light;
  float n=soft(vec3(at*cells,own))*.65+soft(vec3(at*cells*2.3,own+3.))*.35,m=soft(vec3(at*cells*.6,own+11.));
  n=(n-.5)*1.75+.5; // every value as likely as any other, so that the leaves together get as much light as before
  return mix(light,vec2(smoothstep(n-.22,n+.22,light.x),light.y*(.45+1.1*m)),fine);
}
`;

const farVertex = (plants, around, heights) => `
${shared(plants)}
#ifdef SHADOW
uniform vec3 toSun;
#endif
uniform float close;
out vec2 at;
out vec3 path;
out vec4 reach;
out vec2 metres;
flat out ivec4 layer;
flat out vec4 share;
flat out vec3 paint,grain;
flat out float gone;
void main(){
  int p=int(look.y+.5);
  vec2 full=SIZE[p];
  vec3 foot=(modelMatrix*vec4(spot.xyz,1.)).xyz;
  vec3 grow=vec3(look.x*.05/full.x,spot.w/full.y,0.);grow.z=grow.x;
  vec3 middle=foot+vec3(0.,.5*spot.w,0.);
#ifdef SHADOW
  vec3 to=toSun;
  gone=1.;
#else
  vec3 to=cameraPosition-middle;
  // The picture is there in full before the boughs start to go.
  gone=SMALL[p]?smoothstep(close*.80,close*.90,length(cameraPosition.xz-foot.xz)):smoothstep(edge*.80,edge*.90,length(cameraPosition-foot));
  if(gone<=0.){gl_Position=vec4(2.,2.,2.,1.);return;}
#endif
  vec3 way=normalize(unswung(to)/grow); // to the eye, in the plant's own measures
  float level=max(length(way.xz),.0001),turn=atan(way.x,way.z)*${(around / (2 * Math.PI)).toFixed(6)};
  // From below, the picture stands upright at the trunk, or the foot of a tall tree would hang in the air. From above it
  // leans back.
  float back=smoothstep(.14,.42,way.y),lean=way.y*back;
  float tall=mix(full.y+.28*full.x,full.y*level+2.*full.x*abs(way.y),back);
  vec3 right=vec3(way.z,0.,-way.x)/level,up=vec3(-way.x*lean/level,sqrt(1.-lean*lean),-way.z*lean/level);
  vec3 q=right*position.x*full.x+up*position.y*tall*.5;
  vec3 world=middle+swung(q*grow);
  float one=floor(turn),f=turn-one;
  int k=int(one+${around}.)%${around},next=(k+1)%${around};
  float g=clamp((degrees(asin(clamp(way.y,-1.,1.)))-${heights[0]}.)/${heights[1] - heights[0]}.,0.,1.);
  int first=p*${around * heights.length};
  layer=first+ivec4(k,next,k+${around},next+${around});
  f=smoothstep(.12,.88,f);
  share=vec4((1.-f)*(1.-g),f*(1.-g),(1.-f)*g,f*g);
  at=position.xy*vec2(.5,-.5)+.5;
  float high=clamp((q.y+.5*full.y)/full.y,0.,1.);
  vec2 low=parts(look.z),top=parts(look.w);
  reach=vec4(mix(low,top,smoothstep(.15,.9,high)),high,0.);
  paint=tinted(p);
  path=world-cameraPosition;
  gl_Position=projectionMatrix*viewMatrix*vec4(world,1.);
#ifndef SHADOW
  metres=vec2(position.x*full.x*grow.x,position.y*tall*.5*grow.y);
  grain=vec3(FINE[p],tint.a*61.);
#endif
}`;

const farFragment = `${common}${leafLight}${leafCover}
uniform mediump sampler2DArray leaves,shades;
in vec2 at;
in vec3 path;
in vec4 reach;
in vec2 metres;
flat in ivec4 layer;
flat in vec4 share;
flat in vec3 paint,grain;
flat in float gone;
out vec4 colour;
void main(){
  vec2 dx=dFdx(at),dy=dFdy(at);
  vec4 sum=vec4(0.);
  vec2 lights=vec2(0.);
  for(int k=0;k<4;k++){
    float w=share[k];
    if(w<.03)continue;
    vec3 q=vec3(at,float(layer[k]));
    vec4 c=textureGrad(leaves,q,dx,dy);
#ifndef SHADOW
    lights+=textureGrad(shades,q,dx,dy).rg*c.a*w;
#endif
    sum+=vec4(c.rgb*c.a,c.a)*w;
  }
  float cover=sum.a;
#ifdef SHADOW
  if(cover<.42)discard;
  colour=vec4(1.);
#else
  if(cover<.02)discard;
  sum.rgb/=cover;lights/=cover;
  // Close up a leaf is there or not. Far away many share one pixel.
  float texels=max(length(dx),length(dy))*160.;
  // Nearer than the picture is sharp, leaves are drawn into it: some in the light, some not, and single ones at the rim.
  float fine=1.-smoothstep(.35,1.1,texels);
  if(fine>0.){
    vec2 m=metres*grain.xy;
    float n=(soft(vec3(m,grain.z))*.55+soft(vec3(m*2.3,grain.z+5.))*.45-.5)*fine;
    cover+=n*.9;
    lights*=max(0.,1.+n*1.9);
    sum.rgb*=1.+n*.5;
  }
  float crisp=clamp((cover-.44)/max(fwidth(cover),.04)+.5,0.,1.);
  cover=mix(crisp,smoothstep(.04,.72,cover),smoothstep(.5,2.2,texels));
  vec3 light=onLeaf(lights.x*reach.x,lights.y*reach.y);
  // The colour of the tree belongs to its leaves. Its trunk keeps the colour of bark.
  float leafy=clamp((sum.g/max(max(sum.r,sum.b),.003)-1.02)/.16,0.,1.);
  vec3 c=sum.rgb*mix(vec3(1.),paint,leafy)*light+gleam(lights.x*reach.x,lights.y*reach.y);
  float noise=fract(52.9829189*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
  cover*=clamp(gone*1.6-noise*.6,0.,1.);
  if(cover<.02)discard;
  colour=vec4(show(through(c,path)),cover);
#endif
}`;

const nearVertex = (plants) => `
${shared(plants)}
in vec4 card;  // place in the picture, its layer or -1 for bark, how far out on the bough or the way round a stem
in vec3 normal2;
#ifndef SHAPE
in vec3 tangent2;
#endif
in vec2 lights;
#ifndef SHAPE
in vec4 trim; // the way to the road, how many metres one may grow that way, and how high the road is
out vec2 over;
#endif
uniform float close;
out vec3 path,face,side;
out vec4 reach,skin;
flat out vec3 paint;
flat out float here,own;
void main(){
  int p=int(look.y+.5);
  vec2 full=SIZE[p];
  vec3 foot=(modelMatrix*vec4(spot.xyz,1.)).xyz;
  vec3 grow=vec3(look.x*.05/full.x,spot.w/full.y,0.);grow.z=grow.x;
  float away=length(cameraPosition.xz-foot.xz);
#ifdef CLOSE
  here=1.-smoothstep(close*.90,close,away);
#else
  here=(1.-smoothstep(edge*.90,edge,length(cameraPosition-foot)))*smoothstep(close*.80,close*.90,away);
#endif
  if(here<=0.){gl_Position=vec4(2.,2.,2.,1.);return;}
#ifdef SPRIGS
  vec4 card=card*vec4(1.,1.,1.,.01);
#endif
#ifdef SHAPE
  const vec3 tangent2=vec3(1.,0.,0.);
#endif
  vec3 q=position;
  float high=q.y/full.y;
  // A light wind: the whole tree leans a little, boughs nod.
  float beat=tint.a*40.;
  q.xz+=vec2(sin(seconds*.9+beat),cos(seconds*.7+beat*1.7))*high*high*.05*full.y*.06;
  if(card.z>=0.)q.y+=sin(seconds*1.9+beat+q.x*2.1+q.z*1.7)*.022*card.w;
  vec3 world=foot+swung(q*grow);
  skin=card;
  face=swung(normal2);side=swung(tangent2);
  vec2 low=parts(look.z),top=parts(look.w);
  reach=vec4(mix(low,top,smoothstep(.15,.9,high))*lights,high,q.y);
  paint=card.z<0.?STEM[p]:tinted(p)*HUE[p];
#ifdef SHAPE
  reach.xy=clamp(reach.xy,0.,1.);
#else
  over=vec2(dot(world.xz-foot.xz,trim.xy)-trim.z,trim.w+4.4-world.y);
#endif
  path=world-cameraPosition;
  own=fract(dot(position,vec3(3.17,5.31,7.73))+tint.a*9.7)*64.;
  gl_Position=projectionMatrix*viewMatrix*vec4(world,1.);
}`;

const nearFragment = (matter) => `${common}${matter.glsl}${leafLight}${leafCover}
uniform mediump sampler2DArray boughs,facing;
in vec3 path,face,side;
in vec4 reach,skin;
flat in vec3 paint;
flat in float here,own;
#ifndef SHAPE
in vec2 over;
#endif
out vec4 colour;
void main(){
  float fade=here>=1.?1.:clamp(here*1.7-chance(vec3(gl_FragCoord.xy,own))*.7,0.,1.);
#ifndef SHAPE
  // Boughs over the road are cut, up to the height a lorry needs. A trunk stays. Nothing brushes past the eye.
  if((skin.z>-.5||skin.w<.45)&&min(over.x+own*.011-.35,over.y+fract(own*7.3)*.9-.45)>0.)discard;
  fade*=smoothstep(.7,2.2,length(path));
#endif
  if(fade<.02)discard;
#ifdef SHAPE
  // A plant of triangles. skin.w: 1 for a thin leaf, 0 for a stem or the thick flesh of a cactus.
  vec4 t=texture(boughs,skin.xyz);
  bool thin=skin.w>.5;
  float there=thin?leafCover(t.a,skin.xy,own,float(textureSize(boughs,0).x)):1.;
  if(there*fade<.03)discard;
  vec3 m=normalize(face);
  if(thin&&dot(m,path)>0.)m=-m;
  float to=dot(m,sun),gets_=thin?mix(to>0.?to:-to*.5,.44,.35):max(0.,to);
  vec3 falls=onLeaf(gets_*reach.x,reach.y*(.7+.3*m.y));
  if(thin&&to<0.)falls*=vec3(.95,1.12,.62);
  colour=vec4(show(through(t.rgb*paint*falls+gleam(gets_*reach.x,reach.y),path)),there*fade);
  return;
#endif
  if(skin.z<-.5){
    // Bark. The picture goes round the stem a whole number of times.
    float turns=max(1.,floor(skin.w/TILE[BARK]*2.+.5))*.5;
    vec2 q=vec2(skin.x*turns*TILE[BARK]*(skin.w<.6?.5:1.),skin.y);
    vec3 g=grainOf(BARK,q),r=reliefOf(BARK,q),out_=normalize(face),round_=normalize(cross(vec3(0.,1.,0.),out_)+vec3(1e-4));
    vec3 n=normalize(out_+round_*r.x*.9+vec3(0.,r.y*.6,0.));
    // Moss and shade at the foot.
    vec3 c=mix(paint*g*(.62+.6*r.z),vec3(.055,.075,.022)*(.6+.8*r.z),.5*smoothstep(1.1,.1,reach.w));
    vec3 light=onLeaf(max(0.,dot(n,sun))*reach.x,reach.y*(.6+.4*n.y));
    colour=vec4(show(through(c*light,path)),fade);
    return;
  }
  vec4 c=texture(boughs,skin.xyz);
  // A card seen from its edge would be a row of dashes.
  c.a*=smoothstep(.06,.34,abs(dot(normalize(face),normalize(path))));
  float wide=float(textureSize(boughs,0).x),cover=leafCover(c.a,skin.xy,own,wide);
  if(cover*fade<.03)discard;
  vec2 lean=texture(facing,skin.xyz).rg*2.-1.;
  vec3 up=normalize(face),along=normalize(side),down=cross(up,along);
  vec3 n=along*lean.x+down*lean.y+up*sqrt(max(.05,1.-dot(lean,lean)));
  vec3 view=normalize(path);
  if(dot(n,view)>0.)n=-n;
  float toward=dot(n,sun);
  // Sun on the far side shines through the leaf. Seen from further away a sprig has leaves that point in all directions.
  float sunny=toward>0.?toward:-toward*.5,mixed=mix(.35,.8,smoothstep(.4,3.,wide*max(length(dFdx(skin.xy)),length(dFdy(skin.xy)))));
  vec2 gets=flecks(reach.xy,skin.xy,own,LEAVES);
  sunny=mix(sunny,.44,mixed)*gets.x;
  vec3 light=onLeaf(sunny,gets.y*(.7+.3*n.y));
  if(toward<0.)light*=vec3(.95,1.12,.62);
  colour=vec4(show(through(c.rgb*paint*light+gleam(sunny,gets.y),path)),cover*fade);
}`;

/** Pictures side by side on a sheet become the layers of an array. alpha: a second sheet whose red is the cover. */
async function sheet(file, name, columns, width, height, count, size) {
  const image = await picture(file.block(name), 0);
  const w = Math.round(width * size), h = Math.round(height * size);
  const canvas = new OffscreenCanvas(w * columns, h * Math.ceil(count / columns));
  const pen = canvas.getContext('2d', { willReadFrequently: true });
  pen.drawImage(image, 0, 0, canvas.width, canvas.height);
  image.close();
  return pen.getImageData(0, 0, canvas.width, canvas.height).data;
}

function layers(renderer, w, h, count, channels, srgb, fill) {
  const data = new Uint8Array(w * h * count * channels);
  fill(data);
  const t = new THREE.DataArrayTexture(data, w, h, count);
  t.format = channels === 4 ? THREE.RGBAFormat : THREE.RGFormat;
  t.type = THREE.UnsignedByteType;
  if (srgb) t.colorSpace = THREE.SRGBColorSpace;
  t.unpackAlignment = 1;
  t.minFilter = THREE.LinearMipmapLinearFilter;
  t.magFilter = THREE.LinearFilter;
  t.generateMipmaps = true;
  t.anisotropy = 4;
  t.needsUpdate = true;
  renderer.initTexture(t);
  t.image.data = null; // the graphics card has it now
  return t;
}

/** The two arrays a set of pictures needs: colour with cover, and two more numbers per spot. */
function pair(renderer, sheets, columns, w, h) {
  const count = sheets.reduce((n, s) => n + s.count, 0);
  const each = (put) => {
    let layer = 0;
    for (const s of sheets)
      for (let k = 0; k < s.count; k++, layer++) {
        const x0 = (k % columns) * w, y0 = Math.floor(k / columns) * h, wide = columns * w;
        for (let y = 0; y < h; y++)
          for (let x = 0, i = 4 * ((y0 + y) * wide + x0), o = (layer * h + y) * w; x < w; x++, i += 4, o++) put(s, i, o);
      }
  };
  return [
    layers(renderer, w, h, count, 4, true, (d) => each((s, i, o) => {
      d[4 * o] = s.colour[i];
      d[4 * o + 1] = s.colour[i + 1];
      d[4 * o + 2] = s.colour[i + 2];
      d[4 * o + 3] = s.more[i + s.cover];
    })),
    layers(renderer, w, h, count, 2, false, (d) => each((s, i, o) => {
      d[2 * o] = s.more[i + s.first];
      d[2 * o + 1] = s.more[i + s.first + 1];
    })),
  ];
}

/** Pictures with their cover from two sheets, as the layers of one array. */
function pictures(renderer, colour, cover, columns, side, count) {
  return layers(renderer, side, side, count, 4, true, (d) => {
    for (let k = 0, o = 0; k < count; k++)
      for (let y = 0; y < side; y++)
        for (let x = 0, i = 4 * ((Math.floor(k / columns) * side + y) * columns * side + (k % columns) * side); x < side; x++, i += 4, o += 4) {
          d[o] = colour[i];
          d[o + 1] = colour[i + 1];
          d[o + 2] = colour[i + 2];
          d[o + 3] = cover[i];
        }
  });
}

/** The boughs of a plant from the lowest up: first number of each in its recipe. */
const upward = (plant, numbers) => Array.from({ length: plant.boughs }, (_, k) => 13 * k).sort((a, b) => numbers[a + 2] - numbers[b + 2]);

/** Boughs as crossed cards and limbs as tubes, from the recipe that plants.py wrote down. */
function build(plant, numbers, boughs, low) {
  const spots = [], card = [], normal = [], tangent = [], lights = [], index = [], starts = [];
  const rows = 13 * plant.boughs;
  const put = (p, c, n, t, l) => {
    spots.push(...p);
    card.push(...c);
    normal.push(...n.map((v) => v * 127));
    tangent.push(...t.map((v) => v * 127));
    lights.push(l[0] * 255, l[1] * 255);
  };
  for (const i of upward(plant, numbers)) {
    starts.push(numbers[i + 2], index.length);
    const kind = numbers[i], at = [...numbers.subarray(i + 1, i + 4)], x = [...numbers.subarray(i + 4, i + 7)], y = [...numbers.subarray(i + 7, i + 10)];
    const scale = numbers[i + 10], shares = [Math.min(1, numbers[i + 11]), Math.min(1, numbers[i + 12])];
    const z = [x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0]];
    const { low: a, high: b } = boughs[kind];
    const m = a.map((v, k) => (v + b[k]) / 2);
    const place = (u, v, w) => at.map((o, k) => o + scale * (x[k] * u + y[k] * v + z[k] * w));
    const neg = (v) => v.map((q) => -q);
    // Seen from above, from beside, and from its tip. The corners run left to right and top to bottom of the picture.
    const cards = [
      [[[a[0], m[1], a[2]], [b[0], m[1], a[2]], [a[0], m[1], b[2]], [b[0], m[1], b[2]]], y, x],
      [[[a[0], b[1], m[2]], [b[0], b[1], m[2]], [a[0], a[1], m[2]], [b[0], a[1], m[2]]], z, x],
      [[[m[0], b[1], b[2]], [m[0], b[1], a[2]], [m[0], a[1], b[2]], [m[0], a[1], a[2]]], x, neg(z)],
    ];
    cards.slice(0, low ? 2 : 3).forEach(([corners, n, t], k) => {
      const o = spots.length / 3;
      corners.forEach((c, j) => put(place(...c), [j & 1, j >> 1, 3 * kind + k, k === 2 ? 0.6 : c[0] / b[0]], n, t, shares));
      index.push(o, o + 2, o + 1, o + 1, o + 2, o + 3);
    });
  }
  starts.limbs = index.length;
  // Limbs.
  let line = rows + 4 * plant.limbs;
  const sides = low ? 5 : 7;
  for (let k = 0; k < plant.limbs; k++) {
    const count = numbers[rows + 4 * k], first = spots.length / 3;
    let long = 0;
    for (let i = 0; i < count; i++) {
      const p = line + 4 * i, q = line + 4 * Math.min(count - 1, i + 1), o = line + 4 * Math.max(0, i - 1);
      const along = new THREE.Vector3(numbers[q] - numbers[o], numbers[q + 1] - numbers[o + 1], numbers[q + 2] - numbers[o + 2]).normalize();
      const s = new THREE.Vector3(0.31, 0.2, 0.93).cross(along).normalize(), t = new THREE.Vector3().crossVectors(along, s);
      if (i) long += Math.hypot(numbers[p] - numbers[p - 4], numbers[p + 1] - numbers[p - 3], numbers[p + 2] - numbers[p - 2]);
      for (let j = 0; j <= sides; j++) {
        const u = j / sides, c = Math.cos(2 * Math.PI * u), d = Math.sin(2 * Math.PI * u);
        const n = [s.x * c + t.x * d, s.y * c + t.y * d, s.z * c + t.z * d], r = numbers[p + 3] * (i ? 1 : 1.25);
        const deep = i || numbers[p + 1] > 0.6 ? 0 : 0.35;
        put([numbers[p] + n[0] * r, numbers[p + 1] + n[1] * r - deep, numbers[p + 2] + n[2] * r], [u, long, -1, 2 * Math.PI * r], n, [0, 1, 0], k ? [0.3, 0.3] : [0.7, 0.5]);
        if (i && j) {
          const v = first + i * (sides + 1) + j;
          index.push(v, v - 1, v - sides - 2, v, v - sides - 2, v - sides - 1);
        }
      }
    }
    line += 4 * count;
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(spots, 3));
  g.setAttribute('card', new THREE.Float32BufferAttribute(card, 4));
  g.setAttribute('normal2', new THREE.BufferAttribute(new Int8Array(normal), 3, true));
  g.setAttribute('tangent2', new THREE.BufferAttribute(new Int8Array(tangent), 3, true));
  g.setAttribute('lights', new THREE.BufferAttribute(new Uint8Array(lights), 2, true));
  g.setIndex(index);
  return { geometry: g, starts };
}

/**
 * The same boughs made of sprigs of half a metre, for the trees right beside the road.
 * seats: which sprig sits where on each kind of bough. glow: sun and sky on every sprig of this plant.
 */
function sprout(plant, numbers, glow, sprigs, seats, low) {
  const every = low ? 2 : 1, wider = low ? 1.32 : 1;
  const from = [], order = upward(plant, numbers);
  for (let k = 0, at = 0; k < plant.boughs; k++) {
    from.push(at);
    at += seats[numbers[13 * k]].length / 11;
  }
  const count = order.reduce((n, i) => n + Math.ceil(seats[numbers[i]].length / 11 / every), 0);
  const spots = new Float32Array(12 * count), card = new Uint8Array(16 * count), lights = new Uint8Array(8 * count);
  const normal = new Int8Array(12 * count), tangent = new Int8Array(12 * count), index = new Uint32Array(6 * count), starts = [];
  let n = 0;
  for (const i of order) {
    starts.push(numbers[i + 2], 6 * n);
    const [px, py, pz, ax, ay, az, bx, by, bz, scale] = numbers.subarray(i + 1, i + 11);
    const cx = ay * bz - az * by, cy = az * bx - ax * bz, cz = ax * by - ay * bx;
    const turn = (u, v, w) => [ax * u + bx * v + cx * w, ay * u + by * v + cy * w, az * u + bz * v + cz * w];
    const own = seats[numbers[i]], several = own.length / 11, first = 2 * from[i / 13];
    // Sprigs of one bough share half of their light.
    let sun = 0, sky = 0;
    for (let j = 0; j < several; j++) {
      sun += glow[first + 2 * j] / several;
      sky += glow[first + 2 * j + 1] / several;
    }
    for (let j = 0; j < own.length; j += 11 * every, n++) {
      const [piece, sx, sy, sz, ex, ey, ez, fx, fy, fz, size] = own.subarray(j, j + 11);
      const { low: a, high: b } = sprigs[piece];
      const s = scale * size * wider, x = turn(ex, ey, ez), y = turn(fx, fy, fz), z = turn(ey * fz - ez * fy, ez * fx - ex * fz, ex * fy - ey * fx);
      const root = turn(sx, sy, sz), mid = (a[1] + b[1]) / 2, l = first + (2 * j) / 11;
      for (let k = 0; k < 4; k++) {
        const o = 4 * n + k, u = k & 1 ? b[0] : a[0], w = k & 2 ? b[2] : a[2];
        for (let c = 0; c < 3; c++) {
          spots[3 * o + c] = [px, py, pz][c] + scale * root[c] + s * (x[c] * u + y[c] * mid + z[c] * w);
          normal[3 * o + c] = y[c] * 127;
          tangent[3 * o + c] = x[c] * 127;
        }
        card.set([k & 1, k >> 1, piece, 40 + 60 * (k & 1)], 4 * o);
        lights.set([(glow[l] + sun) / 2, (glow[l + 1] + sky) / 2], 2 * o);
      }
      index.set([4 * n, 4 * n + 2, 4 * n + 1, 4 * n + 1, 4 * n + 2, 4 * n + 3], 6 * n);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(spots, 3));
  g.setAttribute('card', new THREE.BufferAttribute(card, 4));
  g.setAttribute('normal2', new THREE.BufferAttribute(normal, 3, true));
  g.setAttribute('tangent2', new THREE.BufferAttribute(tangent, 3, true));
  g.setAttribute('lights', new THREE.BufferAttribute(lights, 2, true));
  g.setIndex(new THREE.BufferAttribute(index, 1));
  return { geometry: g, starts };
}

/** A plant that is kept as triangles: places, pictures, the way they face, and their light. See `packed` in desert.py. */
export function readShape(bytes, [points, faces]) {
  const read = reader(bytes);
  const [x, y, z, u, v] = Array.from({ length: 5 }, () => read.column(points, 2));
  const [nx, ny, nz, skin, sun, sky] = Array.from({ length: 6 }, () => read.bytes(points));
  const position = new Float32Array(3 * points), card = new Float32Array(4 * points), normal = new Uint8Array(3 * points), lights = new Uint8Array(2 * points);
  for (let i = 0; i < points; i++) {
    position.set([x[i] / 1000, y[i] / 1000, z[i] / 1000], 3 * i);
    card.set([u[i] / 4095, v[i] / 4095, skin[i] >> 1, skin[i] & 1], 4 * i);
    normal.set([nx[i], ny[i], nz[i]], 3 * i);
    lights.set([sun[i], sky[i]], 2 * i);
  }
  const index = read.plain(3 * faces, 2);
  let next = 0;
  for (let i = 0; i < index.length; i++) {
    index[i] = next - index[i];
    if (index[i] === next) next++;
  }
  if (next !== points || read.left()) throw Error('Invalid plant');
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(position, 3));
  g.setAttribute('card', new THREE.BufferAttribute(card, 4));
  g.setAttribute('normal2', new THREE.BufferAttribute(new Int8Array(normal.buffer), 3, true));
  g.setAttribute('lights', new THREE.BufferAttribute(lights, 2, true));
  g.setIndex(new THREE.BufferAttribute(index, 1));
  return { geometry: g };
}

/** Where in the index the boughs above this height begin. */
function above(starts, height, end) {
  let a = 0, b = starts.length / 2;
  while (a < b) {
    const m = (a + b) >> 1;
    if (starts[2 * m] < height) a = m + 1;
    else b = m;
  }
  return 2 * a < starts.length ? starts[2 * a + 1] : end;
}

/** library: the file with the plants of this course, `plants` or `island`. verge: how far something is from the road. */
export async function createTrees({ scene, casters, uniforms, matter, renderer, low, verge, library = 'plants' }) {
  const file = await load(new URL(`./${library}.bin`, import.meta.url));
  const { plants, boughs, sprigs, tile, around, heights, columns, card, cards, skins, skin: skinned } = file.header;
  // Shrubs are small, and there are more kinds of them, so their pictures are smaller.
  const size = low ? 0.5 : skins ? 0.75 : 1, count = around * heights.length, w = tile[0] * size, h = tile[1] * size, c = card * (low ? 0.5 : 1);
  const grown = plants.map((p) => !p.mesh);
  const [sheets, cut, recipes, fine, glows, places, shapes, hides] = await Promise.all([
    Promise.all(plants.map(async ({ name }) => {
      const [colour, more] = await Promise.all(['colour', 'light'].map((k) => sheet(file, `${k}-${name}`, columns, ...tile, count, size)));
      return { colour, more, count, cover: 0, first: 1 };
    })),
    Promise.all(['cards', 'facing'].map((k) => sheet(file, k, cards[0], card, card, 3 * boughs.length, low ? 0.5 : 1))),
    Promise.all(plants.map(async ({ name }, k) => grown[k] && decode(await unpack(file.block(`tree-${name}`))))),
    Promise.all(['sprigs', 'leaning'].map((k) => sheet(file, k, 6, card, card, sprigs.length, low ? 0.5 : 1))),
    Promise.all(plants.map(({ name }, k) => grown[k] && unpack(file.block(`glow-${name}`)))),
    unpack(file.block('seats')).then(decode),
    Promise.all(plants.map(async ({ name, mesh }) => mesh && Promise.all(['near', 'far'].slice(0, mesh.length).map(async (k, i) => readShape(await unpack(file.block(`${k}-${name}`)), mesh[i]))))),
    skins ? Promise.all(['skins', 'cover'].map((k) => sheet(file, k, 4, skinned, skinned, skins, low ? 0.5 : 1))) : null,
  ]);
  const seats = [];
  for (let k = 0, at = 0; k < boughs.length; k++) seats.push(places.subarray(at, (at += 11 * file.header.seats[k])));
  const [leaves, shades] = pair(renderer, sheets, columns, w, h);
  const [skin, facing] = pair(renderer, [{ colour: cut[0], more: cut[1], count: 3 * boughs.length, cover: 0, first: 1 }], cards[0], c, c);
  const [twigs, leaning] = pair(renderer, [{ colour: fine[0], more: fine[1], count: sprigs.length, cover: 0, first: 1 }], 6, c, c);
  const hide = hides && pictures(renderer, hides[0], hides[1], 4, skinned * (low ? 0.5 : 1), skins);
  leaves.wrapS = leaves.wrapT = skin.wrapS = skin.wrapT = THREE.ClampToEdgeWrapping;

  const at = uniforms.sun.value, turn = Math.atan2(at.x, at.z) - Math.atan2(SUN.x, SUN.z);
  const edge = { value: 60 }, most = low ? 34 : 150, widest = low ? 34 : 64;
  const close = { value: 0 }, few = low ? 5 : skins ? 40 : 70, beside = low ? 9 : skins ? 22 : 34;
  const own = { ...uniforms, ...matter.uniforms, close, leaves: { value: leaves }, shades: { value: shades }, boughs: { value: skin }, facing: { value: facing }, edge, toSun: uniforms.sun, swing: { value: new THREE.Vector2(Math.cos(turn), Math.sin(turn)) } };
  const make = (vertexShader, fragmentShader, defines = {}, more = {}) => new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3, uniforms: { ...own, ...more }, vertexShader, fragmentShader, defines, side: THREE.DoubleSide, alphaToCoverage: !defines.SHADOW,
  });
  const far = make(farVertex(plants, around, heights), farFragment), shadow = make(farVertex(plants, around, heights), farFragment, { SHADOW: 1 });
  // How many leaves lie side by side across a picture of a bough, and of a sprig.
  const near = make(nearVertex(plants), nearFragment(matter), { LEAVES: '30.' }), top = make(nearVertex(plants), nearFragment(matter), { LEAVES: '30.', CLOSE: 1 });
  const fringe = make(nearVertex(plants), nearFragment(matter), { LEAVES: '9.', CLOSE: 1, SPRIGS: 1 }, { boughs: { value: twigs }, facing: { value: leaning } });
  const whole = [{ CLOSE: 1 }, {}].map((more) => hide && make(nearVertex(plants), nearFragment(matter), { LEAVES: '9.', SHAPE: 1, ...more }, { boughs: { value: hide } }));

  const quad = { position: new THREE.Float32BufferAttribute([-1, -1, 0, 1, -1, 0, -1, 1, 0, 1, 1, 0], 3), index: new THREE.BufferAttribute(new Uint16Array([0, 1, 2, 2, 1, 3]), 1) };
  const squares = new Map();

  // The trees around the rider, one group per plant. A shrub that is not near is a picture.
  const built = plants.map((plant, k) => (grown[k] ? build(plant, recipes[k], boughs, low) : shapes[k][1]));
  const groups = plants.map((plant, k) => {
    if (!built[k]) return null;
    const g = new THREE.InstancedBufferGeometry().copy(built[k].geometry);
    const spot = new THREE.InstancedBufferAttribute(new Float32Array(4 * most), 4), look = new THREE.InstancedBufferAttribute(new Uint8Array(4 * most), 4);
    const tint = new THREE.InstancedBufferAttribute(new Uint8Array(4 * most), 4, true), trim = new THREE.InstancedBufferAttribute(new Float32Array(4 * most), 4);
    for (const a of [spot, look, tint, trim]) a.setUsage(THREE.DynamicDrawUsage);
    g.setAttribute('spot', spot);
    g.setAttribute('look', look);
    g.setAttribute('tint', tint);
    g.setAttribute('trim', trim);
    g.instanceCount = 0;
    const mesh = new THREE.Mesh(g, grown[k] ? near : whole[1]);
    mesh.frustumCulled = false;
    mesh.visible = false;
    mesh.name = plant.name;
    scene.add(mesh);
    return { mesh, spot, look, tint, trim };
  });
  let lastX = Infinity, lastZ = Infinity, dirty = true;

  // The trees right beside the road, each drawn on its own: sprigs up to some height, boughs above.
  const pools = plants.map(() => ({ made: null, slots: [], used: 0 }));
  function slot(k) {
    const pool = pools[k];
    pool.made ||= grown[k] ? sprout(plants[k], recipes[k], glows[k], sprigs, seats, low) : shapes[k][0];
    if (pool.used === pool.slots.length) {
      const own = {
        spot: new THREE.InstancedBufferAttribute(new Float32Array(4), 4), look: new THREE.InstancedBufferAttribute(new Uint8Array(4), 4),
        tint: new THREE.InstancedBufferAttribute(new Uint8Array(4), 4, true), trim: new THREE.InstancedBufferAttribute(new Float32Array(4), 4),
      };
      const meshes = (grown[k] ? [[pool.made, fringe], [built[k], top]] : [[pool.made, whole[0]]]).map(([{ geometry }, material]) => {
        const g = new THREE.InstancedBufferGeometry();
        for (const [name, a] of [...Object.entries(geometry.attributes), ...Object.entries(own)]) g.setAttribute(name, a);
        g.setIndex(geometry.index);
        g.instanceCount = 1;
        g.boundingSphere = new THREE.Sphere();
        const mesh = new THREE.Mesh(g, material);
        mesh.name = `beside ${plants[k].name}`;
        scene.add(mesh);
        return mesh;
      });
      pool.slots.push({ own, meshes });
    }
    return pool.slots[pool.used++];
  }

  /** How a tree at a place has to be cut for the road. d: metres along the course where the rider is. */
  function trimmed(x, z, d) {
    const road = verge(x, z, d);
    return road.edge > 9 ? [0, 0, 1000, 0] : [road.x, road.z, Math.max(0.3, road.edge - 0.7), road.y];
  }

  function besides(found, y, along) {
    for (const pool of pools) pool.used = 0;
    for (const [d, s, i] of found) {
      if (d > (close.value + 2.6) ** 2) break;
      const { spot, look, tint } = s.trees, k = look[4 * i + 1], { own, meshes } = slot(k);
      const foot = s.base + spot[4 * i + 1], tall = spot[4 * i + 3], grow = tall / plants[k].tall;
      own.spot.array.set([s.left + spot[4 * i], foot, s.top + spot[4 * i + 2], tall]);
      own.look.array.set(look.subarray(4 * i, 4 * i + 4));
      own.tint.array.set(tint.subarray(4 * i, 4 * i + 4));
      own.trim.array.set(trimmed(own.spot.array[0], own.spot.array[2], along));
      for (const a of Object.values(own)) a.needsUpdate = true;
      for (const mesh of meshes) mesh.geometry.boundingSphere.set(new THREE.Vector3(own.spot.array[0], foot + tall / 2, own.spot.array[2]), Math.hypot(tall / 2, look[4 * i] * 0.05) + 1);
      if (!grown[k]) {
        meshes[0].visible = true;
        continue;
      }
      const height = (y + (low ? 6 : 11) - foot) / grow, [a, b] = meshes.map((m) => m.geometry);
      const n = above(pools[k].made.starts, height, a.index.count), m = above(built[k].starts, height, built[k].starts.limbs);
      a.setDrawRange(0, n);
      b.setDrawRange(m, b.index.count - m);
      meshes[0].visible = n > 0;
      meshes[1].visible = true;
    }
    for (const pool of pools) for (const { meshes } of pool.slots.slice(pool.used)) for (const mesh of meshes) mesh.visible = false;
  }

  /** Pick the trees that are built from boughs. y: height of the road there. */
  function gather(x, y, z, along) {
    const found = [];
    for (const s of squares.values()) {
      if (x < s.left - widest || x > s.left + s.side + widest || z < s.top - widest || z > s.top + s.side + widest) continue;
      const { spot } = s.trees;
      for (let i = 0; i < s.trees.count; i++) {
        const dx = s.left + spot[4 * i] - x, dz = s.top + spot[4 * i + 2] - z, d = dx * dx + dz * dz;
        if (d < widest * widest) found.push([d, s, i]);
      }
    }
    found.sort((a, b) => a[0] - b[0]);
    // In a dense wood the pictures start nearer to the rider.
    const reach = found.length > most ? Math.sqrt(found[most][0]) : widest;
    edge.value = Math.max(low ? 14 : 24, reach - 5);
    close.value = Math.min(beside, found.length > few ? Math.max(5, Math.sqrt(found[few][0]) - 2.6) : beside);
    besides(found, y, along);
    const n = plants.map(() => 0), within = Math.max(0, close.value * 0.8 - 2.6) ** 2;
    for (const [d, s, i] of found.slice(0, most)) {
      if (d < within) continue;
      const k = s.trees.look[4 * i + 1], g = groups[k];
      if (!g) continue;
      const o = 4 * n[k]++;
      g.spot.array.set([s.left + s.trees.spot[4 * i], s.base + s.trees.spot[4 * i + 1], s.top + s.trees.spot[4 * i + 2], s.trees.spot[4 * i + 3]], o);
      g.look.array.set(s.trees.look.subarray(4 * i, 4 * i + 4), o);
      g.tint.array.set(s.trees.tint.subarray(4 * i, 4 * i + 4), o);
      g.trim.array.set(trimmed(g.spot.array[o], g.spot.array[o + 2], along), o);
    }
    groups.forEach((g, k) => {
      if (!g) return;
      g.mesh.visible = n[k] > 0;
      g.mesh.geometry.instanceCount = n[k];
      for (const a of [g.spot, g.look, g.tint, g.trim]) {
        a.clearUpdateRanges();
        a.addUpdateRange(0, 4 * n[k]);
        a.needsUpdate = true;
      }
    });
  }

  return {
    /** The trees of a square that has been loaded. */
    add(name, trees, { left, top, side, base }) {
      const g = new THREE.InstancedBufferGeometry();
      g.setAttribute('position', quad.position);
      g.setIndex(quad.index);
      g.setAttribute('spot', new THREE.InstancedBufferAttribute(trees.spot, 4));
      g.setAttribute('look', new THREE.InstancedBufferAttribute(trees.look, 4));
      g.setAttribute('tint', new THREE.InstancedBufferAttribute(trees.tint, 4, true));
      g.instanceCount = trees.count;
      let low_ = Infinity, high = -Infinity;
      for (let i = 0; i < trees.count; i++) {
        low_ = Math.min(low_, trees.spot[4 * i + 1]);
        high = Math.max(high, trees.spot[4 * i + 1] + trees.spot[4 * i + 3]);
      }
      g.boundingSphere = new THREE.Sphere(new THREE.Vector3(side / 2, (low_ + high) / 2, side / 2), Math.hypot(side * 0.72, (high - low_) / 2 + 8));
      const meshes = [far, shadow].map((m) => {
        const mesh = new THREE.Mesh(g, m);
        mesh.position.set(left, base, top);
        mesh.updateMatrix();
        mesh.updateMatrixWorld(true);
        mesh.matrixAutoUpdate = false;
        mesh.name = `trees ${name}`;
        return mesh;
      });
      scene.add(meshes[0]);
      casters.add(meshes[1]);
      squares.set(name, { left, top, side, base, trees, meshes, geometry: g });
      dirty = true;
    },
    drop(name) {
      const s = squares.get(name);
      if (!s) return;
      for (const m of s.meshes) m.removeFromParent();
      s.geometry.dispose();
      squares.delete(name);
      dirty = true;
    },
    /** Round the camera. y: height of the road there, along: metres along the course. */
    update(x, y, z, along) {
      if (!dirty && Math.hypot(x - lastX, z - lastZ) < 2.5) return;
      dirty = false;
      lastX = x;
      lastZ = z;
      gather(x, y, z, along);
    },
    dispose() {
      for (const name of [...squares.keys()]) this.drop(name);
      for (const g of groups) {
        g?.mesh.removeFromParent();
        g?.mesh.geometry.dispose();
      }
      for (const { slots } of pools)
        for (const { meshes } of slots)
          for (const mesh of meshes) {
            mesh.removeFromParent();
            mesh.geometry.dispose();
          }
      for (const t of [leaves, shades, skin, facing, twigs, leaning, hide]) t?.dispose();
      for (const m of [far, shadow, near, top, fringe, ...whole]) m?.dispose();
    },
  };
}
