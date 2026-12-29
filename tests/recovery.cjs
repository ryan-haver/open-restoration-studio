// Use only against the three isolated servers created by acceptance.py.
'use strict';
const { chromium } = require('playwright');
const fs = require('node:fs'),
  path = require('node:path'),
  assert = require('node:assert/strict');
const channel = process.argv[2];
const origins = ['STUDIO_URL', 'STUDIO_EMPTY_URL', 'STUDIO_EDITION_URL'].map((k) => process.env[k]);
assert(['chrome', 'msedge'].includes(channel));
assert(origins.every((u) => /^http:\/\/127\.0\.0\.1:\d+$/.test(u)) && new Set(origins).size === 3);
const issues = [],
  report = { channel, issues };
async function named(page, view) {
  const problems = await page.evaluate(() => {
    const visible = Array.from(
      document.querySelectorAll('input,select,textarea,button,[role=slider]'),
    ).filter((t) => t.getClientRects().length);
    return visible
      .filter(
        (elem) =>
          !(
            elem.getAttribute('aria-label') ||
            elem.getAttribute('aria-labelledby') ||
            elem.textContent.trim() ||
            elem.title ||
            elem.labels?.[0]?.textContent.trim()
          ),
      )
      .map((t) => t.id || t.tagName);
  });
  assert.deepEqual(problems, [], view);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  if (overflow > 1) {
    const bounds = await page.evaluate(() => Array.from(document.querySelectorAll('body *'))
      .filter((e) => e.getBoundingClientRect().right > innerWidth + 1)
      .slice(0, 6).map((e) => [e.id || e.tagName, Math.ceil(e.getBoundingClientRect().right)]));
    assert.fail(view + ' overflows by ' + overflow + ' ' + JSON.stringify(bounds));
  }
}
async function download(page, fn) {
  const file = page.waitForEvent('download');
  await fn();
  const d = await file;
  return {
    name: d.suggestedFilename(),
    mimeType: 'application/octet-stream',
    buffer: fs.readFileSync(await d.path()),
  };
}
const button = (p, name) => p.getByRole('button', { name, exact: true });
async function open(browser, base, denyPreferences = false) {
  const page = await browser.newPage({ viewport: { width: 1270, height: 812 } });
  if (denyPreferences) await page.addInitScript(() => {
    Object.defineProperty(window, 'localStorage', {
      get() { throw new DOMException('Browser storage disabled', 'SecurityError'); },
    });
  });
  page.setDefaultTimeout(10000);
  page.on('pageerror', (e) => issues.push(e.message.slice(0, 120)));
  await page.goto(base + '/#cut=E001&f=27&panel=audio');
  await page.waitForFunction(
    () =>
      document.body.dataset.ready === 'true' &&
      document.getElementById('film').readyState >= 2 &&
      document.getElementById('cueTake')?.textContent.includes('E001-0001'),
  );
  return page;
}
async function exportPanel(page) {
  await page.locator('#export').click();
  await button(page, 'Audio takes and mix').click();
}
async function restoreAudio(page, files, allow = false, reason = null) {
  await exportPanel(page);
  await button(page, 'Restore audio').click();
  await named(page, 'Restore audio');
  await page.locator('#content input[type=file]').setInputFiles(files);
  if (allow) await page.locator('#content input[type=checkbox]').check();
  await page.locator('#content .primary').click();
  if (reason) {
    await page.locator('#content').getByText(reason).waitFor();
    await page.locator('#close').click();
  } else await page.locator('#modal').waitFor({ state: 'hidden' });
}
async function status(page) {
  return await page.evaluate(async () => {
    const { records, voiceStem } = await import('./audio-tools.js');
    const { revision } = await (await fetch('/api/catalog')).json();
    const rows = await records(revision + '/E001', 'list');
    const digest = async (file) =>
      Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', await file.arrayBuffer()))).join(',');
    const tracks = [];
    for (const t of rows)
      tracks.push({
        id: t.id,
        name: t.name,
        gain: t.gain,
        offset: t.offset,
        selected: t.enabled,
        cue: t.cue,
        kind: t.kind,
        actor: t.actor,
        sha: await digest(t.blob),
      });
    const active = rows.filter((t) => t.enabled);
    if (!active.length) return { tracks };
    const stem = await voiceStem(active, 4000);
    const samples = new Int16Array(await stem.arrayBuffer(), 44);
    return {
      tracks,
      sha: await digest(stem),
      onset: samples.findIndex((n) => Math.abs(n) > 100),
      samples: samples.length,
    };
  });
}
async function restoreNotes(page, file, allow = false) {
  await page.locator('#export').click();
  await button(page, 'Import notes').click();
  await named(page, 'Import notes');
  await page.locator('#content input[type=file]').setInputFiles(file);
  if (allow) await page.locator('#content input[type=checkbox]').check();
  await page.locator('#content .primary').click();
  await page.locator('#modal').waitFor({ state: 'hidden' });
}
(async () => {
  const browser = await chromium.launch({
    channel,
    headless: true,
    args: ['--mute-audio', '--disable-background-networking', '--autoplay-policy=no-user-gesture-required'],
  });
  try {
    const denied = await open(browser, origins[0], true);
    await denied.click('[data-panel=notes]');
    await denied.click('#author');
    await denied.getByLabel('Name on new notes').fill('Guest reviewer');
    await button(denied, 'Save name').click();
    assert.match(await denied.locator('#author').innerText(), /Guest reviewer/);
    await denied.close();
    const source = await open(browser, origins[0]);
    const audit = require('./accessibility.cjs');
    for (const view of ['Easy', 'Advanced']) {
      await button(source, view).click();
      for (const panel of ['picture', 'audio', 'notes', 'subs']) {
        await source.locator('[data-panel=' + panel + ']').click();
        await audit(source, view + ' ' + panel);
      }
    }
    report.actions = [];
    for (const view of ['Easy', 'Advanced']) {
      const page = await open(browser, origins[0]);
      const otherView = view === 'Easy' ? 'Advanced' : 'Easy';
      await button(page, view).click();
      await page.locator('[data-panel=subs]').click();
      const seek = page.locator('#seek');
      const frame = async (value) => assert.equal(await seek.inputValue(), String(value));
      await frame(27);
      await page.locator('#prevCue').click();
      await frame(26);
      await page.locator('#repeatCue').click();
      await button(page, 'Stop loop').click();
      await seek.press('Home');
      await page.locator('#nextCue').click();
      await frame(26);
      report.actions.push([view, 'manual', 'navigate and loop', 'passed']);
      await page.locator('#help').click();
      await page.getByLabel('Enable character shortcuts').uncheck();
      await page.keyboard.press('Escape');
      await page.keyboard.press('[');
      await frame(26);
      await page.setViewportSize({ width: 320, height: 740 });
      await page.locator('#search').fill('Sample');
      assert.equal(await page.locator('#cues [data-cue]').count(), 2);
      for (const id of ['prevCue', 'repeatCue', 'nextCue'])
        assert(await page.locator('#' + id).isVisible(), view + ' visible ' + id);
      const press = async (id) => {
        await page.locator('#' + id).focus();
        await page.keyboard.press('Enter');
      };
      await press('nextCue');
      await frame(75);
      await press('nextCue');
      await page.getByText('No later matching cue.', { exact: true }).first().waitFor();
      await frame(75);
      await press('prevCue');
      await frame(26);
      await press('prevCue');
      await frame(26);
      report.actions.push([view, 'manual', 'filtered keyboard boundaries', 'passed']);
      await press('repeatCue');
      await button(page, otherView).click();
      await button(page, 'Stop loop').click();
      await button(page, view).click();
      assert.equal(await page.locator('#repeatCue').innerText(), 'Loop cue');
      assert.equal(await page.locator('#search').inputValue(), 'Sample');
      assert.match(page.url(), /cut=E001/);
      report.actions.push([view, 'manual', 'switch while looping', 'passed']);
      await page.context().close();
    }
    await button(source, 'Easy').click();
    await source.locator('[data-panel=audio]').click();
    report.version = browser.version();
    const noteHistory = await source.evaluate(async () => {
      const cat = await (await fetch('/api/catalog')).json();
      if (
        cat.name !== 'Audit' ||
        cat.items.length !== 1 ||
        cat.items[0].key !== 'E001' ||
        cat.items[0].duration !== 4000
      )
        throw Error('Expected a generated test signal.');
      const post = async (path, payload) => {
        const r = await fetch(path, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Review-Revision': cat.revision },
          body: JSON.stringify(payload),
        });
        if (!r.ok) throw Error('Failed to seed test ledger');
        return r.json();
      };
      const row = {
        key: 'E001',
        kind: 'audio',
        text: 'Sample',
        author: 'Test',
        frame: 27,
        variant: 'a',
        cue: 'E001-0001',
        mix: 'Same name',
      };
      const first = await post('/api/notes', [
        { ...row, mixId: 'mix-a' },
        { ...row, mixId: 'mix-b' },
      ]);
      for (let k = 0; k < 3; k++)
        await post(
          '/api/notes',
          Array.from({ length: 200 }, (_, i) => ({ ...row, text: String(k * 200 + i) })),
        );
      await post('/api/notes/' + first[0].id, { rev: 1, state: 'resolved', author: 'Checker' });
      return (await fetch('/api/notes?history=1')).json();
    });
    assert.equal(noteHistory.length, 603);
    await source.locator('#export').focus();
    await source.keyboard.press('Space');
    assert(await source.locator('#menu').isVisible());
    await source.keyboard.press('ArrowDown');
    await source.keyboard.press('ArrowUp');
    const jsonFile = await download(source, () => source.keyboard.press('Enter'));
    assert.deepEqual(JSON.parse(jsonFile.buffer).history, noteHistory);
    await named(source, 'Audio panel');
    const tone = Buffer.from(
      await source.evaluate(async () => {
        const { wav } = await import('./audio-tools.js');
        const samples = new Float32Array(24000);
        for (let n = 2400; n < 18000; n++) samples[n] = Math.cos((n - 2400) / 12) * 0.45;
        return Array.from(new Uint8Array(await wav(samples, 48000).arrayBuffer()));
      }),
    );
    const edgeChecks = await source.evaluate(async () => {
      const {wav, voiceStem, validOffset} = await import('./audio-tools.js');
      const trial = async (at,offset,leading,tail) => {
        const pcm = new Float32Array(leading + 48000 + tail);
        pcm.fill(0.1,leading,leading + 48000);
        try {
          return (await voiceStem([{at,offset,blob:wav(pcm,48000),gain:1,cue:'Edge'}],4000)).size;
        } catch (e) { return e.message; }
      };
      return [await trial(3500,0,0,0),await trial(0,-200,0,0),
        await trial(3000,0,0,4800),await trial(0,-5000,240000,0),
        validOffset('take',-5000,4000),validOffset('mix',-5000,4000)];
    });
    for (const msg of edgeChecks.slice(0,2)) assert.match(msg,/Cue Edge .*extends beyond/);
    assert.deepEqual(edgeChecks.slice(2),[384044,384044,true,false]);
    const toneFile = { name: 'sample.wav', mimeType: 'audio/wav', buffer: tone };
    await button(source, 'Import dub mix').click();
    await source.locator('#content input[type=file]').setInputFiles(toneFile);
    await button(source, 'Add to this cut').click();
    await source.getByText(/Mix length differs/).waitFor();
    await source.locator('#close').click();
    await button(source, 'Import take').click();
    await source.locator('#content input[type=file]').setInputFiles(toneFile);
    await button(source, 'Add to this cut').click();
    const offset = source.locator('#content input[type=number]');
    await offset.fill('70');
    await source.locator('#content input[type=range]').evaluate((input) => {
      input.value = '63';
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await named(source, 'Take settings');
    await button(source, 'Save and audition').click();
    await source.locator('#modal').waitFor({ state: 'hidden' });
    await source.waitForFunction(() => !document.getElementById('film').paused);
    await source.locator('#play').click();
    const before = await status(source);
    assert.equal(before.tracks.length, 1);
    assert.equal(before.tracks[0].gain, 0.63);
    assert(before.tracks[0].selected);
    assert.equal(before.tracks[0].cue, 'E001-0001');
    assert.equal(before.samples, 192000);
    assert.equal(before.onset, 48 * (1010 + 70 + 50));
    await button(source, 'Studio audio').click();
    await button(source, 'Save to Studio').click();
    await source.getByText(/Saved and verified in Studio/).waitFor();
    await source.locator('#close').click();
    const recovered = await open(browser, origins[0]);
    assert.equal((await status(recovered)).tracks.length, 0);
    await button(recovered, 'Studio audio').click();
    await button(recovered, 'Restore version').click();
    await recovered.locator('#modal').waitFor({state:'hidden'});
    assert.deepEqual(await status(recovered), before);
    report.serverRestore = true;
    const longTake = await recovered.evaluate(async () => {
      const { makeArchive } = await import('./voice-archive.js');
      const { records, wav } = await import('./audio-tools.js');
      const { revision } = await (await fetch('/api/catalog')).json();
      const [old] = await records(revision+'/E001', 'list');
      const samples = new Float32Array(264000);
      samples.fill(0.1,240000);
      const bundle = await makeArchive(old.context, [{
        ...old, id:crypto.randomUUID(), duration:5500, enabled:false, name:'Count in',
        offset:-5000, edges:{first:5000,last:5500}, blob:wav(samples,48000),
      }]);
      const reader = new FileReader();
      return new Promise((resolve,reject) => {
        reader.onload = () => resolve(reader.result.split(',')[1]);
        reader.onerror = reject;
        reader.readAsDataURL(bundle);
      });
    });
    await restoreAudio(recovered,[{name:'count.rsv',mimeType:'application/octet-stream',
      buffer:Buffer.from(longTake,'base64')}]);
    const added = (await status(recovered)).tracks.find(row=>row.name==='Count in');
    assert.equal(added.offset,-5000);
    await button(recovered,'Studio audio').click();
    await button(recovered,'Save to Studio').click();
    await recovered.getByText(/Saved and verified in Studio/).waitFor();
    await recovered.locator('#close').click();
    const mixIdentity = await recovered.evaluate(async () => {
      const {Sound} = await import('./sound.js');
      const track = {id:'example',kind:'mix',offset:10,gain:1};
      const sound = Object.assign(Object.create(Sound.prototype),
        {mode:track.id,tracks:[track],activate(mode){this.mode=mode;}});
      const original = sound.mixId;
      sound.mode='original';
      const ok = await sound.recallMix(original);
      track.offset=20;
      const delay = await sound.recallMix(original);
      track.offset=10;
      track.gain=.5;
      const gain = await sound.recallMix(original);
      sound.tracks=[];
      sound.mode='original';
      return [ok,delay,gain,await sound.recallMix(original)];
    });
    assert.deepEqual(mixIdentity,[true,false,false,false]);
    await recovered.context().close();
    await exportPanel(source);
    const archive = await download(source, () => button(source, 'Back up takes and timing').click());
    const sheet = await download(source, () => button(source, 'Save timing sheet · JSON').click());
    const original = await download(source, () =>
      source.locator('#content button').filter({ hasText: 'Save original ·' }).first().click(),
    );
    assert.deepEqual(original.buffer, tone);
    assert.equal(original.name, JSON.parse(sheet.buffer).tracks[0].file);
    await source.context().close();

    const fresh = await open(browser, origins[1]);
    const corrupted = { ...archive, buffer: Buffer.from(archive.buffer) };
    corrupted.buffer[corrupted.buffer.length - 15] ^= 1;
    await restoreAudio(fresh, [corrupted], false, /verification failed/i);
    assert.equal((await status(fresh)).tracks.length, 0);
    await restoreAudio(fresh, [archive]);
    await restoreAudio(fresh, [archive]);
    assert.deepEqual(await status(fresh), before);
    await restoreNotes(fresh, jsonFile);
    await restoreNotes(fresh, jsonFile);
    assert.deepEqual(
      await (await fresh.request.get(origins[1] + '/api/notes?history=1')).json(),
      noteHistory,
    );
    report.notes = noteHistory.length;
    report.onsetSamples = before.onset;
    report.stemSamples = before.samples;
    report.sameBytes = true;
    // Preserve good events on both sides of a malformed entry. Keep the
    // original positions in the rejection file and reject a missing v2 anchor.
    const damaged = JSON.parse(jsonFile.buffer);
    damaged.history = [noteHistory[0], null, noteHistory[1], { ...noteHistory[2], id: '0'.repeat(32) }];
    await fresh.locator('#export').click();
    await button(fresh, 'Import notes').click();
    await fresh.locator('#content input[type=file]').setInputFiles({
      ...jsonFile,
      buffer: Buffer.from(JSON.stringify(damaged)),
    });
    await fresh.locator('#content .primary').click();
    const badFile = await download(fresh, () => button(fresh, 'Save rejected rows').click());
    const rejected = JSON.parse(badFile.buffer);
    assert.deepEqual(
      rejected.map((row) => row.event),
      [2, 4],
    );
    assert.equal(rejected[0].id, null);
    assert.deepEqual(
      await (await fresh.request.get(origins[1] + '/api/notes?history=1')).json(),
      noteHistory,
    );
    report.malformedEvents = rejected.map((row) => row.event);
    await fresh.locator('#close').click();
    await fresh.reload();
    await fresh.waitForFunction(() => document.body.dataset.ready === 'true');
    await fresh.locator('button[data-panel=audio]').click();
    assert.deepEqual(await status(fresh), before);
    for (const [control, expected] of [
      ['+40 ms', 110],
      ['−40 ms', 30],
      ['Reset', null],
    ]) {
      await button(fresh, 'sample.wav').click();
      await button(fresh, control).click();
      const delay = await fresh.locator('#content input[type=number]').inputValue();
      if (expected !== null) assert.equal(Number(delay), expected);
      else assert.notEqual(Number(delay), 70);
      await fresh.mouse.click(2, 2);
      assert(await fresh.locator('#modal').isVisible());
      const dismissed = fresh.waitForEvent('dialog').then((d) => d.dismiss());
      await fresh.keyboard.press('Escape');
      await dismissed;
      assert.equal(await fresh.locator('#content input[type=number]').inputValue(), delay);
      fresh.once('dialog', (d) => d.accept());
      await fresh.locator('#close').click();
      assert.deepEqual(await status(fresh), before);
    }
    report.offsetDrafts = 3;
    await button(fresh, 'sample.wav').click();
    const delayInput = fresh.locator('#content input[type=number]');
    await delayInput.fill('');
    await button(fresh, 'Save and audition').click();
    assert(await fresh.locator('#modal').isVisible());
    await button(fresh, '+40 ms').click();
    assert.equal(await delayInput.inputValue(), '110');
    await delayInput.fill('');
    await button(fresh, '−40 ms').click();
    assert.equal(await delayInput.inputValue(), '30');
    fresh.once('dialog', (d) => d.accept());
    await fresh.locator('#close').click();
    assert.deepEqual(await status(fresh), before);
    report.clearedDelay = { saved: 70, plus: 110, minus: 30, unchanged: true };
    await button(fresh, 'sample.wav').click();
    await button(fresh, 'Remove from this browser').click();
    assert.deepEqual(await status(fresh), before);
    fresh.once('dialog', (d) => d.accept());
    await button(fresh, 'Remove from this browser').click();
    await fresh.locator('#modal').waitFor({ state: 'hidden' });
    assert.equal((await status(fresh)).tracks.length, 0);
    await restoreAudio(fresh, [sheet, original]);
    assert.deepEqual(await status(fresh), before);
    await fresh.context().close();

    const other = await open(browser, origins[2]);
    // The old app indexed takes by UUID alone and had no edition/cue
    // fingerprints. Seed a genuine v1-shaped store under the previous hash.
    const timing = JSON.parse(sheet.buffer);
    const oldLibrary = timing.revision + '/' + timing.key;
    const mixedBytes = await other.evaluate(
      async ({ timing, oldLibrary, sound }) => {
        const { makeArchive } = await import('./voice-archive.js');
        const { tracks, ...ref } = timing;
        const { file, original, type, sha256_4MiB, bytes, cueBinding, ...legacy } = tracks[0];
        const blob = new File([new Uint8Array(sound)], original, { type });
        await new Promise((resolve, reject) => {
          const op = indexedDB.open('restoration-studio-voices', 1);
          op.onerror = () => reject(op.error);
          op.onsuccess = () => {
            const db = op.result,
              tx = db.transaction('tracks', 'readwrite');
            tx.objectStore('tracks').add({ ...legacy, library: oldLibrary, blob });
            tx.onabort = () => reject(tx.error);
            tx.oncomplete = () => {
              db.close();
              resolve();
            };
          };
        });
        const match = { ...legacy, cueBinding, blob };
        const wrong = {
          ...match,
          id: 'mismatch',
          name: 'Changed line',
          enabled: false,
          cueBinding: 'changed',
        };
        return Array.from(new Uint8Array(await (await makeArchive(ref, [match, wrong])).arrayBuffer()));
      },
      { timing, oldLibrary, sound: Array.from(tone) },
    );
    await other.reload();
    await other.waitForFunction(() => document.body.dataset.ready === 'true');
    await exportPanel(other);
    const older = other.locator('#content details').filter({ hasText: timing.revision.slice(0, 8) });
    await older.locator('summary').click();
    await older.getByText(/Older audio lacks comparison data/).waitFor();
    const oldFile = await download(other, () => older.getByRole('button', { name: /Save original/ }).click());
    assert.deepEqual(oldFile.buffer, tone);
    assert.equal(oldFile.name, original.name);
    const oldArchive = await download(other, () => button(other, 'Back up this edition').click());
    await other.locator('#close').click();
    await restoreAudio(other, [oldArchive], true, /original cut or explicitly transfer/);
    assert.equal((await status(other)).tracks.length, 0);
    const mixed = { ...archive, buffer: Buffer.from(mixedBytes) };
    await restoreAudio(other, [mixed], true, /line or speaker changed/);
    assert.equal((await status(other)).tracks.length, 0);
    await exportPanel(other);
    await button(other, 'Restore audio').click();
    await other.locator('#content input[type=file]').setInputFiles(mixed);
    await other.locator('#content input[type=checkbox]').check();
    await button(other, 'Inspect backup').click();
    const rescue = await download(other, () =>
      other.getByRole('button', { name: /Save original .*Changed line/ }).click(),
    );
    assert.deepEqual(rescue.buffer, tone);
    await other.getByRole('button', { name: /Restore this track .*Changed line/ }).click();
    await other
      .locator('#content')
      .getByText(/line or speaker changed/)
      .waitFor();
    assert.equal((await status(other)).tracks.length, 0);
    await other.getByRole('button', { name: /Restore this track .*sample.wav/ }).click();
    await other.locator('#modal').waitFor({ state: 'hidden' });
    assert.deepEqual(await status(other), before);
    const previous = await other.evaluate(async (lib) => {
      const { records } = await import('./audio-tools.js');
      const entries = await records(lib, 'list');
      return entries.map((t) => [t.id, t.enabled, !!t.context, !!t.cueBinding]);
    }, oldLibrary);
    assert.deepEqual(previous, [[before.tracks[0].id, true, false, false]]);
    Object.assign(report, {
      legacyBytes: oldFile.buffer.length,
      preservedLegacy: true,
      selectiveRestore: true,
    });
    await restoreAudio(other, [archive], false, /original cut or explicitly transfer/);
    await restoreAudio(other, [archive], true);
    assert.deepEqual(await status(other), before);
    await restoreNotes(other, jsonFile, true);
    assert.deepEqual(
      await (await other.request.get(origins[2] + '/api/notes?history=1')).json(),
      noteHistory,
    );
    report.widths = [320, 360, 390, 768, 1024, 1440];
    for (const view of ['Easy', 'Advanced']) {
      await button(other, view).click();
      for (const width of report.widths) {
        await other.setViewportSize({ width, height: 844 });
        for (const panel of ['audio', 'notes', 'subs', 'picture']) {
          await other.locator('[data-panel=' + panel + ']').click();
          await named(other, view + ' ' + width + ' ' + panel);
        }
      }
    }
    report.views = ['Easy', 'Advanced'];
    await other.context().close();
    assert.deepEqual(issues, []);
    fs.writeFileSync(
      path.join(process.env.STUDIO_QA_OUT, 'restore-' + channel + '.json'),
      JSON.stringify(report, null, 2),
      { flag: 'wx' },
    );
    console.log(channel, 'recovery OK', JSON.stringify(report));
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e.stack.slice(0, 1350));
  process.exitCode = 1;
});
