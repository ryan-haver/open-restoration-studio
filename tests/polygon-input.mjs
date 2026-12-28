import assert from 'node:assert/strict';
import { polygonInput, polygonError, trackForward } from '../desk/web/tracking.js';

const shape = polygonInput('10,10 20,10 10,18', 32, 32);
assert.deepEqual(shape, {
  x: 10, y: 10, w: 11, h: 9,
  polygon: [[0, 0], [10, 0], [0, 8]],
});
assert.equal(polygonError(shape.polygon), '');
assert.match(polygonError([[0,0],[6,4],[0,4],[6,0]]), /cross/);
assert.match(polygonError([[0,0],[1,1],[2,2]]), /collinear/);
assert.throws(() => polygonInput('32,25', 32, 32), /inside/);
assert.throws(() => polygonInput('2,1 0.5,2', 32, 32), /pairs/);

// A narrow diagonal mark moves over a sharp, static texture.
const mark = polygonInput('10,10 14,10 33,33 29,33', 64, 64);
const mock = async (frame, uniform = false) => {
  const pixels = Uint8Array.from({length: 4096}, (_, i) => (101 * i + (i >> 3) * 71) % 251);
  for (let y = 0; y < 24; y++)
    for (let x = Math.ceil(y * 19 / 23); x <= y * 19 / 23 + 4; x++)
      pixels[(y + 10) * 64 + x + 10 + 4 * frame] = uniform ? 145 : (x * 139 + y * y * 17) % 251;
  return {pixels, top: 0, left: 0, width: 64, height: 64};
};
const shot = {first: 0, end: 2};
const moved = await trackForward(mark, shot, [], frame => mock(frame));
assert.equal(moved.keys[0]?.x, 14);
const flat = await trackForward(mark, shot, [], frame => mock(frame, true));
assert.equal(flat.keys.length, 0);
const tiny = polygonInput('0,0 1,0 12,11', 64, 64);
assert.match((await trackForward(tiny, shot, [], frame => mock(frame))).stop, /Too few/);
