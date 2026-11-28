<!--
  What a Development offer brings: the pull requests merged since the installed version, as the backend read them from
  GitHub, each as "#390 Title" and a link to it. The titles are text from the internet and are drawn as text, never
  as HTML. A link is drawn only for an address that starts https://github.com/; any other row is its words alone.
  When the backend could list only some of them (`more`), a line says so; with none listed, a line says the list
  couldn't be read, or, when nothing was left out, that no pull request was merged. The link to every change is the page's, after this.
-->
<script setup lang="ts">
import { computed } from 'vue'
import { githubLink, type Notes } from './update'

const props = defineProps<{ notes: Notes }>()

const rows = computed(() =>
  props.notes.changes.map((change) => ({ key: change.number, text: `#${change.number} ${change.title}`, href: githubLink(change.url) })),
)
</script>

<template>
  <div>
    <h3 class="text-subtitle-1 font-weight-bold mb-1">Changes since this version</h3>
    <v-list v-if="rows.length" bg-color="transparent" class="py-0">
      <v-list-item v-for="row in rows" :key="row.key" class="px-0" min-height="40" data-change>
        <a v-if="row.href" :href="row.href" target="_blank" rel="noopener noreferrer" class="text-primary text-body-1">{{
          row.text
        }}</a>
        <span v-else class="text-body-1">{{ row.text }}</span>
      </v-list-item>
    </v-list>
    <template v-if="!rows.length">
      <p v-if="notes.more" class="text-body-1">The list of changes couldn't be read.</p>
      <p v-else class="text-body-1">No pull requests were merged since this version.</p>
    </template>
    <p v-else-if="notes.more" class="text-body-2 text-secondary mt-1">Older changes aren't listed here.</p>
  </div>
</template>
