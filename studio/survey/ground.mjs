/**
 * How the ground looks. The aerial photo gives the colour of every half metre. Close to the rider, photos of grass,
 * rock or gravel add the grain, chosen by the map of ground kinds.
 */
import * as THREE from '../vendor/three.module.js';
import { common } from './light.mjs';
import { picture, STEPS } from './squares.mjs';

export const KINDS = { meadow: 0, pasture: 1, wood: 2, rock: 3, scree: 4, paved: 5, gravel: 6, soil: 7, vines: 8, water: 9, marsh: 10, snow: 11, sand: 12, lava: 13, setts: 14, concrete: 15, lawn: 16, ash: 17, wall: 18 };
const CELLS = 2000, RUNNING = 19; // from here on: water that runs down a slope, one kind for each of eight directions

const vertex = `
in vec4 lie;
uniform float side;
uniform vec2 rise;
out vec3 path,face;
out vec3 spot;
void main(){
  path=(modelMatrix*vec4(position,1.)).xyz-cameraPosition;
  vec2 tilt=lie.xy;
  face=vec3(tilt.x,sqrt(max(0.,1.-dot(tilt,tilt))),tilt.y);
  spot=vec3(position.x*(side/${STEPS}.),position.y*rise.x+rise.y,position.z*(side/${STEPS}.));
  gl_Position=projectionMatrix*(modelViewMatrix*vec4(position,1.));
}`;

// The sea. Where the photo shows surf, foam runs over clear water, and sets of waves come and go.
const surf = `
#ifdef SEA
vec3 water_(vec3 body,vec3 path,vec2 at,float sunny,float open){
  float white=smoothstep(.09,.34,dot(body,vec3(.3,.6,.1)));
  if(white<=.01)return water(body,path,at,sunny);
  float foot=max(length(dFdx(at)),length(dFdy(at))),fine=1.-smoothstep(.3,1.6,foot);
  vec2 run=vec2(seconds*.42,-seconds*.23);
  float slow=rippled(at*.045+run*.05).x,set=.5+.5*sin(seconds*.62+slow*14.);
  float lace=rippled(at*.62+run).x*.55+mix(.5,rippled(at*2.1-run*1.7).x,fine)*.45;
  float foam=white*smoothstep(.30,.62,lace*.75+white*.42+(set-.5)*.38);
  vec3 clear=water(mix(body,vec3(.035,.15,.17),white*.75),path,at,sunny);
  return mix(clear,vec3(.80,.84,.86)*(direct*sunny+shaded(open)),foam*.92);
}
#else
#define water_(body,path,at,sunny,open) water(body,path,at,sunny)
#endif
`;

// Coarse land: photo, sun and sky as they were worked out for every spot.
const wide = `${common}${surf}
in vec3 path,face,spot;
uniform sampler2D photo,full,sky;
#ifdef WATER
uniform sampler2D lakes;
#endif
uniform float side;
out vec4 colour;
void main(){
  vec2 uv=spot.xz/side;
  vec3 c=verdure(texture(photo,uv).rgb);
  float sunny=texture(full,uv).r*2.,open=texture(sky,uv).r*2.;
#ifdef WATER
  float wet=smoothstep(.35,.65,texture(lakes,uv).r);
  if(wet>.99){colour=vec4(show(through(water_(texture(photo,uv).rgb,path,spot.xz,1.,1.),path)),1.);return;}
#endif
  vec3 light=direct*sunny+shaded(open)+(direct+skylight)*vec3(.115,.12,.085)*(.5-.5*face.y);
  vec3 seen=c*light;
#ifdef WATER
  if(wet>0.)seen=mix(seen,water_(texture(photo,uv).rgb,path,spot.xz,1.,1.),wet);
#endif
  colour=vec4(show(through(seen,path)),1.);
}`;

const near = (matter) => `${common}${surf}${matter.glsl}
in vec3 path,face,spot;
uniform sampler2D photo,bare,full,sky;
uniform highp usampler2D kinds;
uniform float side,paved;
out vec4 colour;
bool hard(int k){return k==5||k==6||k==14||k==15;}
// Water that runs down a slope. The photo has its stones and where the water is white. Steep little waves run down over
// them, those behind the stones stand still, and what spills over their crests is foam.
vec3 torrent(vec3 seen,vec3 round,vec3 path,vec2 at,float way,vec3 light){
  way*=${(Math.PI / 4).toFixed(7)};
  vec2 down=vec2(sin(way),-cos(way)),aside=vec2(-down.y,down.x),p=vec2(dot(at,aside),dot(at,down));
  float foot=max(length(dFdx(at)),length(dFdy(at)));
  vec2 told=1.-smoothstep(vec2(.35,.11),vec2(1.6,.5),vec2(foot));
  vec2 q=p+(rippled(p*.31).yz)*.35;
  vec3 a=rippled(q*vec2(.38,.52)-vec2(0.,seconds*.06)),b=rippled(q*vec2(1.05,1.5)-vec2(0.,seconds*1.15)),e=rippled(q*vec2(3.1,3.9)-vec2(seconds*.4,seconds*3.6));
  b=mix(vec3(.5,0.,0.),b,told.x);e=mix(vec3(.5,0.,0.),e,told.y);
  vec2 g=a.yz*vec2(.38,.52)*.42+b.yz*vec2(1.05,1.5)*.17+e.yz*vec2(3.1,3.9)*.045;
  vec3 n=normalize(vec3(-aside.x*g.x-down.x*g.y,1.,-aside.y*g.x-down.y*g.y)),view=normalize(path);
  vec3 back=reflect(view,n);
  back.y=abs(back.y)+.06;back=normalize(back);
  float f=.02+.98*pow(1.-clamp(dot(-view,n)+.10,0.,1.),5.);
  float grey=dot(seen,vec3(.3,.6,.1)),crest=smoothstep(1.03,1.32,grey/max(dot(round,vec3(.3,.6,.1)),.02));
  float foam=smoothstep(.62,.83,a.x*.42+b.x*.34+e.x*.24+.24*crest);
  vec3 c=mix(seen*vec3(.80,.90,.92)*(.40+.45*b.x)*light,mirrored(back)*(.45+.55*min(light.g,1.)),f*.8);
  return mix(c,vec3(.72,.77,.79)*light*(.72+.40*e.x),foam*.88);
}
// A material laid on from above and from two sides, so that it does not stretch on slopes.
vec3 around(int layer,vec3 at,vec3 n){
  vec3 s=n*n;s*=s;s/=s.x+s.y+s.z;
  vec3 g=vec3(0.);
  if(s.y>.03)g+=s.y*grainOf(layer,mat2(.8,.6,-.6,.8)*at.xz);
  if(s.x>.03)g+=s.x*grainOf(layer,at.zy);
  if(s.z>.03)g+=s.z*grainOf(layer,at.xy);
  return g;
}
const int LAYER[19]=int[](TURF,TURF,WOOD,ROCK,SCREE,ASPHALT,GRAVEL,SOIL,TURF,ASPHALT,TURF,CONCRETE,GRAVEL,SCREE,SETTS,CONCRETE,TURF,GRAVEL,WALL);
// Sand has finer grains than gravel, and the black ash of a volcano too. Lava lies in larger pieces than scree.
const float FINE[19]=float[](1.,1.,1.,1.,1.,1.,1.6,1.,1.,1.,1.,1.,2.6,.62,1.,1.,1.,1.9,1.);

void main(){
  float d=length(path);
  vec2 uv=spot.xz/side;
  vec3 c=verdure(texture(photo,uv).rgb),n=normalize(face);
  float sunny=texture(bare,uv).r*2.,far=texture(full,uv).r*2.,open=texture(sky,uv).r*2.;
  float close=1.-smoothstep(120.,260.,d),wet=0.,runs=0.,way=0.,turning=0.; // runs: how much of the water does not stand still
  float bend=0.;
  vec3 sea=vec3(0.);
  vec3 tilt=n;
  // The photo shows paved ground brighter than it is, as it does the road. Farther off the photo is all there is.
  float lay=mix(paved,1.,smoothstep(500.,900.,d));
  if(close<=0.){
    int k=int(texelFetch(kinds,clamp(ivec2(spot.xz*2.),ivec2(0),ivec2(${CELLS - 1})),0).r&31u);
    if(k==9||k>18)wet=1.;
    if(k>18){runs=1.;way=float(k-${RUNNING});}
    if(hard(k))c*=lay;
  }
  if(close>0.){
    // The four cells around, and the two kinds that cover most of them.
    vec2 q=spot.xz*${(CELLS / 1000).toFixed(1)}-.5;
    // Smoothed normals lean where a level place meets a steep one, so what counts is how the triangle itself lies.
    float lying=abs(normalize(cross(dFdx(path),dFdy(path))).y);
    // On a steep bank half a metre from above is a metre or more to see. The edges between the kinds are ragged there.
    float bank=smoothstep(.88,.60,n.y)*smoothstep(.95,.84,lying);
    if(bank>0.){
      vec2 on=vec2(spot.x*.8+spot.z*.6,spot.y);
      q+=bank*(1.5*reliefOf(SCREE,on*1.3).xy+2.6*(vec2(textureLod(relief,vec3(on*.47,float(ROCK)),3.).b,textureLod(relief,vec3(on*.47+.4,float(ROCK)),3.).b)-.5));
    }
    vec2 f=fract(q);
    ivec2 i=ivec2(floor(q));
    ivec4 k;
    for(int j=0;j<4;j++)k[j]=int(texelFetch(kinds,clamp(i+ivec2(j&1,j>>1),ivec2(0),ivec2(${CELLS - 1})),0).r);
    vec4 w=vec4((1.-f.x)*(1.-f.y),f.x*(1.-f.y),(1.-f.x)*f.y,f.x*f.y);
    // The upper bits say how much water is around, so that a shore runs smoothly through the cells.
    wet=dot(w,vec4(k>>5))/7.;
    k&=31;
    vec4 stream=vec4(greaterThan(k,ivec4(18)));
    runs=dot(w,stream);
    if(runs>0.){
      runs/=runs+dot(w,vec4(equal(k,ivec4(9))));
      float widest=0.,all=dot(w,stream);
      for(int j=0;j<4;j++)if(w[j]*stream[j]>widest){widest=w[j];way=float(k[j]-${RUNNING});}
      for(int j=0;j<4;j++)if(stream[j]>0.&&float(k[j]-${RUNNING})!=way){turning+=w[j]/all;bend=float(k[j]-${RUNNING});}
      k=ivec4(mix(vec4(k),vec4(9.),stream));
    }
    int a=k.x;float most=-1.;
    for(int j=0;j<4;j++){float s=dot(w,vec4(equal(k,ivec4(k[j]))));if(s>most){most=s;a=k[j];}}
    int b=a;float rest=0.;
    for(int j=0;j<4;j++)if(k[j]!=a){float s=dot(w,vec4(equal(k,ivec4(k[j]))));if(s>rest){rest=s;b=k[j];}}
    float share=rest/(most+rest);
    if(a==18&&lying>.88){a=b==18||b==9?6:b;share=0.;} // the level ground above and below a wall
    if(a==9){a=b==9?6:b;share=0.;}
    else if(b==9)share=0.;
    if(a==18)c=mix(c,vec3(.34,.32,.28),.8*(1.-share)); // over a wall the photo has the plants above or below it
    c*=mix(1.,lay,(hard(a)?1.-share:0.)+(hard(b)?share:0.));
    // Pale gravel and concrete overexpose the photo. In the ride they would look like snow.
    float brightest=max(c.r,max(c.g,c.b));
    if(brightest>.38&&a!=11&&a!=12)c*=mix(1.,(.38+(brightest-.38)*.22)/brightest,close);
    // Asphalt and paving look like the road beside them, which gets light back from the houses.
    if(a==5||a==14||a==15)open=mix(open,.3+.7*open,close*(1.-share));
    int la=LAYER[a],lb=LAYER[b];
    vec2 at=spot.xz;
    // In a wood the photo has only the crowns. Under them lie old leaves and needles, and moss here and there.
    float litter=(la==WOOD?1.-share:0.)+(lb==WOOD?share:0.);
    if(litter>0.){
      float moss=textureLod(relief,vec3(at*.043,float(ROCK)),3.).b*.6+textureLod(relief,vec3(at*.19+.3,float(SCREE)),3.).b*.4;
      c=mix(c,mix(vec3(.128,.102,.062),vec3(.088,.108,.040),smoothstep(.42,.60,moss)),litter*close*.62);
    }
    vec3 ra=reliefOf(la,at*FINE[a]),ga=grainOf(la,at*FINE[a]);
    if(share>.02){
      vec3 rb=reliefOf(lb,at*FINE[b]),gb=grainOf(lb,at*FINE[b]);
      float ha=ra.z+1.-share,hb=rb.z+share,top=max(ha,hb)-.18;
      float x=max(ha-top,0.),y=max(hb-top,0.);
      ga=(ga*x+gb*y)/(x+y);
      ra=(ra*x+rb*y)/(x+y);
    }
    // The same grain much larger breaks up the repeating tiles.
    vec2 turned=mat2(.8,.6,-.6,.8)*at*.19;
    vec3 blotch=grainOf(la,turned);
    ga*=mix(vec3(1.),blotch,.45);
    // Where the photo shows pale spots in the grass there are stones, no white grass. From above they shine in the sun.
    if(la==TURF||la==ROCK||la==SCREE){
      float bright=dot(c,vec3(.3,.6,.1)),stony=smoothstep(.13,.24,bright)*smoothstep(.58,.80,c.b/max(max(c.r,c.g),.01));
      if(stony>0.){
        c=mix(c,vec3(1.03,1.,.93)*bright*(1.-.45*smoothstep(.18,.60,bright)),stony);
        if(la==TURF){
          vec3 s=grainOf(SCREE,at*.7);
          ga=mix(ga,s*mix(vec3(1.),s,.35),stony);
          ra=mix(ra,reliefOf(SCREE,at*.7),stony);
        }
      }
    }
    tilt=normalize(n+vec3(ra.x,0.,-ra.y)*.75*close);
    // On steep ground the picture from above is only streaks. Rock, turf or earth is laid on from the sides there.
    // Loose stones show streaks sooner than grass.
    bool loose=la==SCREE;
    float steep=loose?smoothstep(.94,.80,n.y)*smoothstep(.97,.86,lying):smoothstep(.80,.62,n.y)*smoothstep(.90,.72,lying);
    if(steep>0.){
      vec3 s=abs(n);
      float u=s.x/(s.x+s.z);
      // The steps in a vineyard and the edges of yards are walls, and so is what is steep amid paved ground. No grass
      // holds on where it is nearly upright, and high up in the mountains rock comes through sooner, in patches.
      bool built=a==8||a==18||hard(a)&&(share<.02||hard(b));
      float patch_=textureLod(relief,vec3(vec2(spot.x*.8+spot.z*.6,spot.y)*.29,float(ROCK)),2.).b-.5;
      bool sheer=!built&&n.y<(a==1?.60+.34*patch_:.42+.10*patch_);
      int ls=built?WALL:sheer?ROCK:la==TURF||la==SOIL||loose?la:la==WOOD?SOIL:ROCK;
      vec3 out_;
      if(built){
        // Stones lie in rows along the wall. Two pictures from the side laid over each other would show them crosswise,
        // so each place takes the nearest of sixteen directions. At a corner the smoothed normal looks past the stones,
        // and the triangle itself says where the wall faces.
        vec2 looks=normalize(n.xz+1e-5),lies=normalize(cross(dFdx(path),dFdy(path))).xz;
        if(length(lies)>.6&&abs(dot(looks,normalize(lies)))<.8)looks=lies;
        float turn=atan(looks.y,looks.x)*2.5464791,even=floor(turn*.5+.5)*2.,odd=floor(turn*.5)*2.+1.,x=smoothstep(.42,.58,abs(turn-even));
        vec2 ta=vec2(-sin(even*.39269908),cos(even*.39269908)),tb=vec2(-sin(odd*.39269908),cos(odd*.39269908));
        vec2 pa=vec2(dot(spot.xz,ta),spot.y),pb=vec2(dot(spot.xz,tb),spot.y);
        vec3 r=mix(reliefOf(ls,pa),reliefOf(ls,pb),x);
        vec2 t=mix(ta,tb,x);
        ga=mix(ga,mix(grainOf(ls,pa),grainOf(ls,pb),x),steep);
        out_=vec3(t.x*r.x,r.y,t.y*r.x);
      }else{
        vec3 from=loose?spot*FINE[a]:spot;
        vec3 e=grainOf(ls,from.zy),g=grainOf(ls,from.xy);
        vec3 re=reliefOf(ls,from.zy),rg=reliefOf(ls,from.xy);
        vec3 e2=grainOf(ls,from.zy*.23+.37),g2=grainOf(ls,from.xy*.23+.37);
        ga=mix(ga,mix(g*g2,e*e2,u),steep);
        out_=mix(vec3(rg.x,rg.y,0.),vec3(0.,re.y,re.x),u);
      }
      tilt=normalize(mix(tilt,n+out_*.8,steep));
      c=mix(c,verdure(textureLod(photo,uv,3.5).rgb),steep*.8);
      float grey=dot(c,vec3(.3,.6,.1));
      if(built)c=mix(c,vec3(.34,.32,.28),steep*.75);
      else if(ls==ROCK)c=mix(c,vec3(1.04,1.,.90)*clamp(.11+grey*.9,.16,.34),steep*.8);
      else if(ls==SOIL)c=mix(c,vec3(.135,.112,.072),steep*.45); // the photo has only the crowns above it
    }
    c*=mix(vec3(1.),ga,close);
  }
  // Farther away the photo alone is soft. Tufts and stones bring back some of what one would still see.
  float farther=smoothstep(30.,130.,d)*(1.-smoothstep(1100.,1900.,d));
  if(farther>0.){
    int kind=int(texelFetch(kinds,clamp(ivec2(spot.xz*2.),ivec2(0),ivec2(${CELLS - 1})),0).r&31u),la=LAYER[kind>18?9:kind];
    vec3 tufts=around(la,spot*.31,n);
#ifndef LOW
    tufts*=around(la,spot*.083+7.,n);
#endif
    c*=mix(vec3(1.),clamp(tufts*tufts,.25,2.6)*.86,.62*farther);
  }
  // Small slopes catch more or less sun than the ground they lie on.
  float bump=clamp(max(0.,dot(tilt,sun))/max(dot(n,sun),.18),0.,2.2);
  vec2 free=past(path,n);
  if(wet>.0){
    float clear=mix(far,sunny*free.x,free.y);
    vec3 c0=water_(textureLod(photo,uv,2.).rgb,path,spot.xz,clear,open);
    if(runs>0.){
      vec3 bed=texture(photo,uv).rgb,round=textureLod(photo,uv,3.).rgb,lit_=direct*clear+shaded(open),t=torrent(bed,round,path,spot.xz,way,lit_);
      if(turning>0.)t=mix(t,torrent(bed,round,path,spot.xz,bend,lit_),turning);
      c0=mix(c0,t,runs);
    }
    float edge=max(fwidth(wet),.02);
    if(wet>.5+edge){colour=vec4(show(through(c0,path)),1.);return;}
    // A dark wet rim along the shore. The water itself has its light already.
    float in_=smoothstep(.5-edge,.5+edge,wet);
    sea=c0*in_;
    c*=(1.-in_)*mix(1.,.60,smoothstep(.02,.46,wet));
  }
  sunny=mix(far*mix(1.,bump,close),sunny*bump*free.x,free.y);
  vec3 light=direct*sunny+shaded(open)*(.55+.45*tilt.y)+(direct+skylight)*vec3(.115,.12,.085)*(.5-.5*tilt.y);
  colour=vec4(show(through(c*light+sea,path)),1.);
}`;

/** Makes the material of a square, and the textures that belong to it. */
export function createLook({ uniforms, matter, renderer, low, pale = 1 }) {
  const nearSource = near(matter), paved = { value: Math.min(1.1, Math.max(0.55, 1 / pale)) };
  const grey = async (bytes, size) => {
    const image = await picture(bytes, size);
    const t = new THREE.Texture(image);
    t.flipY = false;
    t.format = THREE.RedFormat;
    t.internalFormat = 'R8';
    t.generateMipmaps = true;
    t.needsUpdate = true;
    return t;
  };
  return {
    /** Decode what a square brings along besides its photo. */
    async prepare(file, unpack) {
      const names = ['bare', 'full', 'sky', 'lakes'].filter(file.has);
      const maps = {};
      await Promise.all(names.map(async (k) => (maps[k] = await grey(file.block(k), low && k === 'lakes' ? 512 : 0))));
      if (file.has('kinds')) {
        const cells = await unpack(file.block('kinds'));
        const t = new THREE.DataTexture(cells, CELLS, CELLS, THREE.RedIntegerFormat, THREE.UnsignedByteType);
        t.internalFormat = 'R8UI';
        t.unpackAlignment = 1;
        t.needsUpdate = true;
        maps.kinds = t;
      }
      return maps;
    },
    material(level, photo, maps, header) {
      const own = { photo: { value: photo }, side: { value: header.side }, rise: { value: new THREE.Vector2(header.unit, header.base) } };
      for (const [k, t] of Object.entries(maps)) {
        renderer.initTexture(t);
        t.image?.close?.();
        own[k] = { value: t };
      }
      return new THREE.ShaderMaterial({
        glslVersion: THREE.GLSL3, side: THREE.DoubleSide, vertexShader: vertex, fragmentShader: level === 1 ? nearSource : wide,
        uniforms: { ...uniforms, ...(level === 1 ? { ...matter.uniforms, paved } : {}), ...own }, defines: { ...(low ? { LOW: 1 } : {}), ...(maps.lakes ? { WATER: 1 } : {}), ...(uniforms.wind.value > 1.5 ? { SEA: 1 } : {}) },
      });
    },
  };
}
