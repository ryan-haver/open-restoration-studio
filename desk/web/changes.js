// Report both directions. Only compatible saved items have a restore action.
export function changesSince(before, current) {
  const changes = [];
  const same = (a, b) => {
    if (a === b) return true;
    if (!a || !b || typeof a !== 'object' || typeof b !== 'object') return false;
    if (Array.isArray(a) !== Array.isArray(b)) return false;
    const keys = Object.keys(a);
    return keys.length === Object.keys(b).length && keys.every(k => Object.hasOwn(b,k) && same(a[k], b[k]));
  };
  function compare(kind, saved, working, key) {
    const remaining = new Map(working.map(x => [key(x), x]));
    const add = (index, prior, now) => {
      if (same(prior, now)) return;
      const fields = [...new Set([...Object.keys(prior || {}), ...Object.keys(now || {})])]
        .filter(k => !same(prior?.[k], now?.[k]));
      const state = !prior ? 'Added' : !now ? 'Removed' : 'Changed';
      changes.push({ kind, index, prior, now, fields, state,
        restore: !!prior && (kind !== 'shot' || !!now) });
    };
    saved.forEach((x, i) => {
      const id = key(x);
      add(i, x, remaining.get(id));
      remaining.delete(id);
    });
    for (const x of remaining.values()) add(-1, undefined, x);
  }
  compare('cue', before.cues, current.cues, x => x.id);
  compare('shot', before.ranges, current.ranges, x => x.first + '/' + x.end);
  const takes = d => d.cues.flatMap((x,i) => d.selected[x.id] ?
    [{ id:x.id, take:d.selected[x.id], index:i }] : []);
  const old = takes(before), active = takes(current);
  const prior = new Map(old.map(x=>[x.id,x]));
  const now = new Map(active.map(x=>[x.id,x]));
  const currentIds = new Set(current.cues.map(x=>x.id));
  for (const id of new Set([...prior.keys(), ...now.keys()])) {
    const a = prior.get(id), b = now.get(id);
    if (same(a?.take, b?.take)) continue;
    changes.push({ kind:'take', index:a?.index, prior:a?.take, now:b?.take, id,
      state: !a ? 'Added' : !b ? 'Removed' : 'Changed', fields:['performance'],
      restore: !!a && currentIds.has(id) });
  }
  return changes;
}
