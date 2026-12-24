// Two runs side by side: which pictures belong together, which differ and by how much, and what to look at first.

// One row for each picture on either side, in the after run's order, then what only the before run has
export function pair(before, after) {
  const listed = (records) =>
    records.flatMap(({ state, page, viewport, shots }) =>
      Object.entries(shots).map(([kind, shot]) => ({ key: `${state}/${page}/${viewport}/${kind}`, state, page, viewport, kind, shot })),
    )
  const old = new Map(listed(before).map((picture) => [picture.key, picture]))
  const rows = listed(after).map(({ shot, ...row }) => {
    const earlier = old.get(row.key)
    old.delete(row.key)
    return { ...row, before: earlier?.shot ?? null, after: shot, status: earlier ? 'both' : 'new' }
  })
  return [...rows, ...[...old.values()].map(({ shot, ...row }) => ({ ...row, before: shot, after: null, status: 'gone' }))]
}

// Settles each row that has both pictures. One that couldn't be counted is changed, with no number, never the same.
export async function judge(rows, { same, count }) {
  const judged = []
  for (const row of rows) {
    if (row.status !== 'both') judged.push(row)
    else if (await same(row)) judged.push({ ...row, status: 'same' })
    else {
      let numbers = { changed_px: null, share: null }
      try {
        const { changed, total } = await count(row)
        numbers = { changed_px: changed, share: changed / total }
      } catch {
        // Its pictures are in the report, which says it wasn't counted
      }
      judged.push({ ...row, status: 'changed', ...numbers })
    }
  }
  return judged
}

const GROUPS = ['changed', 'new', 'gone', 'same']
const taller = (row) => (row.status === 'changed' ? Math.abs(row.after.height - row.before.height) : 0)
const share = (row) => (row.status === 'changed' ? (row.share ?? Infinity) : 0)
const down = (a, b) => (a === b ? 0 : b > a ? 1 : -1)

// What a reviewer should see first comes first: a page that grew or shrank, then by how much of the picture differs
export function order(rows) {
  return [...rows].sort(
    (a, b) =>
      GROUPS.indexOf(a.status) - GROUPS.indexOf(b.status) ||
      down(taller(a), taller(b)) ||
      down(share(a), share(b)) ||
      (a.key < b.key ? -1 : a.key > b.key ? 1 : 0),
  )
}
