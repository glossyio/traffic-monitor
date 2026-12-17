// The operator agreement's own page, reached from the About page: read again what was accepted, at any time.
import { describe, expect, it } from 'vitest'
import { ADMIN, VIEWER, apiError, json, signedIn } from './fake-api'
import { click, mountApp } from './mount'

const EULA = 'GET /api/v1/setup/eula'
const AGREEMENT = { version: '2026-12-16', markdown: '# The agreement\n\n## 1. First\n\nRead me again.' }

describe('the operator agreement page', () => {
  it.each([
    ['a viewer', VIEWER],
    ['an admin', ADMIN],
  ])('shows %s the agreement', async (_, user) => {
    signedIn(user, { [EULA]: AGREEMENT })
    const { wrapper, router } = await mountApp('/about/agreement')
    expect(router.currentRoute.value.path).toBe('/about/agreement')
    expect(wrapper.find('h1').text()).toBe('Operator agreement')
    expect(wrapper.find('h2').text()).toBe('1. First')
    expect(wrapper.text()).toContain('Read me again.')
  })

  it('shows all of it at once, not in a box that scrolls', async () => {
    signedIn(VIEWER, { [EULA]: AGREEMENT })
    const { wrapper } = await mountApp('/about/agreement')
    const sheet = wrapper.find('.eula').element.parentElement!
    expect(sheet.style.maxHeight).toBe('')
    expect(sheet.classList.contains('overflow-y-auto')).toBe(false)
  })

  // The mounting guide's address is wider than a phone and has nowhere to wrap (jsdom lays nothing out, so this holds
  // the class that breaks it)
  it('breaks a long address, so the text never runs past a phone’s edge', async () => {
    signedIn(VIEWER, { [EULA]: AGREEMENT })
    const { wrapper } = await mountApp('/about/agreement')
    expect(wrapper.find('.eula').classes()).toContain('text-break')
  })

  it('asks for nothing to be accepted, and sends nothing', async () => {
    const { sent } = signedIn(ADMIN, { [EULA]: AGREEMENT })
    const { wrapper } = await mountApp('/about/agreement')
    expect(wrapper.find('main').findAll('input, button')).toHaveLength(0)
    expect(sent.filter((s) => s.method !== 'GET')).toEqual([])
  })

  it('names itself in the tab, and leads back to the About page', async () => {
    signedIn(VIEWER, { [EULA]: AGREEMENT })
    const { wrapper } = await mountApp('/about/agreement')
    expect(document.title).toBe('tm-01 · Operator agreement | Traffic Monitor')
    expect(wrapper.find('main a[href="/about"]').text()).toBe('About page')
  })

  it('says why it could not be read, and tries again', async () => {
    let answers = false
    signedIn(VIEWER, { [EULA]: () => (answers ? json(200, AGREEMENT) : apiError(500, 'internal', 'It broke.')) })
    const { wrapper } = await mountApp('/about/agreement')
    expect(wrapper.find('[role="alert"], .v-alert').text()).toContain('It broke.')
    answers = true
    await click(wrapper, 'Try again')
    expect(wrapper.text()).toContain('Read me again.')
    expect(wrapper.text()).not.toContain('It broke.')
  })
})
