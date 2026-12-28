'use strict';
const assert = require('node:assert/strict');

module.exports = async ({ p, base, events, sizes, click, show, approvePicture }) => {
  const read = async (key) => {
    const r = await p.request.get(base + '/v1/' + key);
    assert.equal(r.status(), 200);
    return r.json();
  };
  const view = process.env.STUDIO_CASE_VIEW || 'Easy';
  await click(view);
  await sizes('practice-start');
  const idle = await p.context().newPage();
  await idle.goto(base);
  await idle.waitForSelector('[data-ready=true]');
  await p.bringToFront();
  await click('Try a sample');
  await sizes('practice-setup');
  await click('Open practice project');
  await show('.practice-tip');
  await idle.bringToFront();
  await idle.waitForSelector('#findProjects', {timeout: 8000});
  await idle.close();
  await p.bringToFront();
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
  await click(view === 'Easy' ? 'Advanced' : 'Easy');
  assert.equal(await p.locator('#view [aria-pressed=true]').getAttribute('value'),
    view === 'Easy' ? 'advanced' : 'easy');
  assert.equal(await length.inputValue(), '6');
  assert.equal((await episode()).rev, previous.rev);
  await click(view);
  await sizes('resumed-picture');
  assert.equal(await length.inputValue(), '6');
  assert.equal((await episode()).draft.mode, 'manual');
  await p.click('[data-act=mode]');
  await click('Set mode');
  assert.equal(await length.inputValue(), '6');
  await click('Edit shots');
  await p.click('[data-act=detect]');
  await click('Save shot decisions');
  await p.waitForFunction(() => !document.body.hasAttribute('aria-busy'));
  assert.equal(await length.inputValue(), '6');
  await length.fill('5');
  const route = '**/v1/episodes/*/action';
  const attempts = [];
  await p.route(route, async (r) => {
    const type = r.request().postDataJSON().action;
    attempts.push(type);
    if (type === 'queue' && attempts.length === 2) return r.abort('failed');
    if (type === 'queue' && attempts.length === 3) {
      // The service accepted the retry, but its response never reached the editor.
      assert.equal((await r.fetch()).status(), 202);
      return r.abort('failed');
    }
    return r.continue();
  });
  await click('Create sample');
  await show('#alert');
  assert.match(await p.locator('#alert').innerText(), /Settings saved/);
  await click('Create sample');
  await p.waitForFunction(() => !document.body.hasAttribute('aria-busy'));
  await p.unroute(route);
  assert.deepEqual(attempts, ['recipe', 'queue', 'queue']);
  await approvePicture('Approve sample');
  assert.equal((await episode()).jobs.filter(j => j.kind === 'sample').length, 1);
  await click('Render picture');
  await p.getByRole('button', { name: 'Approve picture', exact: true }).waitFor();
  await approvePicture('Approve picture');
  await p.getByRole('link', { name: 'Continue to English' }).click();
  await show('#waveform');
  await sizes('practice-english');
  await click('Series bible');
  await click('New entry');
  await p.locator('dialog [name=source]').fill('甲');
  await p.locator('dialog [name=english]').fill('A');
  await click('Save entry');
  await p.locator('dialog').waitFor({state:'hidden'});
  assert.equal((await episode()).bible.entries[0].english, 'A');
  await click('QC');
  await p.getByText('New finding', {exact:true}).click();
  await p.getByText('Mark a detail on the reference').click();
  await click('Load reference frame');
  await p.waitForFunction(() => document.querySelector('#markPreview img')?.naturalWidth > 0);
  for (const [key,value] of Object.entries({x:2,y:3,w:19,h:24}))
    await p.locator('[name=mark'+key+']').fill(String(value));
  await p.locator('[data-form=fileIssue] [name=note]').fill('Inspect opening frame');
  await click('File finding');
  await p.locator('dialog').waitFor({state:'hidden'});
  assert.equal((await episode()).issues.entries.length, 1);
  assert.deepEqual((await episode()).issues.entries[0].area,{x:2,y:3,w:19,h:24});
  events.push('shared series term, annotated frame finding');
  const seek = async (seconds, label) => {
    await p.locator('#timeline').evaluate((v, t) => { v.currentTime = t; }, seconds);
    await p.waitForFunction((time) => !document.querySelector('#timeline').seeking &&
      document.querySelector('#time').textContent.includes(time), label);
  };
  await seek(2.4, '00:00:02.400');
  await p.locator('#monitor summary').click();
  await p.locator('[name=comparison]').selectOption('delta');
  await p.locator('[name=scopeType]').selectOption('parade');
  await p.getByText(/Visible luma range/).waitFor();
  await p.locator('[name=marker]').fill('motion');
  await click('Add marker');
  await click('Remove motion');
  await p.locator('[name=marker]').fill('Key range');
  await click('Save range');
  await click('Remove Key range');
  await p.locator('[name=transport]').fill('asd');
  await p.locator('[name=transport]').blur();
  await p.locator('[name=layout]').selectOption('stack');
  assert.equal(await p.locator('#waveform').getAttribute('data-keys'),'asd');
  await p.locator('[name=layout]').selectOption('auto');
  await sizes('comparison');
  const [mirror] = await Promise.all([p.waitForEvent('popup'),click('Open comparison window')]);
  await mirror.waitForSelector('canvas');
  await p.bringToFront();
  await seek(1.2,'00:00:01.200');
  await mirror.getByText(/00:00:01.200/).waitFor();
  await mirror.getByLabel('Viewer detail').selectOption('2');
  await mirror.getByRole('button', { name: 'Next frame' }).click();
  await mirror.getByText(/00:00:01.240/).waitFor();
  await mirror.close();
  await p.bringToFront();
  await p.getByRole('button',{name:'Open comparison window'}).waitFor();
  const [again] = await Promise.all([p.waitForEvent('popup'),click('Open comparison window')]);
  await again.waitForSelector('canvas');
  assert.equal(await again.getByLabel('Viewer detail').inputValue(), '2');
  await p.bringToFront();
  await seek(2.4,'00:00:02.400');
  await p.locator('#waveform').press('a');
  await p.waitForFunction(()=>document.querySelector('#timeline').currentTime<2.3);
  await p.locator('#waveform').press('s');
  await seek(2.4, '00:00:02.400');
  await p.locator('#monitor summary').click();
  await click('Mark out');
  await click('Add subtitle');
  assert.equal(await p.locator('dialog [name=start]').inputValue(), '400');
  assert.equal(await p.locator('dialog [name=end]').inputValue(), '2400');
  await p.keyboard.press('Escape');
  await seek(0.431, '00:00:00.400');
  await click('Mark in');
  assert.match(await p.locator('#marks').textContent(), /00:00:00\.400/);
  await click('+1 frame');
  await p.waitForFunction(() => document.querySelector('#time').textContent.includes('00:00:00.440'));
  await seek(5.990, '00:00:05.960');
  await click('Mark in');
  await click('Add subtitle');
  assert.equal(await p.locator('dialog [name=start]').inputValue(), '5960');
  assert.equal(await p.locator('dialog [name=end]').inputValue(), '6000');
  await p.keyboard.press('Escape');
  await Promise.all([again.waitForEvent('close'),click('Load practice subtitles')]);
  await p.locator('button.cue').nth(2).waitFor();
  assert.deepEqual(
    (await episode()).draft.cues.map((c) => [c.in, c.out]),
    [
      [400, 1800],
      [2400, 3800],
      [4400, 5800],
    ],
  );
  await p.getByText('Pair subtitles or align speech').click();
  await p.locator('[name=sidecar]').setInputFiles({
    name:'source.vtt', mimeType:'text/vtt',
    buffer: Buffer.from('WEBVTT\n\n00:00:00.400 --> 00:00:01.800\n甲\n\n00:00:02.400 --> 00:00:03.800\n乙\n\n00:00:04.400 --> 00:00:05.800\n丙'),
  });
  await click('Preview pairing');
  await click('Apply to working draft');
  await p.locator('dialog').waitFor({state:'hidden'});
  assert.deepEqual((await episode()).draft.cues.map(c=>[c.source,c.uncertain]),[['甲',true],['乙',true],['丙',true]]);
  await click('Check wording and speech');
  await p.locator('#continuityCount').waitFor();
  await click('Close');
  await p.locator('button.cue').first().click();
  await p.locator('#termGuide summary').waitFor();
  await click('Find approved translations');
  await p.getByText(/No approved matching source lines/).waitFor();
  await click('Close');
  await click('History');
  await click('Undo');
  await p.locator('dialog').waitFor({state:'hidden'});
  assert.equal((await episode()).draft.cues[0].source,'');
  await p.getByText('Draft recovery',{exact:true}).click();
  await click('Keep on this device');
  await p.locator('button.cue').first().click();
  await p.locator('dialog [name=en]').fill('Draft A');
  await click('Keep draft');
  const secondTab = await p.context().newPage();
  await secondTab.goto(p.url());
  await secondTab.getByRole('button',{name:'Recover copy',exact:true}).click();
  assert.equal(await secondTab.locator('dialog [name=en]').inputValue(),'Draft A');
  await secondTab.locator('dialog [name=en]').fill('Draft B');
  await secondTab.getByRole('button',{name:'Keep draft',exact:true}).click();
  await secondTab.close();
  await p.bringToFront();
  await p.getByText(/Device draft .*Draft B/).waitFor();
  await click('Recover draft');
  assert.equal(await p.locator('dialog [name=en]').inputValue(),'Draft A');
  await click('Keep draft');
  await click('Discard copy');
  await click('Discard');
  await click('Use tab only');
  await click('History');
  await p.locator('[data-form=savePoint] input').fill('Before timing');
  await click('Save checkpoint');
  await p.locator('dialog').waitFor({state:'hidden'});
  await p.getByText('Timing & draft exports').click();
  await click('Retime selection');
  await p.locator('[name=shift]').fill('40');
  await p.locator('[name=list]').fill('1,3');
  await click('Preview timing');
  await p.getByText(/2 of 2 selected cues changed/).waitFor();
  await p.locator('[name=list]').fill('');
  await click('Preview timing');
  await click('Apply timing');
  await p.locator('dialog').waitFor({state:'hidden'});
  assert.equal((await episode()).draft.cues[0].in, 440);
  await click('History');
  await p.getByText('Before timing', {exact:true}).waitFor();
  await click('Compare');
  await p.locator('[data-act=restoreItem]').first().click();
  await p.locator('dialog').waitFor({state:'hidden'});
  assert.deepEqual((await episode()).draft.cues.map(x=>x.in),[400,2440,4440]);
  await click('History');
  await click('Undo');
  await p.locator('dialog').waitFor({state:'hidden'});
  assert.equal((await episode()).draft.cues[0].in,440);
  await click('History');
  await click('Undo');
  await p.locator('dialog').waitFor({state:'hidden'});
  assert.equal((await episode()).draft.cues[0].in, 400);
  events.push('checkpoint, timing preview, shift, undo');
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
  await line.getByText('Accessible WebVTT draft',{exact:true}).click();
  await line.locator('[name=sdh]').fill('[Tap]');
  await line.locator('[name=position]').selectOption('top');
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
  assert.equal((await episode()).draft.cues[0].sdh,'[Tap]');
  await p.getByText('Timing & draft exports').click();
  await p.locator('[data-form=captions] [name=format]').selectOption('sdh');
  const [access] = await Promise.all([p.waitForEvent('download'),click('Download draft')]);
  const track = require('node:fs').readFileSync(await access.path(),'utf8');
  assert.match(track,/line:10%\n\[Tap\]\nThe square moves right\./);
  assert(!track.includes('Guide'));
  await p.getByText('Timing & draft exports').click();
  await click('Prepare English review');
  await show('[data-form=signLanguage]');
  await p.getByLabel('Bilingual reviewer').fill('Practice test');
  await p.locator('[data-form=signLanguage] [name=note]').fill('Timing fixture only');
  await p.locator('[data-form=signLanguage] [name=checked]').check();
  await click('Approve English');
  await p.getByRole('link', { name: 'Continue to delivery' }).click();
  await click('Stage and verify MKV');
  await show('[data-form=approve]');
  const playback = p.locator('[data-form=approve] [name=playback]');
  await playback.fill('Partial playback notes');
  await click('Change settings');
  await click('Save delivery settings');
  assert.equal(await playback.inputValue(), 'Partial playback notes');
  await playback.fill('');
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
  await p.locator('a[href="#project/'+first.projects[0].id+'"]').first().click();
  await click('Production report');
  await p.locator('#assignments article').first().waitFor();
  await click('Close');
  const tasks = await p.context().newPage();
  await tasks.goto(base + '/#activity');
  await tasks.getByRole('button', {name: 'Review inbox'}).click();
  await tasks.getByRole('link', {name: /Picture · frame/}).first().click();
  await tasks.locator('dialog .finding[open]').getByText('Inspect opening frame').waitFor();
  await tasks.close();
  await p.bringToFront();
  await click('Use as template');
  await p.locator('[data-form=template] [name=name]').fill('Independent template');
  await p.locator('[data-form=template] [name=titles]').check();
  await p.locator('[data-form=template] [name=bible]').check();
  await click('Create from template');
  await p.getByRole('heading',{name:'Independent template'}).waitFor();
  const clone = (await read('desk')).episodes.find(x => x.id !== id);
  const copy = await read('episodes/'+clone.id);
  assert.equal(copy.bible.entries.length,1);
  assert.equal(copy.issues.entries.length + copy.assets.length + copy.jobs.length,0);
  events.push('read project report and copy defaults with no media, issues or jobs');
  events.push(
    'manual chart with 3 shots, exact cues and 150-frame master',
    'no model jobs, duplicate or auto-release on resume',
  );
};
