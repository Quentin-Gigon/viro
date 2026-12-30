/**
 * Reads the files that tools/survey/build.py writes. A file is "VSQ1", the length of a JSON header, the header and
 * blocks of bytes. Numbers are stored as differences, low bytes first and high bytes after. See tools/survey/pack.py.
 */

export async function load(url) {
  const reply = await fetch(url);
  if (!reply.ok) throw Error(`Landscape file unavailable: ${url}`);
  return open(await reply.arrayBuffer());
}

export function open(buffer) {
  const view = new DataView(buffer);
  if (buffer.byteLength < 8 || view.getUint32(0) !== 0x56535131) throw Error('Not a landscape file');
  const size = view.getUint32(4, true);
  if (size % 4 || 8 + size > buffer.byteLength) throw Error('Invalid landscape header');
  const header = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 8, size)));
  const block = (name) => {
    const [at, length] = header.blocks[name];
    if (8 + size + at + length > buffer.byteLength) throw Error(`Landscape file cut short: ${name}`);
    return new Uint8Array(buffer, 8 + size + at, length);
  };
  return { header, block, has: (name) => name in header.blocks };
}

export async function unpack(bytes) {
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

/** Walks through unpacked bytes, column by column. */
export function reader(bytes) {
  let at = 0;
  // Whole numbers without a sign, `width` bytes each.
  const plain = (count, width) => {
    const out = new Uint32Array(count);
    for (let k = 0; k < width; k++) {
      const shift = 8 * k;
      for (let i = 0; i < count; i++) out[i] |= bytes[at + i] << shift;
      at += count;
    }
    return out;
  };
  // Running sums of small steps up and down.
  const column = (count, width) => {
    const steps = plain(count, width);
    const out = new Int32Array(count);
    for (let i = 0, sum = 0; i < count; i++) {
      const u = steps[i];
      sum += (u >>> 1) ^ -(u & 1);
      out[i] = sum;
    }
    return out;
  };
  return { plain, column, bytes: (count) => bytes.subarray(at, (at += count)), left: () => bytes.length - at };
}

export const STEPS = 32768; // a square's side in the units its points are stored in

/** The mesh of a square: whole numbers, to be scaled by side / STEPS, unit and side / STEPS. */
export function mesh(bytes, { points, faces }) {
  const read = reader(bytes);
  const x = read.column(points, 2), z = read.column(points, 2), y = read.column(points, 3);
  const e = read.column(points, 2), s = read.column(points, 2);
  const position = new Uint16Array(4 * points), normal = new Int8Array(4 * points);
  for (let i = 0; i < points; i++) {
    position[4 * i] = x[i];
    position[4 * i + 1] = y[i];
    position[4 * i + 2] = z[i];
    normal[4 * i] = e[i];
    normal[4 * i + 1] = s[i];
  }
  // Each corner says how far its point is from the next one that has not been used yet.
  const index = read.plain(3 * faces, 3);
  let next = 0;
  for (let i = 0; i < index.length; i++) {
    const point = next - ((index[i] << 8) >> 8);
    index[i] = point;
    if (point >= next) next = point + 1;
  }
  if (next > points || read.left()) throw Error('Invalid landscape mesh');
  return { position, normal, index };
}

/** A picture from a block, at full size or smaller. size: its side, or its width and height. */
export function picture(bytes, size, type = 'image/avif') {
  const options = { premultiplyAlpha: 'none', colorSpaceConversion: 'none' };
  const [wide, high] = Array.isArray(size) ? size : [size, size];
  if (size) Object.assign(options, { resizeWidth: wide, resizeHeight: high, resizeQuality: 'medium' });
  return createImageBitmap(new Blob([bytes], { type }), options);
}
