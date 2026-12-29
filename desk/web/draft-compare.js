// A restored draft is a proposal. Never apply it directly to the episode.
const fields = {
  in: 'In (ms)', out: 'Out (ms)', en: 'English', source: 'Source',
  kind: 'Type', speaker: 'Speaker', meaning: 'Meaning', dub: 'Dub line',
  direction: 'Direction', sdh: 'Sound description', position: 'Placement',
  uncertain: 'Needs review',
};
export function compareDraft(base, current, local) {
  if (!current?.id || current.id !== local.id || (base && base.id !== local.id))
    throw Error('The original subtitle is no longer available.');
  const merged = { ...current };
  const differences = [];
  for (const [key, label] of Object.entries(fields)) {
    const now = current[key], mine = local[key], prior = base?.[key];
    if (now === mine) continue;
    const choice = !base ? null : now === prior ? 'draft' : mine === prior ? 'episode' : null;
    if (choice === 'draft') merged[key] = mine;
    differences.push({ key, label, prior, now, mine, choice });
  }
  // Two individually usable edits may overlap when combined. Let the editor
  // choose either stored boundary instead of trapping an invalid auto-merge.
  if (!Number.isInteger(merged.in) || !Number.isInteger(merged.out) ||
      merged.in >= merged.out || differences.some(d => ['in','out'].includes(d.key) && !d.choice)) {
    for (const field of differences)
      if (field.key === 'in' || field.key === 'out') field.choice = null;
  }
  return { merged, differences };
}

export function resolveDraft(comparison, selected) {
  const result = { ...comparison.merged };
  for (const change of comparison.differences) {
    if (change.choice) continue;
    const choice = selected[change.key];
    if (choice !== 'draft' && choice !== 'episode') throw Error('Choose a version for each conflict.');
    result[change.key] = choice === 'draft' ? change.mine : change.now;
  }
  if (!Number.isInteger(result.in) || !Number.isInteger(result.out) || result.in >= result.out)
    throw Error('Choose a positive time range. You can also return and copy the draft text.');
  result.uncertain = true;
  return result;
}
