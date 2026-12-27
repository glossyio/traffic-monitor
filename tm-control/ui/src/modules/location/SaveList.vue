<!--
  The Mounting page's list between "Did the unit move or turn?" and Save: what this save writes, in plain words. It
  only draws the lines saveList.ts built from the API's answer: "Saving will" and one bullet a line, a line that is
  new or changed since the answer before highlighted for a moment (marks.ts), then the row "Show the names", which
  folds open to the files and tables the save reaches. When the save would write nothing, the list is the one line
  that says so. `epoch` counts the page's loads: each one folds the names again, and its lines are where the next
  highlight compares from.
-->
<script setup lang="ts">
import { ref, watch } from 'vue'
import FoldRow from '../../components/FoldRow.vue'
import MarkedLine from './MarkedLine.vue'
import { useMarks } from './marks'
import { NOTHING, type SaveItem } from './saveList'

const props = defineProps<{ items: SaveItem[]; names: string[]; epoch: number }>()

const namesOpen = ref(false)
watch(
  () => props.epoch,
  () => (namesOpen.value = false),
)

const marks = useMarks(
  () => props.items.map((item) => item.line),
  () => props.epoch,
)
</script>

<template>
  <div data-save-list class="mb-4">
    <template v-if="items.length">
      <p class="text-body-1">Saving will</p>
      <ul class="text-body-1 ps-6 mb-2">
        <li v-for="(item, index) in items" :key="index" class="text-break">
          <MarkedLine :line="item.line" :marks="marks[index]" />
        </li>
      </ul>
      <FoldRow v-model="namesOpen" name="names" title="Show the names" :level="3">
        <p v-for="line in names" :key="line" class="text-body-2 text-break mb-2">{{ line }}</p>
      </FoldRow>
    </template>
    <p v-else class="text-body-1">{{ NOTHING }}</p>
  </div>
</template>
