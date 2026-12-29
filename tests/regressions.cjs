'use strict';
const { chromium } = require('playwright'),
  path = require('node:path'),
  fs = require('node:fs'),
  assert = require('node:assert/strict');
const app = path.resolve(__dirname, '../web'),
  box = process.env.STUDIO_QA_OUT,
  fixtures = path.join(box, 'synthetic-AV');
const channel = process.argv[2],
  job = process.argv[3];
assert(['chrome', 'msedge'].includes(channel));
assert(['ui', 'callback', 'notes', 'audio', 'markers', 'offsets', 'stall', 'takes'].includes(job));
assert(box && path.isAbsolute(box));
const marker = job === 'markers' || job === 'offsets';
const ids = marker
  ? ['exact', 'pal', 'pal30', 'film', 'zero30', 'zero200']
  : ['exact', 'short', 'fractional', 'delayed'];
let base, origin;
const micServer = require('node:http').createServer((req, res) => {
  if (req.url === '/recorder.js' && req.method === 'GET') {
    res.setHeader('content-type', 'application/javascript');
    res.end(fs.readFileSync(path.join(app, 'recorder.js')));
  } else {
    res.writeHead(404);
    res.end();
  }
});
const clip = {};
for (const name of ids) {
  const c = JSON.parse(
    fs.readFileSync(path.join(fixtures, name === 'short' ? 'exact' : name, 'catalog.json')),
  ).catalog;
  const i = c.items[0];
  i.key = i.parent = name;
  i.title = name;
  if (job === 'notes' || job === 'audio') i.rows[0].id = name + '-0001';
  i.binding = 'binding-' + name;
  clip[name] = i;
}
const cat = {
  id: 'functional',
  protocol: 2,
  schema: 1,
  name: 'Synthetic',
  notes: [],
  terms: [],
  initial: { key: 'exact', frame: 0, variant: 'a' },
  items: Object.values(clip).map((t) => ({ ...t, cues: t.rows.length, checks: 0 })),
  revision: 'controlled-r1',
};
const seen = [],
  notes = [];
async function network(route) {
  const req = route.request(),
    url = new URL(req.url());
  if (url.origin !== origin) return route.abort();
  const pn = url.pathname,
    match = pn.split('/').at(-1),
    json = (x) => route.fulfill({ json: x });
  if (pn === '/api/catalog') return json(cat);
  if (pn.startsWith('/api/item/')) return json(clip[match]);
  if (pn === '/api/notes') {
    if (req.method() === 'POST') {
      const rows = req
        .postDataJSON()
        .map((n, i) => ({ ...n, id: String(notes.length + i), state: 'open', rev: 1, time: Date.now() }));
      notes.push(...rows);
      return json(rows);
    }
    return json(notes);
  }
  if (pn.startsWith('/api/media/') && clip[match]) {
    const buffer = fs.readFileSync(path.join(fixtures, match === 'short' ? 'exact' : match, 'review.mp4')),
      r = req.headers().range;
    if (!r) return route.fulfill({ body: buffer, contentType: 'video/mp4' });
    const [from, to] = r.substring(6).split('-'),
      a = +from,
      b = to ? Math.min(+to, buffer.length - 1) : buffer.length - 1;
    return route.fulfill({
      status: 206,
      contentType: 'video/mp4',
      body: buffer.subarray(a, b + 1),
      headers: { 'Accept-Ranges': 'bytes', 'Content-Range': 'bytes ' + a + '-' + b + '/' + buffer.length },
    });
  }
  const file = pn === '/' ? 'index.html' : match;
  if (/^[a-z.-]+$/.test(file) && fs.existsSync(path.join(app, file)))
    return route.fulfill({
      path: path.join(app, file),
      contentType: { js: 'text/javascript', html: 'text/html', css: 'text/css', svg: 'image/svg+xml' }[
        file.split('.').at(-1)
      ],
    });
  seen.push('blocked resource');
  return route.abort();
}
(async () => {
  await new Promise((resolve, reject) => {
    micServer.once('error', reject);
    micServer.listen(0, '127.0.0.1', resolve);
  });
  base = 'http://127.0.0.1:' + micServer.address().port + '/';
  origin = new URL(base).origin;
  const browser = await chromium.launch({
    channel,
    headless: true,
    args: [
      '--autoplay-policy=no-user-gesture-required',
      '--disable-background-networking',
      '--mute-audio',
      '--use-fake-device-for-media-stream',
      '--use-fake-ui-for-media-stream',
    ],
  });
  const audit = { browser: browser.version(), errors: seen };
  try {
    const context = await browser.newContext({
      viewport: { width: 1280, height: 800 },
      serviceWorkers: 'block',
    });
    await context.route('**/*', network);
    const page = await context.newPage();
    page.setDefaultTimeout(6500);
    const $ = (s) => page.locator(s),
      wait = (n) => page.waitForTimeout(n);
    page.on('pageerror', (e) => seen.push(e.message.slice(0, 96)));
    async function visit(k, f = 0) {
      await page.goto(
        base + '?qa=' + k + '-' + f + '&txn=' + Date.now() + '#cut=' + k + '&f=' + f + '&panel=subs',
      );
      await page.waitForFunction(
        (key) =>
          document.body.dataset.ready === 'true' &&
          document.querySelector('#film').src.endsWith(key) &&
          !document.querySelector('#film').seeking &&
          !document.querySelector('#picture').hidden,
        k,
      );
      await wait(175);
    }
    const now = () =>
      page.evaluate(() => ({
        ms: document.getElementById('now').textContent,
        frame: document.getElementById('frame').textContent,
        active: !!document.querySelector('.cue.current'),
        caption: document.getElementById('caption').textContent,
        playing: !document.getElementById('film').paused,
      }));

    switch (job) {
      case 'ui': {
        await visit('exact');
        // Check the rendered bars, not just the source waveform array. The
        // 30 ms picture starts in a partial bin. Include a long silent lead.
        audit.wave = await page.evaluate(async () => {
          const { Player } = await import('./player.js');
          const canvas = document.getElementById('wave'),
            points = [];
          for (const pts of [0, 30, 200, 1000, 2000]) {
            const duration = pts + 4000;
            const item = { pts, duration, fps: [25, 1], start: 0, stop: 100, rows: [] };
            for (const offset of [0, 800, 2000, 3920]) {
              item.waveform = new Array(Math.ceil(duration / 40)).fill(0);
              const bin = Math.floor((offset + pts) / 40);
              item.waveform[bin] = 100;
              if (pts >= 200) item.waveform[0] = 100; // Off-screen preroll.
              Player.prototype.drawWave.call({ item, notes: [], local: 67 });
              const width = canvas.width,
                height = canvas.height;
              const data = canvas.getContext('2d').getImageData(0, Math.floor(height / 4), width, 1).data;
              let peak = -1;
              for (let x = 0; x < width; x++) {
                if (data[x * 4 + 3] > 120 && data[x * 4] < 190 && data[x * 4 + 1] > 70) {
                  peak = (x * canvas.clientWidth) / width;
                  break;
                }
              }
              if (peak < 0) throw Error('Missing rendered peak');
              const expected = 1 + ((canvas.clientWidth - 2) * Math.max(0, bin * 40 - pts)) / 3960;
              points.push({ pts, offset, errorPx: Math.round((peak - expected) * 100) / 100 });
            }
          }
          return points;
        });
        assert(
          audit.wave.every((m) => Math.abs(m.errorPx) <= 3),
          JSON.stringify(audit.wave),
        );
        await $('.cue').first().click();
        await wait(200);
        audit.singleClick = await now();
        await $('.cue').first().dblclick();
        await wait(150);
        audit.dialog = await $('#content input[type=number]').evaluateAll((nodes) =>
          nodes.map((n) => n.value),
        );
        const reason = $('#content textarea').last();
        await reason.fill('No timing change requested');
        await $('#content .primary').click();
        await wait(200);
        audit.commentOnlySent = notes[0]?.proposal || null;
        assert.equal(notes.length, 1);
        assert.equal(audit.commentOnlySent, null);
        assert.deepEqual(audit.dialog, ['26', '50']);
        assert(audit.singleClick.active);
        assert.equal(parseInt(audit.singleClick.frame.replace(/\D/g, '')), 26);
        if (await $('#modal').isVisible()) await $('#close').click();
        await $('button[data-panel=notes]').focus();
        await page.keyboard.press('Space');
        await wait(250);
        audit.keyboard = {
          selected: await $('button[data-panel=notes]').getAttribute('aria-pressed'),
          playing: (await now()).playing,
        };
        assert(!audit.keyboard.playing);
        assert.equal(audit.keyboard.selected, 'true');
        if (audit.keyboard.playing) await $('#play').click();
        await $('button[data-panel=notes]').click();
        await $('#addNote').click();
        await $('#content textarea').first().fill('A draft for QA');
        await page.mouse.click(5, 5);
        await wait(100);
        audit.dismissedDraft = !(await $('#modal').isVisible());
        assert(!audit.dismissedDraft);
        assert.equal(await $('#content textarea').first().inputValue(), 'A draft for QA');
        await page.keyboard.press('Escape');
        assert(await $('#modal').isVisible());
        page.once('dialog', (d) => d.accept());
        await $('#close').click();
        await $('#addNote').click();
        audit.reopenedDraft = Boolean(await $('#content textarea').first().inputValue());
        await $('#close').click();
        await visit('fractional', 2);
        audit.before = await now();
        await $('#frame').click();
        const time = $('#content input').first();
        await time.fill('00:00.083');
        await wait(110);
        audit.afterField = await $('#content input[type=number]').first().inputValue();
        await $('#content .primary').click();
        await wait(210);
        audit.afterJump = await now();
        assert.equal(audit.afterField, '2');
        assert.equal(audit.before.frame, audit.afterJump.frame);

        break;
      }
      case 'callback': {
        await page.addInitScript(() => {
          window.frameLog = [];
          const orig = HTMLVideoElement.prototype.requestVideoFrameCallback;
          HTMLVideoElement.prototype.requestVideoFrameCallback = function (fn) {
            return orig.call(this, (n, meta) => {
              const valid = !this.paused && !this.seeking;
              const result = fn(n, meta);
              if (valid && this.id === 'film') {
                const label = Number(document.getElementById('frame').textContent.replace(/[^0-9]/g, ''));
                window.frameLog.push({ mediaTime: meta.mediaTime, label });
              }
              return result;
            });
          };
        });
        for (const [id, rate] of [
          ['exact', 25],
          ['fractional', 24000 / 1001],
        ]) {
          await visit(id);
          await $('#play').click();
          await page.waitForFunction(() => window.frameLog.length >= 72, null, { timeout: 7500 });
          await $('#play').click();
          const rows = await page.evaluate(() => window.frameLog.slice(0, 72));
          const tested = rows.map(({ mediaTime, label }) => ({
            mediaTime,
            label,
            nearest: Math.round(rate * mediaTime),
            floored: Math.floor(rate * (mediaTime + 0.000001)),
          }));
          audit[id] = {
            sampled: tested.length,
            differFromNearest: tested.filter((x) => x.nearest !== x.label).length,
            differFromFloor: tested.filter((x) => x.floored !== x.label).length,
            rows: tested,
          };
          console.log(id, JSON.stringify({ ...audit[id], rows: tested.slice(0, 4) }));
          assert.equal(audit[id].differFromNearest, 0);
        }
        break;
      }
      case 'takes':
      case 'stall': {
        const buf = require('node:child_process').execFileSync('ffmpeg', [
          '-nostdin',
          '-loglevel',
          'error',
          '-f',
          'lavfi',
          '-i',
          'testsrc2=size=320x240:duration=4:rate=25',
          '-c:v',
          'libx264',
          '-profile:v',
          'baseline',
          '-level:v',
          '3.1',
          '-g',
          '31',
          '-sc_threshold',
          '0',
          '-bf',
          '0',
          '-pix_fmt',
          'yuv420p',
          '-movflags',
          '+frag_keyframe+empty_moov+default_base_moof',
          '-f',
          'mp4',
          'pipe:1',
        ]);
        const pos = buf.indexOf(Buffer.from('avcC'));
        assert(pos > 0);
        const mime = 'video/mp4; codecs="avc1.' + buf.subarray(pos + 5, pos + 8).toString('hex') + '"';
        await visit('exact', 0);
        audit.stall = await page.evaluate(
          async ({ encoded, mime, takes }) => {
            const { wav } = await import('./audio-tools.js'),
              { Sound } = await import('./sound.js');
            const sync = Sound.prototype.sync;
            let trace = null;
            let sound;
            Sound.prototype.sync = function (...args) {
              sound = this;
              if (trace && this.bed) {
                const driftMs = Math.round(1000 * (this.p.film.currentTime - this.bed.currentTime));
                if (args[0] || Math.abs(driftMs) >= 24) trace(args[0] ? 'restart' : 'drift', driftMs);
              }
              return sync.apply(this, args);
            };
            const film = document.getElementById('film'),
              delay = (ms) => new Promise((r) => setTimeout(r, ms));
            const once = (elem, event, ms = 5500) =>
              new Promise((resolve, reject) => {
                const t = setTimeout(() => reject(Error('Missing ' + event)), ms);
                elem.addEventListener(
                  event,
                  () => {
                    clearTimeout(t);
                    resolve();
                  },
                  { once: true },
                );
              });
            if (!MediaSource.isTypeSupported(mime)) throw Error(mime);
            const m = new MediaSource(),
              url = URL.createObjectURL(m);
            const open = once(m, 'sourceopen');
            film.src = url;
            await open;
            const b = m.addSourceBuffer(mime),
              seek = once(film, 'seeked'),
              updated = once(b, 'updateend');
            const bytes = Uint8Array.from(atob(encoded), (c) => c.charCodeAt(0)),
              offsets = [];
            for (let j = 4; j < bytes.length; j++)
              if (bytes[j] === 109 && bytes[j + 1] === 111 && bytes[j + 2] === 111 && bytes[j + 3] === 102)
                offsets.push(j - 4);
            if (offsets.length < 3) throw Error('Expected a fragmented movie');
            b.appendBuffer(bytes.subarray(0, offsets[1]));
            await updated;
            m.duration = 4;
            await seek;
            if (!sound) throw Error('Sync not attached');
            const tone = new Float32Array(4 * 48000);
            for (let i = 0; i < tone.length; i++) tone[i] = 0.1 * Math.sin((i / 48000) * 800 * Math.PI * 2);
            const blob = wav(tone, 48000);
            await sound.ingest(
              blob,
              'Synthetic',
              takes ? 'take' : 'mix',
              takes ? sound.item.rows[0] : null,
              '',
            );
            const mix = sound.bed;
            const meter = sound.ctx.createAnalyser(),
              signal = new Float32Array(1024);
            meter.fftSize = signal.length;
            sound.gain.connect(meter);
            const peak = () => {
              meter.getFloatTimeDomainData(signal);
              return Math.round(1000 * Math.max(...signal.map(Math.abs)));
            };
            if (mix && mix.readyState < 2) await once(mix, 'loadeddata');
            const started = once(film, 'playing');
            await sound.p.play();
            await started;
            const stall = once(film, 'waiting');
            await delay(270);
            const startup = takes
              ? null
              : { peak: peak(), errorMs: Math.round(1000 * (mix.currentTime - film.currentTime)) };
            await stall;
            const snapshot = () => ({
              pictureTime: film.currentTime,
              signalPeak: peak(),
              mixTime: mix?.currentTime,
              videoPaused: film.paused,
              mixPaused: mix?.paused,
              ready: film.readyState,
              scheduled: sound.sources.size,
              activeAnchor: Boolean(sound.anchor),
            });
            const atWaiting = snapshot();
            await delay(780);
            const stalled = snapshot();
            const resumed = once(film, 'playing');
            const more = once(b, 'updateend');
            b.appendBuffer(bytes.subarray(offsets[1]));
            await more;
            m.endOfStream();
            await resumed;
            await delay(220);
            const afterResume = snapshot(),
              markers = [];
            for (const sec of [0.22, 1.85, 3.35]) {
              const seek = once(film, 'seeked');
              film.currentTime = sec;
              await seek;
              await delay(235);
              const sample = snapshot();
              const estimate =
                takes && sound.anchor
                  ? sound.anchor.time / 1000 + sound.ctx.currentTime - sound.anchor.stamp
                  : sample.mixTime;
              markers.push({ ...sample, errorMs: Math.round(1000 * (estimate - sample.pictureTime)) });
            }
            // A 25 fps drawing persists 160 ms at quarter speed. The watchdog
            // must follow media time and never interrupt advancing audio.
            const speeds = [];
            for (const rate of [0.5, 0.25, 0.75, 1, 1.25, 1.5, 2]) {
              const changed = once(film, 'ratechange');
              sound.p.rate = film.playbackRate = rate;
              await changed;
              const ready = once(film, 'seeked');
              // Leave room for the full 30 probes even on a busy 2x playback clock.
              // The test take starts at 1.01 s. Keep the first probe inside
              // the take after 250 ms of warmup, including at double speed.
              film.currentTime = rate === 2 ? 0.82 : 1.12;
              await ready;
              await delay(250);
              const originalStop = sound.stopPreview;
              const startedAt = performance.now(), events = [];
              trace = (event, driftMs) => {
                if (events.length < 4)
                  events.push({
                    event,
                    atMs: Math.round(performance.now() - startedAt),
                    driftMs,
                    ready: film.readyState,
                    seeking: film.seeking,
                    buffering: sound.p.buffering,
                  });
              };
              let stops = 0;
              sound.stopPreview = function () {
                trace('stop');
                stops++;
                return originalStop.call(this);
              };
              const begin = film.currentTime;
              let inactive = 0,
                maxErrorMs = 0,
                jumps = 0,
                minPeak = 1000;
              const jump = () => {
                trace('seek');
                jumps++;
              };
              mix?.addEventListener('seeking', jump);
              try {
                for (let j = 0; j < 30; j++) {
                  await delay(32);
                  minPeak = Math.min(minPeak, peak());
                  if (takes ? !sound.anchor || !sound.sources.size : mix.paused) {
                    inactive++;
                    continue;
                  }
                  const clock = takes
                    ? sound.anchor.time / 1000 + rate * (sound.ctx.currentTime - sound.anchor.stamp)
                    : mix.currentTime;
                  maxErrorMs = Math.max(maxErrorMs, Math.abs(Math.round(1000 * (clock - film.currentTime))));
                }
              } finally {
                mix?.removeEventListener('seeking', jump);
                sound.stopPreview = originalStop;
                trace = null;
              }
              speeds.push({
                rate,
                stops,
                jumps,
                inactive,
                maxErrorMs,
                minPeak,
                advancedMs: Math.round((film.currentTime - begin) * 1000),
                elapsedMs: Math.round(performance.now() - startedAt),
                ended: film.ended,
                events,
              });
            }
            sound.p.pause();
            await delay(160);
            const afterPause = snapshot();
            URL.revokeObjectURL(url);
            return { startup, atWaiting, stalled, afterResume, afterPause, markers, speeds };
          },
          { encoded: buf.toString('base64'), mime, takes: job === 'takes' },
        );
        console.log(job, JSON.stringify(audit.stall));
        const evidence = audit.stall;
        if (job === 'stall')
          assert(
            evidence.startup.peak > 40 && Math.abs(evidence.startup.errorMs) <= 40,
            JSON.stringify(evidence.startup),
          );
        assert.equal(evidence.stalled.signalPeak, 0);
        assert.equal(evidence.afterPause.signalPeak, 0);
        assert(evidence.afterResume.signalPeak > 40);
        for (const s of evidence.speeds)
          assert(
            !s.ended &&
              s.stops === 0 &&
              s.jumps === 0 &&
              s.inactive === 0 &&
              s.maxErrorMs <= 40 &&
              s.advancedMs > 150 &&
              s.minPeak > 40,
            JSON.stringify(s),
          );
        assert(!evidence.atWaiting.videoPaused);
        assert.equal(evidence.atWaiting.pictureTime, evidence.stalled.pictureTime);
        for (const point of [evidence.atWaiting, evidence.stalled, evidence.afterPause]) {
          assert.equal(point.scheduled, 0);
          assert(!point.activeAnchor);
          if (job === 'stall') assert(point.mixPaused);
        }
        if (job === 'stall') {
          assert.equal(evidence.atWaiting.mixTime, evidence.stalled.mixTime);
          assert(!evidence.afterResume.mixPaused);
        } else assert(evidence.afterResume.scheduled);
        for (const sample of evidence.markers)
          assert(Math.abs(sample.errorMs) <= 40 && !sample.videoPaused, JSON.stringify(sample));
        break;
      }
      case 'notes': {
        await visit('exact', 27);
        await $('button[data-panel=notes]').click();
        const one = {
          author: 'QA',
          key: 'exact',
          kind: 'audio',
          text: 'same comment',
          issue: '',
          frame: 27,
          cue: 'exact-0001',
          variant: 'a',
          mix: 'Mix A',
          state: 'resolved',
          id: 'n1',
          rev: 2,
          time: 2,
        };
        const envelope = { schema: 1, project: cat.id, revision: cat.revision };
        async function attempt(rows, rev = cat.revision) {
          const buffer = Buffer.from(JSON.stringify({ ...envelope, revision: rev, notes: rows }));
          const n = notes.length;
          await $('#loadNotes').click();
          await $('#content input[type=file]').setInputFiles({
            name: 'case.json',
            mimeType: 'application/json',
            buffer,
          });
          await $('#content .primary').click();
          await wait(400);
          const open = await $('#modal').isVisible();
          const outcome = {
            input: rows.length,
            bytes: buffer.length,
            posted: notes.length - n,
            notice: open ? (await $('#content').innerText()).slice(0, 180) : null,
          };
          if (open) await $('#close').click();
          return outcome;
        }
        audit.oldRevision = await attempt([one], 'pre-revision');
        const many = Array.from({ length: 601 }, (_, i) => ({ ...one, id: 'n' + i, text: 'Comment ' + i }));
        audit.overflow = await attempt(many);
        audit.repeated = await attempt(many);
        audit.mixNotes = await attempt([one, { ...one, mix: 'Mix B', id: 'n2' }]);
        audit.receivedMixes = notes.slice(-2).map((m) => m.mix);
        assert.equal(audit.oldRevision.posted, 0);
        assert.equal(audit.overflow.posted, 601);
        assert.equal(audit.repeated.posted, 0);
        assert.equal(audit.mixNotes.posted, 2);
        audit.revisionStorage = await page.evaluate(async () => {
          const { records, wav } = await import('./audio-tools.js');
          const a = 'controlled-r1/exact',
            b = 'controlled-r2/exact';
          await records(a, 'save', {
            id: 'sim',
            cue: 'exact-0001',
            kind: 'take',
            name: 'Synthetic',
            blob: wav(new Float32Array(4800), 48000),
          });
          return {
            original: (await records(a, 'list')).length,
            afterChange: (await records(b, 'list')).length,
            backOnOriginal: (await records(a, 'list')).length,
          };
        });
        break;
      }
      case 'audio': {
        await visit('exact', 27);
        await $('button[data-panel=audio]').click();
        const file = Buffer.from(
          await page.evaluate(async () => {
            const { wav } = await import('./audio-tools.js');
            const signal = new Float32Array(24000);
            for (let i = 4000; i < 16000; i++) signal[i] = 0.22 * Math.sin((2 * Math.PI * 800 * i) / 48000);
            return new Uint8Array(await wav(signal, 48000).arrayBuffer()).reduce(
              (a, b) => (a.push(b), a),
              [],
            );
          }),
        );
        await page.evaluate(() => {
          const real = OfflineAudioContext.prototype.decodeAudioData;
          OfflineAudioContext.prototype.decodeAudioData = async function (data) {
            const result = await real.call(this, data);
            await new Promise((resolve) => {
              window.finishDecode = resolve;
            });
            return result;
          };
        });
        await $('#sound button:has-text("Import take")').click();
        await $('#content input[type=file]').setInputFiles({
          name: 'test.wav',
          mimeType: 'audio/wav',
          buffer: file,
        });
        await $('#content .primary').click();
        await page.waitForFunction(() => typeof window.finishDecode === 'function');
        await $('#close').click();
        await wait(180);
        await page.evaluate(() => {
          location.hash = 'cut=short&f=27&panel=audio';
        });
        await page.waitForFunction(
          () =>
            document.getElementById('film').src.endsWith('short') &&
            document.getElementById('cueTake').innerText.includes('short-0001'),
        );
        await wait(220);
        await page.evaluate(() => window.finishDecode());
        await wait(750);
        audit.tracks = await page.evaluate(async () => {
          const { records } = await import('./audio-tools.js');
          const result = {};
          for (const name of ['exact', 'short'])
            result[name] = (await records('controlled-r1/' + name, 'list')).map((t) => ({
              name: t.name,
              cue: t.cue,
              enabled: t.enabled,
            }));
          return result;
        });
        assert.deepEqual(audit.tracks, { exact: [], short: [] });
        await visit('exact', 27);
        await $('button[data-panel=audio]').click();
        await page.evaluate(() => {
          navigator.mediaDevices.getUserMedia = async () => {
            const ctx = new AudioContext({ sampleRate: 48000 }),
              signal = ctx.createOscillator(),
              target = ctx.createMediaStreamDestination();
            signal.connect(target);
            signal.start();
            await ctx.resume();
            return target.stream;
          };
          const put = IDBObjectStore.prototype.put;
          IDBObjectStore.prototype.put = function (...a) {
            IDBObjectStore.prototype.put = put;
            if (this.name === 'tracks')
              throw new DOMException('Synthetic storage full', 'QuotaExceededError');
            return put.apply(this, a);
          };
        });
        await $('#sound button:has-text("Record")').first().click();
        await $('#content .primary').click();
        await $('#rec').waitFor({ state: 'visible', timeout: 8500 });
        await wait(850);
        await $('#content .primary').click();
        await wait(1250);
        audit.quota = await $('#content').evaluate((e) => ({
          buttons: Array.from(e.querySelectorAll('button')).map((b) => b.innerText),
          audio: e.querySelectorAll('audio').length,
          status: e.innerText.includes('Synthetic storage full'),
        }));
        assert(audit.quota.status);
        assert(audit.quota.buttons.includes('Retry save'));
        assert(audit.quota.buttons.includes('Download unsaved WAV'));
        const download = page.waitForEvent('download');
        await $('#content button:has-text("Download unsaved WAV")').click();
        const buffer = fs.readFileSync(await (await download).path());
        assert.equal(buffer.toString('ascii', 0, 4), 'RIFF');
        await $('#content button:has-text("Retry save")').click();
        await $('#content button:has-text("Remove from this browser")').waitFor();
        await visit('exact', 27);
        audit.saved = await page.evaluate(async () => {
          const { records } = await import('./audio-tools.js');
          const tracks = await records('controlled-r1/exact', 'list'),
            first = tracks[0];
          const bytes = await first.blob.arrayBuffer();
          return {
            count: tracks.length,
            bytes: bytes.byteLength,
            sha: Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))).join(','),
          };
        });
        assert.equal(audit.saved.count, 1);
        assert.equal(audit.saved.bytes, buffer.length);
        assert.equal(
          audit.saved.sha,
          Array.from(require('node:crypto').createHash('sha256').update(buffer).digest()).join(','),
        );
        audit.saved.sameBytes = true;
        delete audit.saved.sha;
        break;
      }
      case 'offsets':
      case 'markers': {
        page.setDefaultTimeout(15000);
        for (const id of job === 'markers' ? ['pal', 'pal30', 'film'] : ['zero30', 'zero200']) {
          await visit(id, 0);
          audit[id] = await page.evaluate(async (item) => {
            const video = document.getElementById('film'),
              canvas = document.getElementById('image'),
              play = document.getElementById('play');
            const ctx = canvas.getContext('2d');
            const snooze = (t) => new Promise((resolve) => setTimeout(resolve, t));
            function event(type) {
              return new Promise((resolve, reject) => {
                const t = setTimeout(() => reject(Error('No ' + type)), 4500);
                video.addEventListener(
                  type,
                  () => {
                    clearTimeout(t);
                    resolve();
                  },
                  { once: true },
                );
              });
            }
            function snapshot() {
              const y = Math.floor(canvas.height / 2),
                line = ctx.getImageData(0, y, canvas.width, 1).data;
              let mark = 0;
              for (let j = 0; j < 8; j++)
                mark |= (line[4 * Math.floor((canvas.width * (j + 0.5)) / 8)] > 127 ? 1 : 0) << j;
              const label = Number(document.getElementById('frame').innerText.replace(/[^0-9]/g, ''));
              return { mark, label, ms: Math.round(video.currentTime * 10000) / 10 };
            }
            const rate = item.fps[0] / item.fps[1],
              pauses = [],
              steps = [],
              playing = [];
            let seed = 345871;
            const rand = () => {
              seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
              return seed / 4294967296;
            };
            async function settled() {
              // Pause can initiate its own seek to the center of the displayed
              // frame. Do not let that event satisfy the next random seek.
              const limit = performance.now() + 4500;
              do {
                await new Promise((done) => requestAnimationFrame(done));
                if (!video.seeking && video.readyState >= 2) return;
              } while (performance.now() < limit);
              throw Error('Video never reached a decoded, stationary frame');
            }
            await settled();
            for (let k = 0; k < 100; k++) {
              const f = 3 + Math.floor(rand() * (item.stop - 14));
              // A queued seeked from pause can arrive after video.seeking
              // has cleared. Require this request's seeking event first.
              const started = event('seeking');
              video.currentTime = item.pts / 1000 + (f + 0.3) / rate;
              await started;
              await event('seeked');
              await settled();
              steps.push({ ...snapshot(), target: f });
              const on = event('playing');
              play.click();
              await on;
              await snooze(42 + Math.floor(rand() * 90));
              playing.push(snapshot());
              const off = event('pause');
              play.click();
              await off;
              if (video.seeking) await event('seeked');
              await settled();
              pauses.push(snapshot());
            }
            function detail(rows, isSeek = false) {
              const misses = rows.filter((r) => r.mark !== r.label || (isSeek && r.target !== r.mark));
              return {
                trials: rows.length,
                uniqueFrames: new Set(rows.map((r) => r.mark)).size,
                errors: misses.length,
                first: misses.slice(0, 6),
                rows,
              };
            }
            return {
              fps: item.fps,
              pts: item.pts,
              pause: detail(pauses),
              afterSeek: detail(steps, true),
              playing: detail(playing),
            };
          }, clip[id]);
          const d = audit[id];
          console.log(id, d.afterSeek.errors, d.playing.errors, d.pause.errors, d.afterSeek.first, d.playing.first, d.pause.first);
          assert.equal(d.afterSeek.errors + d.playing.errors + d.pause.errors, 0);
        }
        break;
      }
    }
    await context.close();
    fs.writeFileSync(path.join(box, channel + '-' + job + '.json'), JSON.stringify(audit, null, 2), {
      flag: 'wx',
    });
    assert.deepEqual(seen, []);
    console.log(channel, job, 'OK');
  } finally {
    micServer.close();
    await browser.close();
  }
})().catch((e) => {
  micServer.close();
  console.error(e.stack.slice(0, 900));
  process.exitCode = 1;
});
