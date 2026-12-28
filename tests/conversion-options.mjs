import assert from 'node:assert/strict';
import { state } from '../desk/web/ui.js';
import { conversions } from '../desk/web/delivery.js';

const before = state.desk;
const present = (channels, audioRate) => conversions({
  results: { master: {
    size: [720, 576],
    clock: { aspect: [4, 3], fps: [25, 1], frames: 25, audioSamples: audioRate, audioRate },
    tracks: [{kind: 'video'}, {kind: 'audio', channels}],
    streams: 1,
    masterBytes: 10000,
  } },
  jobs: [], goal: 'picture',
});
try {
  state.desk = {available: 12345678, features: {unavailableFormats: {}}};
  assert.match(present(2, 48000), /value="export_mxf"/);
  assert.doesNotMatch(present(6, 48000), /value="export_mxf"/);
  assert.match(present(6, 48000), /mono or stereo/);
  assert.doesNotMatch(present(1, 44100), /value="export_mxf"/);
  state.desk.features.unavailableFormats.pal_mxf = 'mpeg2video encoder';
  assert.doesNotMatch(present(1, 48000), /value="export_mxf"/);
} finally {
  state.desk = before;
}
