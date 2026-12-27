<!--
  A link to the docs site. It opens in a new tab, and says after it that it needs the internet; when the page came over
  the unit's own hotspot, which has none, the note says that too. The note is outside the link, so the link's name is
  the guide's, and it takes the color of the text around it. In the template the link and the note share a line, because
  the compiler drops a space that holds a line break.
-->
<script setup lang="ts">
import { computed } from 'vue'
import { useSession } from '../stores/session'

defineProps<{ href: string }>()

const session = useSession()
const note = computed(() =>
  session.status?.hotspot ? "(needs the internet, and this unit's hotspot has none)" : '(needs the internet)',
)
</script>

<template>
  <span
    ><a :href="href" target="_blank" rel="noopener noreferrer" class="text-primary text-no-wrap"><slot /></a> <span data-docs-note>{{ note }}</span></span
  >
</template>
