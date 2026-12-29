import {
  $,
  E,
  btn,
  clock,
  section,
  el,
  field,
  input,
  clean,
  select,
  saveJSON,
  hint,
  row,
  line,
  dialog,
  close,
  dismiss,
  busy,
  toast,
  pressed,
  option,
  pop,
  clamp,
  saveFile,
} from './ui.js';
import { step, frameOf, timeOf, firstAt, cueFrame } from './player.js';

export const identity = (t) =>
  JSON.stringify([
    t.key,
    t.frame,
    t.cue || '',
    t.issue || '',
    t.kind,
    t.mixId || t.mix || '',
    t.variant,
    t.text,
    JSON.stringify(t.proposal || null),
    t.author,
  ]);
const result = (s) => E('div', 'empty', s);
const noteFor = (cat, i, q) => cat.notes.find((n) => n.key === i.parent && n.first <= q.id && q.id <= n.last);
const textTime = (ms) =>
  String(Math.floor(ms / 3600000)).padStart(2, '0') + ':' + clock(ms % 3600000).replace('.', ',');
function subtitleStats(item, q, candidate) {
  const text = candidate.en.trim().split('\n'),
    a = candidate.in,
    b = candidate.out,
    dur = (b - a) * step(item);
  const count = (s) => Array.from(s).length;
  const cps = dur > 0 ? (count(text.join(' ')) * 1000) / dur : 0;
  const lines = Math.max(...text.map(count)),
    num = item.rows.indexOf(q),
    prev = item.rows[num - 1],
    next = item.rows[num + 1];
  const issues = [];
  if (!Number.isInteger(a) || !Number.isInteger(b) || a < item.start || b > item.stop || b <= a)
    issues.push('Out of range');
  if (text.length > 2 || lines > 42 || text.some((x) => !x.trim())) issues.push('Check line breaks');
  if (cps > 17) issues.push('Over 17 CPS');
  if (dur < (1000 * 5) / 6 - 0.001 || dur > 7000.001) issues.push('Check duration');
  if (
    (prev && timeOf(item, a) - prev.out < step(item) * 2 - 0.5) ||
    (next && next.in - timeOf(item, b) < step(item) * 2 - 0.5)
  )
    issues.push('Tight gap or overlap');
  return {
    issues,
    summary: (dur / 1000).toFixed(2) + ' s · ' + cps.toFixed(1) + ' CPS · ' + lines + ' max characters',
  };
}

export class Review {
  constructor(app) {
    this.app = app;
    this.p = app.p;
    this.cat = app.cat;
    this.follow = true;
    this.showZH = false;
    this.flagOnly = false;
    this.shotOnly = false;
    this.all = false;
    this.author = this.cat.team?.id || 'Reviewer';
    if (!this.cat.team) {
      try { this.author = localStorage.getItem('reviewer') || this.author; }
      catch { /* Use the session label when preferences are disabled. */ }
    }
    this.panel = 'subs';
    this.selected = null;
    this.rows = new Map();
    this.last = -1;
    this.pastShot = -1;
    this.setup();
  }
  get i() {
    return this.p.item;
  }
  get list() {
    return this.p.notes;
  }
  get notes() {
    return this.list.filter((n) => n.key === this.i.key);
  }
  setPanel(name) {
    this.panel = name;
    $('panelTip').textContent = {
      subs: 'Select a line to jump to its first frame. Use Review cue to suggest a change.',
      picture: 'Check fine details. Compare versions where available and note any differences.',
      audio: 'Audition or record a take. Save or export recordings before switching devices.',
      notes: 'Add notes at the current frame. Select a note to return to that moment.',
    }[name];
    document.querySelectorAll('#tabs button').forEach((b) => {
      const on = b.dataset.panel === name;
      pressed(b, on);
      $(b.dataset.panel + 'Panel').hidden = !on;
    });
    if (name === 'subs') this.update(true);
    if (name === 'picture') {
      this.pictureControls();
      this.drawIssues();
    }
    if (name === 'notes') {
      this.refreshNotes();
      this.showNotes();
    }
    if (name === 'audio') this.app.audio.draw();
    this.app.link();
  }
  moveCue(direction) {
    if (!this.i || this.app.audio.recording || this.app.audio.saving) return;
    const indices = [...this.rows.keys()];
    if (direction < 0) indices.reverse();
    for (const index of indices) {
      const cue = this.i.rows[index];
      if (direction > 0 ? cue.in <= this.p.ms : cue.in >= this.p.ms) continue;
      const frame = cueFrame(this.i, cue);
      if (frame === null || (frame - this.p.frame) * direction <= 0) continue;
      this.rows.get(index).click();
      return;
    }
    toast(direction < 0 ? 'No earlier matching cue.' : 'No later matching cue.');
  }
  setup() {
    $('prevCue').onclick = () => this.moveCue(-1);
    $('nextCue').onclick = () => this.moveCue(1);
    $('repeatCue').onclick = () => {
      if (this.app.audio.recording || this.app.audio.saving) return;
      if (this.p.loop) this.p.seek(this.p.frame);
      else if (this.p.q && this.rows.has(this.p.active)) this.p.seekCue(this.p.q, true);
      else toast('Select a matching cue to repeat it.');
    };
    for (const b of document.querySelectorAll('#tabs button'))
      b.onclick = () => this.setPanel(b.dataset.panel);
    $('search').oninput = () => this.drawCues();
    for (const type of ['wheel', 'touchstart'])
      $('cues').addEventListener(type, () => this.setFollow(false), { passive: true });
    el('follow', () => {
      this.setFollow(!this.follow);
      this.update(true);
    });
    el('filters', () =>
      pop(
        $('filters'),
        option(
          'All subtitles',
          () => {
            this.flagOnly = false;
            this.drawCues();
          },
          !this.flagOnly,
        ),
        option(
          'Listening notes',
          () => {
            this.flagOnly = true;
            this.drawCues();
          },
          this.flagOnly,
        ),
        option(
          'Show source sense',
          () => {
            this.showZH = !this.showZH;
            this.drawCues();
          },
          this.showZH,
        ),
      ),
    );
    el('terms', () => this.glossary());
    el('edit', () => this.editCue());
    el('issueFilter', () => {
      this.shotOnly = !this.shotOnly;
      this.drawIssues();
    });
    el('markFrame', () => this.add('picture'));
    el('addNote', () => this.add('general'));
    el('scope', () => {
      this.all = !this.all;
      this.showNotes();
    });
    el('author', () => this.changeName());
    $('findNote').oninput = () => this.showNotes();
  }
  reset() {
    this.selected = null;
    this.last = -1;
    this.pastShot = -1;
    this.pastAudio = -2;
    this.shotOnly = false;
    $('search').value = '';
    this.flagOnly = false;
    this.setFollow(true);
    this.drawCues();
    this.setPanel(this.panel);
  }
  setFollow(value) {
    this.follow = value;
    pressed($('follow'), value);
  }
  drawCues() {
    const i = this.i,
      query = clean($('search').value);
    this.rows.clear();
    const container = $('cues');
    container.replaceChildren();
    const frag = document.createDocumentFragment();
    let count = 0,
      previous = '';
    const cuesWithNotes = new Set(this.notes.filter((n) => n.state === 'open').map((n) => n.cue));
    i.rows.forEach((q, index) => {
      const note = noteFor(this.cat, i, q);
      if (
        (this.flagOnly && !note) ||
        !clean([q.en, q.id, q.zh, q.who, q.chapter, note?.name].join(' ')).includes(query)
      )
        return;
      if (this.flagOnly && previous !== note.first) {
        const label = E('div', 'entry');
        label.append(E('span', 'flag', note.name), hint(note.body));
        frag.append(label);
        previous = note.first;
      }
      const b = btn(
        '',
        () => {
          if (!this.p.seekCue(q)) {
            this.editCue(q);
            return;
          }
          this.setFollow(true);
          this.update(true);
        },
        'cue',
      );
      b.dataset.cue = q.id;
      const head = E('span', 'time', clock(q.in) + ' – ' + clock(q.out));
      if (note) {
        const spot = E('span', 'dot');
        spot.title = note.name;
        head.append(spot);
      }
      if (cuesWithNotes.has(q.id)) head.append(E('span', 'dot mint'));
      if (note || cuesWithNotes.has(q.id)) {
        b.append(E('span', 'sr-only', [note?.name, cuesWithNotes.has(q.id) ? 'Open note' : ''].filter(Boolean).join(' · ')));
      }
      b.title = q.id + ' · ' + q.who + (note ? ' · ' + note.name : '');
      b.append(head, E('p', '', q.en));
      if (this.showZH) b.append(E('p', 'zh', q.zh || q.who));
      b.ondblclick = () => this.editCue(q);
      frag.append(b);
      this.rows.set(index, b);
      count++;
    });
    if (!count)
      frag.append(
        result(
          !i.rows.length ? 'No subtitles on this cut.' : 'No matches. Clear the search or change the filter.',
        ),
      );
    container.append(frag);
    $('cueCount').textContent =
      count + (count === 1 ? ' cue' : ' cues') + (this.flagOnly ? ' to check' : ' · English');
    pressed($('filters'), this.flagOnly || this.showZH);
    this.last = -1;
    this.update(true);
  }
  update(force = false) {
    if (!this.i) return;
    const p = this.p;
    const loop = p.loop ? 'Stop loop' : 'Loop cue';
    if ($('repeatCue').textContent !== loop) $('repeatCue').textContent = loop;
    if (this.panel === 'subs' && (force || this.last !== p.active)) {
      const was = this.rows.get(this.last);
      if (was) {
        was.classList.remove('current');
        was.removeAttribute('aria-current');
      }
      this.last = p.active;
      const b = this.rows.get(p.active);
      if (b) {
        b.classList.add('current');
        b.setAttribute('aria-current', 'true');
        if (this.follow) {
          const list = $('cues'),
            r = b.getBoundingClientRect(),
            l = list.getBoundingClientRect();
          if (force || r.bottom > l.bottom - 10 || r.top < l.top + 5)
            list.scrollTop += r.top - l.top - (l.height - r.height) * 0.42;
        }
      }
      $('edit').disabled = !p.q;
    }
    if (this.panel === 'picture' && this.pastShot !== p.shot) {
      this.pastShot = p.shot;
      if ($('shotPick')) $('shotPick').value = this.i.shots.find(([, s]) => s === p.shot)?.[0];
      if (this.shotOnly) this.drawIssues();
    }
    if (this.panel === 'audio' && (force || p.active !== this.pastAudio)) {
      this.pastAudio = p.active;
      this.app.audio.cueChanged();
    }
  }
  glossary() {
    this.p.pause();
    const search = input('', 'search'),
      results = E('div', 'list');
    search.placeholder = 'Name, term or Chinese text';
    const render = () => {
      results.replaceChildren();
      for (const [han, en, use, context] of this.cat.terms) {
        if (!clean([han, en, use, context].join(' ')).includes(clean(search.value))) continue;
        const e = E('div', 'entry');
        e.append(E('b', '', en + ' · ' + han), hint(use + ' · ' + context));
        results.append(e);
      }
      if (!results.children.length) results.append(result('No matching term.'));
    };
    search.oninput = render;
    render();
    dialog(
      'Glossary',
      section(
        '',
        field('Search glossary', search),
        results,
        hint('Working terminology. Confirm names and forms of address against the performance.'),
      ),
    );
    search.focus();
  }
  editCue(q = this.p.q) {
    if (!q) {
      toast('Select a line first.');
      return;
    }
    const p = this.p,
      i = this.i,
      note = noteFor(this.cat, i, q);
    p.pause();
    const english = E('textarea');
    english.value = q.en;
    english.maxLength = 500;
    const initial = { in: firstAt(i, q.in), out: firstAt(i, q.out), en: q.en.trim() };
    const a = input(initial.in, 'number'),
      b = input(initial.out, 'number');
    const stats = hint(''),
      caution = hint(''),
      message = E('textarea');
    message.placeholder = 'Reason for this suggestion';
    message.maxLength = 2700;
    const candidate = () => ({ in: a.valueAsNumber, out: b.valueAsNumber, en: english.value.trim() });
    const report = () => {
      const s = subtitleStats(i, q, candidate());
      stats.textContent = s.summary;
      caution.className = s.issues.length ? 'muted warn' : 'muted good';
      caution.textContent = s.issues.join(' · ') || 'Within the timing and layout targets';
    };
    a.oninput = b.oninput = english.oninput = report;
    report();
    const save = btn(
      'Save suggestion',
      async () => {
        const edit = candidate(),
          stats = subtitleStats(i, q, edit);
        const fields = Object.keys(initial).filter((key) => edit[key] !== initial[key]);
        const changed = fields.length > 0;
        if (changed && (stats.issues.includes('Out of range') || !edit.en)) {
          caution.textContent = 'Give the line valid frame bounds and English text.';
          return;
        }
        if (!message.value.trim() && !changed) {
          message.focus();
          return;
        }
        const text = message.value.trim() || 'Suggested subtitle revision';
        await this.save(
          {
            kind: 'subtitle',
            text,
            cue: q.id,
            frame: cueFrame(i, q) ?? Math.min(initial.in, i.stop - 1),
            proposal: changed ? { ...edit, fields } : undefined,
          },
          save,
          caution,
        );
      },
      'primary',
    );
    const loop = btn(
      'Replay',
      () => {
        if (!dismiss()) return;
        p.loopCue(q);
        toast('Looping this cue. Pause or seek to exit.');
      },
      'control',
      'loop',
    );
    const body = section('', hint(q.id + '  ·  ' + q.who + '  ·  ' + clock(q.in) + ' – ' + clock(q.out)));
    body.dataset.draft = '';
    if (cueFrame(i, q) === null) {
      loop.disabled = true;
      body.append(E('p', 'warn', 'No frame starts inside this cue. Adjust the bounds to review it.'));
    }
    if (q.zh) body.append(E('p', '', q.zh), hint('Working source sense. Check the original speech.'));
    if (note) body.append(E('p', 'muted warn', note.name + ' · ' + note.body));
    body.append(
      field('English', english),
      row(field('Source in', a), field('Out, exclusive', b)),
      stats,
      caution,
      field('Comment or reason', message),
      row(loop, save),
      hint('Suggestions stay in Notes. The subtitle text and all matching excerpts remain unchanged.'),
    );
    dialog('Review subtitle', body);
  }
  pictureControls() {
    const p = this.p,
      i = this.i,
      block = $('picOptions');
    block.replaceChildren();
    if (!p.a) {
      const variants = this.cat.items.filter((k) => k.parent === i.key && k.key !== i.key);
      const message = variants.length
        ? 'Choose a restored passage to inspect its versions.'
        : 'Only the source cut is available for this episode.';
      block.append(hint(message));
      for (const v of variants)
        block.append(
          btn(v.title, () => this.app.choose(v.key, clamp(p.frame, v.start, v.stop - 1)), 'option'),
        );
    } else {
      const mode = select({ off: 'Single picture', wipe: 'Wipe', pair: 'Side by side' }, p.compare, (x) =>
        p.setCompare(x),
      );
      const zoom = select({ 1: 'Fit', 2: '2×', 3: '3×', 5: '5×', 8: '8×' }, p.zoom, (z) =>
        p.zoomAt(Number(z), ...p.pan),
      );
      if (!zoom.value) zoom.add(new Option('Custom', String(p.zoom), true, true));
      block.append(row(field('View', mode), field('Zoom', zoom)));
      const b = select(i.variants, p.b, (v) => p.variant(v));
      if (p.compare !== 'off') {
        const a = select(i.variants, p.a, (v) => p.variant(v, true));
        const swap = btn('', () => p.swap(), 'icon', 'swap');
        swap.title = 'Swap versions';
        swap.setAttribute('aria-label', swap.title);
        block.append(row(field('Left', a), swap, field('Right', b)));
      } else block.append(row(field('Picture', b)));
    }
    if (i.shots.length) {
      const shots = Object.fromEntries(
        i.shots.map(([f, num]) => [f, 'Shot ' + num + ' · ' + clock(timeOf(i, f + i.start))]),
      );
      const pick = select(shots, i.shots.find(([, s]) => s === p.shot)?.[0], (x) =>
        p.seek(i.start + Number(x)),
      );
      pick.id = 'shotPick';
      pick.setAttribute('aria-label', 'Go to shot');
      block.append(
        row(
          pick,
          btn(
            'Fit',
            () => {
              p.zoomAt(1);
              this.pictureControls();
            },
            'control',
            'zoomOut',
          ),
        ),
      );
    }
    this.drawIssues();
  }
  drawIssues() {
    const items = this.i.issues.filter((x) => !this.shotOnly || x.shot === this.p.shot);
    $('issueFilter').hidden = !this.i.shots.length;
    $('issueFilter').textContent = this.shotOnly ? 'All shots' : 'This shot';
    $('issueCount').textContent = items.length + ' observations';
    const list = $('issues');
    list.replaceChildren();
    if (!items.length)
      list.append(result('No saved picture observations here. Use Add note to flag the current frame.'));
    for (const x of items) {
      const current = x.id === this.selected;
      const card = E('div', current ? 'entry active' : 'entry');
      const open = () => {
        this.selected = x.id;
        this.p.seek(this.i.start + x.example);
        if (this.p.compare === 'off') this.p.setCompare('wipe');
        const roi = this.i.marks?.[x.example]?.[x.region];
        if (roi) {
          const [a, b, w, h] = roi;
          this.p.zoomAt(clamp(Math.min(768 / w, 576 / h) * 0.69, 1, 5), (a + w / 2) / 768, (b + h / 2) / 576);
        } else this.p.zoomAt(1);
        const scroll = list.scrollTop;
        this.pictureControls();
        list.scrollTop = scroll;
        list.querySelector('.entry.active')?.scrollIntoView({ block: 'nearest' });
      };
      card.append(
        E('span', 'meta', x.id + ' · ' + clock(timeOf(this.i, this.i.start + x.example)) + ' · ' + x.action),
        btn(x.label, open, 'jump'),
      );
      if (current)
        card.append(
          E('p', '', x.finding),
          hint(x.review),
          hint(x.trial),
          row(
            btn('Add note', () => this.add('picture', x.id), 'link', 'plus'),
            btn(
              'Close detail',
              () => {
                this.selected = null;
                this.p.zoomAt(1);
                this.pictureControls();
              },
              'link',
            ),
          ),
        );
      else card.append(hint(x.finding));
      list.append(card);
    }
  }
  async refreshNotes() {
    try {
      this.p.notes = await this.app.api('/api/notes');
      $('noteCount').textContent = this.list.filter((n) => n.state === 'open').length || '';
      this.p.drawWave();
      if (this.panel === 'notes') this.showNotes();
    } catch {
      toast('Could not read the review ledger. Your media is unchanged.');
    }
  }
  async save(part, button, status) {
    const rec = { author: this.author, frame: this.p.frame, key: this.i.key, variant: this.p.b, ...part };
    button.disabled = true;
    busy(true);
    try {
      await this.app.api('/api/notes', [rec]);
      close();
      await this.refreshNotes();
      this.drawCues();
      toast('Saved to Notes');
    } catch (e) {
      status.textContent = e.message;
      button.disabled = false;
    } finally {
      busy(false);
    }
  }
  add(kind = 'general', issue = '') {
    const p = this.p;
    p.pause();
    const category = select(
      { general: 'General', picture: 'Picture', subtitle: 'Subtitle', audio: 'Audio' },
      kind,
    );
    const cue = p.q?.id || '';
    const text = E('textarea');
    text.placeholder = 'What should change?';
    text.maxLength = 3000;
    const status = hint('Saved in the private project ledger as ' + this.author + '.');
    const button = btn(
      'Save note',
      async () => {
        if (!text.value.trim()) {
          text.focus();
          return;
        }
        await this.save(
          {
            kind: category.value,
            text: text.value.trim(),
            cue,
            issue,
            mixId: category.value === 'audio' ? this.app.audio.mixId : '',
            mix: category.value === 'audio' ? this.app.audio.mixName() : '',
          },
          button,
          status,
        );
      },
      'primary',
    );
    const meta = [this.i.title, this.i.variants[p.b], clock(p.ms), 'F ' + p.frame, cue, issue]
      .filter(Boolean)
      .join(' · ');
    dialog(
      'New note',
      section('', hint(meta), field('Category', category), field('Comment', text), status, row(button)),
    );
    text.focus();
    text.onkeydown = (e) => {
      if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) button.click();
    };
  }
  changeName() {
    if (this.cat.team) return toast('Signed in as ' + this.cat.team.id + ' · ' + this.cat.team.role);
    const author = input(this.author);
    author.maxLength = 64;
    author.dataset.draft = '';
    dialog(
      'Reviewer',
      section(
        '',
        field('Name on new notes', author),
        hint('This label is local to your browser. Review notes are not release approvals.'),
        btn(
          'Save name',
          () => {
            this.author = author.value.trim() || 'Reviewer';
            try { localStorage.setItem('reviewer', this.author); }
            catch { toast('Reviewer name saved for this visit only.'); }
            $('author').lastChild.textContent = this.author.slice(0, 22);
            close();
          },
          'primary',
        ),
      ),
    );
  }
  showNotes() {
    const all = this.all ? this.list : this.notes;
    const list = $('notes'),
      q = clean($('findNote').value);
    const records = all.filter((x) =>
      clean([x.key, x.text, x.cue, x.kind, x.author, x.issue, x.proposal?.en].join(' ')).includes(q),
    );
    list.replaceChildren();
    $('notesTotal').textContent =
      records.length + ' notes · ' + records.filter((x) => x.state === 'open').length + ' open';
    $('scope').textContent = this.all ? 'This cut' : 'All cuts';
    $('author').lastChild.textContent = this.author.slice(0, 22);
    if (!records.length)
      list.append(
        result(
          q
            ? 'No notes match this search.'
            : 'Pause on a frame and press N to leave a note. You can also restore notes from a Studio export.',
        ),
      );
    for (const n of [...records].reverse()) {
      const card = E('div', 'entry');
      const cut = this.cat.items.find((x) => x.key === n.key);
      const title = [cut.title, clock(timeOf(cut, n.frame))].join(' · ');
      const jump = btn(
        title,
        async () => {
          this.p.pause();
          if (n.key === this.i.key) {
            if (this.p.b !== n.variant) this.p.variant(n.variant);
            this.p.seek(n.frame);
          } else await this.app.choose(n.key, n.frame, n.variant);
          if (n.key !== this.i.key) return;
          this.setPanel('notes');
          if (n.kind === 'audio' && !await this.app.audio.recallMix(n.mixId)) {
            this.p.pause();
            toast('The recorded mix is missing or has changed. Check Audio before playing this note.');
          }
        },
        'jump',
        'play',
      );
      const meta = [n.author, n.kind, cut.variants[n.variant], n.issue, n.cue, n.mix].filter(Boolean);
      const stamps = E(
        'span',
        'meta',
        'F ' +
          n.frame +
          ' · ' +
          new Date(n.time).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }),
      );
      const resolved = n.state === 'resolved';
      card.append(jump, stamps, hint(meta.join(' · ')), E('p', '', n.text));
      if (n.proposal) {
        const fields = n.proposal.fields || ['en', 'in', 'out'];
        if (fields.includes('en')) card.append(E('p', 'good', n.proposal.en));
        if (fields.includes('in')) card.append(hint('New in frame ' + n.proposal.in));
        if (fields.includes('out')) card.append(hint('New exclusive out frame ' + n.proposal.out));
      }
      const action = btn(
        resolved ? 'Reopen' : 'Resolve',
        async () => {
          action.disabled = true;
          try {
            await this.app.api('/api/notes/' + n.id, {
              rev: n.rev,
              state: resolved ? 'open' : 'resolved',
              author: this.author,
            });
          } catch (e) {
            toast(e.message);
          }
          await this.refreshNotes();
          this.drawCues();
        },
        'link',
        resolved ? 'loop' : 'check',
      );
      card.append(
        row(
          E('span', resolved ? 'meta' : 'flag', resolved ? 'Resolved · ' + n.changedBy : 'Open'),
          E('div', 'push'),
          action,
        ),
      );
      list.append(card);
    }
  }
  async export(revision = this.cat.revision) {
    try {
      const backup = await this.app.api('/api/backup?revision=' + encodeURIComponent(revision));
      saveJSON(this.cat.id + '-' + revision.slice(0, 8) + '-review.json', {
        ...backup,
        exported: new Date().toISOString(),
      });
      toast('Exported the review history. Audio and video stay separate.');
    } catch (err) {
      toast(err.message);
    }
  }
  exportSRT() {
    const data = this.i.rows
      .map((q, n) => [String(n + 1), textTime(q.in) + ' --> ' + textTime(q.out), q.en].join('\n'))
      .join('\n\n');
    // Match the subtitle sidecars, including the UTF-8 marker used by legacy players.
    const file = new Blob(['\uFEFF', data, '\n\n'], { type: 'text/plain;charset=utf-8' });
    saveFile(this.i.key + '.review.srt', file);
    toast('Saved the current cut’s original English. Suggestions are in Notes.');
  }
  async restore(payload, transfer, notice) {
    const result = { added: 0, exists: 0, rejected: [] };
    const native = [1, 2].includes(payload.schema) && Array.isArray(payload.history);
    const rows = native ? payload.history : this.importRows(payload);
    let pending = [];
    if (native) {
      const same = payload.revision === this.cat.revision;
      if (payload.project !== this.cat.id || (!same && !(transfer && payload.schema === 2)))
        throw Error(
          'Open the matching project and edition, or allow a verified transfer from a current-format export.',
        );
      // Keep the original event positions, even for corrupt entries. A missing
      // v2 anchor must fail comparison, never fall back to legacy validation.
      pending = rows.map((row) => ({
        row,
        anchor: payload.schema === 2 ? (payload.anchors?.[row?.id] ?? false) : undefined,
      }));
    } else {
      const known = new Set((await this.app.api('/api/notes')).map(identity));
      for (const row of rows) {
        const id = identity(row);
        if (known.has(id)) result.exists++;
        else {
          known.add(id);
          pending.push(row);
        }
      }
    }
    const encoder = new TextEncoder();
    for (let offset = 0; offset < pending.length;) {
      const batch = [];
      let bytes = 0;
      while (batch.length < 250 && offset + batch.length < pending.length) {
        const next = pending[offset + batch.length];
        const size = encoder.encode(JSON.stringify(next)).length + 1;
        if (size > 1024 * 1024) throw Error('One entry exceeds the 1 MiB batch limit.');
        if (bytes + size > 1024 * 1024) break;
        bytes += size;
        batch.push(next);
      }
      notice.textContent =
        'Checking ' + (offset + 1) + '–' + (offset + batch.length) + ' of ' + pending.length + '…';
      if (native) {
        const response = await this.app.api('/api/notes/restore', {
          project: payload.project,
          revision: payload.revision,
          transfer,
          events: batch,
        });
        result.added += response.added;
        result.exists += response.exists;
        for (const entry of response.rejected) {
          const row = batch[entry.index].row;
          result.rejected.push({
            event: offset + entry.index + 1,
            id: row?.id ?? null,
            rev: row?.rev ?? null,
            cut: row?.key || 'Unknown cut',
            reason: entry.reason,
          });
        }
      } else {
        await this.app.api('/api/notes', batch);
        result.added += batch.length;
      }
      offset += batch.length;
    }
    return result;
  }
  load() {
    const file = input('', 'file'),
      transfer = input('', 'checkbox');
    file.accept = '.json,application/json';
    const notice = hint(
      'Restore Studio notes and decisions, or import matching notes from this edition. Existing work stays intact. Retry the same file after an interruption.',
    );
    const problems = E('div', 'stack');
    const button = btn(
      'Import',
      async () => {
        const f = file.files[0];
        if (!f || f.size > 128 * 1024 * 1024) {
          notice.textContent = 'Choose a notes JSON file up to 128 MiB.';
          return;
        }
        file.disabled = transfer.disabled = button.disabled = true;
        busy(true);
        problems.replaceChildren();
        try {
          const { added, exists, rejected } = await this.restore(
            JSON.parse(await f.text()),
            transfer.checked,
            notice,
          );
          this.all = true;
          const summary =
            added + ' added · ' + exists + ' already present · ' + rejected.length + ' rejected';
          if (rejected.length) {
            notice.textContent = summary;
            problems.append(
              btn('Save rejected rows', () => saveJSON('review-rejections.json', rejected), 'link'),
            );
            for (const row of rejected.slice(0, 20))
              problems.append(hint('Event ' + row.event + ' · ' + row.cut + ' · ' + row.reason));
          } else {
            close();
            toast(summary);
          }
        } catch (e) {
          notice.textContent = e.message + ' Check the file and retry. Earlier batches are retained.';
        } finally {
          busy(false);
          file.disabled = transfer.disabled = button.disabled = false;
          await this.refreshNotes();
          this.drawCues();
        }
      },
      'primary',
    );
    const form = section(
      '',
      notice,
      field('Notes file', file),
      field(
        'Allow another edition of this project when the cut, picture, cue and observation match',
        transfer,
      ),
      button,
      problems,
    );
    if (this.cat.unlinked)
      form.append(
        hint(
          'Some earlier notes predate edition tracking. Open their original catalog once with this version to index them.',
        ),
      );
    if (this.cat.earlier?.length) {
      const earlier = section(
        'Earlier editions',
        hint('Export the edition you need, then choose its JSON file above to check for matches.'),
      );
      for (const { revision, count } of this.cat.earlier)
        earlier.append(
          btn('Back up ' + count + ' notes · ' + revision.slice(0, 8), () => this.export(revision), 'link'),
        );
      form.append(earlier);
    }
    dialog('Import notes', form);
  }
  importRows(payload) {
    if (
      payload?.project !== this.cat.id ||
      payload.revision !== this.cat.revision ||
      payload.schema !== 1 ||
      !Array.isArray(payload.notes)
    )
      throw Error('This export belongs to a different project or edition.');
    return payload.notes;
  }
}
