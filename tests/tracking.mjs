import assert from 'node:assert/strict';
import { trackForward } from '../desk/web/tracking.js';

const box = { x: 20, y: 15, w: 8, h: 8 };
const shot = { first: 100, end: 105 };
const key = { ...box, frame: shot.first };
function image(xs, y = 15, brightness = 0) {
  const width = 80, height = 50;
  const pixels = new Uint8Array(width * height);
  for (const x of xs)
    for (let j = 0; j < 8; j++)
      for (let i = 0; i < 8; i++)
        pixels[(j + y) * width + x + i] = 40 + ((i * 123 + j * 41 + i * j * 13) % 155) + brightness;
  return { pixels, width, height, left: 0, top: 0 };
}

const tie = await trackForward(box, shot, [], async frame => {
  const patch = image([]);
  for (let y = frame === 100 ? 15 : 14; y < 23; ++y)
    for (let x = 20; x < 28; ++x) patch.pixels[y*80+x] = x%2 ? 180 : 80;
  return patch;
});
assert.match(tie.stop,/Ambiguous/);
assert.equal(tie.keys.length,0);
const reads = [];
const moving = async frame => {
  reads.push(frame);
  return image([20 + (frame - 100) * 3], 15 - (frame - 100));
};
const path = await trackForward(box, shot, [], moving);
assert.deepEqual(reads, [100, 101, 102, 103, 104]);
assert.deepEqual(path.previous, [key]);
assert.equal(path.keys.length, 4);
assert.deepEqual(path.keys.at(-1), { ...key, frame: 104, x: 32, y: 11 });
assert.match(path.stop, /End of this shot/);
assert.equal(box.keys, undefined);

reads.length = 0;
const stored = { ...box, keys: [key, path.keys[0]] };
const packed = {...shot, areas: [stored, ...[16,16,13].map(n => ({keys:Array(n)}))]};
const limited = await trackForward(stored, packed, [], moving);
assert.match(limited.stop,/48 keys/);
assert.equal(limited.keys.length,1);
assert.deepEqual(reads,[101,102]);
reads.length = 0;
const cut = await trackForward(stored, shot, [103], moving);
assert.deepEqual(reads, [101, 102]);
assert.deepEqual(cut.keys, [path.keys[1]]);
assert.equal(stored.keys.length, 2);
assert.match(cut.stop, /cut at frame 103/);

for (const [xs, reason] of [[[], /hidden/], [[15, 25], /Ambiguous/], [[32], /search limit/]]) {
  const result = await trackForward(box, shot, [], async i => image(i === 100 ? [20] : xs));
  assert.equal(result.keys.length, 0);
  assert.match(result.stop, reason);
}
const blank = await trackForward(box, shot, [], async () => image([]));
assert.match(blank.stop, /distinctive/);
const drift = await trackForward(box, shot, [], async i => image([20], 15, (i - 100) * 10));
assert.equal(drift.keys.length, 2);
assert.match(drift.stop, /Lost/);
const held = await trackForward(box, { first: 100, end: 200 }, [], async () => image([20]));
assert.equal(held.keys.length, 15);
assert.match(held.stop, /16 motion keys/);
const boundary = await trackForward({ ...box, x: 0 }, shot, [], async () => image([0]));
assert.equal(boundary.keys.length, 4);
const full = await trackForward({ ...box, keys: [key, ...held.keys] }, { first: 100, end: 200 }, [], assert.fail);
assert.equal(full.keys.length, 0);
await assert.rejects(trackForward(box, shot, [], async () => { throw Error('Interrupted'); }), /Interrupted/);
