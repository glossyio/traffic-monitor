// The frame around every page after login.
import { beforeEach, describe, expect, it } from 'vitest'
import { VIEWER, signedIn } from './fake-api'
import { mountApp } from './mount'

describe('the app shell', () => {
  beforeEach(() => document.body.replaceChildren())

  it("below md a page has room under its end, so a browser's bar at the bottom never covers its last button", async () => {
    signedIn(VIEWER)
    const { wrapper } = await mountApp('/about')
    const container = wrapper.find('.v-main .v-container')
    expect(container.classes()).toEqual(expect.arrayContaining(['pt-6', 'pb-16', 'py-md-8']))
  })
})
