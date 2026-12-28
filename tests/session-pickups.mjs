import assert from 'node:assert/strict';
import { sessions, pickups } from '../desk/web/sessions.js';

const e = {
  draft: {
    cues: ['a', 'b', 'c'].map((id) => ({ id, kind: 'dialogue', speaker: 'A' })),
    cast: { A: { kind: 'actor' } },
    selected: { a: { job: 'first' }, c: { job: 'other' } },
    takeReviews: Object.fromEntries(['a','b','c'].map((key) =>
      [key, { first: { pickup: true, comment: 'Try again' } }])),
  },
  takes: ['a','b','c'].map((cue) => ({ job: 'first', cue, current: true })),
};
assert.deepEqual([...pickups(e).keys()], ['a', 'b']);
const [group] = sessions(e);
assert.equal(group.ready, 0);
assert.equal(group.pickups, 2);
e.takes.push({ job: 'second', cue: 'b', current: true });
assert.equal(sessions(e)[0].ready, 1);
e.draft.selected.b = { job: 'second' };
e.takes[0].current = false;
assert.equal(pickups(e).size, 0);
