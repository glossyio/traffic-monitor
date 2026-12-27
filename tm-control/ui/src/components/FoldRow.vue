<!--
  The app's one fold: a heading that holds one button showing the part's title and its value, and under the button the
  part itself. Plain, it is a row with a line above it and its part at the page's full width, for a part of a long form
  (a box would take width the fields need on a phone). `boxed`, the same row and its part sit in an outlined box, for a
  section that stands alone on its page. The heading is an <h2> for the page's own rows and an <h3> inside a section, so
  the button sits inside a heading as a screen reader expects. The value shares the title's line when it fits and wraps
  under the title when it doesn't. `attention` puts a small warning mark beside the title while the row is folded, so a
  folded row never hides something that needs a look (the icon sits in a span that carries the role and the name,
  because Vuetify hides a plain icon from screen readers). The part stays in the page while folded, so its fields are
  still checked and sent. The row holds nothing itself: the parent says whether it is open (v-model) and when it
  opens by itself, and never closes it; the person can always fold it again. No fold goes inside another. `name` is only
  a hook for tests.
-->
<script setup lang="ts">
import { mdiAlertCircle, mdiChevronDown, mdiChevronUp } from '@mdi/js'
import { useId } from 'vue'
import { VCard } from 'vuetify/components/VCard'

const open = defineModel<boolean>({ required: true })
defineProps<{ name: string; title: string; value?: string; level: 2 | 3; attention?: boolean; boxed?: boolean }>()
const partId = useId()
// The 4 px above and below the row leave room for the button's focus ring, which the card would cut off
const BOX = { variant: 'outlined', rounded: 'lg', class: 'px-4 py-1' }
</script>

<template>
  <component
    :is="boxed ? VCard : 'div'"
    v-bind="boxed ? BOX : { class: 'border-t' }"
    :data-row="name"
    :data-look="boxed ? 'boxed' : 'plain'"
  >
    <component :is="`h${level}`" class="text-body-1">
      <v-btn
        block
        variant="text"
        height="auto"
        min-height="44"
        class="text-none justify-start px-0 py-2"
        :aria-expanded="open"
        :aria-controls="partId"
        @click="open = !open"
      >
        <span class="d-flex flex-wrap align-center gc-3 gr-0 text-start text-wrap">
          <span class="d-flex align-center ga-2">
            <v-icon :icon="open ? mdiChevronUp : mdiChevronDown" />
            {{ title }}
            <span v-if="attention && !open" role="img" aria-label="Needs attention">
              <v-icon :icon="mdiAlertCircle" color="warning" />
            </span>
          </span>
          <span v-if="value" data-row-value class="text-secondary">{{ value }}</span>
        </span>
      </v-btn>
    </component>
    <v-expand-transition>
      <div v-show="open" :id="partId" data-part class="pb-4">
        <slot />
      </div>
    </v-expand-transition>
  </component>
</template>
