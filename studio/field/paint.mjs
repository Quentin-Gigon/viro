/**
 * Surface materials for the LV95 mesh. The orthophoto supplies land cover and
 * broad colour. Close-up relief is drawn in metres. The sky, lighting and
 * surface grain are interpretations, independent of the road profile.
 * All shader colours and sampled WebP channels use display RGB.
 */
export const skyVertex = `
varying vec3 ray;
void main(){
  vec3 v=vec3(position.xy / vec2(projectionMatrix[0][0],projectionMatrix[1][1]),-1.);
  ray=(vec4(v,0.)*viewMatrix).xyz;
  gl_Position=vec4(position.xy,1.,1.);
}`;

const light = `
uniform vec3 sun;
uniform float seconds;
uniform sampler2D weather;
vec3 haze(vec3 dir){
  return mix(vec3(.737,.837,.914),vec3(.997,.943,.823),pow(max(0.,dot(dir,sun)),4.)*.94);
}
vec3 atmosphere(vec3 colour,vec3 world){
  vec3 path=world-cameraPosition;
  float d=length(path);
  vec3 dir=path/max(.1,d);
  float air=1.-exp(-d*(.000129+d*.0000025*.001));
  float glare=pow(max(0.,dot(dir,sun)),10.);
  vec3 mid=mix(vec3(.40,.57,.722),haze(dir),smoothstep(800.,13500.,d));
  return mix(colour+glare*vec3(.116,.086,.048),mid,air);
}`;

export const skyFragment = light + `
varying vec3 ray;
uniform sampler2D clouds;
void main(){
  vec3 v=normalize(ray);
  float cosine=max(0.,dot(v,sun));
  // Two longitude charts avoid a derivative discontinuity at the meridian.
  float u=.595+atan(v.x*sun.z-v.z*sun.x, dot(v.xz,sun.xz))*.15915494;
  float alt=asin(clamp(v.y,0.,1.))*.63661977;
  vec3 sky=texture2D(clouds,vec2(u,1.-alt),-1.35).rgb;
  float back=.095+atan(v.z*sun.x-v.x*sun.z,-dot(v.xz,sun.xz))*.15915494;
  vec3 rear=texture2D(clouds,vec2(back,1.-alt),-1.35).rgb;
  sky=mix(rear,sky,smoothstep(-.45,.35,dot(v.xz,sun.xz)));
  sky=mix(haze(v),sky*vec3(.87,.958,1.013)+vec3(-.022,.003,.012),.88+.12*smoothstep(.012,.25,v.y));
  sky+=vec3(.163,.094,.054)*pow(cosine,9.);
  gl_FragColor=vec4(sky,1.);
}`;

// What full shade multiplies a surface by, and how much of it falls on a point: 0 in the sun, 1 in the shadow of
// the trees and buildings in the sun-depth atlas.
export const shadeTint=[.54,.598,.697];
export const shadeLookup=(name,bias=.00051)=>`uniform sampler2D depthAtlas;
uniform mat4 fromSun;
uniform float texel;
float ${name}(vec3 p) {
  vec3 s=(fromSun*vec4(p,1.)).xyz*.5+.5;
  float w=1.-smoothstep(.388,.497,max(abs(s.x-.5),abs(s.y-.5)));
  if (w<=.001 || s.z<.0 || s.z>=1.) return 0.;
  vec2 grid=s.xy/texel-.5, base=(floor(grid)+.5)*texel, f=fract(grid);
  float z=s.z-${bias};
  float a=step(texture2D(depthAtlas,base).r,z);
  float b=step(texture2D(depthAtlas,base+vec2(texel,0.)).r,z);
  float c=step(texture2D(depthAtlas,base+vec2(0.,texel)).r,z);
  float d=step(texture2D(depthAtlas,base+vec2(texel)).r,z);
  return mix(mix(a,b,f.x),mix(c,d,f.x),f.y)*w;
}
`;

const groundLight=light+`
varying vec3 world;
uniform sampler2D surface;
uniform sampler2D nearTile,farTile;
uniform sampler2D streetIndex,streets;
uniform float streetSize;
vec2 paving(vec2 xz){
  vec2 cell=floor(xz/64.);
  vec2 grid=texture2D(streetIndex,(cell+128.5)/256.).rg;
  if(grid.x<.001)return vec2(0.);
  vec2 uv=(floor(grid*255.+.5)-1.)*196.+2.+fract(xz/64.)*192.;
  return texture2D(streets,uv/streetSize).rg;
}
uniform vec2 span,extent;
`+shadeLookup('shadeAt')+`
vec3 cover(vec2 p){
  vec2 uv=p/span;
  vec3 detail=texture2D(nearTile,vec2(.5)+uv).rgb;
  vec3 base=texture2D(farTile,vec2(.5)+p/extent).rgb;
  return mix(detail,base,smoothstep(.433,.497,max(abs(uv.x),abs(uv.y))));
}
vec3 shade(vec3 colour){
  return colour*mix(vec3(1.),vec3(${shadeTint}),shadeAt(world));
}
`;

export const landVertex=`
varying vec3 world,slope;
void main(){
  world=position;
  slope=normal;
  gl_Position=projectionMatrix*(modelViewMatrix*vec4(position,1.));
}`;

export const landFragment=groundLight+`
varying vec3 slope;
void main(){
  float d=length(world-cameraPosition);
  vec3 n=normalize(slope);
  vec2 uv=world.xz;
  vec3 c=cover(uv);
  float l=dot(c,vec3(.215,.676,.109));
  float green=smoothstep(.012,.142,c.g-c.b+.58*(c.g-c.r));
  float near=1.-smoothstep(175.,1600.,d);
  float rock=1.-smoothstep(.52,.84,n.y);
  // Lift the deepest cast shadows in the survey without losing large ridges.
  c=mix(vec3(l),c,1.16);
  c+=vec3(.042,.058,.079)*(1.-smoothstep(.03,.43,l));
  c*=vec3(1.023,1.047,1.02);
  vec3 detail=texture2D(surface,uv*vec2(.216,.203)).rgb-.5;
  vec3 grain=texture2D(weather,uv*.03125).rgb-.5;
  vec3 fine=texture2D(surface,mat2(.564,.239,-.239,.564)*uv).rgb-.5;
  float meadow=.72*detail.g+.68*fine.g+.38*grain.g;
  // Triplanar grit on steep cuts avoids stretching grass up the cliff.
  vec3 weight=n*n;
  float stone=dot(weight,vec3(
    texture2D(surface,world.zy*vec2(.113,.158)).b-.5,
    detail.b,
    texture2D(surface,world.xy*vec2(.115,.163)).b-.5));
  float sunlit=clamp(dot(n,sun),0.,1.);
  float contrast=1.+near*.48;
  float boulder=smoothstep(.535,.82,rock+.38*grain.r+.19*detail.b);
  vec3 turf=vec3(.392,.466,.212)+.54*(l-.375);
  vec3 dirt=vec3(.482,.462,.424)+.53*(l-.429);
  float distFade=1.-smoothstep(7.,85.,d);
  c=mix(c,mix(dirt,turf,green),distFade*.51);
  c=mix(c,dirt,near*boulder*.77);
  c*=1.+(.51*meadow*green+.44*(detail.r+fine.b)*(1.-green)+.68*stone*(.53+.59*rock)
            +.19*grain.r)*contrast;
  c*=mix(vec3(.74,.791,.853),vec3(1.179,1.15,1.085),sunlit*.99);
  c+=vec3(.033,.021,.0)*green*near;
  #ifdef LAKE
    float low=1.-smoothstep(.18,1.25,abs(world.y-405.93));
    float lake=low*smoothstep(.025,.136,c.b+c.g-2.*c.r);
    vec2 v=vec2(uv.x*.047,uv.y*.12);
    float ripple=texture2D(weather,v-vec2(.013,.009)*seconds).g-.5;
    vec3 water=mix(vec3(.081,.306,.345),vec3(.43,.613,.7),.71*smoothstep(.5,80.,d));
    c=mix(c,water+.21*ripple,lake);
  #endif
  if(d<258.){
    vec2 way=paving(uv);
    float weight=1.-smoothstep(87.,255.,d);
    vec3 asphalt=vec3(1.,.998,.985)*way.g+way.x*(.12*detail.r+.12*fine.g+.058*grain.r);
    c=mix(c,c*(1.-way.x)+asphalt,weight);
    c=shade(c);
  }
  gl_FragColor=vec4(atmosphere(c,world),1.);
}`;

export const roadVertex=`
attribute vec4 crossSection;
varying vec3 world;
varying vec2 lane;
varying vec4 type;
void main(){
  world=position;
  lane=uv;
  type=crossSection;
  gl_Position=projectionMatrix*(modelViewMatrix*vec4(position,1.));
}`;

export const roadFragment=groundLight+`
varying vec2 lane;
varying vec4 type;
float lineAt(float delta,float halfWidth){
  float aa=clamp(fwidth(delta)*.59,.001,.59);
  return (1.-smoothstep(halfWidth-aa,halfWidth+aa,abs(delta)))*min(1.,halfWidth*1.54/aa);
}
void main(){
  vec3 v=world-cameraPosition;
  float d=length(v),s=lane.y,x=lane.x,r=abs(x),w=type.x;
  float side=r-w;
  vec2 uv=lane;
  vec3 grain=texture2D(weather,vec2(x*.064,s*.023)).rgb-.5;
  vec3 stone=texture2D(surface,mat2(.145,.041,-.041,.145)*uv+.015*grain.xy).rgb-.5;
  vec3 grit=texture2D(surface,mat2(-.462,-.074,-.074,.462)*uv+.31).rgb-.5;
  float rough=.31*stone.r+.115*stone.b+.28*grit.r+.08*grit.g+.099*grain.g;
  float tyres=1.-smoothstep(.041,.418,abs(abs(r-.5*w)-.741));
  float seam=1.-smoothstep(.007,.029,abs(side+.396+.065*grain.b));
  float fade=smoothstep(2.,26.,d);
  float light=pow(max(0.,dot(normalize(v),sun)),4.);
  vec3 c=vec3(.361,.36,.356)+rough*.424;
  c-=.026*tyres+.026*seam+.027*smoothstep(-.41,.013,side);
  c+=vec3(.063,.078,.101)*fade+light*vec3(.179,.138,.084);
  float wear=.027*grit.r+.032*grain.b;
  float period=mod(s+1.5,9.)-4.5;
  float dash=1.-smoothstep(1.466,1.533+min(1.,fwidth(s)*.47),abs(period));
  dash=mix(dash,.333,smoothstep(.4,2.4,fwidth(s)));
  float paint=max(type.y*dash*lineAt(x+wear,.057),type.z*lineAt(side+.2+wear,.053));
  c=mix(c,vec3(.955,.941,.894),paint*clamp(.83+stone.b+.35*grit.r,.18,1.));
  float chips=stone.b*.72+grit.b*.7+grain.r*.24;
  vec3 gravel=vec3(.571,.541,.482)+chips*.57;
  float atEdge=side+grain.g*.128+grit.g*.19;
  c=mix(c,gravel,smoothstep(-.072,.05,atEdge));
  if(side>.085) {
    vec3 verge=cover(world.xz);
    c=mix(c,verge*(1.+.76*stone.g+.73*grit.g),smoothstep(.114,.435,atEdge)*(1.-type.w));
    c*=1.-.35*smoothstep(.35,.56,side);
  }
  if(side>-.23&&d<155.){
    vec2 way=paving(world.xz);
    float hard=smoothstep(-.22,.109,side);
    #ifdef LAKE
      hard=max(hard,type.w*smoothstep(-.21,.01,side));
    #endif
    vec3 link=vec3(1.,1.006,1.014)*way.y+way.x*rough*.28;
    c=mix(c,c*(1.-way.x)+link,hard);
  }
  gl_FragColor=vec4(atmosphere(shade(c),world),1.);
}`;
