import assert from 'node:assert/strict';
import { checklist, complete, initInspection } from '../desk/web/inspection.js';
import { state } from '../desk/web/ui.js';

const warnings = Array.from({length: 10}, (_, i) => ({
  frame: i, kind: i < 3 ? 'fine lines' : 'image change', threshold: 0.25, score: 0.25 + i / 25,
}));
const ranked = warnings.map((_, i) => i).reverse();
const episode = {
  id: 's', signatures: {}, results: { sample: { warnings } },
  inspection: {
    kind: 'sample', stage: 'sample', job: 'j', basis: 'edited', ranked,
    rows: [{ shot: 1, first: 0, end: 10, flags: ranked }],
  },
};
state.ep = episode;
const panel = { innerHTML: '', focus() { this.focused = true; } };
const filter = { value: '' };
const handlers = {}, forms = {};
let onChange;
globalThis.document = {
  addEventListener(event, fn) { if (event === 'change') onChange = fn; },
  querySelector(selector) {
    if (selector === '#rankedWarnings') return panel;
    if (selector === '[name=warningKind]') return filter;
    throw Error('Unexpected element ' + selector);
  },
};
initInspection({ handlers, forms });
const markup = checklist(episode);
assert.match(markup, /Warnings 1–6 of 10/);
assert.match(markup, /2.44× threshold/);
assert.ok(markup.indexOf('Inspect frame 9') < markup.indexOf('Inspect frame 8'));
assert.doesNotMatch(markup, /Inspect frame 0/);
assert.match(markup, /Next warnings/);
handlers.pageWarnings('1');
assert.equal(panel.focused, true);
assert.match(panel.innerHTML, /Warnings 7–10 of 10/);
assert.match(panel.innerHTML, /Inspect frame 0/);
assert.match(panel.innerHTML, /Previous warnings/);
onChange({target: {name: 'warningKind', value: 'fine lines'}});
assert.match(panel.innerHTML, /Warnings 1–3 of 3/);
assert.doesNotMatch(panel.innerHTML, /image change/);
assert.equal(complete(episode), false);
assert.equal(episode.inspection.rows[0].flags.length, 10);
