// An alert with its way there: a link to what fixes it, in this app or outside it, or a button for something on this
// page.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'
import Callout from '../src/components/Callout.vue'
import { createAppRouter } from '../src/router'
import { useSession } from '../src/stores/session'
import { createAppVuetify } from '../src/theme'
import { ADMIN, VIEWER } from './fake-api'

const blank = { render: () => null }
const TEXT = 'A restart is waiting. Restart the unit on the Device page.'

function smallRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/device', component: blank },
      { path: '/update', component: blank, meta: { adminOnly: true } },
      { path: '/:any(.*)*', component: blank },
    ],
  })
}

function mountCallout(user: object, props: Record<string, unknown>, router: Router = smallRouter()) {
  const pinia = createPinia()
  setActivePinia(pinia)
  useSession().user = user as never
  return mount(Callout, {
    props,
    slots: { default: TEXT },
    global: { plugins: [pinia, router, createAppVuetify(undefined)] },
  })
}

describe('Callout', () => {
  it('says what is wrong, with a link to the page and the section that fixes it', () => {
    const callout = mountCallout(ADMIN, { to: '/device#power', actionText: 'Open Device' })
    expect(callout.get('[data-callout]').text()).toContain(TEXT)
    const link = callout.get('a')
    expect(link.text()).toBe('Open Device')
    expect(link.attributes('href')).toBe('/device#power')
    expect(callout.findComponent({ name: 'VAlert' }).props('type')).toBe('warning')
  })

  it("draws no link to a page this person can't open", () => {
    expect(mountCallout(VIEWER, { to: '/update', actionText: 'Open Software update' }).find('a').exists()).toBe(false)
    expect(mountCallout(ADMIN, { to: '/update', actionText: 'Open Software update' }).find('a').exists()).toBe(true)
    expect(mountCallout(VIEWER, { to: '/device#power', actionText: 'Open Device' }).find('a').exists()).toBe(true)
  })

  it('with no page to go to, its button tells the page that was pressed', async () => {
    const callout = mountCallout(ADMIN, { actionText: 'Try again', type: 'error' })
    await callout.get('button').trigger('click')
    expect(callout.emitted('action')).toHaveLength(1)
    expect(callout.findComponent({ name: 'VAlert' }).props('type')).toBe('error')
  })

  it('with nothing to press it is the text alone', () => {
    const callout = mountCallout(ADMIN, { type: 'info' })
    expect(callout.find('a').exists()).toBe(false)
    expect(callout.find('button').exists()).toBe(false)
    expect(callout.text()).toBe(TEXT)
  })

  // The app's own router sends an address it has no page for to Home, so these use it and not the small one
  it.each(['/frigate/', '/nr/', 'https://docs.trafficmonitor.ai/latest/'])(
    'leaves %s to the browser when it is marked external, whoever is looking',
    async (to) => {
      for (const user of [ADMIN, VIEWER]) {
        const router = createAppRouter(createMemoryHistory())
        const callout = mountCallout(user, { to, external: true, actionText: 'Open it' }, router)
        const link = callout.get('a')
        expect(link.attributes('href')).toBe(to)
        expect(link.text()).toBe('Open it')
        const push = vi.spyOn(router, 'push')
        const press = new MouseEvent('click', { bubbles: true, cancelable: true })
        link.element.dispatchEvent(press)
        await flushPromises()
        expect(push).not.toHaveBeenCalled()
        expect(press.defaultPrevented).toBe(false)
        expect(callout.emitted('action')).toBeUndefined()
      }
    },
  )

  it("goes to a page of the app through its router, and draws a viewer no link to an admin's page", async () => {
    const router = createAppRouter(createMemoryHistory())
    const push = vi.spyOn(router, 'push').mockResolvedValue(undefined)
    const link = mountCallout(VIEWER, { to: '/device#power', actionText: 'Open Device' }, router).get('a')
    expect(link.attributes('href')).toBe('/device#power')
    await link.trigger('click')
    expect(push).toHaveBeenCalledTimes(1)
    const update = { to: '/update', actionText: 'Open Software update' }
    expect(mountCallout(VIEWER, update, createAppRouter(createMemoryHistory())).find('a').exists()).toBe(false)
    expect(mountCallout(ADMIN, update, createAppRouter(createMemoryHistory())).find('a').exists()).toBe(true)
  })
})
