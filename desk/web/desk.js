import { remember, filterProjects, icon, quickSwitch } from './workspace.js';
import { mountView } from './view.js';
import {
  $,
  el,
  state,
  h,
  api,
  action,
  showError,
  clearError,
  toast,
  link,
  button,
  form,
  input,
  submit,
  next,
  menu,
  openDialog,
  closeDialog,
  modeOptions,
  bytes,
  check as choice,
  active,
  jobBox,
  stages,
} from './ui.js';
import { home, project, activity, episode, projectForm, workerCheck } from './pages.js';

import { initPicture, refreshPicture } from './picture.js';
import { initLanguage, refreshLanguage } from './language.js';
import { initVoice, refreshVoice } from './voice.js';
import { initDelivery } from './delivery.js';
import { initFlow, lead } from './flow.js';
import { guide } from './guide.js';
import { libraryChanged, refreshSeries, initSeries } from './series.js';
import { download } from './timing.js';
import { initNotes, openFinding } from './notes.js';
import { editTools, initEdits } from './edits.js';
import { capturing } from './capture.js';
import { copyOriginal } from './transfers.js';
let path = '',
  token = 0,
  ticker,
  uploads;
const busy = (b) => {
  state.busy = b;
  document.body.toggleAttribute('aria-busy', b);
  for (const form of el('main [data-form=selection], main [data-form=recipe]')) form.inert = b;
};
function headers() {
  const b = state.desk;
  const signal = b.fault ? 'Worker stopped' : b.paused ? 'Queue paused' :
    b.team ? b.team.role + ' · ' + b.team.id.slice(0, 18) : 'Local workspace';
  const indicator = $('#signal');
  if (indicator.textContent !== signal) indicator.textContent = signal;
  indicator.classList.toggle('warning', Boolean(b.fault || b.paused));
  const notice = $('#queueNotice');
  const message = indicator.classList.contains('warning') ? signal : '';
  if (notice.textContent !== message) notice.textContent = message;
  $('#storage').textContent = bytes(b.available) + ' available';
  $('#jobs').textContent = b.jobs.filter(active).length || '';
  for (const name of ['home', 'activity']) {
    const a = $('#' + name);
    if (name === (state.page === 'activity' ? 'activity' : 'home')) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  }
  if (b.fault) showError(Error(b.fault));
}
function schedule() {
  clearTimeout(ticker);
  if (
    !state.offline &&
    (state.desk?.jobs.some(active) || state.desk?.backup.busy || state.pending || state.transient)
  )
    ticker = setTimeout(tick, 670);
  else if (!state.offline && state.desk && !document.hidden)
    ticker = setTimeout(tick, state.desk.team ? 15000 : 30000);
}
function wake() {
  if (state.desk && !state.offline && !document.hidden) {
    clearTimeout(ticker);
    ticker = setTimeout(tick, 150);
  }
}
// Other tabs only need an invalidation signal. Fetch board data using
// this tab's own session, with polling as a fallback across devices.
try {
  const updates = new BroadcastChannel('studio-projects');
  updates.onmessage = wake;
  window.addEventListener('studio-change', () => updates.postMessage(null));
} catch { /* Polling also works where channels are unavailable. */ }
window.addEventListener('focus', wake);
document.addEventListener('visibilitychange', wake);
async function tick() {
  if (state.busy || menu().open || capturing()) {
    schedule();
    return;
  }
  const old = state.ep?.jobs.find(active),
    serial = token;
  try {
    const data = await api('desk');
    if (serial !== token) return;
    if (state.busy || menu().open || capturing()) return schedule();
    const previous = state.desk;
    state.transient = false;
    state.desk = data;
    headers();
    if (state.page === 'home' && !libraryChanged(previous, data)) {
      const free = $('#libraryFree');
      if (free && previous.available !== data.available) free.textContent = bytes(data.available) + ' free';
      return schedule();
    }
    if (state.page === 'project' && previous.paused === data.paused &&
        !data.jobs.some(active) && !libraryChanged(previous, data)) return schedule();
    if (state.page === 'activity') {
      const markup = activity();
      const main = $('#main');
      if (main.lastActivity === markup) return schedule();
      const current = document.activeElement;
      main.innerHTML = markup;
      main.lastActivity = markup;
      if (current && !current.isConnected) {
        const replacement = el('#main a,#main button').find(node => current.matches('a')
          ? current.href === node.href
          : current.dataset.act && current.dataset.act === node.dataset.act && current.dataset.id === node.dataset.id);
        (replacement || $('#main')).focus({ preventScroll: true });
      }
    }
    if (state.ep) {
      const job = data.jobs.find((j) => j.episode === state.ep.id);
      const now = data.episodes.find((x) => x.id === state.ep.id);
      if (
        (old && (!job || !active(job) || job.id !== old.id)) ||
        (now &&
          (now.rev !== state.ep.rev ||
            now.versions.master !== state.ep.versions.master ||
            Boolean(now.signatures.release) !== Boolean(state.ep.signatures.release) ||
            now.route?.state !== state.ep.route?.state ||
            now.route?.detail !== state.ep.route?.detail)) ||
        (!old && job && (active(job) || job.id !== state.ep.jobs[0]?.id || job.state !== state.ep.jobs[0]?.state))
      ) {
        if ($('[data-edited]')) {
          if (!state.pending) toast('The job changed. Save your draft before refreshing.');
          state.pending = true;
        } else {
          await render(true, data);
          return;
        }
      } else if (job && active(job) && $('#busy')) $('#busy').innerHTML = jobBox(job);
    } else if (state.page === 'project') refreshSeries();
    else if (state.page === 'home') {
      const focused = document.activeElement;
      const selection = focused?.id === 'findProjects' && [focused.selectionStart, focused.selectionEnd];
      await render(true, data);
      if (selection) {
        $('#findProjects')?.focus({ preventScroll: true });
        $('#findProjects')?.setSelectionRange(...selection);
      } else if (focused && !focused.isConnected) {
        const match = el('#main a,#main button').find(node => focused.href
          ? node.href === focused.href
          : focused.dataset.act && focused.dataset.act === node.dataset.act);
        (match || $('#main')).focus({ preventScroll: true });
      }
    }
  } catch (err) {
    state.transient = true;
    showError(err);
  }
  schedule();
}
async function render(background = false, board = null) {
  const s = ++token;
  clearTimeout(ticker);
  const [page, id, panel] = location.hash.slice(1).split('/');
  const b = board ?? await api('desk');
  if (s !== token) return;
  const episodeData = page === 'episode' ? await api('episodes/' + id) : null;
  if (s !== token) return;
  // A user can start editing, uploading or recording while the read is in flight.
  // Leave both the DOM and its episode revision intact until the next safe read.
  if (background && (state.busy || menu().open || capturing() || uploads || $('[data-edited]'))) {
    state.pending = true;
    return schedule();
  }
  clearError();
  state.desk = b;
  state.page = page || 'home';
  state.ep = episodeData;
  state.pending = false;
  state.transient = false;
  let markup;
  if (page === 'episode') markup = episode(panel);
  else if (page === 'project') markup = project(id);
  else if (page === 'activity') markup = activity();
  else markup = home();
  headers();
  $('#main').innerHTML = markup;
  $('#main').lastActivity = page === 'activity' ? markup : null;
  filterProjects();
  if (state.ep) remember(state.ep.id);
  refreshPicture();
  refreshLanguage();
  refreshVoice();
  document.title = (state.ep?.name || $('#main h1')?.textContent || 'Projects') + ' · Restoration Studio';
  if (path !== location.hash) {
    path = location.hash;
    toast('');
    $('#main').focus({ preventScroll: true });
    scrollTo(0, 0);
  }
  document.body.dataset.ready = 'true';
  if (state.ep) {
    for (const f of el('#main form')) f.dataset.rev = state.ep.rev;
    const finding = location.hash.split('/')[3];
    if (finding && /^[a-f0-9]{32}$/.test(finding)) {
      path = location.hash.split('/').slice(0, 3).join('/');
      window.history.replaceState(null, '', path);
      openFinding(finding);
    }
  }
  schedule();
}
// Only navigation retries reads. A lost write response must never replay a command.
async function openPage() {
  const loading = render();
  const serial = token;
  try {
    await loading;
  } catch (error) {
    if (serial !== token || state.offline) return;
    if (menu().open || capturing() || uploads || $('[data-edited]')) {
      window.history.replaceState(null, '', path || '#home');
      showError(error);
      schedule();
      return;
    }
    clearTimeout(ticker);
    state.desk = null;
    state.ep = null;
    state.pending = state.transient = false;
    document.body.removeAttribute('data-ready');
    $('#signal').textContent = 'Disconnected';
    $('#signal').classList.add('warning');
    for (const id of ['#queueNotice', '#storage', '#jobs']) $(id).textContent = '';
    showError(error);
    $('#main').innerHTML = `<section class="panel stack">
      <h1>Couldn’t open this workspace</h1>
      <p>Check that Projects is running, then try loading this page again.</p>
      <div class="actions">${button('Retry connection', 'retryPage', '', 'primary')}
      ${location.hash && location.hash !== '#home' ? link('Back to Projects', '#home') : ''}</div>
    </section>`;
    $('#main [data-act="retryPage"]').focus();
  }
}
function go(to) {
  if (location.hash === to) return render();
  location.hash = to;
}
async function wrap(fn) {
  if (state.busy) return;
  busy(true);
  clearError();
  toast('');
  try {
    await fn();
  } catch (e) {
    showError(e);
  } finally {
    busy(false);
    schedule();
  }
}
// Only reuse a save when the server confirmed that revision and the queue
// failed. Re-read before retrying in case only the response was lost.
const retry = new WeakMap();
function acceptedJob(fresh, before, kind) {
  const previous = new Set(before.jobs.map(job => job.id));
  return fresh.jobs.some(j => j.kind === kind && j.rev === before.rev && !previous.has(j.id));
}
function checkSettings(form, keys, message) {
  const fields = $(`main [data-form=${form}]`)?.elements;
  if (fields && keys.some(key => fields[key] && fields[key].value !== String(state.ep.draft[key])))
    throw Error(message);
}
function checkRecipe() {
  checkSettings('recipe', ['size','sampleLength','sampleStart','strength','treatment'],
    'Picture settings changed. Save and review a new sample or restore the previous settings.');
}
async function save(name, p, ep = state.ep) {
  if (['reviewShot', 'signPicture', 'startFlow', 'resumeFlow'].includes(name)) checkRecipe();
  const command = JSON.stringify([name, p]);
  const pending = retry.get(ep);
  if (pending && pending.name === name) {
    const fresh = await api('episodes/' + ep.id);
    if (acceptedJob(fresh, pending.saved, pending.kind)) {
      await render();
      throw Error('The earlier job was received. Check Activity before starting another.');
    }
    if (fresh.rev !== pending.saved.rev)
      throw Error('This episode changed. Review the latest version before saving.');
    if (pending.saved.command === command) return pending.saved;
    ep = fresh;
  }
  const { rev } = await action(name, p, ep);
  return { ...ep, rev, command, savedAction: name };
}
async function run(kind, e = state.ep) {
  const serial = token;
  try {
    await action('queue', { kind }, e);
  } catch (error) {
    if (serial !== token || state.ep?.id !== e.id) throw error;
    if (e.command) retry.set(state.ep, { name: e.savedAction, saved: e, kind });
    const fresh = await api('episodes/' + e.id).catch(() => null);
    if (serial !== token) throw error;
    if (!fresh) throw Error('Connection lost. Check Activity before retrying the job.');
    if (acceptedJob(fresh, e, kind)) {
      await render();
      toast('The job is already in Activity. Check its status there.');
      return;
    }
    if (e.command && fresh.rev === e.rev) {
      await render();
      if (state.ep?.id === e.id && state.ep.rev === e.rev)
        retry.set(state.ep, { name: e.savedAction, saved: e, kind });
      throw Error('Settings saved. The job did not start. ' + error.message);
    }
    throw error;
  }
  if (serial === token) await render();
}
async function upload(fileData, role = 'source', cue = null) {
  let receipt;
  if (!fileData) return;
  const e = state.ep;
  const status = $('#transfer');
  status.innerHTML = `<div class="split">Copying ${h(fileData.name)}${button('Stop transfer', 'stopUpload', '', 'tight')}</div><progress max="100"></progress>`;
  if (role === 'source' && window.crypto?.subtle) {
    uploads = new AbortController();
    try {
      await copyOriginal(fileData, e, state.desk.guard, status, uploads.signal);
    } catch (error) {
      if ($('#pick')) $('#pick').value = '';
      const message = uploads.signal.aborted ? 'Transfer stopped.' : error.message;
      throw Error(message + ' Check the episode or choose the same file to resume.');
    } finally {
      uploads = null;
      status.replaceChildren();
    }
  } else await new Promise((resolve, reject) => {
    const req = new XMLHttpRequest();
    uploads = req;
    req.open(
      'POST',
      '/v1/episodes/' + e.id + '/upload?role=' + role + '&name=' + encodeURIComponent(fileData.name),
    );
    req.setRequestHeader('X-Desk-Key', state.desk.guard);
    req.setRequestHeader('X-Episode-Revision', String(e.rev));
    req.setRequestHeader('Content-Type', 'application/octet-stream');
    req.upload.onprogress = (ev) => {
      if (ev.lengthComputable) status.querySelector('progress').value = (100 * ev.loaded) / ev.total;
    };
    req.responseType = 'json';
    req.onload = () => {
      if (req.status !== 201) {
        reject(Error(req.response?.error || 'The upload could not be saved.'));
      } else if (!Number.isInteger(req.response?.rev) || req.response.rev <= e.rev) {
        reject(Error('Upload confirmation was incomplete. Check episode media before retrying.'));
      } else {
        receipt = req.response;
        resolve();
      }
    };
    req.onabort = () => reject(Error('Transfer stopped. Choose the original to retry.'));
    req.onerror = () => reject(Error('Transfer failed. Check the local workspace.'));
    req.send(fileData);
  }).finally(() => {
    uploads = null;
    status.innerHTML = '';
  });
  window.dispatchEvent(new Event('studio-change'));
  await render();
  if (role === 'take' && cue && state.ep?.id === e.id && receipt?.asset) {
    const form = $('[data-form=takeRequest]');
    if (form?.elements.cue.value === cue && form.elements.asset)
      form.elements.asset.value = receipt.asset;
  }
}
function history() {
  const e = state.ep;
  const items = e.jobs
    .filter((j) => j.state === 'done' && !j.kind.startsWith('export_'))
    .map(
      (j) =>
        `<div class="split"><div><strong>${h(stages[j.kind])}</strong><p class="muted">${h(new Date(j.ended).toLocaleString())}</p></div>${button('Use a copy', 'fork', j.id, 'tight')}</div>`,
    );
  openDialog(
    'Version history',
    `${editTools(e)}<p>Start from an earlier verified version. Current results stay in history. Check dependent steps again.</p><div class="stack">${items.join('<hr>') || '<p>No versions yet.</p>'}</div>`,
  );
}
const handlers = {
  retryPage: openPage,
  help: guide,
  switchWorkspace: quickSwitch,
  workerCheck,
  practiceInfo: () => openDialog(
    'Try a sample',
    `<div class="stack">
    <p>Practice in Manual mode with a six-second timing chart, three clicks and an English subtitle file. You control every step. No model or download is needed.</p>
    <p>Studio keeps the sample in a separate project in this workspace. Opening it again resumes your work. Allow space for versions and a backup. Your other episodes stay unchanged.</p>
    <div id="practiceStatus" role="status"></div>
    ${button('Open practice project', 'practice', '', 'primary')}
    </div>`,
  ),
  practice: async (_, btn) => {
    const line = $('#practiceStatus');
    line.textContent = 'Preparing the timing chart locally…';
    btn.disabled = true;
    try {
      const item = await api('practice', { confirmed: true });
      closeDialog(true);
      const prior = state.desk.episodes.find((e) => e.id === item.id);
      await go(next(item, prior ? lead(prior) : 'media'));
    } finally {
      line.textContent = '';
      btn.disabled = false;
    }
  },
  workload: async id => {
    const data = await api('projects/'+id+'/workload');
    const rows = data.episodes.flatMap(e => e.assignments.map(a =>
      '<article><strong>'+ h(e.name) + ' · '+h(a.track)+' · frame '+a.frame+'</strong><p>'+
      h([a.severity,a.owner || 'Unassigned',a.due || 'No deadline',a.state].join(' · '))+'</p>'+
      link('Open episode',next({id:e.episode},''),'tight')+'</article>'));
    openDialog('Production report',
      '<p>'+data.episodes.length+' episodes · '+data.total.cues+' cues · '+data.total.selected+
      ' selected performances · '+data.total.holds+' holds</p><small>Logical asset references · '+bytes(data.assetBytes)+
      '. Repeated sources count separately.</small><p>'+h(Object.entries(data.jobs).map(([k,n])=>k+' '+n).join(' · '))+'</p>'+
      (data.queueForecast.length ? '<details><summary>Estimated queue time and output</summary>' +
        '<small>Queued work only. Median of up to 20 recent jobs of each type in this project. Allow extra room for scratch, different shot lengths and other projects.</small>' +
        data.queueForecast.map(x => '<p>'+h(x.kind)+' × '+x.queued+' · '+
          (x.samples < 3 ? 'Needs three completed examples' : Math.ceil(x.seconds / 60)+' min · '+bytes(x.outputBytes)+' from '+x.samples+' samples')+'</p>').join('')+'</details>' : '') +
      button('Save report','downloadWorkload')+input('Filter assignments','assignments','','type="search"')+
      '<div id="assignments" class="cues">'+(rows.join('')||'No open findings.')+'</div>');
    handlers.downloadWorkload = () => download('workload-'+id+'.json',JSON.stringify(data,null,2));
    $('[name=assignments]').oninput = ev => {
      ev.stopPropagation();
      for (const row of el('#assignments article')) row.hidden = !row.textContent.toLowerCase().includes(ev.target.value.toLowerCase());
    };
    for (const a of el('#assignments a')) a.onclick = () => closeDialog(true);
  },
  template: id => openDialog('Use as template', form('template',
    '<p>Copy project defaults into an independent project. Media, performers, approvals and jobs stay behind.</p>'+
    '<input type="hidden" name="template" value="'+h(id)+'">'+input('Project name','name','','required maxlength="80"')+
    choice('Copy series bible','bible')+choice('Create empty episodes with the same names','titles')+submit('Create from template'))),
  new: () => openDialog('New project', projectForm()),
  episode: (id) =>
    openDialog(
      'Add episode',
      form(
        'episode',
        `<input type="hidden" name="project" value="${h(id)}">` +
          input('Episode or scene title', 'name', '', 'required maxlength="100" autofocus') +
          submit('Add episode'),
      ),
    ),
  dismiss: () => closeDialog(),
  mode: () =>
    openDialog(
      'Operating mode',
      form(
        'mode',
        modeOptions(state.ep.draft.mode) +
          '<p class="muted">Switching stops automation and clears the active sample, picture, English and sound approvals. Manual also removes active AI assignments. Saved versions remain in History.</p>' +
          submit('Set mode'),
      ),
    ),
  history,
  fork: async (id) => {
    if (confirm('Start a revision using these saved settings and results? Recheck changed stages and cast. Release approval will be cleared.')) {
      await save('fork', { id });
      closeDialog(true);
      await go(next(state.ep, ''));
    }
  },
  pick: () => $('#pick').click(),
  inbox: async () => {
    const items = await api('inbox');
    openDialog(
      'Read-only inbox',
      `<div class="stack"><p>No copy is made. Keep the original in place while working. Large files take time to verify.</p>${items.map((x) => button(x.name + ' · ' + bytes(x.size), 'chooseInbox', x.id)).join('') || '<p>Add files to the configured Inbox folder or use Choose file.</p>'}<div id="inbox-progress" role="status"></div></div>`,
    );
  },
  chooseInbox: async (asset) => {
    $('#inbox-progress').textContent = 'Checking source identity…';
    await save('inbox', { asset });
    closeDialog(true);
    await render();
  },
  run: (kind) => {
    if (kind === 'render') checkRecipe();
    return run(kind);
  },
  acknowledge: async (id) => {
    if (
      !confirm(
        'Did you verify that the interrupted worker and its children have stopped and the device is free?',
      )
    )
      return;
    await api('queue', { action: 'acknowledge', id, checked: true });
    await render();
  },
  quit: async () => {
    if (!confirm('Stop the production desk? Running work will need to be retried.')) return;
    await api('quit', {});
    state.offline = true;
    closeDialog(true);
    $('#main').textContent = 'Production desk stopped. Reopen Projects to continue.';
  },
};
for (const command of ['cancel', 'retry', 'pause', 'resume'])
  handlers[command] = async (id) => {
    if (command === 'cancel' && !confirm('Stop this job and keep the previous verified version?')) return;
    await api('queue', { action: command, id });
    await render();
  };
function requestId(form) {
  return form.dataset.requestId ||= Array.from(crypto.getRandomValues(new Uint8Array(16)),
    n => n.toString(16).padStart(2, '0')).join('');
}
const forms = {
  template: async (p, form) => {
    const project = await api('projects', {...p, titles:!!p.titles,bible:!!p.bible,requestId:requestId(form)});
    closeDialog(true);
    await go('#project/'+project.id);
  },
  new: async (p, form) => {
    for (const key of ['name', 'language', ...(p.fromInbox ? [] : ['episode'])]) {
      p[key] = p[key].trim();
      if (!p[key]) {
        form.elements[key].focus();
        throw Error({ name: 'Enter a project name.', language: 'Enter the spoken language.',
          episode: 'Enter a first episode title.' }[key]);
      }
    }
    const project = await api('projects', { ...p, requestId: requestId(form) });
    closeDialog(true);
    await go(project.episode ? next({ id: project.episode }, 'media') : '#project/' + project.id);
  },
  episode: async (p, form) => {
    const e = await api('projects/' + p.project + '/episodes', { ...p, requestId: requestId(form) });
    closeDialog(true);
    await go(next(e, 'media'));
  },
  mode: async (p) => {
    if (state.ep.draft.mode === p.mode) return closeDialog(true);
    if ($('main [data-edited]') && !confirm('Discard unsaved edits and change operating mode?')) return;
    await save('mode', p);
    closeDialog(true);
    await render();
  },
  selection: async (p) =>
    run(
      'probe',
      await save('selection', {
        title: Number(p.title || 1),
        angle: Number(p.angle || 1),
        audio: p.track ? Number(p.track) - 1 : Number(p.audio),
      }),
    ),
  confirm: async (p) => {
    checkSettings('selection', ['title','angle','audio'],
      'Program or soundtrack changed. Analyze the source again before building the reference.');
    return run(
      'conform',
      await save('confirm', {
        fields: p.fields,
        order: p.order,
        phase: p.phase !== '' ? Number(p.phase) : null,
        confirmed: !!p.confirmed,
        subtitleTrack: p.subtitleTrack?.startsWith('s') && p.subtitleTrack !== 'skip' ? Number(p.subtitleTrack.slice(1)) : null,
        tail: !!p.tail,
      }),
    );
  },
  approve: async (p) => {
    await save('approve', {
      name: p.name,
      checked: !!p.checked,
      digest: state.ep.digest,
      playback: p.playback,
      compared: !!p.compared,
      rights: !!p.rights,
      verification: state.ep.results.master.files['verification.json'].sha,
    });
    await render();
    toast('Version approved. Keep the verification record with the master.');
  },
};
if (navigator.platform.startsWith('Mac')) {
  $('#jump kbd').textContent = '⌘ K';
}
$('.skip').onclick = (event) => {
  event.preventDefault();
  $('#main').focus();
};
$('#home').insertAdjacentHTML('afterbegin', icon('folder'));
$('#activity').insertAdjacentHTML('afterbegin', icon('wave'));
mountView(toast);
const hooks = { handlers, forms, save, render, run, upload, wrap };
initPicture(hooks);
initLanguage(hooks);
initVoice(hooks);
initDelivery(hooks);
initFlow(hooks);
initSeries(hooks);
initNotes(hooks);
initEdits(hooks, () => !!uploads);
document.addEventListener('click', (e) => {
  const t = e.target.closest('[data-act]');
  if (!t) return;
  const name = t.dataset.act;
  if (!state.desk && name !== 'retryPage') return toast('Reconnect to Projects first.');
  if (name === 'stopUpload') {
    uploads?.abort();
    return;
  }
  if (capturing() && name !== 'stopLine') {
    toast('Finish the recording first.');
    return;
  }
  if (handlers[name]) wrap(() => handlers[name](t.dataset.id || '', t));
});
document.addEventListener('submit', (e) => {
  e.preventDefault();
  const f = e.target;
  const handler = forms[f.dataset.form];
  if (capturing()) {
    toast('Finish the recording first.');
    return;
  }
  if (handler)
    wrap(async () => {
      const p = Object.fromEntries(new FormData(f));
      const focused = document.activeElement;
      f.inert = true;
      try {
        await handler(p, f, e.submitter);
        delete f.dataset.edited;
      } finally {
        f.inert = false;
        if (f.isConnected && f.contains(focused) && document.activeElement === document.body)
          focused.focus();
      }
    });
});
document.addEventListener('input', (e) => {
  if (e.target.id === 'jumpQuery') return;
  if (e.target.id === 'findProjects') filterProjects();
  // The shot editor distinguishes navigation, pending boxes and actual edits.
  if (menu().contains(e.target) && !menu().querySelector('#boxmark') && e.target.name !== 'compareShot')
    menu().dataset.dirty = 'yes';
  const f = e.target.closest('main form');
  if (f) f.dataset.edited = 'true';
});
document.addEventListener('change', (e) => {
  if (e.target.id === 'pick') wrap(() => upload(e.target.files[0]));
});
document.addEventListener('keydown', (event) => {
  if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 'k' ||
      event.altKey || event.shiftKey || event.isComposing || event.defaultPrevented ||
      menu().open || !state.desk || state.offline) return;
  event.preventDefault();
  if (state.busy || capturing()) return toast('Finish the current operation first.');
  $('#jump').click();
});
menu().addEventListener('cancel', (e) => {
  e.preventDefault();
  if (!state.busy) closeDialog();
});
document.addEventListener('dragover', (e) => {
  e.preventDefault();
  e.target.closest('#drop')?.classList.add('over');
});
document.addEventListener('dragleave', (e) => e.target.closest('#drop')?.classList.remove('over'));
document.addEventListener('drop', (e) => {
  e.preventDefault();
  const area = e.target.closest('#drop');
  if (area) {
    area.classList.remove('over');
    wrap(() => upload(e.dataTransfer.files[0]));
  }
});
window.addEventListener('beforeunload', (e) => {
  if (capturing() || uploads || menu().dataset.dirty || $('[data-edited]')) {
    e.preventDefault();
    e.returnValue = '';
  }
});
window.addEventListener('hashchange', () => {
  if (capturing() || uploads) {
    window.history.replaceState(null, '', path || '#home');
    toast('Finish your transfer or recording first.');
    return;
  }
  if (
    location.hash !== path &&
    (uploads || $('[data-edited]') || menu().dataset.dirty) &&
    !confirm('Leave without saving your changes?')
  ) {
    window.history.replaceState(null, '', path || '#home');
    return;
  }
  if (menu().open) menu().dispatchEvent(new Event('discard'));
  closeDialog(true);
  openPage();
});
openPage();
