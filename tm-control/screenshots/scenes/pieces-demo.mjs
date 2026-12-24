// The sample page of the shared pieces, as it opens, and then with every fold and every help open and a failed result.
// It imports nothing: see pages.mjs.

export default {
  name: 'pieces-demo',
  role: 'admin',
  path: '/page-pieces-demo.html',
  async run({ page, shot, settle }) {
    await shot('rest')
    const closed = page.locator('button[aria-expanded="false"]')
    while (await closed.count()) await closed.first().click()
    await page.getByRole('button', { name: 'Fail', exact: true }).click()
    await settle(page)
    await shot('open')
  },
}
