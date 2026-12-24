<!--
  A section's heading, named for the job the section does. With a `help` slot, a help button follows the heading, and
  a press shows the slot's text in a short paragraph under it, which stays until the button is pressed again. The
  button is beside the heading and not inside it, so a screen reader's list of headings reads "Hotspot" and not
  "Hotspot, Help: Hotspot". The paragraph stays in the page while it is hidden, so the button can name it.
  Help says how to find a value or what a word means. What an action will do is never help: it stays in view.
  FieldHelp is the same button for one field. A class or an id a page gives it, such as the #id a link ends in, lands on
  the whole.
-->
<script setup lang="ts">
import { mdiHelpCircleOutline } from '@mdi/js'
import { ref, useId } from 'vue'

withDefaults(defineProps<{ title: string; level?: 2 | 3 }>(), { level: 2 })
const open = ref(false)
const helpId = useId()
</script>

<template>
  <div>
    <div class="d-flex align-center ga-1 mb-2" data-section-heading>
      <component :is="`h${level}`" :class="level === 2 ? 'text-h6' : 'text-subtitle-1 font-weight-medium'">
        {{ title }}
      </component>
      <v-btn
        v-if="$slots.help"
        icon
        variant="text"
        :size="44"
        :aria-label="`Help: ${title}`"
        :aria-expanded="open"
        :aria-controls="helpId"
        @click="open = !open"
      >
        <v-icon :icon="mdiHelpCircleOutline" />
      </v-btn>
    </div>
    <v-expand-transition v-if="$slots.help">
      <p v-show="open" :id="helpId" class="text-body-2 text-secondary mb-4" data-section-help><slot name="help" /></p>
    </v-expand-transition>
  </div>
</template>
