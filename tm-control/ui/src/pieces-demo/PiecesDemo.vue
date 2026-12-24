<!--
  The sample page of the shared pieces: each one in each of its states, in the frame App.vue gives a page after login
  (the same container and the same 760 px). It is how a piece is judged from a picture before a page uses it, so a new
  piece, or a new state of one, is added here. The help beside each heading says when to use the piece; the rest of the
  words are filler. `npm run dev` serves it at /page-pieces-demo.html, and the build leaves it out.
-->
<script setup lang="ts">
import { reactive, ref } from 'vue'
import Callout from '../components/Callout.vue'
import FoldRow from '../components/FoldRow.vue'
import PageHead from '../components/PageHead.vue'
import ResultLine from '../components/ResultLine.vue'
import SectionHeading from '../components/SectionHeading.vue'
import StageList, { type StageRow } from '../components/StageList.vue'
import type { Note } from '../components/status'

const folds = reactive({ closed: false, open: true, attention: false, long: false, boxClosed: false, boxOpen: true })

const SAVED: Note = { text: 'Saved. The radar confirmed.', error: false }
const DEPLOYED: Note = { text: 'Deployed. Next, record how the unit is mounted.', error: false }
const FAILED: Note = {
  text: "The radar didn't answer, so nothing was saved. Check its cable, then save again.",
  error: true,
}
const note = ref<Note>(SAVED)

const stages: StageRow[] = [
  { key: 'done', title: 'Get the new version', state: 'done' },
  { key: 'stopped', title: 'Check it', state: 'stopped' },
  { key: 'running', title: 'Switch to it', note: 'The unit stops answering for a few minutes.', state: 'running' },
  { key: 'waiting', title: 'Check that everything works', state: 'waiting' },
  { key: 'failed', title: 'Clean up', state: 'failed' },
]
</script>

<template>
  <v-app>
    <v-main>
      <v-container class="pt-6 pb-16 py-md-8 px-4 px-md-8">
        <v-sheet max-width="760" color="transparent">
          <PageHead
            title="Page pieces"
            line="Every shared piece of the page standard, in each of its states. The words here are filler."
          />

          <section class="mb-8">
            <SectionHeading title="A section's heading">
              <template #help>
                Names the job a section does. Its help says how to find a value or what a word means, in three sentences
                at most.
              </template>
            </SectionHeading>
            <p class="mb-4">The heading above has help. The two below have none.</p>
            <SectionHeading title="Join a Wi-Fi network" />
            <p class="mb-4">A section of the page.</p>
            <SectionHeading title="Networks in range" :level="3" />
            <p>A part of a section.</p>
          </section>

          <section class="mb-8">
            <SectionHeading title="A fold">
              <template #help>
                For what only some people need, sometimes. Plain rows are parts of a long form; a box is a section that
                stands alone.
              </template>
            </SectionHeading>
            <FoldRow v-model="folds.closed" name="closed" title="The street" value="1 lane each way" :level="3">
              <p>The fields of the street.</p>
            </FoldRow>
            <FoldRow
              v-model="folds.open"
              name="open"
              title="Speed correction"
              value="Worked out from the angle"
              :level="3"
            >
              <p>An open part, at the page's full width.</p>
            </FoldRow>
            <FoldRow
              v-model="folds.attention"
              name="attention"
              title="The radar reports"
              value="Other angles than saved"
              :level="3"
              attention
            >
              <p>Something here needs a look.</p>
            </FoldRow>
            <FoldRow
              v-model="folds.long"
              name="long"
              title="The street and its lanes at this place"
              value="2 lanes inbound, 1 lane outbound, a turn lane, toward the near side"
              :level="3"
            >
              <p>A title and a value that are too long for one line of a phone.</p>
            </FoldRow>
            <FoldRow
              v-model="folds.boxClosed"
              class="mt-4"
              name="box-closed"
              title="Hotspot"
              value="On"
              :level="3"
              boxed
            >
              <p>The hotspot's settings.</p>
            </FoldRow>
            <FoldRow
              v-model="folds.boxOpen"
              class="mt-4"
              name="box-open"
              title="This device"
              value="On Wi-Fi"
              :level="3"
              boxed
            >
              <p>An open part, inside its box.</p>
            </FoldRow>
          </section>

          <section class="mb-8">
            <SectionHeading title="The result line">
              <template #help>
                What the last action said, beside the control that caused it, until the next action there.
              </template>
            </SectionHeading>
            <div class="d-flex flex-wrap ga-3">
              <v-btn variant="outlined" min-height="44" @click="note = SAVED">Succeed</v-btn>
              <v-btn variant="outlined" min-height="44" @click="note = DEPLOYED">Succeed with a next step</v-btn>
              <v-btn variant="outlined" min-height="44" @click="note = FAILED">Fail</v-btn>
            </div>
            <ResultLine :note="note" class="mt-4">
              <router-link v-if="note.text === DEPLOYED.text" to="/location/mounting" class="text-primary">
                Open Mounting
              </router-link>
            </ResultLine>
          </section>

          <section class="mb-8">
            <SectionHeading title="A callout">
              <template #help>
                Only when something needs doing, or needs knowing now. A background fact is plain text.
              </template>
            </SectionHeading>
            <Callout class="mb-4" action-text="Open Device" to="/device#power">
              A restart is waiting. Restart the unit on the Device page.
            </Callout>
            <Callout class="mb-4" action-text="Open Frigate" to="/frigate/" external>
              This camera has no zone to count in. Draw one in Frigate.
            </Callout>
            <Callout class="mb-4" type="error" action-text="Try again">
              Frigate didn't answer, so its cameras can't be listed. Wait a minute, then try again.
            </Callout>
            <Callout type="info">
              The unit stops answering for a few minutes while it switches to the new version.
            </Callout>
          </section>

          <section>
            <SectionHeading title="A stage list">
              <template #help>
                For a wait that takes minutes or has several parts. It shows what is done and what is to come.
              </template>
            </SectionHeading>
            <StageList :rows="stages" />
          </section>
        </v-sheet>
      </v-container>
    </v-main>
  </v-app>
</template>
