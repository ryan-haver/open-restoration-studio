import assert from 'node:assert/strict';
import { polygonInput, polygonError } from '../desk/web/tracking.js';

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
