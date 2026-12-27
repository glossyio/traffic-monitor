// Starts the sample page of the shared pieces (page-pieces-demo.html), which only `npm run dev` serves. It has an
// administrator's session, so every link is drawn, and the default colors, and it asks the device for nothing.
import { createPinia } from 'pinia'
import { createApp, h } from 'vue'
import { createRouter, createWebHistory, RouterLink, RouterView } from 'vue-router'
import { useSession } from '../stores/session'
import { createAppVuetify } from '../theme'
import PiecesDemo from './PiecesDemo.vue'
import '../styles/focus.css' // after Vuetify's styles, which theme.ts loads

const HERE = '/page-pieces-demo.html'

// Where the sample links lead: every other address. A link marked external leaves this page instead.
const Elsewhere = {
  render: () =>
    h('div', { class: 'pa-4' }, [
      h('p', { class: 'mb-4' }, 'Another page, to show a link going somewhere.'),
      h(RouterLink, { to: HERE, class: 'text-primary' }, () => 'Back to the pieces'),
    ]),
}

const pinia = createPinia()
useSession(pinia).user = { id: 1, username: 'admin', role: 'admin', created_at: '2026-01-01T00:00:00Z' }
const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: HERE, component: PiecesDemo },
    { path: '/:any(.*)*', component: Elsewhere },
  ],
})
createApp({ render: () => h(RouterView) }).use(pinia).use(router).use(createAppVuetify(undefined)).mount('#app')
