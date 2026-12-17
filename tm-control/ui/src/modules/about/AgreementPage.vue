<!-- The operator agreement again (GET /setup/eula), for every signed-in user. Nothing here is accepted or sent. -->
<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, messageOf } from '../../api/client'
import type { Eula } from '../../api/types'
import EulaText from '../../components/EulaText.vue'

const eula = ref<Eula | null>(null)
const error = ref('')

async function load() {
  error.value = ''
  try {
    const { data } = await api.GET('/api/v1/setup/eula')
    eula.value = data as Eula
  } catch (caught) {
    error.value = messageOf(caught)
  }
}

onMounted(load)
</script>

<template>
  <div>
    <h1 class="text-h5 text-primary mb-6">Operator agreement</h1>
    <!-- A new version closes the app's pages until it is accepted, so the one shown here always has been -->
    <p class="text-body-1 mb-6">
      An administrator accepted this agreement for this device. The licenses of the device's software are on the
      <router-link to="/about" class="text-primary">About page</router-link>.
    </p>
    <v-alert v-if="error" type="error">
      {{ error }}
      <template #append>
        <v-btn variant="text" @click="load">Try again</v-btn>
      </template>
    </v-alert>
    <EulaText v-else-if="eula" :markdown="eula.markdown" full />
    <v-progress-linear v-else indeterminate color="primary" />
  </div>
</template>
