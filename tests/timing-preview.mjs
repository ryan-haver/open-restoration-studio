import assert from 'node:assert/strict';
import { retime } from '../desk/web/timing.js';
import { at } from '../desk/web/cue-review.js';

for (const fps of [[24, 1], [25, 1], [30, 1], [24000, 1001], [30000, 1001], [60000, 1001]]) {
  const clock = { lead: 513, fps, frames: 900, end: 15000 };
  const e = { draft: { ranges: [], selected: {} }, results: { conform: { clock } }, mixSamples: 720000 };
  e.draft.cues = Array.from({ length: 5 }, (_, i) => {
    const a = at(e, 30 * (i + 1));
    e.draft.selected[i] = { start: a * 48 + 11, samples: 10000 };
    return { id: i, in: a, out: at(e, 30 * (i + 1) + 20) };
  });
  const opts = { track: 'linked', list: '1,3', snap: 0, frames: 'yes', scale: 100, shift: 40 };
  const preview = retime(e, opts);
  assert.deepEqual(preview.command.moves.map(m => m.index), [0, 2]);
  for (const item of preview.changes) assert.equal(item.start, item.a * 48 + 11);
  const ripple = retime(e, { ...opts, ripple: 'on', track: 'captions' });
  assert.deepEqual(ripple.changes.map(m => m.n), [1, 3, 4, 5]);
  for (const item of ripple.changes) assert.equal(item.start, item.take.start);
  const trimmed = retime(e, { ...opts, frames: '', shift: 0, trimIn: 40, trimOut: 30 });
  for (const item of trimmed.changes) {
    assert.equal(item.a, item.old.in + 40);
    assert.equal(item.b, item.old.out - 30);
    assert.equal(item.start, item.take.start + 1920);
  }
  assert.throws(() => retime(e, { ...opts, trimIn: 1000 }));
  const slipped = retime(e, { ...opts, track: 'takes', slip: -17 });
  assert.deepEqual(slipped.cues, e.draft.cues);
  assert.equal(slipped.command.slip, 1903);
  for (const item of slipped.changes) assert.equal(item.start, item.take.start + 1903);
  assert.throws(() => retime(e, { ...opts, track: 'captions', slip: 1 }));
  assert.throws(() => retime(e, { ...opts, track: 'takes', shift: -5000 }));
}
