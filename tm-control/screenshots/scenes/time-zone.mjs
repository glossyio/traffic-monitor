// Date and time with another time zone picked and not yet saved, then saved. It imports nothing: see pages.mjs.

export default {
  name: 'time-zone',
  role: 'admin',
  path: '/time',
  async run({ page, shot, settle }) {
    // The fake unit starts in America/Los_Angeles
    await page.getByRole('combobox', { name: 'Time zone' }).fill('Europe/Berlin')
    await page.getByRole('option', { name: 'Europe/Berlin' }).click()
    await shot('picked')
    await page.getByRole('button', { name: 'Save time zone' }).click()
    await settle(page)
    await shot('saved')
  },
}
