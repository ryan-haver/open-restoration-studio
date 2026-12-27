'use strict';
const assert = require('node:assert/strict');

module.exports = async ({ p, base, events, sizes, click, show, approvePicture }) => {
  const read = async (key) => {
    const r = await p.request.get(base + '/v1/' + key);
    assert.equal(r.status(), 200);
    return r.json();
  };
  await sizes('practice-start');
  await click('Try a sample');
  await sizes('practice-setup');
  await click('Open practice project');
  await show('.practice-tip');
  const first = await read('desk');
  assert.equal(first.projects.length, 1);
  assert.equal(first.episodes.length, 1);
  const id = first.episodes[0].id;
  const episode = () => read('episodes/' + id);
  const pending = await episode();
  assert.equal(pending.draft.mode, 'manual');
  assert.equal(pending.draft.goal, 'english');
  assert.equal(pending.assets.length, 2);
  assert.equal(pending.jobs.length, 0);
  await sizes('practice-media');
  await click('Analyze source');
  await show('[name=confirmed]');
  await p.locator('[name=confirmed]').check();
  await click('Build lossless reference');
  await p.getByRole('link', { name: 'Continue to picture' }).click();
  await show('[name=sampleLength]');
  const ref = (await episode()).results.conform;
  assert.equal(ref.clock.frames, 150);
  assert.deepEqual(ref.suggested, [50, 100]);
  assert.equal(ref.clock.audioSamples, 288000);
  const length = p.locator('[name=sampleLength]');
  await length.fill('6');
  const previous = await episode();
  await click('Advanced');
  await sizes('advanced-picture');
  assert.equal(await length.inputValue(), '6');
  assert.equal((await episode()).rev, previous.rev);
  await click('Easy');
  assert.equal(await length.inputValue(), '6');
  assert.equal((await episode()).draft.mode, 'manual');
  await p.locator('[name=sampleLength]').fill('5');
  await click('Create sample');
  await approvePicture('Approve sample');
  await click('Render picture');
  await p.getByRole('button', { name: 'Approve picture', exact: true }).waitFor();
  await approvePicture('Approve picture');
  await p.getByRole('link', { name: 'Continue to English' }).click();
  await show('#waveform');
  await sizes('practice-english');
  await click('Load practice subtitles');
  await p.locator('button.cue').nth(2).waitFor();
  assert.deepEqual(
    (await episode()).draft.cues.map((c) => [c.in, c.out]),
    [
      [400, 1800],
      [2400, 3800],
      [4400, 5800],
    ],
  );
  const query = p.getByRole('searchbox', { name: 'Find cues' });
  const scope = p.getByLabel('Filter cues by check');
  await scope.selectOption('speakers');
  await query.fill('RiGHT');
  assert.equal(await p.locator('#cueCount').textContent(), '2 of 3');
  await sizes('filtered-cues');
  await p.locator('#timeline').evaluate((v) => {
    v.currentTime = 3;
  });
  await p.waitForFunction(() => document.querySelector('#time').textContent.includes('00:00:03.000'));
  await click('Mark in');
  await p.locator('button.cue:visible').first().click();
  const line = p.locator('dialog[open] [data-form=line]');
  const end = line.locator('[name=end]');
  await end.fill('1790');
  await click('Out to next frame');
  assert.equal(await end.inputValue(), '1800');
  await end.press('Shift+ArrowDown');
  assert.equal(await end.inputValue(), '1760');
  await end.fill('2500');
  assert.match(await line.locator('#speed').textContent(), /Overlaps cue 2/);
  assert(await line.locator('[type=submit]').first().isDisabled());
  await end.fill('2360');
  assert.match(await line.locator('#speed').textContent(), /two frames after/);
  await end.fill('1800');
  await line.locator('[name=en]').fill('Draft on screen');
  await click('Preview cue');
  await p.waitForFunction(
    () => document.querySelector('#cuePreview .live-sub').textContent === 'Draft on screen',
  );
  await p.waitForFunction(() => document.querySelector('#cuePreview').hidden);
  assert.equal((await episode()).draft.cues[0].en, 'The square moves right.');
  assert.equal(await p.locator('#timeline').evaluate((v) => v.currentTime), 3);
  assert.match(await p.locator('#marks').textContent(), /00:00:03.000/);
  await line.locator('[name=en]').fill('The square moves right.');
  await line.locator('[name=speaker]').fill('Guide');
  await sizes('cue-editor');
  await click('Save & next');
  await p.waitForFunction(() => document.querySelector('dialog[open] input[name=start]')?.value === '4400');
  assert.equal(await query.inputValue(), 'RiGHT');
  assert.equal(await scope.inputValue(), 'speakers');
  assert.equal(await p.locator('#cueCount').textContent(), '1 of 3');
  assert.equal(await line.locator('[data-advance]').count(), 0);
  await click('Preview cue');
  await show('#cuePreview');
  await line.locator('[name=en]').fill('Temporary draft');
  assert(await p.locator('#cuePreview').isHidden());
  await click('Preview cue');
  await show('#cuePreview');
  await click('Close');
  await p.waitForFunction(
    () => !document.querySelector('dialog').open && document.querySelector('#cuePreview video').paused,
  );
  assert.deepEqual(
    (await episode()).draft.cues.map((c) => [c.in, c.out, c.speaker]),
    [
      [400, 1800, 'Guide'],
      [2400, 3800, ''],
      [4400, 5800, ''],
    ],
  );
  await scope.selectOption('required');
  assert.equal(await p.locator('#cueCount').textContent(), '0 of 3');
  await click('Clear filters');
  assert.equal(await p.locator('#cueCount').textContent(), '3 of 3');
  events.push(
    'combined subtitle filters, overlap guard, draft playback, save and advance skips hidden cue, close stops preview',
  );
  await click('Prepare English review');
  await show('[data-form=signLanguage]');
  await p.getByLabel('Bilingual reviewer').fill('Practice test');
  await p.locator('[data-form=signLanguage] [name=note]').fill('Timing fixture only');
  await p.locator('[data-form=signLanguage] [name=checked]').check();
  await click('Approve English');
  await p.getByRole('link', { name: 'Continue to delivery' }).click();
  await click('Stage and verify MKV');
  await show('[data-form=approve]');
  const final = await episode();
  assert.equal(final.results.master.passed, true);
  assert.equal(final.signatures.picture.inspection.count, 3);
  assert.equal(final.results.master.subtitles, 3);
  assert.equal(final.results.master.clock.frames, 150);
  assert.equal(final.results.master.clock.audioSamples, 288000);
  assert.equal(final.signatures.release, undefined);
  assert(
    final.jobs.every((j) => ['probe', 'conform', 'sample', 'render', 'language', 'master'].includes(j.kind)),
  );
  await sizes('practice-delivery');
  await p.locator('[data-act=help]').click();
  await click('Try a sample');
  await click('Open practice project');
  await p.locator('dialog[open]').waitFor({ state: 'detached' });
  await show('[data-form=approve]');
  const last = await read('desk');
  assert.equal(last.episodes.length, 1);
  assert.equal(last.episodes[0].id, id);
  assert.equal((await episode()).versions.master, final.versions.master);
  events.push(
    'manual chart with 3 shots, exact cues and 150-frame master',
    'no model jobs, duplicate or auto-release on resume',
  );
};
