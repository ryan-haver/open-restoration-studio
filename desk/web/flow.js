import {
  $,
  state,
  h,
  api,
  button,
  link,
  input,
  form,
  check,
  select,
  facts,
  submit,
  openDialog,
  closeDialog,
  next,
  bytes,
  running,
  toast,
} from './ui.js';
const here = () => state.ep;
const brief = (s) => '<small>' + h(s) + '</small>';
const hold = () => {
  if ($('main [data-edited]')) throw Error('Save your edits before changing automation.');
};
export function lead(e) {
  if (!e.versions.conform) return 'media';
  if (e.route && e.route.state !== 'ready') return e.route.panel;
  if (!e.signatures.picture) return 'picture';
  if (e.goal !== 'picture' && !e.signatures.language) return 'english';
  if (e.goal === 'dub' && !e.signatures.mix) return 'voice';
  return 'delivery';
}
export function stepName(e) {
  const phase = lead(e);
  if (e.signatures.release) return 'Approved';
  if (e.route?.blocked) return 'Needs attention';
  if (phase === 'picture' && e.shotProgress?.repair)
    return 'Repair ' + e.shotProgress.repair + (e.shotProgress.repair === 1 ? ' shot' : ' shots');
  if (phase === 'media')
    return e.confirmed
      ? 'Build reference'
      : e.versions.probe
        ? 'Confirm source'
        : e.source
          ? 'Analyze source'
          : 'Add media';
  if (phase === 'picture')
    return e.versions.render
      ? 'Review picture'
      : e.signatures.sample
        ? 'Render picture'
        : e.versions.sample
          ? 'Review sample'
          : 'Picture settings';
  if (phase === 'english') return 'English review';
  if (phase === 'voice') return 'Voice and mix';
  return e.versions.master ? 'Review master' : 'Delivery';
}
export function automation(e) {
  if (e.draft.mode !== 'automated' || !e.results.conform) return '';
  const route = e.route;
  if (!e.routing)
    return `<div class="flow split"><span>Review settings to start automatic processing.</span>${button('Review automation', 'plan', '', 'tight')}</div>`;
  const linkTo =
    route && route.panel !== state.panel && !running() && route.state !== 'ready'
      ? link('Continue', next(e, route.panel), 'tight')
      : '';
  const action = running()
    ? link('Activity', '#activity', 'tight')
    : (route?.blocked ? button('Resume episode', 'resumeFlow', '', 'tight') : '') +
      button('Stop automation', 'stopFlow', '', 'tight plain');
  return `<div class="flow split"><div><strong>${route?.blocked ? 'On hold' : state.desk.paused ? 'Queue paused' : running() ? 'Automated' : 'Automated · ' + h(stepName(e))}</strong> ${brief(route?.detail || 'Checking the next step')}</div><div class="actions">${linkTo}${action}</div></div>`;
}
function recipe() {
  hold();
  const e = here(),
    d = e.draft,
    b = state.desk;
  if (running()) throw Error('Wait for this job to finish before enabling automation.');
  const enabled = (key) => b.providers?.[key]?.available;
  const a = e.assets.find((x) => x.id === d.source);
  const c = e.results.conform.clock;
  const n = Math.min(c.frames, Math.round((d.sampleLength * c.fps[0]) / c.fps[1]));
  const first = Math.max(0, Math.min(c.frames - n, d.sampleStart));
  const speech = enabled('whisper')
    ? select(
        'Transcribe with Whisper when there are no cues',
        'speech',
        { '': 'Supply cues myself', ...e.choices.languages },
        '',
      )
    : brief('Whisper is unavailable. Supply your own timed cues.');
  const english = enabled('qwen')
    ? check('Ask local Qwen for an English draft where source lines are ready', 'translate')
    : brief('Qwen is unavailable. Supply the English translation.');
  const stock = enabled('kokoro')
    ? check('Allow Kokoro drafts after separate authorization per character and script', 'voice')
    : brief('Stock voices unavailable. Use approved recordings.');
  const labels = {
    scale: 'Conventional resize',
    clean: 'Subtle line definition',
    soft: 'Mild spatial cleanup',
    archive: 'Reference copy',
    anime6b: 'Anime6B',
    animevideo: 'AnimeVideo',
    artist: 'Artist correction',
    lab: 'Lab correction',
    default: 'As above',
  };
  const overrides = d.ranges.filter((x) => x.use !== 'default' || x.areas.length);
  openDialog(
    'Review automation',
    form(
      'startFlow',
      '<p>Run one local job at a time. Pause at each review. Only temporary file errors can retry once.</p>' +
        facts({
          Source: a.name,
          Picture: labels[d.treatment],
          Height: d.size ? d.size + 'p' : 'Source',
          Sample: 'Frames ' + first + '–' + (first + n - 1),
          Shots: d.ranges.length || 1,
          Deliverable: b.goals[e.goal],
        }) +
        `<details><summary>Source, shots and output</summary>${facts({ Program: d.title + ' · Angle ' + d.angle, Sound: 'Track ' + (d.audio + 1) + ' · ' + (d.audioTag || 'und'), Styled: e.goal !== 'picture' && d.styled ? 'Yes' : 'No', 'Neural blend': Object.keys(d.models).length ? d.strength + '%' : 'Off' })}${overrides.map((o) => brief('Frames ' + o.first + '–' + (o.end - 1) + ' · ' + labels[o.use] + ' · ' + o.areas.length + ' protected')).join('')}<code>Source SHA-256 ${h(a.sha)}</code><code>Recipe ${h(e.planBasis)}</code></details>` +
        (e.goal === 'picture' ? '' : speech + english) +
        (e.goal === 'dub' ? stock : '') +
        '<small>You decide on the sample, full picture, any text or performances, and the final file. Nothing is published.</small>' +
        input('Operator', 'by', '', 'required maxlength="72"') +
        check('I checked this source, recipe and local model choices.', 'checked', false, true) +
        submit('Start automation'),
    ),
  );
}
export function backups(b) {
  const { current: cur, recent, busy } = b.backup;
  if (!cur && !recent.length) return '';
  const top = recent[0];
  const scope = x => x.project ? 'Project · '+(b.projects.find(p=>p.id===x.project)?.name || x.project) : 'Entire workspace';
  return `<section class="panel stack small"><div class="split"><h2>Private backups</h2>${top ? link('Save backup', '/v1/backups/' + top.id, 'tight') : ''}</div>
 ${cur ? `<span role="status" class="${cur.failed ? 'error' : ''}">${h(cur.message)}</span>` : ''}
 ${busy ? `<progress aria-label="Backup progress" ${cur?.total ? 'max="' + cur.total + '" value="' + cur.done + '"' : ''}></progress>` : ''}
 ${
   top
     ? `<details><summary>Latest verified copy · ${h(scope(top))} · ${bytes(top.size)} · ${h(new Date(top.created).toLocaleString())}</summary>
 ${brief('SHA-256 · check this value on the independent copy')}<code id="backupDigest">${h(top.sha256)}</code>
 ${recent
   .slice(1)
   .map((x) =>
     '<div>'+link(scope(x)+' · '+new Date(x.created).toLocaleString() + ' · ' + bytes(x.size), '/v1/backups/' + x.id, 'plain tight')+'<code>'+h(x.sha256)+'</code></div>',
   )
   .join('')}
 </details>`
     : ''
 }</section>`;
}
function backup() {
  const b = state.desk;
  const ready =
    b.paused && !b.jobs.some((j) => ['running', 'stopping'].includes(j.state)) && !b.hold && !b.fault;
  const tip =
    '<p>Includes source media, recordings, review notes and saved versions. Protect the ZIP like the originals. Save it to a separate disk and keep the SHA-256 receipt.</p><small>Save every tab first. Work pauses during the copy. Models, browser drafts and the separate review library need their own backups.</small>';
  openDialog(
    'Private backup',
    !b.paused
      ? '<p>Pause the queue first. Active jobs can finish.</p>' +
          button('Pause queue', 'pauseForBackup', '', 'primary')
      : !ready
        ? '<p>Allow active jobs to finish and resolve any worker hold. Then open Backups again.</p>'
        : form(
            'privateCopy',
            tip +
              select('Backup scope','project',{'':'Entire workspace',...Object.fromEntries(b.projects.map(x=>[x.id,x.name+' · '+x.id.slice(0,8)]))},'') +
              brief('One project restores to a separate paused workspace. Keep full workspace backups too.') +
              check('I have saved all work and can store this private copy.', 'confirmed', false, true) +
              submit('Create private backup') +
              button('Review reusable storage', 'cache', '', 'plain tight'),
          ),
  );
}
export function titleList(text) {
  if (!text.trim()) return null;
  const result = new Set();
  for (const part of text.split(',')) {
    const m = /^(\d{1,2})(?:\s*-\s*(\d{1,2}))?$/.exec(part.trim());
    if (!m || +m[1] < 1 || +(m[2] || m[1]) < +m[1])
      throw Error('Use title numbers from 1 to 99, like 1-3, 5.');
    for (let i = +m[1]; i <= +(m[2] || m[1]); i++) {
      if (result.has(i)) throw Error('Title ' + i + ' is listed twice.');
      result.add(i);
      if (result.size > 40) throw Error('Select up to 40 titles.');
    }
  }
  return [...result];
}

async function batch(id) {
  const items = await api('inbox'),
    project = state.desk.projects.find((x) => x.id === id);
  const choices = items
    .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }))
    .map(
      (x) =>
        `<label class="check"><input type="checkbox" name="ids" value="${h(x.id)}"><span>${h(x.name)} · ${bytes(x.size)}</span></label>`,
    )
    .join('');
  openDialog(
    'Add from inbox',
    choices
      ? form(
          'batch',
          `<input type="hidden" name="project" value="${h(id)}">
    <input type="search" id="findSource" placeholder="Find a movie or disc" aria-label="Find inbox files">
    <div class="split"><div class="actions">${button('Select visible', 'selectInbox', '', 'tight')}${button('Clear selection', 'clearInbox', '', 'tight plain')}</div>
    <small id="batchCount" role="status"></small></div>
    <div class="cues stack small" id="batchFiles">${choices}</div>
    <div id="discMap" hidden>${input('DVD title numbers (optional)', 'titles', '', 'placeholder="1-4, 7" maxlength="200"')}<small id="titleSummary" role="status"></small></div>` +
            check('Analyze movies after import', 'analyze', project.mode !== 'manual') +
            '<small>Up to 40 files. Originals stay in place. For several programs on one DVD, select only that ISO. Each title needs a picture and soundtrack check.</small><div id="batchNote" role="status"></div>' +
            submit('Add selected files'),
        )
      : '<p>The inbox is empty. Place movies or DVD images in the configured inbox, or add one episode and choose a file.</p>',
  );
  if (!choices) return;
  const f = $('[data-form=batch]');
  const boxes = [...f.querySelectorAll('[name=ids]')];
  const titles = f.elements.titles;
  const normalized = (s) => s.normalize('NFKC').toLocaleLowerCase();
  function refresh() {
    const q = normalized($('#findSource').value.trim());
    const picked = [];
    let shown = 0,
      hidden = 0,
      total = 0;
    boxes.forEach((box, i) => {
      const item = items[i];
      const visible = normalized(item.name).includes(q);
      box.parentElement.hidden = !visible;
      if (visible) shown++;
      if (box.checked) {
        picked.push(item);
        total += item.size;
        if (!visible) hidden++;
      }
    });
    $('#batchCount').textContent =
      shown +
      ' shown · ' +
      picked.length +
      ' selected · ' +
      bytes(total) +
      (hidden ? ' · ' + hidden + ' hidden' : '');
    const disc = picked.length === 1 && /\.iso$/i.test(picked[0].name);
    $('#discMap').hidden = !disc;
    if (titles.dataset.disc !== (disc ? picked[0].id : '')) titles.value = '';
    titles.dataset.disc = disc ? picked[0].id : '';
    titles.disabled = !disc;
    const analyze = f.elements.analyze;
    analyze.disabled = !picked.some((x) => !/\.iso$/i.test(x.name));
    let valid = picked.length > 0 && picked.length <= 40;
    if (disc) {
      try {
        const nums = titleList(titles.value);
        $('#titleSummary').textContent = nums
          ? nums.length + ' episode entries · Titles ' + nums.join(', ')
          : 'Blank creates one entry. List known DVD titles to create one episode per title.';
      } catch (err) {
        valid = false;
        $('#titleSummary').textContent = err.message;
      }
    }
    f.querySelector('[type=submit]').disabled = !valid;
    f.querySelector('[data-act=selectInbox]').disabled = shown === 0 || shown + hidden > 40;
  }
  f.setSelection = (add) => {
    for (const box of boxes) if (!add || !box.parentElement.hidden) box.checked = add;
    refresh();
  };
  f.addEventListener('input', refresh);
  refresh();
}
export function initFlow({ handlers, forms, render, save }) {
  Object.assign(handlers, {
    cache: async () => {
      if (!state.desk.paused) throw Error('Pause the queue before reviewing storage.');
      openDialog(
        'Reusable storage',
        '<p role="status">Checking shot segments against the verified versions…</p>',
      );
      const result = await api('storage', { action: 'estimate' });
      openDialog(
        'Reusable storage',
        result.count
          ? form(
              'trim',
              `<input type="hidden" name="basis" value="${h(result.basis)}"><p>${result.count} reusable segments · ${bytes(result.size)} across all projects.</p><p>Trimming keeps original files, recordings, saved versions and backups. Future edits may need to render those shots again.</p>` +
                check('Clear just these verified cache files.', 'confirmed', false, true) +
                submit('Clear reusable segments'),
            )
          : '<p>No saved shot segments are eligible for cleanup.</p>',
      );
    },
    plan: recipe,
    batch,
    selectInbox: (_, btn) => btn.form.setSelection(true),
    clearInbox: (_, btn) => btn.form.setSelection(false),
    backup,
    pauseForBackup: async () => {
      await api('queue', { action: 'pause' });
      closeDialog(true);
      await render();
      backup();
    },
  });
  for (const action of ['resumeFlow', 'stopFlow'])
    handlers[action] = async () => {
      hold();
      if (
        action === 'stopFlow' &&
        !confirm('Stop automatic processing after the current step? Your saved work stays available.')
      )
        return;
      await save(action, {});
      await render();
    };
  Object.assign(forms, {
    startFlow: async (p) => {
      await save('startFlow', {
        by: p.by,
        checked: !!p.checked,
        basis: here().planBasis,
        speech: p.speech || null,
        translate: !!p.translate,
        voice: !!p.voice,
      });
      closeDialog(true);
      await render();
    },
    batch: async (p, f) => {
      const ids = new FormData(f).getAll('ids');
      if (!ids.length || ids.length > 40) throw Error('Select between one and 40 files.');
      const titles = titleList(p.titles || '');
      $('#batchNote').textContent = 'Verifying original media. Large files take time…';
      const r = await api('projects/' + p.project + '/import', { ids, titles, analyze: !!p.analyze });
      closeDialog(true);
      await render();
      if (r.issues.length)
        openDialog(
          r.added.length + ' added · ' + r.issues.length + ' need review',
          r.issues.map((x) => `<p><strong>${h(x.name)}</strong> · ${h(x.detail)}</p>`).join(''),
        );
      else toast(r.added.length + ' added. Check each source before continuing.');
    },
    trim: async (p) => {
      const result = await api('storage', { action: 'trim', basis: p.basis, confirmed: !!p.confirmed });
      closeDialog(true);
      await render();
      toast('Cleared ' + result.removed + ' reusable segments · ' + bytes(result.size));
    },
    privateCopy: async (p) => {
      await api('backups', { confirmed: !!p.confirmed, project: p.project || null });
      closeDialog(true);
      await render();
    },
  });
  document.addEventListener('change', (ev) => {
    if (ev.target.name === 'fromInbox') {
      const f = ev.target.form.elements.episode;
      f.disabled = ev.target.checked;
      f.closest('label').hidden = ev.target.checked;
    }
  });
}
