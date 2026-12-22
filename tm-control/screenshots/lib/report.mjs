// index.html: one file to open from disk, beside the before and after folders. No script, nothing from the internet.

const ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }
const text = (value) => String(value ?? '').replace(/[&<>"']/g, (character) => ESCAPES[character])
const address = (side, shot) => text(`${side}/${shot.file.split('/').map(encodeURIComponent).join('/')}`)

const STYLE = `
  body { margin: 0 auto; max-width: 1800px; padding: 24px; font: 15px/1.5 system-ui, sans-serif; color: #1b1f24; background: #f4f5f7; }
  h1 { font-size: 24px; } h2 { font-size: 19px; margin-top: 40px; } h3 { font-size: 16px; margin: 32px 0 4px; }
  p { margin: 4px 0; } ul { margin: 4px 0; }
  table { border-collapse: collapse; } th, td { text-align: left; padding: 3px 12px 3px 0; border-bottom: 1px solid #d5d9de; }
  .cells { display: grid; gap: 16px; margin-top: 8px; }
  .phone { grid-template-columns: repeat(auto-fill, 392px); } .desk { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  figure { margin: 0; } figcaption { color: #57606a; }
  .frame { border: 1px solid #b6bcc4; background: #000; }
  .phone .frame { height: 812px; overflow-y: scroll; } .phone img { width: 375px; } .desk img { width: 100%; }
  img { display: block; }
  .stack { display: grid; isolation: isolate; align-items: start; } .stack img { grid-area: 1 / 1; }
  .stack img + img { mix-blend-mode: difference; }
`

const picture = (side, shot) =>
  `<a href="${address(side, shot)}"><img loading="lazy" alt="" src="${address(side, shot)}"></a>`
const cell = (caption, inside) => `<figure><figcaption>${caption}</figcaption><div class="frame">${inside}</div></figure>`
const heading = (row) => `<h3>${text(`${row.state} / ${row.page} · ${row.viewport} · ${row.kind}`)}</h3>`
const cells = (row, inside) => `<div class="cells ${row.viewport === 'phone' ? 'phone' : 'desk'}">${inside.join('')}</div>`

function amount(share) {
  if (share === null || share === undefined) return 'how much differs was not counted'
  return `${share < 0.001 ? 'under 0.1%' : `${(share * 100).toFixed(1)}%`} of the picture differs`
}

function changedRow(row) {
  const { before, after } = row
  const heights = before.height === after.height ? `${after.height} px tall, as before` : `${before.height} px tall before, ${after.height} px after`
  const both = `<div class="stack"><img loading="lazy" alt="" src="${address('before', before)}"><img loading="lazy" alt="" src="${address('after', after)}"></div>`
  const three = [cell('Before', picture('before', before)), cell('After', picture('after', after)), cell('Difference', both)]
  return `${heading(row)}<p>${heights} · ${amount(row.share)}</p>${cells(row, three)}`
}

function oneSided(row) {
  const [side, caption] = row.after ? ['after', 'After'] : ['before', 'Before']
  return `${heading(row)}<p>${row[side].height} px tall</p>${cells(row, [cell(caption, picture(side, row[side]))])}`
}

function tree(name, run) {
  if (!run) return `<p><b>${name}:</b> no pictures. Everything below is new.</p>`
  const { ref, commit, changed } = run.tree
  const what = `${ref ?? 'the working tree'} at ${commit}${changed ? ', with changes not committed' : ''}`
  return `<p><b>${name}:</b> ${text(what)}, taken ${text(run.made_at)}</p>`
}

const list = (items, none) => (items.length ? `<ul>${items.map((item) => `<li>${item}</li>`).join('')}</ul>` : `<p>${none}</p>`)

function needsALook({ issues, refused_origins: refused, records }) {
  const wide = records.filter((record) => record.viewport === 'phone' && record.overflow_x > 0)
  return [
    '<h2>Needs a look</h2>',
    list(
      issues.map(({ where, kind, text: said }) => `${text(where)}: ${text(kind)}: ${text(said)}`),
      'No page had an error, and none landed on another address.',
    ),
    refused.length ? '<p>Addresses off the machine that a page asked for, all refused:</p>' : '',
    list(refused.map(text), 'No page asked for anything off the machine.'),
    wide.length ? '<p>Pages that scroll sideways at 375 px:</p>' : '',
    list(
      wide.map((record) => `${text(`${record.state} / ${record.page}`)}, by ${text(record.overflow_x)} px`),
      'No page scrolls sideways at 375 px.',
    ),
  ].join('\n')
}

function measures(before, after) {
  const key = ({ state, page, viewport }) => `${state}/${page}/${viewport}`
  const height = (record) => (record?.shots.full ?? Object.values(record?.shots ?? {})[0])?.height
  const old = new Map((before?.records ?? []).map((record) => [key(record), record]))
  const rows = after.records.map((record) => {
    const was = height(old.get(key(record)))
    const now = height(record)
    const values = [
      `${record.state} / ${record.page}`, record.viewport, now, was !== undefined && was !== now ? was : '', record.h1 ?? 'none',
      record.h2_count, record.folds_opened,
    ]
    return `<tr>${values.map((value) => `<td>${text(value)}</td>`).join('')}</tr>`
  })
  const head = ['Page', 'Width', 'Height, px', 'Height before', 'Title (h1)', 'Sections (h2)', 'Folds opened']
  return `<h2>Measures</h2><table><tr>${head.map((name) => `<th>${name}</th>`).join('')}</tr>${rows.join('\n')}</table>`
}

// `before` may be null: the report is then a gallery of one run
export function renderIndex({ before, after, rows }) {
  const of = (status) => rows.filter((row) => row.status === status)
  const [changed, added, gone, same] = ['changed', 'new', 'gone', 'same'].map(of)
  const section = (title, group, render) => (group.length ? `<h2>${title} (${group.length})</h2>\n${group.map(render).join('\n')}` : '')
  const link = (row) => `<li><a href="${address('after', row.after)}">${text(row.key)}</a></li>`
  return `<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>The control app, before and after</title><style>${STYLE}</style></head>
<body>
<h1>The control app, before and after</h1>
${tree('Before', before)}
${tree('After', after)}
<p>${changed.length} changed, ${added.length} new, ${gone.length} gone, ${same.length} same</p>
${needsALook(after)}
${section('Changed', changed, changedRow)}
${section('New', added, oneSided)}
${section('Gone', gone, oneSided)}
<h2>Same (${same.length})</h2>
<details><summary>Pictures with no difference at all</summary><ul>${same.map(link).join('')}</ul></details>
${measures(before, after)}
</body>
</html>
`
}
