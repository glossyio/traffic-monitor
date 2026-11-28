<!--
  The frame around every page. Before login (and while a new license waits for an admin) a page stands alone in a
  narrow column. After login, pages get the app bar and the menu, which stays open on wide screens and slides in from
  the menu button below Vuetify's md breakpoint (960 px).
-->
<script setup lang="ts">
import { mdiAccountOutline, mdiLogout } from '@mdi/js'
import { computed, onBeforeUnmount, ref, watch, watchEffect } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useDisplay } from 'vuetify'
import { MODULES } from './modules'
import { useSession } from './stores/session'
import { pageTitle } from './title'

const session = useSession()
const route = useRoute()
const router = useRouter()
const { smAndDown } = useDisplay()

const drawer = ref<boolean | null>(null) // null: open on wide screens, closed on narrow ones
const navItems = computed(() =>
  MODULES.flatMap((module) => module.nav).filter((item) => !item.adminOnly || session.isAdmin),
)
const roleName = computed(() => (session.isAdmin ? 'Administrator' : 'Viewer'))
// True while the session can't be loaded, and, once it can again, until the router has sent the visitor where the
// session leads (see the retry below), so no page mounts and asks for data before that
const settling = ref(false)
const unreachable = computed(() => (!session.loaded && session.loadError !== '') || settling.value)

// The page's name for the tab: its own title, or else its entry in the menu. Setup, login, and the license pages stand
// alone but still name the unit; only the error page, with no answer to take the name from, says "Traffic Monitor".
const standalone = computed(() => unreachable.value || !!route.meta.bare)
const pageName = computed(
  () => route.meta.title ?? MODULES.flatMap((module) => module.nav).find((item) => item.to === route.path)?.title,
)
watchEffect(() => {
  document.title = pageTitle(session.hostname, pageName.value)
})

// While an update switches, nginx answers /update-switching (204) with no help from the control app, which is stopped
// for those minutes. Asked once when the page can't load the session; on a 204 the page says the device is updating,
// drops the error and the button, and tries the session again by itself until it loads, then starts the app afresh.
// Any other answer, or none, leaves the error page as it is.
const SWITCH_RETRY_MS = 10_000
const updating = ref(false)
let retry: ReturnType<typeof setInterval> | undefined

function stopRetrying() {
  clearInterval(retry)
  retry = undefined
}

async function switching(): Promise<boolean> {
  try {
    return (await fetch('/update-switching', { cache: 'no-store' })).status === 204
  } catch {
    return false
  }
}

watch(
  unreachable,
  async (down) => {
    if (!down) {
      updating.value = false
      stopRetrying()
      return
    }
    if (!(await switching()) || !unreachable.value) return
    updating.value = true
    retry ??= setInterval(async () => {
      if (settling.value) return // the last try is still going
      settling.value = true
      try {
        await session.refresh()
        if (!session.loaded) return
        // The guard didn't run for a session that wasn't there: run it now, for where this address leads. The page
        // stays the "updating" one until it has, because a page behind the login that mounted first would ask for
        // data, get 401s, and send the visitor to the login page again from the login page.
        const { path, query, hash } = router.currentRoute.value
        await router.replace({ path, query, hash, force: true })
      } finally {
        settling.value = false
      }
    }, SWITCH_RETRY_MS)
  },
  { immediate: true },
)
onBeforeUnmount(stopRetrying)

function logOut() {
  // The server ends the session and redirects to /login; the full page load starts the app afresh.
  window.location.assign('/logout')
}

function reload() {
  window.location.reload()
}
</script>

<template>
  <v-app>
    <template v-if="standalone">
      <v-main>
        <v-container class="py-8 py-sm-12">
          <v-sheet max-width="480" color="transparent" class="mx-auto">
            <p class="text-subtitle-1 font-weight-bold text-primary mb-8">
              <template v-if="session.hostname">
                {{ session.hostname }}<span class="text-secondary"> | Traffic Monitor</span>
              </template>
              <template v-else>Traffic Monitor</template>
            </p>
            <template v-if="unreachable">
              <template v-if="updating">
                <h1 class="text-h5 text-primary mb-4">The device is updating</h1>
                <v-alert type="info">
                  The device stops answering for a few minutes while an update switches to the new version. This page
                  keeps trying and opens the app when the device answers.
                </v-alert>
              </template>
              <template v-else>
                <h1 class="text-h5 text-primary mb-4">The control app isn't answering</h1>
                <v-alert type="error" class="mb-6">{{ session.loadError }}</v-alert>
                <v-btn color="primary" size="large" @click="reload">Try again</v-btn>
              </template>
            </template>
            <router-view v-else />
          </v-sheet>
        </v-container>
      </v-main>
    </template>

    <template v-else>
      <v-app-bar flat color="background" border="b">
        <v-app-bar-nav-icon v-if="smAndDown" aria-label="Menu" @click="drawer = !drawer" />
        <!-- A long name is cut with an ellipsis, so it never pushes the controls off the bar -->
        <v-app-bar-title class="text-primary font-weight-bold">
          <template v-if="session.hostname">
            {{ session.hostname }}<span class="text-secondary"> | Traffic Monitor</span>
          </template>
          <template v-else>Traffic Monitor</template>
        </v-app-bar-title>
      </v-app-bar>

      <v-navigation-drawer v-model="drawer" mobile-breakpoint="md" color="background">
        <!-- Not a "nav" list: that shrinks the item text to 13 px -->
        <v-list>
          <v-list-item
            v-for="item in navItems"
            :key="item.to"
            :to="item.to"
            :prepend-icon="item.icon"
            :title="item.title"
            color="primary"
            exact
          />
        </v-list>
        <template #append>
          <v-divider />
          <v-list>
            <v-list-item :prepend-icon="mdiAccountOutline" :title="session.user?.username" :subtitle="roleName" />
            <v-list-item :prepend-icon="mdiLogout" title="Log out" @click="logOut" />
          </v-list>
        </template>
      </v-navigation-drawer>

      <v-main>
        <v-container class="py-6 py-md-8 px-4 px-md-8">
          <v-sheet max-width="760" color="transparent">
            <router-view />
          </v-sheet>
        </v-container>
      </v-main>
    </template>
  </v-app>
</template>
