<!--
  A release's notes, as GitHub has them. They are text from the internet, so they never become HTML: marked's lexer
  splits the Markdown into tokens, and this component draws each token itself, with Vue's h(), from a short list:
  headings, paragraphs, lists, strong, emphasis, code, line breaks, block quotes, and links whose address starts
  https://. Everything else is the text it was typed as: raw HTML, images (so nothing is loaded), links to any other
  address (their words only), tables, rules, struck-out text, task boxes, reference definitions, and any token this
  list doesn't name. The only attributes set are href, target, rel, and class, and every class is a constant below,
  never a word from the notes.

  No element sits more than 20 levels inside the notes: a list, quote, or code block whose contents would go deeper
  is its text, with its lines, and so is inline markup past that depth. Notes the lexer can't take apart at all
  (thousands of nested quotes run its own stack out) are drawn whole, as text.
-->
<script lang="ts">
import { getDefaults, marked, type Token, type Tokens } from 'marked'
import { computed, defineComponent, h, type VNode } from 'vue'

type Drawn = VNode | string

const MAX_DEPTH = 20

// Vuetify's classes: the license text's spacing, and headings below the page's own section headings
const ROOT = 'text-body-1 text-break'
const HEADING = { h3: 'text-subtitle-1 font-weight-bold mb-2', h4: 'text-subtitle-2 font-weight-bold mb-2' }
const PARAGRAPH = 'mb-3'
const LIST = 'ps-6 mb-3'
const LIST_IN_ITEM = 'ps-6'
const QUOTE = 'border-s-lg ps-4 mb-3'
const CODE_BLOCK = 'text-body-2 text-pre-wrap mb-3'
const LINK = 'text-primary'
const TYPED = 'text-pre-wrap mb-3' // a block shown as it was typed keeps its lines

// A block shown as it was typed, in a paragraph of its own
function typedBlock(raw: string): Drawn[] {
  return [h('p', { class: TYPED }, raw.replace(/\n+$/, ''))]
}

// Block tokens whose elements sit `depth` levels inside the notes (the top level is 1)
function blocks(tokens: Token[], depth: number, inItem = false): Drawn[] {
  return tokens.flatMap((token) => block(token, depth, inItem))
}

function block(token: Token, depth: number, inItem: boolean): Drawn[] {
  switch (token.type) {
    case 'space': // blank lines
      return []
    case 'text': {
      // a tight list item's words: inline tokens, with no paragraph around them
      const text = token as Tokens.Text
      return text.tokens ? inlines(text.tokens, depth) : [text.text]
    }
    case 'checkbox': // a task box, at the start of a tight list item
      return [token.raw]
  }
  if (depth > MAX_DEPTH) return [token.raw]
  switch (token.type) {
    case 'heading': {
      const heading = token as Tokens.Heading
      const tag = heading.depth <= 2 ? 'h3' : 'h4'
      return [h(tag, { class: HEADING[tag] }, inlines(heading.tokens, depth + 1))]
    }
    case 'paragraph':
      return [h('p', { class: PARAGRAPH }, inlines((token as Tokens.Paragraph).tokens, depth + 1))]
    case 'list': {
      const list = token as Tokens.List
      // A list that starts at another number would be renumbered from 1 (no start attribute), so it stays as typed
      if (depth + 2 > MAX_DEPTH || (list.ordered && list.start !== 1)) break
      const items = list.items.map((item) => h('li', blocks(item.tokens, depth + 2, true)))
      return [h(list.ordered ? 'ol' : 'ul', { class: inItem ? LIST_IN_ITEM : LIST }, items)]
    }
    case 'blockquote':
      if (depth + 1 > MAX_DEPTH) break
      return [h('blockquote', { class: QUOTE }, blocks((token as Tokens.Blockquote).tokens, depth + 1))]
    case 'code': // the language named after the fence is left out
      if (depth + 1 > MAX_DEPTH) break
      return [h('pre', { class: CODE_BLOCK }, [h('code', (token as Tokens.Code).text)])]
  }
  // Raw HTML, tables, rules, reference definitions, and anything else
  return typedBlock(token.raw)
}

// Inline tokens whose elements sit `depth` levels inside the notes
function inlines(tokens: Token[] | undefined, depth: number): Drawn[] {
  return (tokens ?? []).flatMap((token) => inline(token, depth))
}

function inline(token: Token, depth: number): Drawn[] {
  switch (token.type) {
    case 'text':
    case 'escape': // what a backslash escape stands for: \* is *
      return [(token as Tokens.Text | Tokens.Escape).text]
    case 'link': {
      const link = token as Tokens.Link
      if (!link.href.startsWith('https://')) return inlines(link.tokens, depth) // its words, and no link
      if (depth > MAX_DEPTH) return [link.raw]
      const attributes = { href: link.href, target: '_blank', rel: 'noopener noreferrer', class: LINK }
      return [h('a', attributes, inlines(link.tokens, depth + 1))]
    }
  }
  if (depth > MAX_DEPTH) return [token.raw]
  switch (token.type) {
    case 'strong':
      return [h('strong', inlines((token as Tokens.Strong).tokens, depth + 1))]
    case 'em':
      return [h('em', inlines((token as Tokens.Em).tokens, depth + 1))]
    case 'codespan':
      return [h('code', (token as Tokens.Codespan).text)]
    case 'br':
      return [h('br')]
  }
  // Raw HTML, images, struck-out text, task boxes in a loose list, and anything else
  return [token.raw]
}

export default defineComponent({
  name: 'ReleaseNotes',
  props: { markdown: { type: String, required: true } },
  setup(props) {
    // A prop's type is only checked with a warning, so anything but text is no notes
    const markdown = computed(() => (typeof props.markdown === 'string' ? props.markdown : ''))
    // marked's own defaults, fresh each time, so a marked.use() elsewhere in the app can't change how notes are read
    const tokens = computed<Token[] | null>(() => {
      try {
        return marked.lexer(markdown.value, getDefaults())
      } catch {
        return null
      }
    })
    return () => {
      let drawn: Drawn[]
      try {
        drawn = tokens.value ? blocks(tokens.value, 1) : typedBlock(markdown.value)
      } catch {
        drawn = typedBlock(markdown.value)
      }
      return h('div', { class: ROOT }, drawn)
    }
  },
})
</script>
