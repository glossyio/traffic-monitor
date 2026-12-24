<!--
  An alert with its way there. Use one only when something needs doing, or needs knowing now; a background fact is plain
  text. The default slot says what is wrong and what to do. Under it, never beside it (on a phone a button there leaves
  the sentence a few words a line), comes the way: with `to`, a link to what fixes it; without it, a button for
  something on this page, which emits `action`.
  `to` is a page of this app, and may end in the section's #id. A link to a page this person can't open isn't drawn, so
  the text has to make sense alone. With `external` it is anything else, another app on the unit (/frigate/) or an
  https address: the browser follows it as it is given, and it is always drawn, because this app's router knows nothing
  about who may open it. Whether a viewer can is for the caller to judge.
-->
<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useSession } from '../stores/session'
import { opens } from './links'

const props = withDefaults(
  defineProps<{ type?: 'warning' | 'error' | 'info'; actionText?: string; to?: string; external?: boolean }>(),
  { type: 'warning' },
)
const emit = defineEmits<{ action: [] }>()
const router = useRouter()
const session = useSession()

const linked = computed(() => !!props.to && (props.external || opens(router, props.to, session.isAdmin)))
// A plain address for the browser, or a page for the router, which sends an address it has no page for to Home
const way = computed(() => (props.external ? { href: props.to } : { to: props.to }))
</script>

<template>
  <v-alert :type="type" data-callout>
    <slot />
    <div v-if="actionText && (linked || !to)" class="mt-3">
      <v-btn v-if="linked" variant="outlined" min-height="44" v-bind="way">{{ actionText }}</v-btn>
      <v-btn v-else variant="outlined" min-height="44" @click="emit('action')">{{ actionText }}</v-btn>
    </div>
  </v-alert>
</template>
