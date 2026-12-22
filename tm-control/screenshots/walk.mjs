// Setup's five steps, pressed as a person would, on a unit nobody has claimed. It ends on Home with the unit claimed.
// It imports nothing: see pages.mjs. Its argument may gain a field and never loses or renames one.

export async function walk({ page, shot, code, admin }) {
  const press = (name) => page.getByRole('button', { name }).click()

  await page.getByText('Start setup').waitFor()
  await shot('setup-1-welcome')
  await page.getByText('Start setup').click()

  await page.getByText('I accept the operator agreement').waitFor()
  await shot('setup-2-agreement')
  await page.getByLabel('I accept the operator agreement').check()
  await press('Continue')

  await page.getByText('Create the administrator account').waitFor()
  await shot('setup-3-account')
  await page.getByLabel('Setup code').fill(code)
  await page.getByLabel('Username').fill(admin.username)
  await page.getByLabel('Password', { exact: true }).fill(admin.password)
  await page.getByLabel('Confirm password').fill(admin.password)
  await press('Claim this device')

  await page.getByText('Set the system password').first().waitFor({ timeout: 20_000 })
  await shot('setup-4-system-password')
  await press('Skip and keep the current password')

  await page.locator('h1', { hasText: 'Sharing' }).waitFor()
  await shot('setup-5-sharing')
  await press('Not now')
  await page.waitForURL((url) => url.pathname === '/')
}
