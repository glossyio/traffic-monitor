<!--
  The example streets on the Mounting page: a button that opens a menu of the API's example streets, each with its note,
  and tells its parent which one was chosen. It fills nothing itself: the parent puts the street's numbers into the
  fields once, and from then on they are the person's own. Nothing is chosen or remembered here, so it is a menu and
  not a select. With no streets (an older API) it draws nothing.
-->
<script setup lang="ts">
import { mdiMenuDown } from '@mdi/js'
import type { components } from '../../api/schema'

type Street = components['schemas']['Street']

defineProps<{ streets: Street[]; disabled?: boolean }>()
const emit = defineEmits<{ choose: [street: Street] }>()
</script>

<template>
  <div v-if="streets.length">
    <v-menu location="bottom start">
      <template #activator="{ props: activator }">
        <v-btn
          v-bind="activator"
          variant="outlined"
          :append-icon="mdiMenuDown"
          min-height="44"
          class="text-none"
          :disabled="disabled"
        >
          Start from an example street
        </v-btn>
      </template>
      <v-list max-width="min(24rem, 90vw)">
        <v-list-item
          v-for="street in streets"
          :key="street.key"
          lines="two"
          :title="street.title"
          :subtitle="street.note"
          @click="emit('choose', street)"
        />
      </v-list>
    </v-menu>
    <p class="text-body-2 text-secondary mt-1">
      Example numbers for this kind of street. Change any you measured.
    </p>
  </div>
</template>
