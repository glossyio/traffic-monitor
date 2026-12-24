// An alert with its way there: a link to the page that fixes it, or a button for something on this page.
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import Callout from '../src/components/Callout.vue'
import { useSession } from '../src/stores/session'
import { createAppVuetify } from '../src/theme'
import { ADMIN, VIEWER } from './fake-api'

const blank = { render: () => null }
const TEXT = 'A restart is waiting. Restart the unit on the Device page.'

function mountCallout(user: object, props: Record<string, unknown>) {
  const pinia = createPinia()
  setActivePinia(pinia)
  useSession().user = user as never
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/device', component: blank },
      { path: '/update', component: blank, meta: { adminOnly: true } },
      { path: '/:any(.*)*', component: blank },
    ],
  })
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
})
