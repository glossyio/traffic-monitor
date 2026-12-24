// A link to the docs site: a new tab, and a note that it needs the internet, which the unit's hotspot doesn't have.
import { flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import DocsLink from '../src/components/DocsLink.vue'
import { useSession } from '../src/stores/session'
import { mountAlone } from './mount'

const DOCS = 'https://docs.trafficmonitor.ai/latest/use/backup/'
const mountLink = () => mountAlone(DocsLink, { href: DOCS }, { default: 'How to back up' })

describe('a link to the docs', () => {
  beforeEach(() => document.body.replaceChildren())

  it('opens in a new tab without a referrer, and says it needs the internet', () => {
    const wrapper = mountLink()
    const link = wrapper.get('a')
    expect(link.attributes()).toMatchObject({ href: DOCS, target: '_blank', rel: 'noopener noreferrer' })
    expect(link.text()).toBe('How to back up')
    expect(wrapper.get('[data-docs-note]').text()).toBe('(needs the internet)')
    expect(wrapper.text().replace(/\s+/g, ' ')).toBe('How to back up (needs the internet)')
  })

  it('says the hotspot has no internet when the page came over it, and stays a link', async () => {
    const wrapper = mountLink()
    useSession().status = { hotspot: { local_name: 'tm-fake.local' } } as never
    await flushPromises()
    expect(wrapper.get('[data-docs-note]').text()).toBe("(needs the internet, and this unit's hotspot has none)")
    expect(wrapper.get('a').attributes('href')).toBe(DOCS)
  })

  it("keeps the note out of the link, so the link's name is the guide's", () => {
    expect(mountLink().get('a').find('[data-docs-note]').exists()).toBe(false)
  })
})
