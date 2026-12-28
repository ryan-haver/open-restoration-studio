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
      console.log(channel,view,'OK');
    } catch(e) {
      console.log((await p.locator('body').innerText()).slice(-620),errors);
      throw e;
    }
  } finally { await browser.close(); }
})().catch(e=>{console.error(e.message);process.exitCode=1});
