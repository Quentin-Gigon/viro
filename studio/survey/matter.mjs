/** Close-up materials (grass, rock, gravel …) as two texture arrays: colour grain, and slope with height. */
import * as THREE from '../vendor/three.module.js';
import { load, picture } from './squares.mjs';

export async function createMatter({ renderer, low }) {
  const file = await load(new URL('./matter.bin', import.meta.url));
  const { layers, mean } = file.header, size = low ? file.header.size / 2 : file.header.size;
  const gl = renderer.getContext();
  const levels = Math.log2(size) + 1;
  const anisotropic = gl.getExtension('EXT_texture_filter_anisotropic');
  const stack = async (name, format) => {
    const images = await Promise.all(layers.map((_, k) => picture(file.block(name + k), size)));
    const array = new THREE.DataArrayTexture(null, size, size, layers.length);
    const raw = gl.createTexture();
    renderer.state.bindTexture(gl.TEXTURE_2D_ARRAY, raw);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4);
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
    gl.texStorage3D(gl.TEXTURE_2D_ARRAY, levels, format, size, size, layers.length);
    images.forEach((image, k) => {
      gl.texSubImage3D(gl.TEXTURE_2D_ARRAY, 0, 0, 0, k, size, size, 1, gl.RGBA, gl.UNSIGNED_BYTE, image);
      image.close();
    });
    gl.generateMipmap(gl.TEXTURE_2D_ARRAY);
    for (const [key, value] of [[gl.TEXTURE_WRAP_S, gl.REPEAT], [gl.TEXTURE_WRAP_T, gl.REPEAT], [gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR]])
      gl.texParameteri(gl.TEXTURE_2D_ARRAY, key, value);
    if (anisotropic) gl.texParameterf(gl.TEXTURE_2D_ARRAY, anisotropic.TEXTURE_MAX_ANISOTROPY_EXT, low ? 2 : 6);
    // Three.js can only fill an array from raw bytes. It binds this one as it is.
    const kept = renderer.properties.get(array);
    kept.__webglTexture = raw;
    kept.__webglInit = true;
    array.userData.free = () => {
      gl.deleteTexture(raw);
      renderer.properties.remove(array);
    };
    return array;
  };
  const [colour, relief] = await Promise.all([stack('colour', gl.SRGB8_ALPHA8), stack('relief', gl.RGBA8)]);
  const names = Object.fromEntries(layers.map((l, k) => [l.name, k]));
  return {
    uniforms: { grain: { value: colour }, relief: { value: relief } },
    // Constants for the shaders: the number of each layer and its size on the ground.
    glsl: `
uniform mediump sampler2DArray grain,relief;
${layers.map((l, k) => `const int ${l.name.toUpperCase()}=${k};`).join('\n')}
const float TILE[${layers.length}]=float[](${layers.map((l) => l.tile.toFixed(1)).join(',')});
// Colour of a material compared with its mean, and its small slopes and height, at a place in metres.
// The aerial photo knows the hue better, so most of the hue of the close-up is left out.
vec3 grainOf(int layer,vec2 at){vec3 g=texture(grain,vec3(at/TILE[layer],float(layer))).rgb*${(1 / mean).toFixed(1)};return mix(g,vec3(dot(g,vec3(.3,.6,.1))),.62);}
vec3 reliefOf(int layer,vec2 at){vec3 r=texture(relief,vec3(at/TILE[layer],float(layer))).rgb;return vec3(r.xy*2.-1.,r.z);}
`,
    names,
    dispose() {
      colour.userData.free();
      relief.userData.free();
    },
  };
}
