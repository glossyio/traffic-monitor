// Whether a link in the status report goes to a page the person looking can open. A viewer is sent home from a page
// only an administrator may open, so the report draws no link to one.
import type { Router } from 'vue-router'

// False only when `href` resolves to a route marked `adminOnly` and the user isn't an admin. An address the router
// has no page for (another app's, such as the Dashboard's) resolves to no such route, so it is drawn.
export function opens(router: Router, href: string, admin: boolean): boolean {
  return admin || !router.resolve(href).meta.adminOnly
}
