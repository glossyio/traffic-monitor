<!--
  An alert with its way there. Use one only when something needs doing, or needs knowing now; a background fact is plain
  text. The default slot says what is wrong and what to do. Under it, never beside it (on a phone a button there leaves
  the sentence a few words a line), comes the way: with `to`, a link to the page that fixes it, which may end in the
  section's #id; without it, a button for something on this page, which emits `action`. A link to a page this person
  can't open isn't drawn, so the text has to make sense alone.
-->
<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useSession } from '../stores/session'
import { opens } from './links'

const props = withDefaults(
  defineProps<{ type?: 'warning' | 'error' | 'info'; actionText?: string; to?: string }>(),
  { type: 'warning' },
)
const emit = defineEmits<{ action: [] }>()
const router = useRouter()
const session = useSession()

const linked = computed(() => !!props.to && opens(router, props.to, session.isAdmin))
</script>

<template>
  <v-alert :type="type" data-callout>
    <slot />
    <div v-if="actionText && (linked || !to)" class="mt-3">
      <v-btn v-if="linked" variant="outlined" min-height="44" :to="to">{{ actionText }}</v-btn>
      <v-btn v-else variant="outlined" min-height="44" @click="emit('action')">{{ actionText }}</v-btn>
    </div>
  </v-alert>
</template>
