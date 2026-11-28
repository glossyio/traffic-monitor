// A release's notes, drawn as text. The notes come from GitHub, so only a short list of elements is drawn and
// everything else is the text it was typed as: no raw HTML, no image, and no link but an https one.
import { readdirSync, readFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it, vi } from 'vitest'
import ReleaseNotes from '../src/modules/update/ReleaseNotes.vue'
import { mountAlone } from './mount'

const ALLOWED = ['DIV', 'H3', 'H4', 'P', 'UL', 'OL', 'LI', 'STRONG', 'EM', 'CODE', 'PRE', 'BR', 'BLOCKQUOTE', 'A']
const ATTRIBUTES = ['href', 'target', 'rel', 'class']

// Read through a variable: Vite rewrites `new URL(path, import.meta.url)` into a served asset's address
const here = import.meta.url

function notes(markdown: string) {
  return mountAlone(ReleaseNotes, { markdown })
}

// The root and every element inside it
function elements(root: Element): Element[] {
  return [root, ...root.querySelectorAll('*')]
}

// How many levels below the root the deepest element sits
function deepest(root: Element): number {
  let most = 0
  for (const element of root.querySelectorAll('*')) {
    let depth = 0
    for (let at: Element | null = element; at && at !== root; at = at.parentElement) depth++
    most = Math.max(most, depth)
  }
  return most
}

const nestedList = (levels: number, marker: string) =>
  Array.from({ length: levels }, (_, i) => ' '.repeat(i * marker.length) + `${marker}level ${i + 1}`).join('\n')

const SAMPLE = [
  '# Traffic Monitor 0.8.1',
  "## What's new",
  'The Software update page shows a release\'s **notes** before you *update*, and `tm-control` keeps a history.',
  '### Before you update',
  '1. Download the database.\n2. Check the Status page.',
  '- One\n- Two\n  - Two and a half',
  '#### Known issues',
  '> A quote with **bold** in it.',
  '##### Small print',
  '```sh\nsudo systemctl status tm-control.service\n```',
  'Line one  \nline two',
].join('\n\n')

const RAW_HTML = [
  '<script>alert(1)</script>',
  '<img src=x onerror=alert(1)>',
  '<a href="https://github.com/">x</a>',
  '<iframe src="https://x"></iframe>',
  '<b>bold</b>',
  '<!-- note -->',
  '<style>p{display:none}</style>',
  'Before <img src=x onerror=alert(1)> after',
]

// Each address that isn't https, and the words that stay on the page
const NOT_HTTPS: [string, string][] = [
  ['[x](javascript:alert(1))', 'x'],
  ['[x](http://example.com)', 'x'],
  ['[x](data:text/html,x)', 'x'],
  ['[x](//example.com)', 'x'],
  ['[x](/path)', 'x'],
  ['[x](&#106;avascript:alert(1))', 'x'], // the scheme as an entity
  ['<javascript:alert(1)>', 'javascript:alert(1)'],
]

const IMAGE = '![alt](https://example.com/a.png)'
const IMAGE_IN_LINK = '[![alt](https://example.com/a.png)](https://example.com/)'

const REFERENCES = [
  'See [the release][rel], [the old page][old], and [the mail][mail].',
  '',
  '[rel]: https://github.com/glossyio/traffic-monitor/releases "The releases"',
  '[old]: http://example.com/old',
  '[mail]: mailto:someone@example.com',
].join('\n')

const LINKS =
  'Read [the release](https://github.com/glossyio/traffic-monitor/releases/tag/v0.8.1 "A title") or ' +
  'https://github.com/glossyio/traffic-monitor.'

// What the notes don't draw: a table, a rule, struck-out text, task boxes, and the address a reference names
const NOT_DRAWN: [string, string][] = [
  ['| a | b |\n|---|---|\n| 1 | 2 |', '| a | b |\n|---|---|\n| 1 | 2 |'],
  ['Above\n\n---\n\nBelow', '---'],
  ['It was ~~gone~~ back.', '~~gone~~'],
  ['- [ ] to do\n- [x] done', '[ ] to do'],
  ['- [ ] to do\n\n- [x] done', '[x] done'],
  ['[a][r]\n\n[r]: http://example.com/r', '[r]: http://example.com/r'],
]

// A language name never becomes a class: Vuetify's utility classes could hide or move the page
const CLASS_IN_LANGUAGE = '```d-none position-fixed\nstill shown\n```'

const LONG = (
  '## Changes\n\n' + '- A change with **bold**, *emphasis*, `code`, and [a link](https://github.com/)\n'.repeat(300)
).slice(0, 20_000)

// Text the lexer itself can't take apart: its own stack runs out
const TOO_DEEP_TO_READ = ['>'.repeat(20_000), '1. '.repeat(6_667).slice(0, 20_000)]

const EVERY_CASE = [
  SAMPLE,
  LINKS,
  ...RAW_HTML,
  ...NOT_HTTPS.map(([markdown]) => markdown),
  IMAGE,
  IMAGE_IN_LINK,
  REFERENCES,
  ...NOT_DRAWN.map(([markdown]) => markdown),
  CLASS_IN_LANGUAGE,
  '3. three\n4. four',
  LONG,
  nestedList(50, '- '),
  nestedList(50, '1. '),
  '>'.repeat(50) + ' deep',
  ...TOO_DEEP_TO_READ,
]

describe('ReleaseNotes', () => {
  it('draws headings, paragraphs, lists, emphasis, and code', () => {
    const root = notes(SAMPLE).element as HTMLElement
    const texts = (selector: string) => [...root.querySelectorAll(selector)].map((e) => e.textContent?.trim())

    expect(texts('h3')).toEqual(['Traffic Monitor 0.8.1', "What's new"])
    expect(texts('h4')).toEqual(['Before you update', 'Known issues', 'Small print'])
    expect(texts('p strong')).toEqual(['notes', 'bold'])
    expect(texts('p em')).toEqual(['update'])
    expect(texts('p code')).toEqual(['tm-control'])
    expect(texts('ol > li')).toEqual(['Download the database.', 'Check the Status page.'])
    expect(texts(':scope > ul > li > ul > li')).toEqual(['Two and a half'])
    expect(root.querySelector('blockquote')?.textContent?.trim()).toBe('A quote with bold in it.')
    expect(texts('pre > code')).toEqual(['sudo systemctl status tm-control.service'])
    const broken = [...root.querySelectorAll('p')].find((p) => p.querySelector('br'))
    expect(broken?.textContent).toBe('Line oneline two')
  })

  it('draws an https link that opens in a new tab and sends no referrer', () => {
    const links = notes(LINKS).findAll('a')
    expect(links.map((a) => [a.text(), a.attributes('href')])).toEqual([
      ['the release', 'https://github.com/glossyio/traffic-monitor/releases/tag/v0.8.1'],
      ['https://github.com/glossyio/traffic-monitor', 'https://github.com/glossyio/traffic-monitor'],
    ])
    for (const a of links) {
      expect(a.attributes('target')).toBe('_blank')
      expect(a.attributes('rel')).toBe('noopener noreferrer')
      expect(a.attributes('title')).toBeUndefined()
    }
  })

  it.each(RAW_HTML)('shows raw HTML as the text it was typed as: %s', (markdown) => {
    const wrapper = notes(markdown)
    expect(wrapper.text()).toContain(markdown)
    expect(wrapper.findAll('a')).toHaveLength(0)
    for (const element of elements(wrapper.element)) expect(ALLOWED).toContain(element.tagName)
  })

  it.each(NOT_HTTPS)('draws no link for an address that is not https: %s', (markdown, words) => {
    const wrapper = notes(markdown)
    expect(wrapper.findAll('a')).toHaveLength(0)
    expect(wrapper.text()).toContain(words)
  })

  it('loads no image', () => {
    const alone = notes(IMAGE)
    expect(document.querySelectorAll('img')).toHaveLength(0)
    expect(alone.text()).toBe(IMAGE)

    const linked = notes(IMAGE_IN_LINK)
    expect(document.querySelectorAll('img')).toHaveLength(0)
    const link = linked.get('a')
    expect(link.attributes('href')).toBe('https://example.com/')
    expect(link.text()).toBe(IMAGE)
  })

  it('draws a reference link only when its address is https', () => {
    const wrapper = notes(REFERENCES)
    const links = wrapper.findAll('a')
    expect(links.map((a) => [a.text(), a.attributes('href')])).toEqual([
      ['the release', 'https://github.com/glossyio/traffic-monitor/releases'],
    ])
    expect(links[0].attributes('title')).toBeUndefined()
    expect(wrapper.text()).toContain('See the release, the old page, and the mail.')
  })

  it.each(NOT_DRAWN)('shows what it does not draw as the text it was typed as: %s', (markdown, typed) => {
    const wrapper = notes(markdown)
    expect(wrapper.element.textContent).toContain(typed)
    for (const element of elements(wrapper.element)) expect(ALLOWED).toContain(element.tagName)
  })

  it('shows an ordered list that starts at another number as it was typed, so the numbers stay', () => {
    const wrapper = notes('3. three\n4. four')
    expect(wrapper.find('ol').exists()).toBe(false)
    expect(wrapper.element.textContent).toContain('3. three\n4. four')
  })

  it('takes no class from the notes', () => {
    const wrapper = notes(CLASS_IN_LANGUAGE)
    expect(wrapper.get('pre > code').text()).toBe('still shown')
    for (const element of elements(wrapper.element)) {
      expect(element.classList.contains('d-none')).toBe(false)
      expect(element.classList.contains('position-fixed')).toBe(false)
    }
  })

  it('sets no attribute but href, target, rel, and class, on any element', () => {
    for (const markdown of EVERY_CASE) {
      const wrapper = notes(markdown)
      for (const element of elements(wrapper.element)) {
        for (const name of element.getAttributeNames()) expect(ATTRIBUTES, `${element.tagName} ${name}`).toContain(name)
      }
      wrapper.unmount()
    }
  })

  it('keeps to the allowed elements for every case above', () => {
    for (const markdown of EVERY_CASE) {
      const wrapper = notes(markdown)
      const [root, ...inside] = elements(wrapper.element)
      expect(root.tagName).toBe('DIV')
      for (const element of inside) {
        expect(ALLOWED).toContain(element.tagName)
        expect(element.tagName).not.toBe('DIV')
      }
      wrapper.unmount()
    }
  })

  it('draws twenty thousand characters and fifty levels of nested lists without failing', () => {
    expect(LONG).toHaveLength(20_000)
    const long = notes(LONG)
    expect(long.findAll('li').length).toBeGreaterThan(200)
    expect(long.findAll('a').length).toBeGreaterThan(200)

    for (const marker of ['- ', '1. ']) {
      const wrapper = notes(nestedList(50, marker))
      expect(wrapper.findAll('li').length).toBeGreaterThan(5)
      expect(deepest(wrapper.element)).toBeLessThanOrEqual(20)
      // the levels past that are a paragraph as typed, one line each
      const rest = wrapper.get('li p').element.textContent ?? ''
      expect(rest.split('\n').map((line) => line.trim())).toContain(`${marker}level 50`)
    }

    const quotes = notes('>'.repeat(50) + ' deep')
    expect(quotes.findAll('blockquote').length).toBeGreaterThan(5)
    expect(quotes.text()).toContain('deep')
    expect(deepest(quotes.element)).toBeLessThanOrEqual(20)

    for (const markdown of TOO_DEEP_TO_READ) {
      const wrapper = notes(markdown)
      expect(wrapper.text()).toContain(markdown.slice(0, 1000))
      expect(deepest(wrapper.element)).toBeLessThanOrEqual(20)
    }
  })

  it('draws nothing for empty text', () => {
    for (const markdown of ['', '\n\n   \n']) {
      const wrapper = notes(markdown)
      expect(wrapper.element.childNodes).toHaveLength(0)
      expect(wrapper.text()).toBe('')
    }
  })

  it('draws nothing for notes that are not text', () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {}) // Vue's warning about the prop's type
    try {
      for (const markdown of [12345, null, { raw: '<b>x</b>' }, ['<b>x</b>']]) {
        const wrapper = mountAlone(ReleaseNotes, { markdown })
        expect(wrapper.element.tagName).toBe('DIV')
        expect(wrapper.element.childNodes).toHaveLength(0)
      }
    } finally {
      warn.mockRestore()
    }
  })

  it('never uses v-html or innerHTML', () => {
    const source = readFileSync(new URL('../src/modules/update/ReleaseNotes.vue', here), 'utf8')
    expect(source).not.toContain('v-html')
    expect(source).not.toContain('innerHTML')
    // nor anything else that turns text into HTML: marked's parse (its HTML output) included
    expect(source).not.toContain('outerHTML')
    expect(source).not.toContain('insertAdjacentHTML')
    expect(source).not.toMatch(/\bparse\s*\(/)
    expect(source).toContain('marked.lexer(')
  })

  it("leaves the license text as the app's only v-html", () => {
    const src = fileURLToPath(new URL('../src/', here))
    const files = readdirSync(src, { recursive: true, encoding: 'utf8' }).map((f) => join(src, f))
    const using = files.filter((f) => f.endsWith('.vue') && readFileSync(f, 'utf8').includes('v-html'))
    expect(using.map((f) => relative(src, f))).toEqual(['components/EulaText.vue'])
  })
})
