/* Use only a disposable workspace with the companion local test launcher. */
'use strict';
const { chromium } = require('playwright'),
  assert = require('node:assert/strict'),
  fs = require('node:fs'),
  path = require('node:path');
const [base, root, channel = 'chrome'] = process.argv.slice(2);
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
const run = async () => {
  const browser = await chromium.launch({
    channel,
    headless: true,
    args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'],
  });
  const errors = [],
    widths = [],
    events = [];
  const context = await browser.newContext({
    viewport: { width: 1420, height: 955 },
    acceptDownloads: true,
  });
  const p = await context.newPage();
  const watch = (page) => {
    page.setDefaultTimeout(45000);
    page.on('pageerror', (e) => errors.push(e.message.slice(0, 110)));
    page.on('dialog', (d) => d.accept());
    page.on('response', (r) => {
      if (r.status() >= 400) errors.push(r.status() + ' ' + new URL(r.url()).pathname);
    });
    page.on('request', (r) => {
      if (!r.url().startsWith(base + '/') && !r.url().startsWith('blob:')) errors.push('unexpected network');
    });
  };
  watch(p);
  const click = (name) => p.getByRole('button', { name, exact: true }).click();
  const show = (s) => p.locator(s).first().waitFor({ state: 'visible' });
  const load = async (name) => {
    await p.goto(base + '/');
    await show('[data-ready=true]');
    await p.screenshot({ path: path.join(root, name + '.png') });
  };
  const view = process.env.STUDIO_CASE_VIEW || 'Easy';
  const actions = [];
  const sizes = async (name) => {
    const observed = await p.locator('#view [aria-pressed=true]').getAttribute('value');
    assert.equal(observed, view.toLowerCase(), name);
    for (const width of [320, 390, 768, 1024, 1420]) {
      await p.setViewportSize({ width, height: 915 });
      const result = await p.evaluate(() => ({
        w: document.documentElement.scrollWidth,
        tags: [
          ...document.querySelectorAll(
            'main a,main h1,main button,dialog[open],input:not([hidden]),textarea,select',
          ),
        ]
          .filter(
            (a) =>
              a.offsetWidth > 1 && a.scrollWidth > a.clientWidth + 2 && !a.matches('input,select,textarea'),
          )
          .map((a) => a.tagName),
      }));
      if (name === 'pending-region') {
        for (const btn of await p.locator('#pendingBox button').all()) {
          assert(
            await btn.evaluate((b) => {
              const r = b.getBoundingClientRect();
              return (
                r.top >= 0 &&
                r.bottom <= innerHeight &&
                document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) === b
              );
            }),
            'Both box actions must be visible and reachable at ' + width,
          );
        }
      }
      if (!process.env.STUDIO_COMPACT_TESTS && (width === 390 || width === 1420))
        await p.screenshot({
          path: path.join(root, name + '-' + width + '.png'),
          fullPage: name !== 'pending-region',
        });
      assert.equal(result.w, width, name + ' page width');
      assert.deepEqual(result.tags, [], name + ' control overflow');
      widths.push([name, width]);
    }
    const policy = ['batch', 'episodes', 'recipe', 'hold', 'automated'].includes(name)
      ? 'automated' : ['start', 'restored-view', 'guide', 'project', 'library', 'backups', 'worker', 'disc-map'].includes(name)
        ? 'workspace' : 'manual';
    if (['ingest','language','signed-delivery','voice','recipe','hold','automated'].includes(name)) {
      const id = p.url().split('#episode/')[1].split('/')[0];
      const record = await (await p.request.get(base+'/v1/episodes/'+id)).json();
      assert.equal(record.draft.mode,policy,name);
    }
    actions.push([observed === 'easy' ? 'Easy' : 'Advanced', policy, name, 'passed']);
  };
  let testedRepair = false, testedFinding = false;
  const shotReport = async () => {
    const url = await p.getByRole('link', { name: 'Shot report', exact: true }).getAttribute('href');
    const response = await p.request.get(base + url);
    assert.equal(response.status(), 200);
    const report = await response.json();
    assert.equal(report.format, 'studio-shot-review-v1');
    assert.match(report.sourceSha256, /^[a-f0-9]{64}$/);
    assert.match(report.pictureSha256, /^[a-f0-9]{64}$/);
    return report;
  };
  const approvePicture = async (name) => {
    await show('[data-form=signPicture]');
    const sign = p.locator('[data-form=signPicture] button[type=submit]');
    assert(await sign.isDisabled(), 'An unreviewed comparison must hold approval');
    await click('Review shots');
    const reviewShot = p.locator('dialog[open] [data-form=resolveShot]');
    await show('[data-form=resolveShot]');
    let inspected = 0;
    while (await reviewShot.count()) {
      const current = await p.locator('[name=compareShot]').inputValue();
      if (++inspected > 25) throw Error('Review did not advance');
      await p.waitForFunction(() => !document.querySelector('[value=repair]').disabled);
      const finalPending = await p.locator('[name=compareShot] option').evaluateAll(
        (items) => items.filter((x) => x.textContent.includes('Unchecked')).length === 1,
      );
      if (!testedFinding) {
        const frame = (await p.locator('#frameStatus').textContent()).split(' ')[1];
        await click('Send frame to QC');
        assert.equal(await p.locator('[data-form=fileIssue] [name=frame]').inputValue(),frame);
        assert.match(await p.locator('[data-form=fileIssue] [name=note]').inputValue(),/shot /);
        await click('Close');
        await click('Review shots');
        await show('[data-form=resolveShot]');
        testedFinding = true;
        continue;
      }
      if (!testedRepair && finalPending) {
        await click('Inspect detail');
        await click('Zoom in');
        const detail=p.locator('#detailPanel');
        await detail.focus();
        const before=await detail.locator('output').textContent();
        await p.keyboard.press('ArrowRight');
        assert.notEqual(await detail.locator('output').textContent(),before);
        assert.equal(await p.locator('.detail-target:visible').count(),2);
        assert.equal(await detail.locator('canvas').evaluateAll(nodes=>nodes.every(c=>c.getContext('2d').getImageData(240,240,1,1).data[3]===255)),true);
        await sizes('detail');
        const point=(await detail.locator('output').textContent()).split('Source ')[1];
        await click('First');
        await show('#detailPanel');
        assert((await detail.locator('output').textContent()).endsWith(point));
        await click('Close detail');
        events.push('linked detail crops, keyboard pan and persistent position across frames');
        await reviewShot.locator('[name=name]').fill('Fixture review');
        await reviewShot.locator('[name=note]').fill('Check the distant figure again');
        await click('Needs repair');
        await p.waitForFunction(() => !document.body.hasAttribute('aria-busy') && !document.querySelector('dialog[open]'));
        await p.reload();
        await show('[data-form=signPicture]');
        assert(await sign.isDisabled(), 'Saved repair must hold approval across a reload');
        const held = await shotReport();
        assert.equal(held.approval, null);
        assert.equal(held.checks[current].verdict, 'repair');
        assert.equal(held.checks[current].note, 'Check the distant figure again');
        await click('Review shots');
        await show('[data-form=resolveShot]');
        assert.equal(await p.locator('[name=compareShot]').inputValue(), current);
        await p.getByText(/Check the distant figure again/).waitFor();
        testedRepair = true;
        events.push('unresolved repair holds approval across reload, exact shot report and resume');
        continue;
      }
      const markers = p.locator('#markers button:not(:text("Viewed"))');
      while (await markers.count()) {
        const count = await markers.count();
        await markers.first().click();
        await p.waitForFunction((n) => [...document.querySelectorAll('#markers button')].filter((x) => !x.textContent.includes('Viewed')).length < n, count);
      }
      await reviewShot.locator('[name=name]').fill('Fixture review');
      await reviewShot.locator('[name=note]').fill('Synthetic frame pair only');
      await reviewShot.locator('[name=checked]').check();
      await click('Checked & next');
      await p.waitForFunction((previous) => !document.body.hasAttribute('aria-busy') && (document.querySelector('dialog[open] [name=compareShot]')?.value !== previous), current);
    }
    assert(inspected > 0);
    await p.waitForFunction(() => !document.querySelector('[data-form=signPicture] button[type=submit]').disabled);
    const report = await shotReport();
    assert.equal(Object.keys(report.checks).length, report.comparison.rows.length);
    for (const row of report.comparison.rows) {
      const check = report.checks[row.shot];
      assert.equal(check.job, report.comparison.job);
      assert.equal(check.verdict, 'checked');
      assert.deepEqual(check.seen, [...new Set(row.flags.map((i) => report.warnings[i].frame))].sort((a, b) => a - b));
    }
    await p.locator('[data-form=signPicture] [name=name]').fill('Fixture review');
    await p.locator('[data-form=signPicture] [name=note]').fill('Technical fixture only');
    await p.locator('[data-form=signPicture] [name=checked]').check();
    await click(name);
  };
  try {
    if (process.argv[5] === 'practice') {
      const desk = base + '/v1/desk';
      let requests = 0;
      await p.route(desk, route => {
        assert.equal(route.request().method(), 'GET');
        if (++requests === 1) return route.abort('failed');
        return route.fulfill({ status: 200, contentType: 'application/json', body: '{"projects":' });
      });
      await p.goto(base + '/');
      const retry = p.getByRole('button', { name: 'Retry connection' });
      await retry.waitFor({ state: 'visible' });
      assert(await retry.evaluate(node => node === document.activeElement));
      await retry.press('Enter');
      await p.getByRole('alert').filter({ hasText: 'incomplete reply' }).waitFor();
      assert.equal(requests, 2);
      await p.unroute(desk);
      await retry.click();
      await show('[data-ready=true]');
      assert(await p.locator('#alert').isHidden());
      events.push('recover initial disconnect and unreadable response by retrying the page');
    } else await load('home');
    if (process.argv[5] === 'practice') {
      await require('./practice-client.cjs')({p, root, base, events, sizes, click, show, approvePicture});
      assert.deepEqual(errors, []);
      console.log(channel, 'passed', widths.length, 'practice layouts', events.join(', '));
      return;
    }
    const audit = require('./accessibility.cjs');
    await click(view);
    await sizes('start');
    await audit(p, 'First use');
    const opposite = view === 'Easy' ? 'advanced' : 'easy';
    const alternate = p.locator('#view [value=' + opposite + ']');
    await alternate.focus();
    await p.keyboard.press('Enter');
    assert.equal(await alternate.getAttribute('aria-pressed'), 'true');
    await click(view);
    await p.reload();
    await show('[data-ready=true]');
    await sizes('restored-view');
    await audit(p, view + ' after reload');
    await p.getByRole('button', { name: 'Studio guide', exact: true }).focus();
    await p.keyboard.press('Enter');
    await show('dialog[open]');
    await p.locator('dialog .capabilities summary').focus();
    await p.keyboard.press('Space');
    assert.equal(await p.locator('dialog .capabilities').evaluate((el) => el.open), true);
    await sizes('guide');
    await p.keyboard.press('Escape');
    await p.locator('dialog[open]').waitFor({ state: 'detached' });
    assert.equal(await p.evaluate(() => document.activeElement.dataset.act), 'help');
    events.push('keyboard guide, capabilities and return focus');
    await click('＋ New project');
    await sizes('project');
    await audit(p, 'Project setup');
    await p.getByLabel('Project name').fill('Northern pass');
    await p.getByLabel('Spoken language').fill('Cantonese');
    const firstTitle = p.getByLabel('First episode or scene');
    await firstTitle.fill('   ');
    await click('Create project');
    await show('dialog .error');
    assert.equal((await (await p.request.get(base + '/v1/desk')).json()).projects.length, 0);
    await firstTitle.fill('Episode 1');
    await click('Create project');
    await show('#drop');
    await sizes('ingest');
    await audit(p, 'Media intake');
    const episodeUrl = p.url();
    await p.locator('.skip').focus();
    await p.keyboard.press('Enter');
    assert.equal(await p.evaluate(() => document.activeElement.id), 'main');
    assert.equal(p.url(), episodeUrl);
    await p.locator('#home').click();
    await show('#findProjects');
    await p.locator('#findProjects').fill('nothing matches');
    assert.equal(await p.locator('#projectGrid a:visible').count(), 0);
    await p.locator('#findProjects').fill('cantONEse');
    assert.equal(await p.locator('#projectGrid a:visible').count(), 1);
    await p.locator('#findProjects').fill('');
    await audit(p, 'Project library');
    await p.locator('.resume').click();
    await show('#drop');
    assert.equal(p.url(), episodeUrl);
    await p.keyboard.press('Control+k');
    await p.locator('#jumpQuery').fill('episode northern');
    await audit(p, 'Quick switch');
    await p.keyboard.press('Escape');
    await p.locator('dialog[open]').waitFor({state: 'detached'});
    assert.equal(p.url(), episodeUrl);
    await p.keyboard.press('Control+k');
    await p.locator('#jumpQuery').fill('episode northern');
    assert.equal(await p.locator('#jumpList a').count(), 1);
    await p.keyboard.press('ArrowDown');
    await p.keyboard.press('Enter');
    await p.locator('dialog[open]').waitFor({state: 'detached'});
    assert.equal(p.url(), episodeUrl);
    await p.locator('#jump').click();
    await p.locator('#jumpQuery').fill('Activity');
    await p.keyboard.press('Enter');
    await show('[data-act=workerCheck]');
    await audit(p, 'Activity');
    await p.locator('#jump').click();
    await p.locator('#jumpQuery').fill('episode northern');
    await p.keyboard.press('Enter');
    await show('#drop');
    events.push('layout preference, library search, resume and accessibility');
    await p.route(/\/upload\?.*transfer=finish/, (route) => route.abort(), { times: 1 });
    await p.locator('#pick').setInputFiles(path.join(root, 'example.mkv'));
    await p.getByText(/Check the episode or choose the same file to resume/).first().waitFor();
    await p.waitForFunction(() => !document.body.hasAttribute('aria-busy'));
    await p.locator('#pick').setInputFiles(path.join(root, 'example.mkv'));
    await click('Resume copy');
    events.push('resume interrupted original copy after final block');
    await click('Analyze source');
    await show('[name=confirmed]');
    await sizes('probe');
    await p.locator('[name=confirmed]').check();
    await p.locator('summary',{hasText:'Change program or audio'}).click();
    await p.locator('[name=audio]').selectOption('1');
    await click('Build lossless reference');
    await p.getByText(/Program or soundtrack changed/).first().waitFor();
    assert.equal(await p.locator('[name=audio]').inputValue(),'1');
    await click('Analyze source');
    await p.waitForFunction(() =>
      !document.body.hasAttribute('aria-busy') &&
      document.querySelector('[name=audio]')?.value === '1' &&
      document.querySelector('[name=confirmed]')?.checked === false);
    await p.locator('[name=confirmed]').check();
    await click('Build lossless reference');
    await p.getByRole('link', { name: 'Continue to picture' }).click();
    await click('Edit shots');
    await p.waitForFunction(() => document.querySelector('.artboard img')?.naturalWidth === 320);
    await p.locator('[name=at]').fill('20');
    await click('Show frame');
    const saveShots = p.locator('[data-act=saveShots]');
    const shotDirty = () => p.locator('dialog[open]').getAttribute('data-dirty');
    const pending = p.locator('#pendingBox');
    await p.waitForFunction(() => document.querySelector('.artboard img')?.naturalWidth === 320);
    assert.equal(await shotDirty(), null);
    assert(await saveShots.isDisabled());
    await p.locator('#boxmark').scrollIntoViewIfNeeded();
    const area = await p.locator('#boxmark').boundingBox();
    await p.mouse.move(area.x + 20, area.y + 15);
    await p.mouse.down();
    await p.mouse.move(area.x + 70, area.y + 80, { steps: 8 });
    await p.mouse.up();
    await pending.waitFor();
    assert(Number(await p.locator('#rubber').getAttribute('width')) > 1);
    assert.equal(await shotDirty(), 'yes');
    assert((await saveShots.isHidden()) && (await saveShots.isDisabled()));
    for (const s of ['[data-act=splitShot]', '[name=at]', '[name=currentShot]', '[data-act=detect]'])
      assert(await p.locator(s).isDisabled());
    await click('Clear box');
    assert.equal(await shotDirty(), null);
    assert(await saveShots.isDisabled());
    await click('Split here');
    assert.equal(await shotDirty(), 'yes');
    assert(await saveShots.isEnabled());
    await p.locator('[name=x]').fill('23');
    await p.locator('[name=w]').fill('41');
    await pending.waitFor();
    await sizes('pending-region');
    assert.equal(await p.locator('#rubber').getAttribute('x'), '23');
    assert.equal(await p.locator('#rubber').getAttribute('width'), '41');
    await click('Clear box');
    assert.equal(await shotDirty(), 'yes');
    assert(await saveShots.isEnabled());
    await p.locator('[name=x]').fill('23');
    await pending.getByRole('button', { name: 'Protect region' }).press('Enter');
    await pending.waitFor({ state: 'hidden' });
    assert(await saveShots.isEnabled());
    await p.locator('[name=currentShot]').selectOption('0');
    await p.locator('[name=currentShot]').selectOption('1');
    await p.getByText(/Face · 23, 0/).waitFor();
    await sizes('shots');
    await click('Save shot decisions');
    await p
      .getByText(/2 saved shots · 1 protected region · 0 suggested cuts/)
      .first()
      .waitFor();
    await click('Edit shots');
    await p.locator('[name=currentShot]').selectOption('1');
    await p.getByText(/Face · 23, 0/).waitFor();
    await p.locator('[name=shape]').selectOption('polygon');
    await p.locator('[name=vertices]').fill('10,10 24,10 10,24');
    await p.locator('[name=retain]').fill('75');
    await p.locator('#shapeDraft polygon').waitFor({ state: 'attached' });
    await p.locator('[name=area]').fill('Second box');
    assert(await p.locator('[data-act=unprotect]').isDisabled());
    assert(await p.locator('[data-act=trackRegion]').isDisabled());
    await pending.getByRole('button', { name: 'Clear box' }).press('Space');
    await pending.waitFor({ state: 'hidden' });
    await p.getByText(/Face · 23, 0/).waitFor();
    assert.equal(await shotDirty(), null);
    assert(await saveShots.isDisabled());
    await p.locator('[name=shape]').selectOption('polygon');
    await p.locator('[name=vertices]').fill('10,10 24,10 10,24');
    await pending.getByRole('button', {name:'Protect region'}).click();
    await click('+1 frame');
    await click('+1 frame');
    await p.locator('[name=targetRegion]').selectOption('r1');
    await p.locator('[name=deform]').check();
    assert.equal(await p.locator('[name=vertices]').inputValue(),'10,10 24,10 10,24');
    await p.locator('[name=vertices]').fill('10,10 24,10 20,24');
    await pending.getByRole('button', {name:'Protect region'}).click();
    await click('−1 frame');
    await p.locator('[name=targetRegion]').selectOption('r1');
    await p.locator('[name=deform]').check();
    assert.equal(await p.locator('[name=vertices]').inputValue(),'10,10 24,10 15,24');
    await pending.getByRole('button', {name:'Clear box'}).click();
    await p.locator('[data-act=unprotect]').nth(1).click();
    await click('−1 frame');
    assert.equal(await shotDirty(), null);
    events.push('keyed polygon midpoint and removal');
    // Supply a moving textured square followed by an occlusion. The actual
    // reference and the saved protection must survive both review and discard.
    const samples = await p.evaluate(() => {
      const canvas = document.createElement('canvas');
      const view = document.querySelector('#boxmark').viewBox.baseVal;
      canvas.width = view.width;
      canvas.height = view.height;
      const ctx = canvas.getContext('2d');
      return [23, 25, 27, null].map(left => {
        ctx.fillStyle = 'black';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        if (left !== null) {
          for (let y = 0; y < 36; y++)
            for (let x = 0; x < 36; x++) {
              const v = 40 + ((x * 123 + y * 41 + x * y * 13) % 155);
              ctx.fillStyle = 'rgb(' + [v, v, v].join(',') + ')';
              ctx.fillRect(left + x, y, 1, 1);
            }
        }
        return canvas.toDataURL().split(',')[1];
      });
    });
    const mask = '**/v1/frames/*/*.png';
    await p.route(mask, route => {
      const n = Number(route.request().url().split('/').at(-1).split('.')[0]);
      return route.fulfill({ contentType: 'image/png', body: Buffer.from(samples[n - 20] || samples[3], 'base64') });
    });
    await click('Track from 20');
    await show('#trackPreview');
    assert.match(await p.locator('#trackStatus').innerText(), /hidden at frame 23/);
    await click('Return without adding keys');
    assert.equal(await shotDirty(), null);
    await click('Track from 20');
    await click('Next estimate');
    assert.equal(await p.locator('#trackFields [name=x]').inputValue(), '27');
    await click('Previous estimate');
    await p.locator('#trackFields [name=x]').fill('24');
    await click('Add through frame 21');
    await p.unroute(mask);
    await p.getByText(/Face · 23, 0.*keys 20, 21$/).waitFor();
    assert.equal(await p.locator('#boxmark rect').first().getAttribute('x'), '24');
    assert(await saveShots.isEnabled());
    await click('Close');
    await click('Edit shots');
    await p.locator('[name=currentShot]').selectOption('1');
    await p.getByText(/Face · 23, 0.*keys 20$/).waitFor();
    assert.equal(await shotDirty(), null);
    events.push('tracked motion, stopped at occlusion, corrected and staged a prefix, discarded without saving');
    await click('Close');
    events.push(
      'navigation unchanged, pending box blocks save, typed and dragged areas, clear retains cuts, region survives reopen',
    );
    await click('Create sample');
    await show('a[href^="/review/"]');
    await click('Inspect at 100%');
    await p.waitForFunction(
      () =>
        [...document.querySelectorAll('.pixels img')].length === 2 &&
        [...document.querySelectorAll('.pixels img')].every((el) => el.naturalWidth > 0),
    );
    await sizes('pixels');
    await click('Close');
    await sizes('treatment');
    const review = await Promise.all([
      p.waitForEvent('popup'),
      p.getByRole('link', { name: 'Compare pictures' }).click(),
    ]).then(([page]) => page);
    watch(review);
    await review.waitForFunction(
      () => document.body.dataset.ready === 'true' && document.querySelector('#film').readyState >= 2,
    );
    await review.locator('#compare').click();
    assert.match(await review.locator('#cutTitle').innerText(), /Episode 1/);
    await review.screenshot({ path: path.join(root, 'compare.png') });
    const first = new URL(review.url()).pathname;
    await review.close();
    const catalog = async (u) => await (await p.request.get(base + u + 'api/catalog')).json();
    const notes = async (u) => await (await p.request.get(base + u + 'api/notes')).json();
    const a = await catalog(first);
    const post = (u, rev) =>
      p.request.post(base + u + 'api/notes', {
        headers: { Origin: base, 'X-Review-Revision': rev },
        data: [{ key: a.items[0].key, frame: a.items[0].start, text: 'One edition' }],
      });
    assert.equal((await post(first, a.revision)).status(), 201);
    await approvePicture('Approve sample');
    assert(testedRepair);
    await show('[data-act=run][data-id=render]');
    await p.waitForFunction(() => !document.body.hasAttribute('aria-busy'));
    const size = p.locator('[data-form=recipe] [name=size]');
    const savedSize = await size.inputValue();
    const changedSize = savedSize === '1080' ? '720' : '1080';
    await size.selectOption(changedSize);
    await click('Render picture');
    await p.getByText(/Picture settings changed/).first().waitFor();
    assert.equal(await size.inputValue(),changedSize);
    await size.selectOption(savedSize);
    await click('Render picture');
    await p.waitForFunction(
      (path) =>
        document.querySelector('a[href^="/review/"]')?.pathname &&
        document.querySelector('a[href^="/review/"]').pathname !== path,
      first,
    );
    const second = await p.locator('a[href^="/review/"]').first().getAttribute('href');
    const b = await catalog(second);
    assert.notEqual(a.revision, b.revision);
    assert.equal((await post(second, a.revision)).status(), 409);
    assert.equal((await notes(first)).length, 1);
    assert.equal((await notes(second)).length, 0);
    events.push('immutable reviews with separate ledgers', 'shot split, protection and full-size inspection');
    await approvePicture('Approve picture');
    await p.getByRole('link', { name: 'Continue to English' }).click();
    await show('#waveform');
    await p.locator('#waveform').press('Home');
    await p.waitForFunction(() => !document.querySelector('#timeline').seeking);
    await p.locator('#waveform').press('ArrowRight');
    await p.waitForFunction(() => document.querySelector('#time').textContent.includes('2 / 75'));
    await click('Mark in');
    await click('+1 frame');
    await p.waitForFunction(() => document.querySelector('#time').textContent.includes('3 / 75'));
    await click('Mark out');
    await click('Add subtitle');
    assert.equal(await p.locator('input[name=start]').inputValue(), '40');
    assert.equal(await p.locator('input[name=end]').inputValue(), '80');
    await click('Close');
    await p.locator('#subtitleFile').setInputFiles({
      name: 'rough.srt',
      mimeType: 'text/plain',
      buffer: Buffer.from('1\n00:00:00,200 --> 00:00:02,190\nTwo lines of text.\n', 'utf8'),
    });
    await click('Use SRT');
    await show('button.cue');

    await show('[data-act=selectReview]');
    await p.locator('button.cue').first().click();
    await p.locator('[name=speaker]').fill('Edited');
    await click('Save subtitle');
    await p.locator('#reviewReference').waitFor({ state: 'detached' });
    await p.locator('summary', { hasText: 'Original files' }).click();
    await click('Use SRT');
    await show('[data-act=selectReview]');
    const reviewItem = {
      key: 'A1',
      title: 'Sample <input id="catalog-tag">',
      start: 0,
      stop: 75,
      pts: 0,
      duration: 3000,
      aspect: [4, 3],
      fps: [25, 1],
      rows: [
        {
          id: 'L1',
          en: 'Two lines of text.',
          zh: '试验台词。',
          who: 'Scout',
          role: 'Visitor',
          style: 'Dialogue',
          chapter: 'Opening',
          in: 200,
          out: 2190,
        },
      ],
    };
    const imported = [];
    p.on('request', (request) => {
      if (request.method() === 'POST' && new URL(request.url()).pathname.endsWith('/action')) {
        const payload = request.postDataJSON();
        if (payload.action === 'previewNotes' || payload.action === 'reviewNotes') imported.push(payload);
      }
    });
    const showCatalog = async (items) => {
      await p.locator('#reviewReference').setInputFiles({
        name: 'catalog.json',
        mimeType: 'application/json',
        buffer: Buffer.from(
          JSON.stringify({
            catalog: { id: 'review', items },
            privateOutsideNotes: 'UNRELATED_CONTENT',
          }),
        ),
      });
    };
    await showCatalog([{ ...reviewItem, pts: 1 }]);
    await p.getByText(/No matching cut/).waitFor();
    await showCatalog([reviewItem, { ...reviewItem, key: 'Other' }]);
    await p.getByText(/Several cuts match/).waitFor();
    await showCatalog([
      {
        ...reviewItem,
        rows: [{ ...reviewItem.rows[0], chapter: ['UNRELATED_CONTENT'] }],
      },
    ]);
    await p.getByText(/Invalid speaker notes/).waitFor();
    assert.equal(imported.length, 0);
    const selected = [
      { ...reviewItem, assets: ['UNRELATED_CONTENT'] },
      { ...reviewItem, key: 'B', pts: 100, title: 'UNRELATED_CONTENT' },
      { ...reviewItem, key: 'Z', start: -1, stop: 74, title: 'UNRELATED_CONTENT' },
      { ...reviewItem, key: 'Y', start: '0', stop: '75', title: 'UNRELATED_CONTENT' },
    ];
    await showCatalog(selected);
    await show('form[data-form=applyNotes]');
    assert.equal(await p.locator('#catalog-tag').count(), 0);
    await p.getByText(/1 matching cue ·/).waitFor();
    await sizes('speaker-notes');
    await click('Close');
    assert.equal(imported.length, 1);
    await showCatalog(selected);
    await p.locator('form[data-form=applyNotes] input[name=checked]').check();
    await click('Add notes to draft');
    await p.locator('[data-form=applyNotes]').waitFor({ state: 'hidden' });
    assert.deepEqual(
      imported.map((x) => x.action),
      ['previewNotes', 'previewNotes', 'reviewNotes'],
    );
    assert(!JSON.stringify(imported).includes('UNRELATED_CONTENT'));
    await p.locator('#reviewReference').waitFor({ state: 'detached' });
    events.push(
      'catalog preview cancelled, malformed, mismatched and ambiguous catalogs refused, only selected notes submitted, original English and cue time preserved',
    );

    await p.locator('button.cue').first().click();
    assert.equal(await p.locator('[name=speaker]').inputValue(), 'Scout');
    assert.equal(await p.locator('[name=source]').inputValue(), '试验台词。');
    assert.equal(await p.locator('[name=en]').inputValue(), 'Two lines of text.');
    assert.equal(await p.locator('[name=start]').inputValue(), '200');
    assert.equal(await p.locator('[name=end]').inputValue(), '2190');
    await p.locator('textarea[name=en]').evaluate((x) => x.setSelectionRange(9, 9));
    await click('Split cue');
    await p.locator('button.cue').nth(1).waitFor();
    await p.locator('button.cue').first().click();
    await p.locator('dialog summary', { hasText: 'Source, meaning' }).click();
    await p.locator('[name=dub]').fill('Custom wording');
    await click('Merge next');
    await p.getByText(/Only one cue has custom/).waitFor();
    await p.locator('[name=dub]').fill('');
    await click('Merge next');
    await p.waitForFunction(
      () =>
        !document.body.hasAttribute('aria-busy') &&
        document.querySelectorAll('button.cue').length === 1 &&
        !document.querySelector('dialog').open,
    );
    await p.locator('button.cue').first().click();
    assert.equal(await p.locator('textarea[name=en]').inputValue(), 'Two lines\nof text.');
    assert.equal(await p.locator('[name=direction]').inputValue(), 'Section · Opening');
    assert.equal(await p.locator('[name=source]').inputValue(), '试验台词。');
    await p.locator('textarea[name=en]').evaluate((x) => x.setSelectionRange(9, 9));
    await click('Split cue');
    await p.locator('button.cue').nth(1).click();
    await p.locator('[name=en]').fill('Two lines');
    await p.locator('dialog summary', { hasText: 'Source, meaning' }).click();
    await p.locator('[name=source]').fill('试验台词。');
    await p.locator('[name=direction]').fill('Softer');
    await click('Save subtitle');
    await p.waitForFunction(
      () =>
        !document.body.hasAttribute('aria-busy') &&
        document.querySelectorAll('button.cue')[1]?.textContent.trim() === 'Two lines',
    );
    await p.locator('button.cue').first().click();
    await click('Merge next');
    await p.waitForFunction(
      () =>
        !document.body.hasAttribute('aria-busy') &&
        document.querySelectorAll('button.cue').length === 1 &&
        !document.querySelector('dialog').open,
    );
    await p.locator('button.cue').first().click();
    assert.equal(await p.locator('[name=en]').inputValue(), 'Two lines\nTwo lines');
    assert.equal(await p.locator('[name=source]').inputValue(), '试验台词。\n试验台词。');
    assert.equal(await p.locator('[name=direction]').inputValue(), 'Section · Opening\nSofter');
    events.push('repeated dialogue and distinct direction notes preserved');
    await p.locator('dialog summary', { hasText: 'Source, meaning' }).click();
    await p.locator('[name=source]').fill('试验台词。');
    await p.locator('[name=direction]').fill('Section · Opening');
    await p.locator('[name=uncertain]').uncheck();
    events.push(
      'waveform and frame marks, original SRT import, split and merge preserved one direction and source line',
    );
    await p.locator('input[name=start]').fill('200');
    await p.locator('input[name=end]').fill('2190');
    await p.locator('textarea[name=en]').fill('A line from the\nmanual test.');
    await p.locator('[name=speaker]').fill('Scout');
    await click('Keep draft');
    await show('[data-act=restoreCue]');
    await p.locator('button.cue').first().click();
    await p.locator('textarea[name=en]').fill('Do not replace my other draft');
    await click('Close');
    await show('[data-act=restoreCue]');
    const collaborator = await context.newPage();
    watch(collaborator);
    await collaborator.goto(p.url());
    await collaborator.locator('button.cue').first().click();
    await collaborator.locator('textarea[name=en]').fill('Different wording');
    await collaborator.locator('dialog summary', {hasText:'Source, meaning'}).click();
    await collaborator.locator('[name=meaning]').fill('Independent decision');
    await collaborator.getByRole('button',{name:'Save subtitle',exact:true}).click();
    await collaborator.getByText('Different wording',{exact:true}).first().waitFor();
    await collaborator.close();
    await p.reload();
    await click('Recover draft');
    await show('[data-form=compareDraft]');
    await audit(p, 'Recovered draft comparison');
    await p.locator('input[name=en][value=draft]').check();
    await click('Review combined subtitle');
    assert.equal(await p.locator('[name=meaning]').inputValue(), 'Independent decision');
    assert.equal(await p.locator('textarea[name=en]').inputValue(), 'A line from the\nmanual test.');
    assert.equal(await p.locator('[name=uncertain]').isChecked(), true);
    await p.locator('[name=uncertain]').uncheck();
    events.push('two-tab field conflict reviewed, independent meaning preserved');
    assert.equal(await p.locator('[name=speaker]').inputValue(), 'Scout');
    events.push('unsaved line survived tab reload with metadata, explicit recovery');
    await click('Save subtitle');
    await show('.cue');
    await sizes('language');
    await click('Prepare English review');
    await show('[data-form="signLanguage"]');
    const u = await p.locator('a[href^="/review/"]').first().getAttribute('href'),
      lang = await catalog(u);
    const item = lang.items[0];
    const proposal = await p.request.post(base + u + 'api/notes', {
      headers: { Origin: base, 'X-Review-Revision': lang.revision },
      data: [
        {
          key: item.key,
          frame: item.start,
          kind: 'subtitle',
          cue: item.key + '-0001',
          text: 'Text only',
          proposal: {
            en: 'Proposed revision.',
            in: 1,
            out: 29,
            fields: ['en'],
          },
        },
      ],
    });
    assert.equal(proposal.status(), 201);
    await click('Read proposals');
    await click('Open as edit');
    assert.equal(await p.locator('textarea[name=en]').inputValue(), 'Proposed revision.');
    assert.equal(await p.locator('input[name=start]').inputValue(), '200');
    assert.equal(await p.locator('input[name=end]').inputValue(), '2190');
    await click('Close');
    await p.locator('dialog').waitFor({ state: 'hidden' });
    assert.match(await p.locator('button.cue').innerText(), /manual test/);
    events.push('proposal preview kept unedited off-grid milliseconds, closing preserved working draft');
    await p.getByLabel('Bilingual reviewer').fill('Fixture reviewer');
    await p
      .locator('[data-form=signLanguage] [name=note]')
      .fill('Synthetic recording. Subtitle fixture only.');
    await p.locator('[data-form=signLanguage] [name=checked]').check();
    await click('Approve English');
    await require('./dialogue-client.cjs')({
      p,
      base,
      root,
      events,
      sizes,
      click,
      show,
    });
    await p.getByRole('link', { name: 'Delivery', exact: true }).click();
    await click('Stage and verify MKV');
    await show('[data-form="approve"]');
    await sizes('delivery');
    const packageLink = p.getByRole('link', { name: 'Save delivery ZIP', exact: true });
    assert.equal(await packageLink.count(), 0);
    await p.getByLabel('Reviewer name').fill('Fixture check');
    await p.locator('[name=playback]').fill('Browser fixture and independent FFmpeg decoder, test only');
    await p.locator('[name=compared]').check();
    await p.locator('[name=rights]').check();
    await p.locator('[name=checked]').check();
    await click('Approve this version');
    const saved = await Promise.all([
      p.waitForEvent('download'),
      p.getByRole('link', { name: 'Save approved MKV' }).click(),
    ]).then((x) => x[0]);
    assert.match(saved.suggestedFilename(), /^approved-/);
    await saved.saveAs(path.join(root, 'checked.mkv'));
    const url = await packageLink.getAttribute('href');
    const pinned = await p.locator('#packageDigest').textContent();
    assert.match(pinned, /^[0-9a-f]{64}$/);
    const [zip] = await Promise.all([p.waitForEvent('download'), packageLink.click()]);
    assert.match(zip.suggestedFilename(), /^delivery-[0-9a-f]{12}\.zip$/);
    await zip.saveAs(path.join(root, 'delivery.zip'));
    fs.writeFileSync(path.join(root, 'manifest.sha256'), pinned + '\n', { flag: 'wx' });
    await p.getByText('Make another format', { exact: true }).click();
    assert.equal(await p.locator('[data-form=convert] option').count(), 6);
    await click('Queue conversion');
    const converted = p.getByRole('link', { name: 'Download converted ZIP' });
    await converted.waitFor();
    const convertedUrl = await converted.getAttribute('href');
    const zipResponse = await p.request.get(base + convertedUrl);
    assert.equal(zipResponse.status(), 200);
    assert.equal((await zipResponse.body()).readUInt32LE(0), 0x04034b50);
    const reportUrl = await p.getByRole('link', { name: 'Conversion report' }).getAttribute('href');
    const receipt = await (await p.request.get(base + reportUrl)).json();
    assert.equal(receipt.inputManifest, pinned);
    assert.equal(receipt.profile, 'screening');
    assert.equal(receipt.approved, false);
    assert(receipt.files['picture.mp4'] && receipt.files['english.srt']);
    assert.equal(await packageLink.getAttribute('href'), url);
    await sizes('signed-delivery');
    events.push('manual with typed English and approval', 'approved delivery ZIP with separate digest');
    await p.getByRole('link', { name: 'English', exact: true }).click();
    await p.locator('button.cue').first().click();
    assert.equal(await p.locator('textarea[name=en]').inputValue(), 'A line from the\nmanual test.');
    await p.locator('textarea[name=en]').fill('Edited line');
    await click('Save subtitle');
    await p.getByText('Edited line', { exact: false }).first().waitFor();
    await p.getByRole('link', { name: 'Delivery', exact: true }).click();
    await p.getByText('Review and approve the English cues first').waitFor();
    assert.equal(await p.getByText('Save approved MKV').count(), 0);
    assert.equal(await packageLink.count(), 0);
    assert.equal((await p.request.get(base + url)).status(), 409);
    assert.equal((await p.request.get(base + convertedUrl)).status(), 409);
    assert.equal((await p.request.get(base + reportUrl)).status(), 409);
    events.push('upstream edit clears release and revokes the old package URL');
    await p.getByRole('link', { name: 'Projects', exact: true }).first().click();
    await sizes('library');
    await require('./flow-client.cjs')({
      p,
      base,
      root,
      events,
      sizes,
      click,
      show,
      approvePicture,
    });
    assert.deepEqual(errors, []);
    console.log(channel, 'passed', widths.length, 'layouts', events.join(', '));
  } catch (e) {
    await p.screenshot({ path: path.join(root, 'failure.png'), fullPage: true }).catch(() => {});
    console.log(
      'Failure',
      String(e.stack || e).slice(0, 650),
      errors,
      process.argv[5] === 'practice' ? (await p.locator('main').innerText().catch(() => '')).slice(0, 540) : '',
      await p
        .locator('#alert')
        .textContent()
        .catch(() => ''),
    );
    throw e;
  } finally {
    fs.writeFileSync(
      path.join(root, 'browser.json'),
      JSON.stringify({
        channel,
        version: browser.version(),
        events,
        actions,
        widths,
        errors,
      }),
    );
    await browser.close();
  }
};
run().catch(() => (process.exitCode = 1));
