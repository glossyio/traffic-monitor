<!--
  The top of a page: its title, which is the menu's word for the page, and under it one line that says what you can do
  there. The line starts with a verb and names jobs, not the parts of the page, so a person who came from a link knows
  they are in the right place. A page passes its own line in; with none, the title stands alone, spaced as it is today.
  Two kinds of page don't use it: Home, which opens with the unit's name, and the pages before login, where the step's
  heading is the title. A class or an id a page gives it lands on the whole.
-->
<script setup lang="ts">
defineProps<{ title: string; line?: string }>()
</script>

<template>
  <div>
    <h1 class="text-h5 text-primary" :class="line ? 'mb-2' : 'mb-6'">{{ title }}</h1>
    <p v-if="line" class="text-body-1 text-secondary mb-6" data-page-line>{{ line }}</p>
  </div>
</template>
