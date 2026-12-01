// The part the one-picture review and the many-picture review share: both views of one stored picture, the line for its
// mark above them, the note for a restart under them, and whether both views have loaded.
import { flushPromises, type VueWrapper } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import PictureViews from '../src/modules/location/PictureViews.vue'
import { ADMIN, pictureOut, signedIn } from './fake-api'
import { mountAlone } from './mount'

const ID = '0123456789abcdef'
const OTHER = 'fedcba9876543210'
const PERSON = 'Frigate was tracking a person. Blur them before you share it, or leave it out.'
const RESTART = 'The unit restarted before this picture, so it may not show this place.'
const VIEW_FAILED = "A view didn't load. Close this and open it again."

function views(picture = pictureOut()) {
  signedIn(ADMIN, {})
  return mountAlone(PictureViews, { picture })
}

const images = (wrapper: VueWrapper) => wrapper.findAll('img')

// The last value the component said for a model; a model that has said nothing is still false (it starts there)
function said(wrapper: VueWrapper, name: 'ready' | 'failed') {
  return wrapper.emitted(`update:${name}`)?.at(-1)?.[0] ?? false
}

async function fire(wrapper: VueWrapper, index: number, event: 'load' | 'error') {
  await images(wrapper)[index].trigger(event)
  await flushPromises()
}

describe('both views of one stored picture', () => {
  beforeEach(() => document.body.replaceChildren())

  it('shows both views, each with its caption, at the full width', () => {
    const wrapper = views()
    expect(images(wrapper).map((img) => [img.attributes('src'), img.attributes('alt'), img.attributes('loading')])).toEqual([
      [`/api/v1/pictures/${ID}/clean.jpg`, "The camera's view", undefined],
      [`/api/v1/pictures/${ID}/zones.jpg`, "The same view with Frigate's zone outlines", undefined],
    ])
    expect(images(wrapper).every((img) => img.classes().includes('w-100'))).toBe(true)
    expect(wrapper.findAll('p').map((p) => p.text())).toEqual([
      "The camera's view",
      "The same view with Frigate's zone outlines",
    ])
  })

  it('says ready only once both views have loaded', async () => {
    const wrapper = views()
    expect(said(wrapper, 'ready')).toBe(false)
    await fire(wrapper, 0, 'load')
    expect(said(wrapper, 'ready')).toBe(false)
    await fire(wrapper, 1, 'load')
    expect(said(wrapper, 'ready')).toBe(true)
    expect(said(wrapper, 'failed')).toBeFalsy()
  })

  it('says failed, shows its alert above the views, and stays not ready when a view fails', async () => {
    const wrapper = views()
    await fire(wrapper, 0, 'load')
    await fire(wrapper, 1, 'error')
    expect(said(wrapper, 'failed')).toBe(true)
    expect(said(wrapper, 'ready')).toBe(false)
    const alert = wrapper.get('[data-view-failed]')
    expect(alert.text()).toBe(VIEW_FAILED)
    expect(alert.classes().join(' ')).toContain('text-error')
    expect(alert.element.compareDocumentPosition(images(wrapper)[0].element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    // A view that loads after another failed doesn't make it ready
    await fire(wrapper, 1, 'load')
    expect(said(wrapper, 'ready')).toBe(false)
  })

  it('shows a person picture\'s warning above the views', () => {
    const wrapper = views(pictureOut({ mark: 'person' }))
    const line = wrapper.get('[data-mark]')
    expect(line.text()).toBe(PERSON)
    expect(line.classes().join(' ')).toContain('text-warning')
    expect(line.element.compareDocumentPosition(images(wrapper)[0].element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('shows no line for a clear picture', () => {
    const wrapper = views()
    expect(wrapper.find('[data-mark]').exists()).toBe(false)
    expect(wrapper.find('[data-restart]').exists()).toBe(false)
  })

  it('shows the note for a picture taken after a restart as plain text under the views', () => {
    const wrapper = views(pictureOut({ after_restart: true }))
    const note = wrapper.get('[data-restart]')
    expect(note.text()).toBe(RESTART)
    expect(note.element.closest('.v-alert')).toBeNull()
    expect(images(wrapper).at(-1)!.element.compareDocumentPosition(note.element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('counts both views again, and forgets a failure, for another picture', async () => {
    const wrapper = views()
    await fire(wrapper, 0, 'load')
    await fire(wrapper, 1, 'error')
    await wrapper.setProps({ picture: pictureOut({ id: OTHER }) })
    await flushPromises()
    expect(images(wrapper)[0].attributes('src')).toBe(`/api/v1/pictures/${OTHER}/clean.jpg`)
    expect(wrapper.find('[data-view-failed]').exists()).toBe(false)
    expect(said(wrapper, 'failed')).toBe(false)
    expect(said(wrapper, 'ready')).toBe(false)
    await fire(wrapper, 0, 'load')
    expect(said(wrapper, 'ready')).toBe(false) // one view of the new picture is not both
    await fire(wrapper, 1, 'load')
    expect(said(wrapper, 'ready')).toBe(true)
  })

  it('says not ready again when it is taken away', async () => {
    const wrapper = views()
    await fire(wrapper, 0, 'load')
    await fire(wrapper, 1, 'load')
    expect(said(wrapper, 'ready')).toBe(true)
    wrapper.unmount()
    expect(said(wrapper, 'ready')).toBe(false)
  })
})
