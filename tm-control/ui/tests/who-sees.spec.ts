// The table "Who can see where this device is": what each receiver of the device's location gets, from the saved state.
import type { VueWrapper } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import WhoSees from '../src/modules/sharing/WhoSees.vue'
import { DOWNLOAD_FACTS, SHARING_ON, sharingState, type SharingState } from './fake-api'
import { mountAlone } from './mount'

const AT_DEFAULT = 'An approximate location, 0.8 mi (1.4 km)'
const AT_FOUR = 'An approximate location, 0.42 mi (680 m)'
const STORED = 'The location as the database stores it; not chosen yet'
const HTTP_EXACT = 'The location as the database stores it; the exact location goes over https only'
const COPY = 'The same as the default; chosen again at each download'
const CHOICE = { recorded: true, at: '2026-11-02T12:00:00+00:00', notice_version: '1' }

// An admin's answer, which holds the widths
const sharing = (changes: Partial<SharingState> = {}) => sharingState({ download: DOWNLOAD_FACTS, ...changes })
const on = (changes: Partial<SharingState> = {}) => sharing({ ...SHARING_ON, download: DOWNLOAD_FACTS, ...changes })

function mountTable(state: SharingState, admin = true) {
  return mountAlone(WhoSees, { state, admin })
}

// The value beside a row's label, or undefined when there is no such row
function row(wrapper: VueWrapper, label: string) {
  const box = wrapper.findAll('.text-body-2').find((d) => d.text() === label)
  return box?.element.nextElementSibling?.textContent?.trim()
}
const labels = (wrapper: VueWrapper) => wrapper.findAll('[data-row] > .text-body-2').map((d) => d.text())

describe('the table of who can see where the device is', () => {
  beforeEach(() => document.body.replaceChildren())

  it('has its heading, four rows in order, and the sentence under them', () => {
    const wrapper = mountTable(sharing())
    expect(wrapper.get('h2').text()).toBe('Who can see where this device is')
    expect(labels(wrapper)).toEqual(['By default', 'A copy you download', 'A server', 'The public map'])
    expect(wrapper.text()).toContain("A later change doesn't take back what was already sent.")
  })

  it.each([
    ['the default alone, nothing shared', sharing(), ['Not sharing', 'Not live yet']],
    [
      'a server at the default',
      on({ location: { ...CHOICE, location: 'approximate', size: 8 } }),
      [`${AT_DEFAULT}, the same as the default`, 'Not live yet'],
    ],
    [
      'no location at the default, whatever size is kept beside it',
      on({ default: { location: 'none', size: 8 }, location: { ...CHOICE, location: 'none', size: 2 } }),
      ['No location, the same as the default', 'Not live yet'],
    ],
  ])('says what each receiver gets: %s', (_name, state, [server, map]) => {
    const wrapper = mountTable(state)
    expect(row(wrapper, 'By default')).toBe(state.default.location === 'none' ? 'No location' : AT_DEFAULT)
    expect(row(wrapper, 'A copy you download')).toBe(COPY)
    expect(row(wrapper, state.target === 'maintainer' ? "Traffic Monitor's server" : 'A server')).toBe(server)
    expect(row(wrapper, 'The public map')).toBe(map)
  })

  it("says the server's own choice when it differs from the default", () => {
    const wrapper = mountTable(on({ location: { ...CHOICE, location: 'approximate', size: 4 } }))
    expect(row(wrapper, 'By default')).toBe(AT_DEFAULT)
    expect(row(wrapper, "Traffic Monitor's server")).toBe(AT_FOUR) // no "the same as the default"
    expect(row(wrapper, "Traffic Monitor's server")).not.toContain('default')
  })

  it("says the server's choice is the exact location over https, and what is sent over http", () => {
    const exact = { ...CHOICE, location: 'exact' as const, size: 8 as const }
    expect(row(mountTable(on({ location: exact })), "Traffic Monitor's server")).toBe('The exact location')
    expect(row(mountTable(on({ location: exact, protocol: 'http' })), "Traffic Monitor's server")).toBe(HTTP_EXACT)
  })

  it.each([
    ['the default is No location', { location: 'none', size: 8 }],
    ['the default is the database size', { location: 'approximate', size: 8 }],
    ['the default is size 2', { location: 'approximate', size: 2 }],
  ] as const)('says what an upload with no choice sends, never "no location" (%s)', (_name, theDefault) => {
    const wrapper = mountTable(on({ default: theDefault })) // sharing, with no choice in force
    const value = row(wrapper, "Traffic Monitor's server")
    expect(value).toBe(STORED)
    expect(value).not.toContain('No location')
  })

  it('says not sharing when the upload is off, even with a choice left in the state', () => {
    const wrapper = mountTable(
      on({ enabled: false, location: { ...CHOICE, location: 'approximate', size: 4 } }),
    )
    expect(row(wrapper, "Traffic Monitor's server")).toBe('Not sharing')
  })

  it.each([
    ['maintainer', "Traffic Monitor's server"],
    ['own', 'Your own server'],
    [null, 'A server'],
  ] as const)('names the server it is for (%s)', (target, name) => {
    expect(labels(mountTable(sharing({ target }))).slice(2, 3)).toEqual([name])
  })

  it('says the public map is not live yet, shown, or not shown', () => {
    expect(row(mountTable(on()), 'The public map')).toBe('Not live yet')
    const live = { public_map_live: true }
    expect(row(mountTable(on({ ...live })), 'The public map')).toBe('Not shown')
    const granted = { ...live, public_map: { ...CHOICE, granted: true } }
    expect(row(mountTable(on(granted)), 'The public map')).toBe('Shown')
    expect(row(mountTable(on({ ...granted, enabled: false })), 'The public map')).toBe('Not shown')
  })

  it('has no width for a viewer, who has no widths', () => {
    const state = { ...on({ location: { ...CHOICE, location: 'approximate', size: 8 } }), download: null }
    const wrapper = mountTable(state, false)
    expect(row(wrapper, 'By default')).toBe('An approximate location')
    expect(row(wrapper, "Traffic Monitor's server")).toBe('An approximate location, the same as the default')
  })

  describe('with no width for the server\'s size, a size other than the default', () => {
    const SMALLER = 'An approximate location, a smaller area than the default'
    const LARGER = 'An approximate location, a larger area than the default'
    const sized = (size: 2 | 32) => on({ location: { ...CHOICE, location: 'approximate', size } }) // the default is 8

    it.each([
      [2, SMALLER],
      [32, LARGER],
    ] as const)('tells a viewer how size %i compares with the default', (size, words) => {
      const wrapper = mountTable({ ...sized(size), download: null }, false)
      expect(row(wrapper, 'By default')).toBe('An approximate location')
      expect(row(wrapper, "Traffic Monitor's server")).toBe(words)
    })

    it.each([
      [2, SMALLER],
      [32, LARGER],
    ] as const)('tells an admin the same while no place has a location (size %i)', (size, words) => {
      const wrapper = mountTable({ ...sized(size), download: { ...DOWNLOAD_FACTS, areas: [] } })
      expect(row(wrapper, "Traffic Monitor's server")).toBe(words)
    })

    it.each([2, 32] as const)('never says it with widths, which already differ (size %i)', (size) => {
      const text = row(mountTable(sized(size)), "Traffic Monitor's server")
      expect(text).toMatch(/^An approximate location, \d/)
      expect(text).not.toContain('than the default')
    })

    it('keeps the plain words for No location and the exact location', () => {
      const viewer = (location: 'none' | 'exact') => ({
        ...on({ protocol: 'https', location: { ...CHOICE, location, size: 8 } }),
        download: null,
      })
      expect(row(mountTable(viewer('none'), false), "Traffic Monitor's server")).toBe('No location')
      expect(row(mountTable(viewer('exact'), false), "Traffic Monitor's server")).toBe('The exact location')
    })
  })

  it('shows Change to an admin only, and asks for the dialog', async () => {
    const admin = mountTable(sharing())
    const change = admin.findAll('button').filter((b) => b.text() === 'Change')
    expect(change).toHaveLength(1)
    expect(change[0].element.closest('[data-row]')?.querySelector('.text-body-2')?.textContent).toBe('By default')
    await change[0].trigger('click')
    expect(admin.emitted('change')).toHaveLength(1)

    const viewer = mountTable({ ...sharing(), download: null }, false)
    expect(viewer.findAll('button')).toHaveLength(0)
  })
})
