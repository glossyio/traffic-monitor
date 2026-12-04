<!--
  The numbers the API worked out for a radar's two directions, side by side: one column for inbound and one for
  outbound, so each number sits beside the other direction's. A number that changed since the answer before is
  highlighted (marks.ts). It shows the rows it is given and works nothing out; `marks` is, for each row, which of its
  three cells to highlight (the label, the inbound number, the outbound number).
-->
<script setup lang="ts">
import Marked from './Marked.vue'
import type { DirectionRow } from './radarAim'

defineProps<{ rows: DirectionRow[]; marks?: boolean[][] }>()
</script>

<template>
  <v-table density="compact">
    <thead>
      <tr>
        <td />
        <th scope="col" class="text-wrap">Inbound, toward the unit</th>
        <th scope="col" class="text-wrap">Outbound, going away</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="(row, index) in rows" :key="row.label">
        <th scope="row" class="text-wrap font-weight-regular">{{ row.label }}</th>
        <td>
          <Marked :on="marks?.[index]?.[1] === true" class="font-weight-bold">{{ row.inbound }}</Marked>
        </td>
        <td>
          <Marked :on="marks?.[index]?.[2] === true" class="font-weight-bold">{{ row.outbound }}</Marked>
        </td>
      </tr>
    </tbody>
  </v-table>
</template>
