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
    p.setDefaultTimeout(6000);
    const click = name=>p.getByRole('button',{name,exact:true}).click();
    try {
      await p.goto(target);
      await click(view);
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
      await click('History');
      await p.getByLabel('Checkpoint name').fill('Copied wording');
      await click('Save checkpoint');
      await p.locator('dialog[open]').waitFor({state:'detached'});
      await p.locator('button.cue').click();
      await p.locator('textarea[name=en]').fill('Later wording');
      await click('Save subtitle');
      await p.locator('button.cue',{hasText:'Later wording'}).waitFor();
      await click('History');
      await click('Compare');
      await p.locator('[name=compareTrack]').selectOption('cue');
      await p.getByLabel('Include cue 1').check();
      await p.locator('[name=compareChange]').selectOption('Added');
      assert.equal(await p.locator('#differences article').count(),0);
      await audit(p,'Restore selection');
      p.once('dialog',d=>d.accept());
      await click('Restore selection');
      await p.locator('button.cue',{hasText:'First'}).waitFor();
      assert.deepEqual(errors,[]);
      console.log(channel,view,'OK');
    } catch(e) {
      console.log((await p.locator('body').innerText()).slice(-620),errors);
      throw e;
    }
  } finally { await browser.close(); }
})().catch(e=>{console.error(e.message);process.exitCode=1});
