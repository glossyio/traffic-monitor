<!--
  Asks before something that can't be undone. The confirm button names the action, as in "Remove viewer", in the error
  colour unless the page says the action changes nothing. A line break in `text` starts a new paragraph. A page that
  needs part of a paragraph in bold gives `paragraphs` instead: each is a string or a list of pieces (`text`, and
  `bold` for one in bold), shown as plain markup, never as HTML. The default slot adds a control under the text (a box
  the page reads when it handles `confirm`).
-->
<script setup lang="ts">
import { computed } from 'vue'

interface Piece {
  text: string
  bold?: boolean
}

const open = defineModel<boolean>({ required: true })

const props = defineProps<{
  title: string
  text?: string
  paragraphs?: (string | Piece[])[]
  confirmText: string
  confirmColor?: string
}>()
const emit = defineEmits<{ confirm: [] }>()

const shown = computed<Piece[][]>(() =>
  (props.paragraphs ?? (props.text ?? '').split('\n')).map((p) => (typeof p === 'string' ? [{ text: p }] : p)),
)

// Emits before closing, so a parent that closes the dialog by clearing what it confirms still has it in the handler
function confirm() {
  emit('confirm')
  open.value = false
}
</script>

<template>
  <v-dialog v-model="open" max-width="440">
    <v-card color="surface" rounded="lg">
      <v-card-title class="text-h6 text-wrap pt-4">{{ title }}</v-card-title>
      <v-card-text class="text-body-1">
        <p v-for="(paragraph, index) in shown" :key="index" :class="{ 'mb-3': index < shown.length - 1 }">
          <template v-for="(piece, at) in paragraph" :key="at"
            ><strong v-if="piece.bold">{{ piece.text }}</strong
            ><template v-else>{{ piece.text }}</template></template
          >
        </p>
        <slot />
      </v-card-text>
      <v-card-actions class="px-4 pb-4">
        <v-spacer />
        <v-btn variant="text" @click="open = false">Cancel</v-btn>
        <v-btn :color="confirmColor ?? 'error'" variant="flat" @click="confirm">{{ confirmText }}</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
