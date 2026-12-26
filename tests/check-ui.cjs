/* Local-only read-only acceptance test for a supplied review catalog.
   Set STUDIO_URL and STUDIO_QA_OUT. Optionally set STUDIO_SRT_DIR to the pilot
   subtitle folder to verify complete exports. The report omits dialogue. */
'use strict';
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const base = process.env.STUDIO_URL;
if (!base || !/^http:\/\/127\.0\.0\.1:\d+$/.test(base))
  throw Error('Set STUDIO_URL to the local test instance');
const root = process.env.STUDIO_QA_OUT;
if (!root || !fs.existsSync(root)) throw Error('Choose an owned result directory');
async function test(channel, width, height) {
  const browser = await chromium.launch({ channel, headless: true });
  const report = { channel, width, height, version: browser.version(), items: [], errors: [] };
  try {
    const page = await browser.newPage({ viewport: { width, height } });
    page.setDefaultTimeout(12000);
    page.on('pageerror', (e) => report.errors.push(e.name + ' ' + e.message.slice(0, 80)));
    page.on('response', (r) => {
      if (r.status() >= 400) report.errors.push('HTTP ' + r.status() + ' ' + new URL(r.url()).pathname);
    });
    const cat = await (await page.request.get(base + '/api/catalog')).json();
    report.revision = cat.revision;
    for (const item of cat.items) {
      await page.goto(base + '/#cut=' + encodeURIComponent(item.key) + '&f=' + item.start, {
        waitUntil: 'domcontentloaded',
      });
      await page.waitForFunction(
        (key) =>
          document.body.dataset.ready === 'true' &&
          document.querySelector('#film').readyState >= 2 &&
          document.querySelector('#film').src.endsWith(key) &&
          !document.querySelector('#picture').hidden,
        item.key,
      );
      const result = await page.evaluate(async (item) => {
        const id = (x) => document.getElementById(x),
          v = id('film'),
          track = id('seek'),
          clk = (ms) =>
            [Math.floor(ms / 60000), Math.floor(ms / 1000) % 60]
              .map((z) => String(z).padStart(2, '0'))
              .join(':') +
            '.' +
            String(ms % 1000).padStart(3, '0');
        const cut = await (await fetch('/api/item/' + item.key)).json();
        const failures = [];
        const go = async (frame) => {
          if (frame < 0 || frame >= cut.stop - cut.start) throw Error('Invalid test frame');
          track.value = frame;
          track.dispatchEvent(new Event('input'));
          if (v.seeking)
            await new Promise((resolve, reject) => {
              const tid = setTimeout(
                () => reject(Error('Seek timed out, ' + cut.key + ' frame ' + frame)),
                8000,
              );
              v.addEventListener(
                'seeked',
                () => {
                  clearTimeout(tid);
                  resolve();
                },
                { once: true },
              );
            });
        };
        let count = 0,
          positions = 0;
        const time = (f) => cut.pts + Math.round((f * 1000 * cut.fps[1]) / cut.fps[0]);
        const first = (ms) => {
          let f = Math.max(0, Math.floor(((ms - cut.pts) * cut.fps[0]) / (1000 * cut.fps[1])));
          while (f > 0 && time(f - 1) >= ms) f--;
          while (f < cut.stop - cut.start && time(f) < ms) f++;
          return f;
        };
        for (const q of cut.rows) {
          const begin = first(q.in),
            end = first(q.out);
          count++;
          if (end <= begin) {
            failures.push({ id: q.id, problems: ['no frame'] });
            continue;
          }
          for (const f of new Set([begin, Math.floor((begin + end) / 2), end - 1])) {
            await go(f);
            positions++;
            const problems = [],
              sub = id('caption'),
              b = sub.getBoundingClientRect(),
              parent = id('picture').getBoundingClientRect();
            if (sub.textContent !== q.en) problems.push('text');
            if (document.querySelector('.cue.current')?.dataset.cue !== q.id) problems.push('identity');
            if (sub.classList.contains('top') !== (q.style === 'Lyrics' || q.style.startsWith('High')))
              problems.push('position');
            if (
              b.left < parent.left - 1 ||
              b.right > parent.right + 1 ||
              b.bottom > parent.bottom + 1 ||
              b.top < parent.top - 1
            )
              problems.push('bounds');
            if (id('now').textContent !== clk(time(f))) problems.push('time');
            if (Number(id('frame').textContent.replace(/\D/g, '')) !== cut.start + f) problems.push('clock');
            if (document.documentElement.scrollWidth > innerWidth + 1) problems.push('overflow');
            if (problems.length) failures.push({ id: q.id, frame: f, problems });
          }
          if (end < cut.stop - cut.start) {
            await go(end);
            positions++;
            if (document.querySelector('.cue.current')?.dataset.cue === q.id)
              failures.push({ id: q.id, frame: end, problems: ['cue remains visible'] });
          }
        }
        const last = cut.stop - cut.start - 1;
        await go(last);
        if (Number(id('frame').textContent.replace(/\D/g, '')) !== cut.stop - 1)
          failures.push({ id: 'end', problems: ['last'] });
        return { key: item.key, count, positions, failures };
      }, item);
      await page.locator('#export').click();
      const ready = page.waitForEvent('download');
      await page.locator('#menu button:has-text("English subtitles")').click();
      const download = await ready;
      assert.equal(download.suggestedFilename(), item.key + '.review.srt');
      const bytes = fs.readFileSync(await download.path());
      assert.equal(bytes.subarray(0, 3).toString('hex'), 'efbbbf');
      result.exportsChecked = [];
      if (process.env.STUDIO_SRT_DIR) {
        assert.match(item.key, /^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/);
        const file = path.join(process.env.STUDIO_SRT_DIR, item.key + '.eng.srt');
        assert(bytes.equals(fs.readFileSync(file)), 'Unexpected subtitle bytes for ' + item.key);
        result.exportsChecked.push(item.key);
      }
      report.items.push(result);
      console.log(channel, result.key, result.count, 'mismatches', result.failures.length);
    }
    assert(report.items.length > 0, 'No cuts tested');
    assert(report.items.some((v) => v.count > 0), 'No subtitle cues tested');
    assert.equal(
      report.items.reduce((s, v) => s + v.failures.length, 0),
      0,
    );
    assert.equal(report.errors.length, 0);
  } finally {
    await browser.close();
    fs.writeFileSync(path.join(root, 'checks-' + channel + '.json'), JSON.stringify(report, null, 2), {
      flag: 'wx',
    });
  }
}
const mode = process.argv[2] || 'chrome';
(mode === 'chrome' ? test(mode, 1440, 900) : test(mode, 390, 844)).catch((e) => {
  console.error(e.message.slice(0, 450));
  process.exitCode = 1;
});
