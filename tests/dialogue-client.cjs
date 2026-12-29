/* Called only in the generated test library, with both Chromium fake-device flags. */
'use strict';
const assert = require('node:assert/strict'),
  fs = require('node:fs'),
  path = require('node:path'),
  crypto = require('node:crypto');
module.exports = async ({ p, base, root, events, sizes, click, show }) => {
  const f = (key) => p.locator('[data-form=' + key + ']');
  const link = (name) => p.getByRole('link', { name, exact: true }).click();
  await link('Add voices');
  await click('Cast performer');
  assert.equal(await f('performer').locator('option[value=stock]').count(), 0);
  await f('performer').locator('[name=credit]').fill('Generated tone');
  await f('performer').locator('[name=permission]').fill('Generated in Chromium for isolated QA');
  await f('performer').locator('[name=reviewer]').fill('Test session');
  await f('performer').locator('[name=permitted]').check();
  await click('Save performer');
  await show('#startMic');
  await sizes('voice');
  await click('Recording sessions');
  await p.getByText('1 without takes · 0 to audition').waitFor();
  await sizes('session-sheet');
  await click('Work on these lines');
  await show('[data-act=allActors]');
  await click('All characters');
  await p.locator('[data-act=allActors]').waitFor({state:'detached'});
  events.push('recording session sheet, performer permissions and character navigation');
  await p.getByText('Actor rehearsal', {exact:true}).click();
  await click('Rehearse line');
  await show('#streamer');
  await click('Stop rehearsal');
  assert(await p.locator('#streamer').isHidden());
  await p.locator('#allowMic').check();
  await p.evaluate(() => {
    const devices = navigator.mediaDevices;
    const request = devices.getUserMedia.bind(devices);
    devices.getUserMedia = opts => new Promise(resolve => {
      window.delayedMic = async () => {
        devices.getUserMedia = request;
        window.lateStream = await request(opts);
        resolve(window.lateStream);
      };
    });
  });
  await click('Record line');
  await p.waitForFunction(() => !!window.delayedMic);
  await click('Cancel microphone');
  await p.evaluate(() => window.delayedMic());
  await p.waitForFunction(() => window.lateStream.getTracks().every(t => t.readyState === 'ended'));
  assert(await p.locator('#startMic').isVisible());
  assert.equal(await p.locator('#recovery article').count(),0);
  await p.locator('[name=punchOut]').check();
  await p.locator('#actorVideo').evaluate(video=>{video.play = () => new Promise(()=>{});});
  await click('Record line');
  await show('#recovery [data-act=recoverFile]');
  assert.match(await p.locator('#recovery').innerText(),/-interrupted/);
  assert.equal(await p.locator('[data-form=takeRequest]').count(),0);
  await click('Discard copy');
  await p.locator('#recovery').waitFor({state:'hidden'});
  await p.locator('#actorVideo').evaluate(video=>{delete video.play;});
  await p.locator('[name=postRoll]').fill('0');
  await click('Record line');
  await p.waitForFunction(() => {
    const v = document.querySelector('#actorVideo');
    return !v.paused && v.currentTime > .35 && !v.seeking;
  });
  await p.locator('#actorVideo').evaluate(v => { v.currentTime = v.duration - 0.04; });
  await show('#recovery [data-act=recoverFile]');
  assert.match(await p.locator('#recovery').innerText(),/-interrupted/);
  await click('Discard copy');
  await p.locator('#recovery').waitFor({state:'hidden'});
  await p.locator('[name=punchOut]').uncheck();
  const upload = '**/upload?role=take**';
  let aborted = 0;
  await p.route(
    upload,
    (route) => {
      aborted++;
      return route.abort('failed');
    },
    { times: 1 },
  );
  await click('Record line');
  await p.waitForFunction(() => /Recording/.test(document.querySelector('#voiceDuration').textContent));
  await p.waitForFunction(
    () => Number(document.querySelector('#voiceDuration').textContent.match(/[\d.]+/)?.[0]) >= 0.78,
  );
  await click('Stop & save');
  await show('#recovery [data-act=recoverFile]');
  await p.waitForFunction(
    () => !document.body.hasAttribute('aria-busy') && !document.body.hasAttribute('data-recording'),
  );
  assert.equal(aborted, 1);
  await p.reload();
  await show('#recovery [data-act=recoverFile]');
  const [d] = await Promise.all([p.waitForEvent('download'), click('Download WAV')]);
  const name = path.join(root, 'recovered.wav');
  await d.saveAs(name);
  const wav = fs.readFileSync(name);
  assert.equal(wav.readUInt32LE(24), 48000);
  assert.equal(wav.readUInt16LE(34), 24);
  assert.equal(wav.readUInt16LE(22), 1);
  assert.ok(wav.length > 72044);
  await click('Retry upload');
  await show('[data-form=takeRequest]');
  await p.locator('#recovery').waitFor({ state: 'hidden' });
  const selected = await f('takeRequest').locator('[name=asset]').inputValue();
  const original = await p.request.get(base + '/v1/original/' + selected);
  assert.equal(original.status(), 200);
  assert.equal(
    crypto
      .createHash('sha256')
      .update(await original.body())
      .digest('hex'),
    crypto.createHash('sha256').update(wav).digest('hex'),
  );
  events.push(
    'generated input, failed upload, browser reload, 48 kHz 24-bit WAV recovery, byte-identical original',
  );
  await f('takeRequest').locator('[name=session]').fill('Session one');
  await click('Prepare recorded take');
  await click('Align & select');
  await click('Use detected onset');
  await sizes('placement');
  await click('Audition with picture');
  await p.waitForFunction(() => document.querySelector('#alignVideo').currentTime > 0.12);
  await click('Stop');
  await f('selectTake').locator('[name=reviewer]').fill('Fixture engineer');
  await f('selectTake').locator('[name=heard]').check();
  await click('Select take');
  await show('[data-act=unselect]');
  await click('Review take');
  const review = f('reviewTake');
  await review.locator('[name=rating]').selectOption('3');
  await review.locator('[name=pickup]').check();
  await review.locator('[name=comment]').fill('Gentler ending');
  await review.locator('[name=reviewer]').fill('Fixture director');
  await click('Save take review');
  await show('[data-act=nextPickup]');
  assert.equal(await p.locator('[data-act=chooseTake]').count(), 0);
  await click('Recording sessions');
  await p.locator('dialog').getByText('Pickup · Gentler ending', {exact:true}).waitFor();
  await click('Work on these lines');
  await p.locator('dialog').waitFor({state:'hidden'});
  await click('Review take');
  assert.equal(await review.locator('[name=rating]').inputValue(), '3');
  assert.equal(await review.locator('[name=comment]').inputValue(), 'Gentler ending');
  await review.locator('[name=pickup]').uncheck();
  await review.locator('[name=reviewer]').fill('Fixture director');
  await click('Save take review');
  await show('[data-act=chooseTake]');
  assert.equal(await p.locator('[data-act=nextPickup]').count(), 0);
  events.push('rated take, directed pickup, retained selection and clearance');
  // The fake microphone can clip. Use two level-controlled fixture recordings
  // for the edit, retaining and checking the original microphone selection.
  for (const [label,divisor] of [['base',2],['pickup',4]]) {
    const alternate = Buffer.from(wav);
    for (let i=44;i<alternate.length-2;i+=3) {
      const value = Math.round(alternate.readIntLE(i,3)/divisor);
      alternate.writeIntLE(value,i,3);
    }
    await p.locator('#takeInput').setInputFiles({name:label+'.wav',mimeType:'audio/wav',buffer:alternate});
    const option = f('takeRequest').locator('option',{hasText:label+'.wav'});
    await option.waitFor({state:'attached'});
    await p.waitForFunction(() => !document.body.hasAttribute('aria-busy'));
    assert.equal(await f('takeRequest').locator('[name=asset]').inputValue(), await option.getAttribute('value'));
    await f('takeRequest').locator('[name=session]').fill('Fixture '+label);
    await click('Prepare recorded take');
    await p.getByText('Fixture '+label,{exact:true}).first().waitFor();
  }
  await click('Combine recordings');
  for (const [name,label] of [['base','base'],['insert','pickup']]) {
    const field = f('compTake').locator('[name='+name+']');
    await field.selectOption(await field.locator('option',{hasText:'Fixture '+label}).getAttribute('value'));
  }
  await f('compTake').locator('[name=start]').fill('20');
  await f('compTake').locator('[name=end]').fill('140');
  await f('compTake').locator('summary').click();
  await f('compTake').locator('[name=startExtra]').fill('1');
  await require('./accessibility.cjs')(p,'Combine dry recordings');
  await click('Prepare edited take');
  await p.getByText(/Edited take · samples 961–6719/).waitFor();
  assert.equal(await p.locator('[data-act=chooseTake]').count(),4);
  events.push('sample edit with two dry originals preserved');
  await click('Open mix');
  await click('Preview dialogue');
  await show('[src$="/performance.mp4"]');
  await sizes('dry');
  await p.waitForFunction(() => document.querySelector('video')?.readyState >= 1);
  assert.equal(await f('signMix').count(), 0);
  assert.match(await p.locator('#main').textContent(), /Check cast permission/);
  events.push('Manual studio take, alignment, audition, synchronized dry preview, release denied');
};
