// Read one block at a time. A file with the same name and size may be a different cut.
const block = 8 * 1024 * 1024;
const hash = async (bytes) => new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
const hex = (bytes) => Array.from(bytes, (n) => n.toString(16).padStart(2, '0')).join('');

export async function copyOriginal(file, episode, guard, status, signal) {
  if (!file.size || file.size > 256 * 1024 ** 3) throw Error('Choose a nonempty file up to 256 GiB.');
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
  const send = async (transfer, fields = {}, body = null) => {
    const query = new URLSearchParams({ name: file.name, size: file.size, manifest, transfer, ...fields });
    const response = await fetch('/v1/episodes/' + episode.id + '/upload?' + query, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/octet-stream',
        'X-Desk-Key': guard,
        'X-Episode-Revision': String(episode.rev),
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
  let result = await send('status');
  progress.value = result.offset;
  if (result.offset && !result.complete) {
    label.textContent = `${Math.floor(100 * result.offset / file.size)}% already copied. `;
    const restart = await new Promise((resolve, reject) => {
      signal.throwIfAborted();
      signal.addEventListener('abort', () => reject(signal.reason), { once: true });
      for (const [text, value] of [['Resume copy', false], ['Discard partial copy and restart', true]]) {
        const choice = document.createElement('button');
        choice.type = 'button';
        choice.textContent = text;
        choice.onclick = () => resolve(value);
        label.append(choice);
      }
    });
    label.textContent = '';
    if (restart) result = await send('discard');
  }
  while (result.offset < file.size) {
    const offset = result.offset;
    const i = offset / block;
    label.textContent = 'Copying original…';
    detail.textContent = `Block ${i + 1} of ${inventory.length / 32} · Episode revision ${episode.rev}`;
    result = await send('block', { offset, sha: hex(inventory.subarray(i * 32, i * 32 + 32)) }, slice(offset));
    if (result.offset <= offset) throw Error('Transfer did not advance.');
    progress.value = result.offset;
  }
  label.textContent = 'Verifying every copied block…';
  if (!result.complete) result = await send('finish');
  if (!result.complete || result.rev !== episode.rev + 1)
    throw Error('Check the current episode before retrying.');
}
