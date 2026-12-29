// Isolated, disposable workspace prepared by tests/map_browser.py.
const assert = require('node:assert/strict');
const audit = require('./accessibility.cjs');
const [target, view, channel] = process.argv.slice(2);
assert.match(target, /^http:\/\/127\.0\.0\.1:\d+\/#episode\/[a-f0-9]{32}\/english$/);
(async()=>{
  const browser = await require('playwright').chromium.launch({channel});
  try {
    const p = await browser.newPage({viewport:{width:390,height:850}});
    const errors = [];
    p.on('pageerror',e=>errors.push(e.message));
    p.setDefaultTimeout(15000);
    const idle = () => p.locator('body[data-ready=true]:not([aria-busy])').waitFor();
    const click = async name => {
      await idle();
      await p.getByRole('button',{name,exact:true}).click();
      await idle();
    };
    try {
      await p.goto(target);
      await click(view);
      const episode = async () => (await p.request.get(new URL('/v1/episodes/'+target.split('/').at(-2), target).href)).json();
      const before = await episode();
      assert.equal(before.draft.mode,'manual');
      await p.locator('[data-act=mode]').click();
      await p.locator('[name=mode][value=assisted]').check();
      await click('Set mode');
      await p.locator('summary',{hasText:'Local drafts'}).click();
      await p.getByText(/Speech recognition unavailable/).waitFor();
      await p.getByText(/Translation unavailable/).waitFor();
      assert.equal((await episode()).draft.mode,'assisted');
      assert.equal(await p.locator('#view [aria-pressed=true]').getAttribute('value'),view.toLowerCase());
      await audit(p,'AI-assisted manual fallback');
      await p.locator('[data-act=mode]').click();
      await p.locator('[name=mode][value=manual]').check();
      await click('Set mode');
      const after = await episode();
      assert.equal(after.draft.mode,'manual');
      assert.deepEqual(after.jobs,before.jobs);
      assert.equal(await p.locator('summary',{hasText:'Local drafts'}).count(),0);
      await click('Copy from another cut');
      await p.locator('summary',{hasText:'Match changed'}).click();
      await p.locator('[name=ranges]').fill('0,5,10');
      await click('Preview matches');
      await p.locator('[data-form=applyMap]').waitFor();
      await audit(p,'Compare editions');
      assert.match(await p.locator('dialog').innerText(), /From Old .* to Revised/);
      assert.match(await p.locator('dialog').innerText(),/1 omitted/);
      await click('Edit matches');
      assert.equal(await p.locator('[name=ranges]').inputValue(),'0,5,10');
      await click('Preview matches');
      await p.locator('[name=omit]').check();
      await p.locator('[name=checked]').check();
      await click('Copy as unapproved subtitles');
      await p.locator('button.cue').waitFor();
      await p.reload();
      await p.locator('button.cue').click();
      assert.equal(await p.locator('[name=start]').inputValue(),'440');
      assert.equal(await p.locator('[name=uncertain]').isChecked(),true);
      assert.equal(await p.locator('#view [aria-pressed=true]').getAttribute('value'),view.toLowerCase());
      assert.deepEqual(errors,[]);
      await click('Close');
      await p.locator('#extraTracks summary').click();
      await click('Add caption track');
      await p.getByLabel('Track name').fill('French access');
      await p.getByLabel('Language tag').fill('fr-CA');
      await p.getByLabel('Optional subtitle file').setInputFiles({
        name:'speech.srt',mimeType:'text/plain',buffer:Buffer.from(
          '1\n00:00:00,200 --> 00:00:01,600\nBonjour\n\n2\n00:00:00,800 --> 00:00:02,500\n[Pluie]\n'),
      });
      await click('Continue');
      await click('Import as draft');
      await click('Review track');
      await p.getByText('Overlaps a caption in the same position').waitFor();
      assert.equal(await p.locator('[data-form=signCaptions]').count(),0);
      await click('Edit caption 2');
      await p.getByRole('combobox',{name:'Position',exact:true}).selectOption('top');
      await p.getByRole('combobox',{name:'Event',exact:true}).selectOption('sound');
      await click('Save caption');
      await click('Review track');
      await p.locator('[data-form=signCaptions]').waitFor();
      await audit(p,'Separate track');
      await p.getByLabel('Reviewed by').fill('Test only');
      await p.locator('[data-form=signCaptions] [name=checked]').check();
      await click('Approve track');
      await click('Review track');
      await p.getByRole('button',{name:'Download approved WebVTT'}).waitFor();
      const [file] = await Promise.all([
        p.waitForEvent('download'),
        click('Download approved WebVTT')
      ]);
      const content = require('node:fs').readFileSync(await file.path(),'utf8');
      const decoded = await p.evaluate(async content=>{
        const track = document.createElement('track');
        const url = URL.createObjectURL(new Blob([content],{type:'text/vtt'}));
        try {
          const video = document.createElement('video');
          const loaded = new Promise((ok,fail)=>{track.onload=ok;track.onerror=()=>fail(Error('WebVTT load'));});
          track.src=url;video.append(track);track.track.mode='hidden';
          await loaded;
          return [...track.track.cues].map(c=>[c.startTime,c.endTime,c.line,c.text]);
        } finally {URL.revokeObjectURL(url)}
      },content);
      assert.deepEqual(decoded,[[.2,1.6,85,'Bonjour'],[.8,2.5,10,'[Pluie]']]);
      p.once('dialog',d=>d.accept());
      await click('Withdraw track approval');
      await p.locator('#extraTracks').getByText(/French access .* Draft/).waitFor();
      assert.deepEqual(errors,[]);
      await click('History');
      await p.getByLabel('Checkpoint name').fill('Copied wording');
      await click('Save checkpoint');
      await p.locator('dialog[open]').waitFor({state:'detached'});
      await p.locator('button.cue').click();
      await p.locator('textarea[name=en]').fill('Later wording');
      let release;
      const wait = new Promise(resolve => { release = resolve; });
      await p.route('**/action', async route => { await wait; await route.continue(); }, {times:1});
      await p.getByRole('button',{name:'Save subtitle',exact:true}).click();
      try {
        await p.locator('form[data-form=line][inert]').waitFor({state:'attached'});
        await p.keyboard.type('unexpected');
        assert.equal(await p.locator('textarea[name=en]').inputValue(),'Later wording');
      } finally { release(); }
      await idle();
      await p.locator('button.cue',{hasText:'Later wording'}).waitFor();
      await click('History');
      await click('Compare');
      await p.locator('[name=compareTrack]').selectOption('cue');
      await p.getByLabel('Include cue 1').check();
      await p.locator('[name=compareChange]').selectOption('Added');
      assert.equal(await p.locator('#differences article').count(),0);
      assert.match(await p.locator('#multiRestore').textContent(),/cue 1/);
      await audit(p,'Restore selection');
      p.once('dialog',d=>d.accept());
      await click('Restore selection');
      await p.locator('button.cue',{hasText:'First'}).waitFor();
      assert.deepEqual(errors,[]);
      await p.locator('[data-act=mode]').click();
      await p.locator('[name=mode][value=assisted]').check();
      await click('Set mode');
      const assisted = await episode();
      assert.equal(assisted.draft.mode,'assisted');
      await p.locator('button.cue').click();
      await p.locator('textarea[name=en]').fill('Typed with providers unavailable');
      await click('Save subtitle');
      await p.reload();
      await p.locator('button.cue',{hasText:'Typed with providers unavailable'}).waitFor();
      const saved = await episode();
      assert.deepEqual(saved.jobs,assisted.jobs);
      assert.equal(saved.draft.mode,'assisted');
      assert.equal(await p.locator('#view [aria-pressed=true]').getAttribute('value'),view.toLowerCase());
      assert.deepEqual(errors,[]);
      console.log(JSON.stringify([view,'assisted','manual fallback without providers','passed']));
    } catch(e) {
      console.log((await p.locator('body').innerText()).slice(-800),errors,e.stack);
      throw e;
    }
  } finally { await browser.close(); }
})().catch(e=>{console.error(e.message);process.exitCode=1});
