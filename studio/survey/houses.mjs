/**
 * Houses with their measured walls and roofs (swissBUILDINGS3D). Close to the rider every wall gets storeys, windows,
 * shutters, a door, balconies and a chimney. Those are laid out by the size and kind of the house, no survey has them.
 * Far away a house is a block with a roof of its own size.
 */
import * as THREE from '../vendor/three.module.js';
import { common } from './light.mjs';
import { reader } from './squares.mjs';

// How the walls look, as tools/survey/houses.py says. Roofs and other parts follow.
const PLAIN = 0, PLASTER = 1, SHUTTERS = 2, CHALET = 3, MODERN = 4, CHURCH = 5, SHED = 6, STONE = 7, WALL = 8, INDUSTRY = 9;
const TILES = 10, METAL = 11, FLAT = 12, UNDER = 13, SLAB = 14, RAIL = 15, CUBE = 16; // CUBE: a white house of the Canary Islands
const TOWN = 17, IRON = 18, CLOTH = 19; // an old town house, railings of iron, awnings
const CELL = 125;

/** The houses of a square from its file. */
export function readHouses(bytes, { houses, points, roofs, walls, sides }) {
  const read = reader(bytes), many = (n, count, width) => Array.from({ length: n }, () => read.column(count, width));
  const [nPoints, nRoofs, nSides, x, y, z] = many(6, houses, 3);
  const look = Array.from({ length: 14 }, () => read.bytes(houses));
  const spots = many(3, points, 3);
  const roof = read.column(3 * roofs, 2), wall = read.column(3 * walls, 2);
  const side = many(13, sides, 3), far = many(9, houses, 3);
  if (read.left()) throw Error('Invalid list of houses');
  const out = [];
  let p = 0, r = 0, w = 0, s = 0;
  for (let i = 0; i < houses; i++) {
    const faces = [];
    for (let k = 0; k < nSides[i]; k++, s++) {
      const v = side.map((c) => c[s]);
      faces.push({
        first: w, count: v[0], ex: v[1] / 1e4, ez: v[2] / 1e4, start: v[3] / 100, wide: v[4] / 100,
        left: v[5] / 100, right: v[6] / 100, rise: v[7] / 100, fall: v[8] / 100, footA: v[9] / 100, footB: v[10] / 100,
        shops: v[12] > v[11] ? [v[11] / 100, v[12] / 100] : null, // where along it there are shop windows
      });
      w += 3 * v[0];
    }
    const bytesOf = (k) => [0, 1, 2].map((c) => look[k + c][i]);
    out.push({
      x: x[i] / 100, y: y[i] / 100, z: z[i] / 100, first: p, points: nPoints[i], roof: r, roofs: nRoofs[i], faces,
      style: look[0][i], seed: look[1][i], wall: bytesOf(2), tiles: bytesOf(5), trim: bytesOf(8),
      // The height of a storey in steps of 2 cm above 2 m; its age and how densely the place is built; the wall at the road.
      high: look[11][i], info: look[12][i], front: look[13][i],
      far: { x: far[0][i] / 100, y: far[1][i] / 100, z: far[2][i] / 100, ax: far[3][i] / 1e4, az: far[4][i] / 1e4, long: far[5][i] / 100, wide: far[6][i] / 100, ridge: far[7][i] / 100, deep: far[8][i] / 100 },
    });
    p += nPoints[i];
    r += 3 * nRoofs[i];
  }
  return { list: out, spots, roof, wall };
}

const vertex = `
in vec4 wall;  // metres along the wall, below the eaves, width of the wall, above the ground
in vec4 make;  // distance to the roof on the left and on the right, kind, chance with flags
in vec4 paint,trim;
in vec2 trade; // from where to where along the wall there are shops
out vec3 path;
out vec4 on,of;
flat out vec4 colourA,colourB;
flat out vec2 shops;
void main(){
  on=wall;of=make;colourA=paint;colourB=trim;shops=trade;
  path=(modelMatrix*vec4(position,1.)).xyz-cameraPosition;
  gl_Position=projectionMatrix*(modelViewMatrix*vec4(position,1.));
}`;

const fragment = (matter) => `${common}${matter.glsl}
in vec3 path;
in vec4 on,of;
flat in vec4 colourA,colourB;
flat in vec2 shops;
out vec4 colour;
float hash(vec2 p){vec3 q=fract(vec3(p.xyx)*vec3(.1031,.1137,.0973));q+=dot(q,q.yzx+19.19);return fract((q.x+q.y)*q.z);}
vec3 light_(vec3 c){return mix(c/12.92,pow((c+.055)/1.055,vec3(2.4)),step(.04045,c));}
// 1 inside a box, with an edge as soft as a pixel.
float inside(vec2 p,vec2 size,float blur){vec2 q=abs(p)-size;return 1.-smoothstep(-blur,blur,max(q.x,q.y));}
void main(){
  float d=length(path);
  vec3 n=normalize(cross(dFdx(path),dFdy(path)));
  vec3 view=path/d;
  if(dot(n,view)>0.)n=-n;
  int kind=int(of.z+.5);
  float flags=floor(of.w),chance=fract(of.w);
  bool door=mod(flags,2.)>.5,attic=mod(flags,4.)>1.5,boarded=flags>3.5;
  vec3 paint=light_(colourA.rgb),trim=light_(colourB.rgb);
  float cover=1.;
  vec2 at=on.xy;
  float blur=max(.004,.6*length(fwidth(at))),near=1.-smoothstep(.02,.10,blur),shown=1.-smoothstep(.16,.62,blur);
  vec2 p2=pastOwn(path,n,sun);
  float sunny=mix(1.,p2.x,p2.y),open=1.,mirror=0.;
  vec3 tilt=n;
  // Thin roofs have no underside of their own.
  if(kind>=${TILES}&&kind<=${FLAT}&&n.y<-.1){kind=${UNDER};flags=0.;paint=vec3(.27,.19,.12)*(.8+.5*chance);}
  vec3 c=paint;
  if(kind>=${TILES}&&kind!=${CUBE}&&kind!=${TOWN}){
    if(kind==${TILES}){
      vec2 q=vec2(at.x,at.y);
      vec3 g=grainOf(TILES,q),r=reliefOf(TILES,q);
      c=paint*mix(vec3(1.),g,.35+.65*near);
      c*=mix(1.,.86+.24*hash(floor(q/vec2(.3,.36))),near);
      c*=1.-.22*smoothstep(.45,.75,textureLod(relief,vec3(at/23.,float(ROCK)),4.5).b);
      tilt=normalize(n+vec3(r.x,0.,-r.y)*.35*near);
    }else if(kind==${METAL}){
      float seam=abs(fract(at.x/.55)-.5)*2.;
      c=paint*(.94+.1*hash(vec2(floor(at.x/.55),1.)));
      c*=1.-near*.35*smoothstep(.90,.97,seam);
      mirror=.10;
    }else if(kind==${FLAT}){
      c=paint*mix(vec3(1.),grainOf(GRAVEL,at),.6*near+.2);
    }else if(kind==${UNDER}){
      // Below the eaves: boards on wooden and older houses, plaster on the others.
      if(flags<.5){
        c=paint*mix(vec3(1.),grainOf(PLANKS,at.yx),near)*(.86+.28*hash(vec2(floor(at.x/.145),2.)));
        c*=1.-.55*near*smoothstep(.86,.98,abs(fract(at.x/.145)-.5)*2.);
      }else c=paint*mix(vec3(1.),grainOf(CONCRETE,at),.2*near);
      open=.55;
    }else if(kind==${SLAB}){
      c=paint*mix(vec3(1.),grainOf(CONCRETE,at),.5*near);
    }else if(kind==${IRON}){
      // Bars a hand apart between two rails. Far away they are a veil.
      float bar=abs(fract(at.x/.115)-.5)*.115,rod=1.-smoothstep(.008,.008+blur,bar);
      float rail=max(1.-smoothstep(.022,.022+blur,abs(at.y-.03)),1.-smoothstep(.016,.016+blur,abs(at.y-.93)));
      cover=clamp(max(mix(.17,rod,near),rail),0.,1.);
      c=paint;
    }else if(kind==${CLOTH}){
      float stripe=chance<.55?smoothstep(.5-blur*3.,.5+blur*3.,abs(fract(at.x/.42)-.5)*2.):1.;
      c=mix(vec3(.72,.70,.64),paint,stripe);
      open=.8;
    }else{
      // A railing: upright boards or bars, with flower boxes on some.
      vec3 g=grainOf(PLANKS,at.yx);
      float bar=abs(fract(at.x/.13)-.5)*2.;
      c=paint*mix(vec3(1.),g,near)*(1.-.4*near*smoothstep(.72,.95,bar));
      if(chance>.45&&at.y<.27){
        float leafy=hash(floor(at*38.));
        vec3 bloom=chance>.75?vec3(.55,.03,.03):vec3(.55,.10,.22);
        c=mix(vec3(.05,.10,.025)*(.5+leafy),bloom*(.5+.8*leafy),step(.55,hash(floor(at*21.)+3.)));
      }
    }
  }else{
    float below=on.y,high=on.w,wide=on.z;
    bool wooden=kind==${CHALET}||kind==${SHED},boards=boarded&&below<min(-.12,shops.y);
    vec3 r=vec3(0.,0.,.5);
    // The wall itself.
    float base=kind==${CHALET}?2.7:0.;
    if(boards){
      // The upper part of a gable, clad with boards that have turned brown or grey.
      vec3 g=grainOf(PLANKS,at);
      r=reliefOf(PLANKS,at);
      c=mix(vec3(.125,.080,.052),vec3(.205,.175,.140),step(.6,fract(chance*13.)))*mix(vec3(1.),g,.25+.75*near);
      c*=.85+.3*textureLod(relief,vec3(at/9.,float(ROCK)),3.).b;
      c*=1.-.45*smoothstep(.10,.0,min(-.12,shops.y)-below)*near;
    }else if(wooden&&(high>base||wide<.6)){
      vec2 q=kind==${SHED}?at:at.yx;
      vec3 g=grainOf(PLANKS,q.yx);
      r=reliefOf(PLANKS,q.yx);
      c=paint*mix(vec3(1.),g,.25+.75*near);
      c*=.85+.3*textureLod(relief,vec3(at/9.,float(ROCK)),3.).b;
    }else if(kind==${STONE}||kind==${WALL}){
      vec3 g=grainOf(WALL,at);
      r=reliefOf(WALL,at);
      c=paint*mix(vec3(1.),g,.3+.7*near);
    }else if(kind==${INDUSTRY}){
      float rib=abs(fract(at.x/.32)-.5)*2.;
      c=paint*(1.-.18*near*smoothstep(.7,.9,rib));
      mirror=.04;
    }else{
      // Nothing is quite as white as the charts of painters say.
      c=kind==${CHALET}?vec3(.60,.565,.50):c*.84;
      vec3 g=grainOf(CONCRETE,at*1.31+chance*7.);
      r=reliefOf(CONCRETE,at*2.3)*vec3(.34,.34,1.);
      float wash=textureLod(relief,vec3(at/11.+chance*3.,float(ROCK)),4.).b,cloudy=textureLod(relief,vec3(at.x/3.7+chance*5.,at.y/6.1,float(ROCK)),2.5).b;
      c*=mix(vec3(1.),g,.16*near+.03)*(.91+.13*wash+.05*cloudy);
      // Rain leaves grey marks under the eaves and at the foot.
      c*=1.-.15*smoothstep(1.4,0.,high)*(.35+wash);
      float streak=textureLod(relief,vec3(at.x/1.3+.6*sin(at.x*.41+chance*9.),at.y/19.+chance,float(ROCK)),2.).b;
      c*=1.-.12*smoothstep(.52,.74,streak)*smoothstep(2.6,.2,below);
    }
    // Many houses stand on a foot of another colour, some higher than others.
    float some_=fract(chance*17.3),plinth=(int(colourB.a*255.+.5)&7)>3?.16:some_<.22?0.:.24+.5*some_;
    if(high<plinth&&kind!=${SHED}&&kind!=${WALL}&&kind!=${INDUSTRY}&&(kind!=${CUBE}||chance>.68)){
      vec3 g=grainOf(CONCRETE,at*.8);
      c=mix(c,mix(vec3(.25,.245,.235),vec3(.37,.33,.27),fract(chance*29.))*g,smoothstep(plinth,plinth-.03,high)*.85);
    }
    float eave=min(of.x,of.y);
    float side=min(at.x,wide-at.x);
    open=(.62+.38*smoothstep(0.,1.6,high))*(.6+.4*smoothstep(0.,.9,eave))*(.88+.12*smoothstep(0.,.25,side));
    int info=int(colourB.a*255.+.5),age=info&7;
    bool town=kind==${TOWN};
    float dense=float(info>>4)/15.,tall_=colourA.a*255.;
    // A gutter pipe near one corner.
    if((kind==${PLASTER}||kind==${SHUTTERS}||kind==${MODERN}||town)&&chance>.35&&wide>5.&&eave>.02&&near>0.){
      float round_=(at.x-.24)/.045;
      if(abs(round_)<1.3){
        float on_=1.-smoothstep(1.-blur/.045,1.+blur/.045,abs(round_));
        vec3 pipe=(chance>.7?vec3(.30,.19,.13):vec3(.33,.34,.33))*(.55+.75*sqrt(max(0.,1.-round_*round_)));
        c=mix(c,pipe,on_*near);
      }
    }
    float storey=tall_>.5?2.+.02*tall_:kind==${CHURCH}?5.2:kind==${CUBE}?2.95:2.72+.25*chance;
    float rows=max(1.,floor((below+high)/storey+.4));
    float spacing=town?2.15+.5*fract(chance*7.3):kind==${MODERN}?3.1+.9*chance:kind==${CHURCH}?4.4:kind==${INDUSTRY}?5.5:kind==${CUBE}?3.2+1.5*fract(chance*7.3):age>1?2.9+1.1*fract(chance*7.3):2.3+.8*fract(chance*7.3);
    float count=floor((wide-.7)/spacing+.25);
    bool blind=kind==${PLAIN}||kind==${STONE}&&chance<.35&&below+high<7.||kind==${WALL}||kind==${SHED}&&chance>.3||wide<1.7||kind==${CUBE}&&below+high<2.2;
    vec3 stone=mix(vec3(.57,.52,.42),vec3(.60,.585,.53),fract(chance*11.));
    float ledge=0.; // how far something stands out of the wall and keeps the light off what is below
    if(town&&shown>0.){
      // Corner stones, a band above the ground floor, a moulding under the roof.
      float course_=floor(at.y/.31),quoin=.20+.13*mod(course_,2.);
      float corner=(1.-smoothstep(quoin-blur,quoin+blur,side))*step(3.,wide);
      corner*=1.-.4*near*(1.-smoothstep(.0,.02+blur,abs(fract(at.y/.31+.5)-.5)*.31));
      float floor_=below-(rows-1.)*storey;
      float band=1.-smoothstep(.10-blur,.10+blur,abs(floor_));
      float crown=1.-smoothstep(.30-blur,.30+blur,below);
      if(rows>1.5&&floor_>.1&&age==0&&high>.5){
        // Joints in the plaster of the ground floor.
        float joint=1.-smoothstep(.012,.012+blur,abs(fract(floor_/.40)-.5)*.40);
        c*=1.-.38*joint*near;
      }
      float some=rows>1.5?max(band,crown):crown;
      c=mix(c,stone*mix(vec3(1.),grainOf(CONCRETE,at*.9),.3*near),max(some,corner*.85)*shown);
      ledge=max((1.-smoothstep(.0,.26,floor_-.10))*step(.10,floor_)*step(1.5,rows),(1.-smoothstep(0.,.45,below-.30))*step(.30,below));
      c*=1.-.42*ledge*shown*sunny;
    }
    // A garage has its door in the wall that looks at the drive.
    if(kind==${PLAIN}&&door&&wide<9.&&below+high<4.6&&shown>0.){
      float many=max(1.,floor((wide-.3)/2.9)),step_=(wide-.3)/many;
      vec2 q=vec2(mod(at.x-.15,step_)-step_*.5,1.02-high);
      float leaf_=inside(q,vec2(min(1.25,step_*.5-.18),1.02),blur);
      vec3 sheet=(chance<.55?vec3(.70,.69,.66):chance<.8?vec3(.30,.19,.11):vec3(.36,.38,.39))*(1.-.30*near*smoothstep(.80,.96,abs(fract(q.y/.34)-.5)*2.));
      float deep=smoothstep(.0,.22,q.y+1.02);
      c=mix(c,sheet*(.55+.45*deep),leaf_*shown);
      r*=1.-leaf_;
    }
    if(!blind&&shown>0.){
      count=max(1.,count);
      float step_=(wide-.5)/count,row=floor((below-.12)/storey),col=floor((at.x-.25)/step_);
      vec2 q=vec2(at.x-.25-(col+.5)*step_,(below-.12)-(row+.5)*storey);
      vec2 size=vec2(.46+.12*fract(chance*3.7),.60+.14*fract(chance*5.1));
      q.y+=.08;
      if(age>1)size=vec2(min(step_*.33,.66+.30*fract(chance*3.7)),.62+.08*fract(chance*5.1));
      if(town)size=vec2(.48+.08*fract(chance*3.7),clamp(storey*.5-.66,.72,1.05));
      if(kind==${MODERN})size=age>3?vec2(min(step_*.38,.95+.45*fract(chance*3.7)),min(storey*.5-.30,1.10)):vec2(min(step_*.36,1.25),.72);
      if(kind==${CHURCH})size=vec2(.42,1.45);
      if(kind==${INDUSTRY})size=vec2(1.7,.42);
      if(kind==${SHED})size=vec2(.32,.30);
      if(kind==${CHALET})size=vec2(.44,.52);
      if(kind==${STONE})size=vec2(.27+.14*fract(chance*3.7),.38+.24*fract(chance*5.1));
      if(kind==${CUBE})size=vec2(.40+.22*fract(chance*3.7),.52+.10*fract(chance*5.1));
      float hole=high+q.y-size.y; // height of the sill above the ground
      bool real=col>=0.&&col<count&&row>=0.&&hole>.35;
      float luck=hash(vec2(col+chance*91.,row+7.));
      if(kind!=${MODERN}&&!town&&luck<(kind==${STONE}?.50:kind==${CUBE}?.24:.10)&&!door)real=false;
      if(attic&&below<-.2&&eave>.62){
        // One or two windows under the ridge.
        real=true;col=0.;row=-1.;
        vec2 t=vec2(at.x-wide*.5,below+1.45);
        if(wide>9.){t.x=abs(t.x)-.95;}
        q=t;size=vec2(.42,.52);
      }
      bool level=row>=0.&&row>rows-1.5,front=level&&at.x>shops.x&&at.x<shops.y&&storey>2.5;
      bool entry=!front&&level&&door&&col==floor(count*(.25+.5*chance));
      if(front){
        // Shops: large panes on a low sill, a door in every second one, a board with the name above them.
        float many=max(1.,floor((shops.y-shops.x)/2.7)),bay=(shops.y-shops.x)/many,most=min(storey-.55,2.65);
        float nr=floor((at.x-shops.x)/bay),shop=floor(nr/2.),own=hash(vec2(shop+chance*53.,11.));
        entry=mod(nr,2.)==(own<.5&&nr<many-1.?0.:1.);
        q=vec2(mod(at.x-shops.x,bay)-bay*.5,(entry?0.:.38)+(most-(entry?0.:.38))*.5-high);
        size=vec2(bay*.5-.13,(most-(entry?0.:.38))*.5);
        real=true;
        luck=hash(vec2(nr+chance*91.,3.));
        float begin=shops.x+shop*2.*bay,end=min(shops.y,begin+2.*bay);
        vec2 board=vec2(at.x-(begin+end)*.5,high-most-.24);
        vec3 sheet=own<.2?vec3(.62,.61,.57):own<.4?vec3(.035,.037,.04):own<.55?vec3(.30,.035,.03):own<.7?vec3(.03,.10,.075):own<.85?vec3(.045,.075,.16):vec3(.42,.33,.20);
        float on_=inside(board,vec2((end-begin)*.5-.13,.17),blur);
        c=mix(c,sheet,on_*shown);
        // Letters, too small to read.
        float line_=fract(at.x/.165),stroke=step(.30,line_)*step(line_,.86)*step(.28,hash(vec2(floor(at.x/.165),nr+7.)));
        c=mix(c,own<.2||own>.85?vec3(.05):vec3(.66,.64,.58),stroke*inside(board,vec2(min((end-begin)*.32,1.7),.075),blur)*near*on_*.85);
        c*=1.-.35*inside(vec2(board.x,high-most-.02),vec2((end-begin)*.5-.11,.05),blur+.03)*sunny;
      }else if(entry){
        q=vec2(q.x,1.08-high);
        size=vec2(.52,1.08);
        real=true;
      }
      if(real){
        float arch=kind==${CHURCH}?smoothstep(0.,.02,length(vec2(q.x,min(0.,q.y+1.0)))-.42):0.;
        vec3 frame=kind==${CUBE}?trim:kind==${CHALET}||kind==${SHED}?vec3(.42,.30,.19):front||kind==${MODERN}&&chance>.45?vec3(.09,.095,.10):chance>.22?vec3(.78,.77,.74):vec3(.17,.15,.13);
        // Shutters stand open on both sides. A few are closed.
        bool leaves=(kind==${SHUTTERS}||town&&chance>.35||kind==${CHALET}&&chance>.4)&&!entry&&!front;
        bool closed=leaves&&luck>.90;
        if(leaves&&!closed){
          vec2 s=vec2(abs(q.x)-size.x-.05-size.x*.5,q.y);
          float leaf_=inside(s,vec2(size.x*.5,size.y+.03),blur);
          float slat=fract(q.y/.052);
          vec3 wood=trim*(1.-near*.42*smoothstep(.55,.95,slat))*(.92+.16*luck);
          c=mix(c*(1.-.35*shown*inside(s-vec2(.03,.05),vec2(size.x*.5,size.y+.04),blur*2.)),wood,leaf_*shown);
        }
        // The frame of stone or plaster round the opening. The pane lies some way behind it in the wall.
        float rim_=town?.13:kind==${MODERN}||front?.03:.085;
        float around=inside(q,size+rim_,blur),pane=inside(q,size,blur)*(1.-arch);
        vec3 lintel=town?stone:kind==${CUBE}?paint*1.02:kind==${CHALET}||kind==${SHED}||front?frame:mix(vec3(.62,.60,.55),frame,step(.5,chance));
        c=mix(c,lintel*.95,around*shown*(1.-pane)*(entry&&!front?.6:1.));
        if(town&&!entry&&!front&&age==0){
          // A small roof of stone over the window.
          float cap=inside(q+vec2(0.,size.y+.21),vec2(size.x+.20,.05),blur);
          c=mix(c*(1.-.4*sunny*inside(q+vec2(0.,size.y+.12),vec2(size.x+.19,.05),blur+.02)),stone*1.03,cap*shown);
        }
        float into=max(.08,-dot(view,n)),deep=(kind==${CHURCH}?.30:kind==${CUBE}||kind==${STONE}||town?.20:kind==${INDUSTRY}?.05:front?.10:.13)*near;
        vec3 right=vec3(n.z,0.,-n.x);
        vec2 on_=q;
        q+=vec2(dot(view,right),-view.y)*deep/into;
        vec2 out_=abs(q)-size;
        float jamb=smoothstep(-blur*.5,blur*.5,max(out_.x,out_.y))*near*step(.002,deep);
        vec3 inner=out_.x>out_.y?right*-sign(q.x):vec3(0.,sign(q.y),0.);
        // The part of the pane that the sun reaches past the edge of the wall.
        float facing=dot(sun,n);
        vec2 sun_=q+vec2(dot(sun,right),-sun.y)*deep/max(facing,.04);
        float lit_=facing>0.?inside(sun_,size,blur+.01):0.;
        // What the glass mirrors: the houses across the street, trees and hills where it stands alone, and the sky above.
        vec3 back=reflect(view,n);
        back=normalize(back+vec3(.012,.02,.012)*(luck-.5));
        float glance=pow(1.-abs(dot(view,n)),4.),away=mix(55.,12.,dense)/max(.06,dot(back,n));
        float meets=high+back.y*away,along_=at.x+dot(back,right)*away;
        float block_=hash(vec2(floor(along_/13.+chance*31.),5.)),top=mix(5.+4.*block_,8.+6.*block_,dense);
        vec3 sky_=distance_(normalize(vec3(back.x,abs(back.y)+.02,back.z)))*mix(.95,.55,smoothstep(0.,.8,back.y));
        float soft=.6+away*.02;
        vec2 grid=abs(fract(vec2(along_/2.6,meets/2.95))-.5);
        float dark_=(1.-smoothstep(.17,.17+.1*soft,grid.x))*(1.-smoothstep(.27,.27+.1*soft,grid.y));
        float lit2=max(0.,-dot(sun,n))*.8+.1;
        vec3 opposite=mix(vec3(.60,.54,.44),vec3(.42,.40,.37),block_)*(1.-.75*dark_)*(direct*lit2+skylight*.7);
        vec3 land=(direct*.6+skylight)*vec3(.05,.062,.03)*(.6+.9*textureLod(relief,vec3(along_*.03,meets*.05,float(ROCK)),2.).b);
        vec3 seen=mix(mix(land,opposite,smoothstep(.15,.45,dense)),sky_,smoothstep(top-soft,top+soft,meets));
        float curtain=luck>.42&&!front?smoothstep(.10,.02,abs(abs(q.x)-size.x*.78)-size.x*.16):0.;
        if(luck>.86&&!front)curtain=step(q.y,-.1);
        vec3 room=mix(vec3(.012,.013,.014),vec3(.34,.33,.30),curtain*.8);
        if(front){
          // Goods on display, and lamps further in.
          vec2 shelf=floor(vec2(on_.x*3.2+luck*17.,q.y*4.));
          float some=hash(shelf+7.);
          room=mix(vec3(.02),vec3(.35,.28,.20)*(.3+some)+vec3(.25,.1,.05)*step(.8,some),smoothstep(-.2,size.y,q.y)*.8);
        }
        room*=direct*.18*sunny*mix(1.,lit_,near)+skylight*.5;
        vec3 glass=room*.8+seen*(.10+.80*glance);
        // Roller shutters, let down more or less.
        if(!leaves&&!entry&&!front&&(kind==${PLASTER}||kind==${MODERN}||kind==${SHUTTERS})){
          float down=luck>.80?1.9:luck>.55?.75*fract(luck*37.):0.,edge2=-size.y+down*size.y;
          float slats=1.-.22*near*smoothstep(.6,.95,abs(fract(q.y/.055)-.5)*2.);
          glass=mix(glass,vec3(.50,.49,.46)*mix(1.,.45,step(.7,fract(chance*23.)))*slats*lit(n,sunny*mix(1.,lit_,near),.8),smoothstep(blur,-blur,q.y-edge2)*step(.01,down));
        }
        if(closed||entry&&!front&&(chance<.7||kind==${CUBE}||town))glass=trim*(.55+.3*grainOf(PLANKS,at).r)*(1.-.35*near*smoothstep(.9,.99,abs(fract(q.x/.21+.5)-.5)*2.))*lit(n,sunny*mix(1.,lit_,near),.75);
        // Many a window on the islands has its boards closed against the sun.
        if(kind==${CUBE}&&!entry&&luck>.62)glass=trim*(1.-.40*near*smoothstep(.80,.96,abs(fract(q.x/.12)-.5)*2.))*lit(n,sunny*mix(1.,lit_,near),.75);
        // Bars, and the shade of the reveal on the glass.
        float bar=abs(q.x);
        if(kind==${MODERN})bar=min(abs(abs(q.x)-size.x*.34),9.);
        if(front)bar=abs(fract(q.x/1.45+.5)-.5)*1.45;
        if(size.x>.9&&kind==${INDUSTRY})bar=abs(fract(q.x/.85+.5)-.5)*.85;
        if(kind!=${MODERN}&&kind!=${CHURCH}&&(town||chance<.62)&&!front)bar=min(bar,abs(q.y+size.y*(town?.42:.32)));
        if(entry&&!front||closed)bar=1.;
        float edge_=min(size.x-abs(q.x),size.y-abs(q.y));
        glass*=.55+.45*smoothstep(0.,.10,min(edge_,min(size.y+q.y,10.)));
        float wood=max(1.-smoothstep(.024,.024+blur,bar),1.-smoothstep(.045,.045+blur,edge_));
        vec3 result=mix(glass,frame*lit(n,sunny*mix(1.,lit_,near),open)*.9,wood*near+.18*(1.-near));
        result=mix(result,lintel*.92*lit(inner,sunny,open*.62),jamb);
        float sill=inside(on_-vec2(0.,size.y+.10),vec2(size.x+.12,.035),blur)*(kind==${CUBE}?.5:1.)*(entry||front?0.:1.);
        c=mix(c,town?stone:vec3(.52,.50,.46),sill*near);
        // The sill keeps the wall below it in the shade.
        c*=1.-.45*inside(on_-vec2(0.,size.y+.20),vec2(size.x+.11,.055),blur+.03)*near*(entry||front?0.:1.);
        vec3 wallLight=c*lit(normalize(n+(right*r.x+vec3(0.,1.,0.)*r.y)*.30*near),sunny,open);
        vec3 whole=mix(wallLight,result,pane*shown);
        colour=vec4(show(through(whole,path)),1.);
        return;
      }
    }
    tilt=normalize(n+(vec3(n.z,0.,-n.x)*r.x+vec3(0.,1.,0.)*r.y)*.30*near);
  }
  vec3 light=lit(tilt,sunny,open);
  if(mirror>0.){
    vec3 back=reflect(view,n);
    light+=distance_(normalize(vec3(back.x,abs(back.y),back.z)))*mirror/max(c,vec3(.05))*(.3+.7*pow(1.-abs(dot(view,n)),3.));
  }
  colour=vec4(show(through(c*light,path)),cover);
}`;

// A block with a saddle roof. x: along the ridge, y: 0 foot, 1 eaves, 2 ridge.
const farVertex = `
in vec4 spot,size;  // middle and eaves; half length, half width, ridge above the eaves, eaves above the foot
in vec4 way,paint,tiles;
uniform float edge;
uniform vec2 rider;
out vec3 path,face,shade_;
out vec3 place;
void main(){
  vec3 q=position;
  float over=position.y>.5?1.05:1.;
  vec3 p=vec3(q.x*size.x*over,q.y<.5?-size.w:q.y<1.5?0.:size.z,q.z*size.y*over);
  vec2 a=way.xy*2.-1.;
  vec3 turned=vec3(p.x*a.x-p.z*a.y,p.y,p.x*a.y+p.z*a.x);
  vec3 n=normal;
  if(n.y>.1)n=normalize(vec3(0.,size.y,n.z*max(size.z,.01)));
  face=vec3(n.x*a.x-n.z*a.y,n.y,n.x*a.y+n.z*a.x);
  shade_=n.y>.1?tiles.rgb:paint.rgb;
  place=vec3(abs(n.x)>.5?q.z*size.y:q.x*size.x,p.y,n.y);
  vec4 world=modelMatrix*vec4(spot.xyz+turned,1.);
  path=world.xyz-cameraPosition;
  // A cell is drawn either as blocks or in detail.
  vec2 cell=(modelMatrix*vec4((floor(spot.x/${CELL}.)+.5)*${CELL}.,0.,(floor(spot.z/${CELL}.)+.5)*${CELL}.,1.)).xz;
  if(distance(cell,rider)<edge)gl_Position=vec4(2.,2.,2.,1.);
  else gl_Position=projectionMatrix*viewMatrix*world;
}`;

const farFragment = `${common}
in vec3 path,face,shade_,place;
out vec4 colour;
vec3 light_(vec3 c){return mix(c/12.92,pow((c+.055)/1.055,vec3(2.4)),step(.04045,c));}
void main(){
  vec3 c=light_(shade_),n=normalize(face);
  if(place.z<.1){
    c*=.88;
    // Windows as they look from far away: a darker pattern.
    vec2 q=fract(place.xy/vec2(2.7,2.8))-.5;
    float blur=.6*length(fwidth(place.xy/2.7));
    float hole=1.-smoothstep(.2-blur,.2+blur,max(abs(q.x)*1.1,abs(q.y)*.8));
    c*=1.-.62*mix(hole,.16,smoothstep(.2,.6,blur));
    c*=.72+.28*smoothstep(0.,1.2,-place.y);
  }
  colour=vec4(show(through(c*lit(n,1.,.85),path)),1.);
}`;

function block() {
  // Foot 0–3, eaves 4–7, ridge 8–9, with corners doubled so that every side has its own normal.
  const at = [[-1, 0, -1], [1, 0, -1], [1, 0, 1], [-1, 0, 1], [-1, 1, -1], [1, 1, -1], [1, 1, 1], [-1, 1, 1], [-1, 2, 0], [1, 2, 0]];
  const faces = [
    [[0, 1, 5, 4], [0, 0, -1]], [[1, 2, 6, 5], [1, 0, 0]], [[2, 3, 7, 6], [0, 0, 1]], [[3, 0, 4, 7], [-1, 0, 0]],
    [[4, 5, 9, 8], [0, 1, -1]], [[6, 7, 8, 9], [0, 1, 1]], [[5, 6, 9], [1, 0, 0]], [[7, 4, 8], [-1, 0, 0]],
  ];
  const position = [], normal = [], index = [];
  for (const [corners, n] of faces) {
    const o = position.length / 3;
    for (const k of corners) {
      position.push(...at[k]);
      normal.push(...n);
    }
    index.push(o, o + 1, o + 2);
    if (corners.length === 4) index.push(o, o + 2, o + 3);
  }
  return { position: new THREE.Float32BufferAttribute(position, 3), normal: new THREE.Float32BufferAttribute(normal, 3), index: new THREE.BufferAttribute(new Uint16Array(index), 1) };
}

/** Vertices of some houses, in metres from the corner of their square. */
function detailed({ spots, roof, wall }, list, low) {
  const position = [], along = [], make = [], paint = [], trim = [], trade = [];
  let high = 0, info = 0, from = 0, to = 0;
  const put = (p, w, m, a, b) => {
    position.push(p[0], p[1], p[2]);
    along.push(w[0], w[1], w[2], w[3]);
    make.push(m[0], m[1], m[2], m[3]);
    paint.push(a[0], a[1], a[2], high);
    trim.push(b[0], b[1], b[2], info);
    trade.push(from, to);
  };
  for (const h of list) {
    const at = (i) => [h.x + spots[0][h.first + i] / 100, h.y + spots[1][h.first + i] / 100, h.z + spots[2][h.first + i] / 100];
    const chance = (h.seed + 0.5) / 256, age = h.info & 7;
    // As in the shader above.
    const storey = h.high ? 2 + 0.02 * h.high : h.style === CHURCH ? 5.2 : h.style === CUBE ? 2.95 : 2.72 + 0.25 * chance;
    high = h.high;
    info = h.info;
    const wooden = h.style === CHALET || h.style === SHED, flat_ = h.style === CUBE;
    const smooth = [MODERN, INDUSTRY, TOWN].includes(h.style) || flat_ || age > 3;
    const under = wooden ? h.wall.map((v) => v * 0.9) : smooth ? [198, 194, 184] : [[142, 112, 82], [126, 98, 72], [168, 156, 138]][h.seed % 3];
    const quad = (a, b, c, d, w, m, one, two) => {
      for (const k of [0, 1, 2, 0, 2, 3]) put([a, b, c, d][k], w[k], m, one, two);
    };
    const warm = h.tiles[0] > h.tiles[2] * 1.12;
    let top = -Infinity;
    const slopes = [];
    for (let k = h.roof; k < h.roof + 3 * h.roofs; k += 3) {
      const a = at(roof[k]), b = at(roof[k + 1]), c = at(roof[k + 2]);
      const u = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], v = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
      const n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
      const size = Math.hypot(...n);
      if (size < 1e-5) continue;
      const [nx, ny, nz] = n.map((q) => q / size), flat = Math.hypot(nx, nz);
      let kind = UNDER;
      if (ny > 0.25) {
        kind = flat < 0.1 ? (flat_ ? SLAB : FLAT) : warm || (h.seed & 7) < 5 ? TILES : METAL;
        slopes.push([a, b, c]);
      }
      if (h.style >= SHED && kind === TILES && !warm) kind = METAL;
      top = Math.max(top, a[1], b[1], c[1]);
      for (const p of [a, b, c]) {
        const across = flat > 0.1 ? ((p[0] - h.x) * nz - (p[2] - h.z) * nx) / flat : p[0] - h.x;
        const down = flat > 0.1 ? -(p[1] - h.y) / Math.max(0.2, flat) : p[2] - h.z;
        put(p, kind === UNDER && Math.abs(ny) < 0.25 ? [across, 0.4, 0, 0] : [across, down, 0, 0], [0, 0, kind, kind === UNDER && smooth && Math.abs(ny) >= 0.25 ? 1 + chance : chance], kind === UNDER ? under : h.tiles, h.trim);
      }
    }
    // The door is in the wall at the road, or in the widest one with level ground in front of it.
    let entry = h.front < 255 ? h.faces[h.front] : null;
    if (!entry)
      for (const f of h.faces)
        if (Math.abs(f.footA - f.footB) < 0.7 && f.wide > 3 && Math.min(f.left, f.right) - Math.max(f.footA, f.footB) > 2.2 && (!entry || f.wide > entry.wide)) entry = f;
    // How far from the middle of the house every wall stands, and both its ends on the ground.
    const walls = h.faces.map((f) => {
      let stands = 0;
      if (low) return { f };
      for (let k = f.first; k < f.first + 3 * f.count; k++) {
        const p = at(wall[k]);
        stands += ((p[2] - h.z) * f.ex - (p[0] - h.x) * f.ez) / (3 * f.count);
      }
      const end = (u) => [h.x + f.ex * u - f.ez * stands, 0, h.z + f.ez * u + f.ex * stands];
      return { f, stands, top: Math.max(f.left, f.right), a: end(f.start), b: end(f.start + f.wide) };
    });
    for (const { f, stands } of walls) {
      const eave = Math.min(f.left, f.right), gable = f.rise > 0.05 && f.fall > 0.05;
      const ridge = gable ? Math.max(f.left, f.right) + (Math.min(f.rise, f.fall) * 0.5) : eave;
      const attic = gable && ridge - eave > 1.9 && f.wide > 4.2 && h.style !== CHURCH;
      const boarded = attic && h.info & 8;
      const flags = chance + (f === entry && (h.style < SHED || flat_ || h.style === TOWN) ? 1 : 0) + (attic ? 2 : 0) + (boarded ? 4 : 0);
      // Without shops the second number says how far below the ridge boards begin: at the eaves, or higher up on a tall gable.
      [from, to] = f.shops ?? [0, boarded && ridge - eave > 6 ? -0.5 * (ridge - eave) : 0];
      for (let k = f.first; k < f.first + 3 * f.count; k++) {
        const p = at(wall[k]);
        const u = (p[0] - h.x) * f.ex + (p[2] - h.z) * f.ez - f.start, t = f.wide ? u / f.wide : 0, y = p[1] - h.y;
        const foot = f.footA + (f.footB - f.footA) * t;
        put(p, [u, eave - y, f.wide, y - foot], [f.left + f.rise * t - y, f.right + f.fall * (1 - t) - y, h.style, flags], h.wall, h.trim);
      }
      from = to = 0;
      if (low) continue;
      const nx = -f.ez, nz = f.ex; // outward: the wall runs to the right when seen from outside
      const foot = Math.max(f.footA, f.footB), tall = eave - foot, sunny = nx * -0.5 + nz * 0.8;
      const point = (u, y, out) => [h.x + f.ex * (u + f.start) + nx * (stands + out), h.y + y, h.z + f.ez * (u + f.start) + nz * (stands + out)];
      if (f.shops && storey > 2.5) {
        // Awnings over some of the shop windows, as wide as the shops in the shader above.
        const y = foot + Math.min(storey - 0.55, 2.65) + 0.05, step = (f.shops[1] - f.shops[0]) / Math.max(1, Math.floor((f.shops[1] - f.shops[0]) / 2.7));
        for (let k = 0, a = f.shops[0]; a < f.shops[1] - 1; k++, a += 2 * step) {
          const luck = fractOf(chance * 37 + k * 0.618 + f.start);
          if (luck > 0.4) continue;
          const b = Math.min(f.shops[1], a + 2 * step) - 0.15, m = [9, 9, CLOTH, fractOf(luck * 7.3)];
          const cloth = [[126, 30, 32], [38, 74, 62], [44, 58, 98], [204, 188, 150], [92, 94, 98], [190, 120, 48]][Math.floor(luck * 15) % 6];
          const w = [[a, 0, 0, 0], [b, 0, 0, 0], [b, 1.3, 0, 0], [a, 1.3, 0, 0]];
          quad(point(a + 0.15, y, 0.04), point(b, y, 0.04), point(b, y - 0.42, 1.2), point(a + 0.15, y - 0.42, 1.2), w, m, cloth, h.trim);
          quad(point(a + 0.15, y - 0.42, 1.2), point(b, y - 0.42, 1.2), point(b, y - 0.62, 1.2), point(a + 0.15, y - 0.62, 1.2), w, m, cloth, h.trim);
        }
      }
      // Balconies on wide walls that look towards the light, and in the middle of an old front.
      const flats = h.style === MODERN || (h.style === PLASTER && age > 1 && tall > 7.5), old = h.style === TOWN && f === entry && f.wide > 6;
      if ((!old && ((h.style !== CHALET && !flats) || sunny < 0.2)) || f.wide < 5 || tall < 4.6) continue;
      const deep = h.style === CHALET ? 1.05 : old ? 0.85 : 1.5;
      const board = h.style === CHALET ? h.wall.map((v) => Math.min(255, v * 1.12)) : old ? [176, 168, 150] : [205, 203, 196];
      const iron = old || (flats && age > 2), metal = old || h.seed & 16 ? [38, 40, 42] : [150, 154, 156];
      const spans = [];
      if (old) {
        const count = Math.max(1, Math.floor((f.wide - 0.7) / (2.15 + 0.5 * fractOf(chance * 7.3)) + 0.25)), step = (f.wide - 0.5) / count;
        for (const c of f.wide > 15 ? [0.22, 0.5, 0.78] : [0.5]) {
          const u = 0.25 + (Math.floor(count * c) + 0.5) * step;
          spans.push([Math.max(0.2, u - 1.1), Math.min(f.wide - 0.2, u + 1.1)]);
        }
      } else if (f.wide > 14 && flats) {
        const n = Math.round(f.wide / 7.5);
        for (let i = 0; i < n; i++) spans.push([(f.wide * (i + 0.14)) / n, (f.wide * (i + 0.86)) / n]);
      } else spans.push([0.35, f.wide - 0.35]);
      // None in a corner where it would reach into another wall.
      const free = ([a, b]) => {
        const [p, q, r, s] = [[a, 0.2], [a, deep], [b, deep], [b, 0.2]].map(([u, out]) => point(u, 0, out));
        return !walls.some((w) => w.f !== f && w.top > foot + 2 && [[p, q], [q, r], [r, s]].some(([c, d]) => crosses(c, d, w.a, w.b)));
      };
      const open = spans.filter(free);
      if (!open.length) continue;
      for (let row = h.style === CHALET ? 0 : old ? 1 : 0; row < 12; row++) {
        const y = eave - 0.12 - (row + 1) * storey + 0.02;
        if (y - foot < 2.1) break;
        // Chalets have boards, new flats bars, and those of the fifties and sixties closed parapets.
        const m = [9, 9, SLAB, chance], r = [9, 9, iron ? IRON : h.style === CHALET ? RAIL : SLAB, h.style === CHALET ? fractOf(chance * 5 + row * 0.37) : 0.1];
        const front = h.style === CHALET ? board : [[205, 203, 196], [190, 187, 180], [212, 202, 182], [163, 172, 176]][h.seed & 3];
        for (const [a, b] of open) {
          const w = [[a, 0, 0, 0], [b, 0, 0, 0], [b, deep, 0, 0], [a, deep, 0, 0]];
          quad(point(a, y, 0), point(b, y, 0), point(b, y, deep), point(a, y, deep), w, m, board, h.trim);
          quad(point(a, y - 0.16, 0), point(b, y - 0.16, 0), point(b, y - 0.16, deep), point(a, y - 0.16, deep), w, m, board, h.trim);
          const rail = (u0, o0, u1, o1, long) => {
            if (iron) quad(point(u0, y, o0), point(u1, y, o1), point(u1, y - 0.16, o1), point(u0, y - 0.16, o0), [[0, 0, 0, 0], [long, 0, 0, 0], [long, 0.16, 0, 0], [0, 0.16, 0, 0]], m, board, h.trim);
            const deepest = iron ? 0 : 0.16, up = 0.98 + deepest;
            quad(point(u0, y + 0.98, o0), point(u1, y + 0.98, o1), point(u1, y - deepest, o1), point(u0, y - deepest, o0), [[0, 0, 0, 0], [long, 0, 0, 0], [long, up, 0, 0], [0, up, 0, 0]], r, iron ? metal : front, h.trim);
          };
          rail(a, deep, b, deep, b - a);
          rail(a, 0, a, deep, deep);
          rail(b, 0, b, deep, deep);
        }
      }
    }
    // A chimney near the ridge.
    if ((h.style <= CHALET || h.style === TOWN) && slopes.length && h.style !== PLAIN) {
      const f = h.far, t = (chance - 0.5) * 0.9 * f.long, o = 0.22 * f.wide;
      const cx = f.x + f.ax * t - f.az * o, cz = f.z + f.az * t + f.ax * o;
      let y = -Infinity;
      for (const [p, q, r] of slopes) {
        const area = (q[0] - p[0]) * (r[2] - p[2]) - (q[2] - p[2]) * (r[0] - p[0]);
        if (Math.abs(area) < 1e-6) continue;
        const s1 = ((cx - p[0]) * (r[2] - p[2]) - (cz - p[2]) * (r[0] - p[0])) / area, s2 = ((q[0] - p[0]) * (cz - p[2]) - (q[2] - p[2]) * (cx - p[0])) / area;
        if (s1 >= 0 && s2 >= 0 && s1 + s2 <= 1) y = Math.max(y, p[1] + s1 * (q[1] - p[1]) + s2 * (r[1] - p[1]));
      }
      if (Number.isFinite(y)) {
        const e = 0.34, up = Math.max(top + 0.5, y + 0.9);
        const corner = (i, j, v) => [cx + (f.ax * i - f.az * j) * e, v, cz + (f.az * i + f.ax * j) * e];
        const w = [[0, 0, 0, 0], [0.7, 0, 0, 0], [0.7, 1.4, 0, 0], [0, 1.4, 0, 0]], m = [9, 9, SLAB, chance], brick = [176, 160, 146];
        for (const [i, j, k, l] of [[-1, -1, 1, -1], [1, -1, 1, 1], [1, 1, -1, 1], [-1, 1, -1, -1]]) quad(corner(i, j, up), corner(k, l, up), corner(k, l, y - 0.4), corner(i, j, y - 0.4), w, m, brick, h.trim);
        quad(corner(-1.15, -1.15, up), corner(1.15, -1.15, up), corner(1.15, 1.15, up), corner(-1.15, 1.15, up), w, m, [92, 84, 78], h.trim);
      }
    }
  }
  if (!position.length) return null;
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(position, 3));
  g.setAttribute('wall', new THREE.Float32BufferAttribute(along, 4));
  g.setAttribute('make', new THREE.Float32BufferAttribute(make, 4));
  g.setAttribute('paint', new THREE.BufferAttribute(new Uint8ClampedArray(paint), 4, true));
  g.setAttribute('trim', new THREE.BufferAttribute(new Uint8ClampedArray(trim), 4, true));
  g.setAttribute('trade', new THREE.Float32BufferAttribute(trade, 2));
  g.computeBoundingSphere();
  return g;
}

const fractOf = (v) => v - Math.floor(v);

/** Whether two lines on the ground cross. */
function crosses(a, b, c, d) {
  const side = (p, q, r) => (q[0] - p[0]) * (r[2] - p[2]) - (q[2] - p[2]) * (r[0] - p[0]);
  return side(a, b, c) * side(a, b, d) < 0 && side(c, d, a) * side(c, d, b) < 0;
}

export function createHouses({ scene, casters, uniforms, matter, low }) {
  const reach = low ? 260 : 420, throwing = low ? 120 : 200;
  const here = { edge: { value: 0 }, rider: { value: new THREE.Vector2() } };
  const material = new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, uniforms: { ...uniforms, ...matter.uniforms }, vertexShader: vertex, fragmentShader: fragment(matter), side: THREE.DoubleSide, alphaToCoverage: true });
  const blocks = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3, uniforms: { ...uniforms, ...here }, side: THREE.DoubleSide, vertexShader: farVertex, fragmentShader: farFragment,
  });
  const plain = new THREE.MeshBasicMaterial({ side: THREE.DoubleSide, colorWrite: false });
  const shape = block();
  const squares = new Map();
  const work = [];

  function shut(cell) {
    for (const m of cell.meshes) m.removeFromParent();
    cell.meshes[0]?.geometry.dispose();
    cell.meshes = [];
    cell.open = false;
  }

  return {
    add(name, data, { left, top, side, base }) {
      const n = data.list.length;
      const g = new THREE.InstancedBufferGeometry();
      g.setAttribute('position', shape.position);
      g.setAttribute('normal', shape.normal);
      g.setIndex(shape.index);
      const spot = new Float32Array(4 * n), size = new Float32Array(4 * n), way = new Uint16Array(4 * n), paint = new Uint8Array(4 * n), tiles = new Uint8Array(4 * n);
      data.list.forEach(({ far: f, wall, tiles: t }, i) => {
        spot.set([f.x, f.y, f.z, 0], 4 * i);
        size.set([f.long, f.wide, f.ridge, f.deep], 4 * i);
        way.set([(f.ax * 0.5 + 0.5) * 65535, (f.az * 0.5 + 0.5) * 65535, 0, 0], 4 * i);
        paint.set([...wall, 255], 4 * i);
        tiles.set([...t, 255], 4 * i);
      });
      g.setAttribute('spot', new THREE.InstancedBufferAttribute(spot, 4));
      g.setAttribute('size', new THREE.InstancedBufferAttribute(size, 4));
      g.setAttribute('way', new THREE.InstancedBufferAttribute(way, 4, true));
      g.setAttribute('paint', new THREE.InstancedBufferAttribute(paint, 4, true));
      g.setAttribute('tiles', new THREE.InstancedBufferAttribute(tiles, 4, true));
      g.instanceCount = n;
      const heights = data.list.map((h) => h.far.y);
      const low_ = heights.reduce((a, b) => Math.min(a, b), Infinity), high = heights.reduce((a, b) => Math.max(a, b), -Infinity);
      g.boundingSphere = new THREE.Sphere(new THREE.Vector3(side / 2, (low_ + high) / 2, side / 2), Math.hypot(side * 0.75, (high - low_) / 2 + 30));
      const mesh = new THREE.Mesh(g, blocks);
      mesh.position.set(left, base, top);
      mesh.updateMatrix();
      mesh.updateMatrixWorld(true);
      mesh.matrixAutoUpdate = false;
      mesh.name = `far houses ${name}`;
      scene.add(mesh);
      const cells = new Map();
      for (const h of data.list) {
        const i = Math.floor(h.far.x / CELL), j = Math.floor(h.far.z / CELL), key = i * 100 + j;
        if (!cells.has(key)) cells.set(key, { x: left + (i + 0.5) * CELL, z: top + (j + 0.5) * CELL, list: [], meshes: [], open: false });
        cells.get(key).list.push(h);
      }
      squares.set(name, { data, mesh, cells: [...cells.values()], left, top, base });
    },
    drop(name) {
      const s = squares.get(name);
      if (!s) return;
      for (const c of s.cells) shut(c);
      s.mesh.removeFromParent();
      s.mesh.geometry.dispose();
      squares.delete(name);
    },
    /** Build the houses that have come near. Returns true when something new throws a shadow. */
    update(x, z, all = false) {
      let changed = false;
      work.length = 0;
      here.rider.value.set(x, z);
      for (const s of squares.values())
        for (const c of s.cells) {
          c.far = Math.hypot(c.x - x, c.z - z);
          if (!c.open && c.far < reach) work.push([c.far, s, c]);
          else if (c.open && c.far > reach + CELL) shut(c);
        }
      work.sort((a, b) => a[0] - b[0]);
      const now = all ? work.length : 1;
      for (const [far, s, c] of work.slice(0, now)) {
        c.open = true;
        const g = detailed(s.data, c.list, low);
        if (!g) continue;
        c.meshes = [new THREE.Mesh(g, material), new THREE.Mesh(g, plain)];
        for (const m of c.meshes) {
          m.position.set(s.left, s.base, s.top);
          m.updateMatrix();
          m.updateMatrixWorld(true);
          m.matrixAutoUpdate = false;
        }
        c.meshes[0].name = 'houses';
        scene.add(c.meshes[0]);
        casters.add(c.meshes[1]);
        changed ||= far < throwing + CELL;
      }
      // Up to the first cell that is still missing, houses are drawn in detail.
      const edge = here.edge.value = Math.min(reach, work[now]?.[0] ?? Infinity);
      for (const s of squares.values())
        for (const c of s.cells)
          if (c.open && c.meshes.length) {
            c.meshes[0].visible = c.far < edge;
            c.meshes[1].visible = c.far < throwing + CELL;
          }
      return changed;
    },
    dispose() {
      for (const name of [...squares.keys()]) this.drop(name);
      material.dispose();
      blocks.dispose();
      plain.dispose();
    },
  };
}
