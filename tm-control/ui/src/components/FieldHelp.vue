<!--
  The help button of one field, on the Mounting page and in the Device page's radar settings. The default slot holds the
  field and anything beside it (such as Clear); a help button ends the row. While the button is pressed in, the `help`
  slot's text shows in a paragraph under the row. The paragraph stays in the page while it is hidden, so the field can
  name it in `aria-describedby` (`helpId`) and a screen reader still reads it. The caller gives its field a `min-width`,
  which is what makes the button drop under the field when the row is too tight.
-->
<script setup lang="ts">
import { mdiHelpCircleOutline } from '@mdi/js'
import { ref } from 'vue'

defineProps<{ label: string; helpId: string }>()
const open = ref(false)
</script>

<template>
  <div class="d-flex flex-wrap align-start ga-3">
    <slot />
    <v-btn
      icon
      variant="text"
      :size="44"
      :aria-label="`Help: ${label}`"
      :aria-expanded="open"
      :aria-controls="helpId"
      @click="open = !open"
    >
      <v-icon :icon="mdiHelpCircleOutline" />
    </v-btn>
  </div>
  <v-expand-transition>
    <p :id="helpId" v-show="open" class="text-body-2 text-secondary mt-2"><slot name="help" /></p>
  </v-expand-transition>
</template>
