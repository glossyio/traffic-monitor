// The dialog that asks before something that can't be undone: a line break in `text` starts a paragraph, and
// `paragraphs` gives paragraphs whose pieces can be bold, shown as text and never as HTML.
import { flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import ConfirmDialog from '../src/components/ConfirmDialog.vue'
import { clickInDialog, mountAlone } from './mount'

function mountDialog(props: Record<string, unknown>) {
  return mountAlone(ConfirmDialog, { modelValue: true, title: 'Remove viewer?', confirmText: 'Remove viewer', ...props })
}

// The open dialog's paragraphs, each as the markup inside it
function paragraphs(): string[] {
  return [...document.querySelectorAll('.v-overlay-container .v-dialog .v-card-text p')].map((p) => p.innerHTML)
}

describe('the confirm dialog', () => {
  beforeEach(() => document.body.replaceChildren())

  it('starts a paragraph at each line break of text', async () => {
    mountDialog({ text: 'The viewer is removed.\nTheir sessions end.' })
    await flushPromises()
    expect(paragraphs()).toEqual(['The viewer is removed.', 'Their sessions end.'])
  })

  it('shows paragraphs as strings and pieces, a bold piece in strong', async () => {
    mountDialog({
      paragraphs: [
        'The file holds everything.',
        [{ text: 'This copy holds ' }, { text: 'no location', bold: true }, { text: '.' }],
      ],
    })
    await flushPromises()
    expect(paragraphs()).toEqual(['The file holds everything.', 'This copy holds <strong>no location</strong>.'])
  })

  it('shows markup in a piece or in text as the characters it is', async () => {
    const first = mountDialog({ paragraphs: [[{ text: '<b>x</b>' }, { text: '<i>y</i>', bold: true }]] })
    await flushPromises()
    expect(paragraphs()).toEqual(['&lt;b&gt;x&lt;/b&gt;<strong>&lt;i&gt;y&lt;/i&gt;</strong>'])
    expect(document.querySelector('.v-overlay-container .v-dialog .v-card-text b')).toBeNull()
    first.unmount()
    mountDialog({ text: '<b>x</b>' })
    await flushPromises()
    expect(paragraphs()).toEqual(['&lt;b&gt;x&lt;/b&gt;'])
  })

  it('takes paragraphs over text when given both', async () => {
    mountDialog({ text: 'Not this.', paragraphs: ['This one.'] })
    await flushPromises()
    expect(paragraphs()).toEqual(['This one.'])
  })

  it('emits confirm and closes', async () => {
    const dialog = mountDialog({ text: 'The viewer is removed.' })
    await flushPromises()
    await clickInDialog('Remove viewer')
    expect(dialog.emitted('confirm')).toHaveLength(1)
    expect(dialog.emitted('update:modelValue')).toEqual([[false]])
  })
})
