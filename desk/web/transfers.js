// Read one block at a time. A file with the same name and size may be a different cut.
const block = 8 * 1024 * 1024;
const hash = async (bytes) => new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
const hex = (bytes) => Array.from(bytes, (n) => n.toString(16).padStart(2, '0')).join('');

export async function copyOriginal(file, episode, guard, status, signal) {
  if (!file.size || file.size > 256 * 1024 ** 3) throw Error('Choose a nonempty file up to 256 GiB.');
  const revision = episode.rev;
  const progress = status.querySelector('progress');
  progress.max = file.size;
  const label = document.createElement('span');
  const detail = document.createElement('small');
  detail.className = 'advanced-only';
  status.append(label, detail);
  const inventory = new Uint8Array(Math.ceil(file.size / block) * 32);
  label.textContent = 'Checking local file…';
  const slice = (start) => file.slice(start, start + block);
  for (let start = 0; start < file.size; start += block) {
    signal.throwIfAborted();
    inventory.set(await hash(await slice(start).arrayBuffer()), (start / block) * 32);
    progress.value = Math.min(start + block, file.size);
  }
  const manifest = hex(await hash(inventory));
  const send = async (transfer, fields = {}, body = null, target = revision) => {
    const query = new URLSearchParams({ name: file.name, size: file.size, manifest, transfer, ...fields });
    const response = await fetch('/v1/episodes/' + episode.id + '/upload?' + query, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/octet-stream',
        'X-Desk-Key': guard,
        'X-Episode-Revision': String(target),
      },
      body,
      signal,
    });
    const result = await response.json();
    if (!response.ok) throw Error(result.error || 'Copy failed.');
    if (!Number.isSafeInteger(result.offset) || result.offset < 0 || result.offset > file.size ||
        (result.offset !== file.size && result.offset % block))
      throw Error('Unexpected copy position. Reload the episode.');
    return result;
  };
  const choose = (message, choices) =>
    new Promise((resolve, reject) => {
      signal.throwIfAborted();
      label.textContent = message + ' ';
      const abort = () => reject(signal.reason);
      signal.addEventListener('abort', abort, { once: true });
      for (const [text, value] of choices) {
        const choice = document.createElement('button');
        choice.type = 'button';
        choice.textContent = text;
        choice.onclick = () => {
          signal.removeEventListener('abort', abort);
          label.replaceChildren();
          resolve(value);
        };
        label.append(choice);
      }
    });
  let result = await send('status');
  while (result.stale) {
    const prior = result.stale;
    if (!Number.isSafeInteger(prior.revision) || prior.revision < 1 || prior.revision >= revision)
      throw Error('Reload this episode before managing older copies.');
    const discard = await choose(
      `Revision ${prior.revision} has an unfinished copy (${prior.bytes.toLocaleString()} bytes). ` +
      `Revision ${revision} cannot resume those blocks.`,
      [['Discard older partial copy and continue', true], ['Keep older copy and continue', false]],
    );
    if (!discard) break;
    await send('discard', {}, null, prior.revision);
    result = await send('status');
  }
  progress.value = result.offset;
  if (!result.complete && (result.offset || result.partial)) {
    const choices = [];
    if (!result.blocked) choices.push([result.verifyOnly ? 'Finish verification' : 'Resume copy', false]);
    if (!result.verifyOnly)
      choices.push([result.blocked ? 'Discard partial copy' : 'Discard partial copy and restart', true]);
    if (choices.length) {
      const restart = await choose(
        result.blocked || (result.verifyOnly
          ? 'The original is in place. Verify it to finish attaching it.'
          : `${Math.floor(100 * result.offset / file.size)}% already copied.`),
        choices,
      );
      if (restart) {
        const discardOnly = !!result.blocked;
        result = await send('discard');
        if (discardOnly) return;
        progress.value = 0;
        if (!result.complete) result = await send('status');
      }
    }
  }
  if (result.blocked) throw Error(result.blocked);
  while (result.offset < file.size) {
    const offset = result.offset;
    const i = offset / block;
    label.textContent = 'Copying original…';
    detail.textContent = `Block ${i + 1} of ${inventory.length / 32} · Episode revision ${revision}`;
    result = await send('block', { offset, sha: hex(inventory.subarray(i * 32, i * 32 + 32)) }, slice(offset));
    if (result.offset <= offset) throw Error('Transfer did not advance.');
    progress.value = result.offset;
  }
  label.textContent = 'Verifying every copied block…';
  if (!result.complete) result = await send('finish');
  if (!result.complete || result.rev !== revision + 1)
    throw Error('Check the current episode before retrying.');
}
