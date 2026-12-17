// The About page (/about): what the project is, what it is built on, and the licenses. It makes no request of its own.
// It leads to the operator agreement (/about/agreement, GET /setup/eula), a page with no menu entry of its own.
import { mdiInformationOutline } from '@mdi/js'
import type { Module } from '..'
import AboutPage from './AboutPage.vue'
import AgreementPage from './AgreementPage.vue'

export default {
  id: 'about',
  routes: [
    { path: '/about', component: AboutPage },
    { path: '/about/agreement', component: AgreementPage, meta: { title: 'Operator agreement' } },
  ],
  nav: [{ title: 'About', to: '/about', icon: mdiInformationOutline }],
} satisfies Module
