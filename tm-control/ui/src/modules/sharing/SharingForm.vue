<!--
  The sharing form, for admins: which server the device uploads to, its access token, what the device shares (Share
  data and the public map, each its own box, none ticked until the person ticks it; and the location the server
  receives, one `LocationChoice`), the notice, and Save (PUT /sharing). `state` is what GET /sharing says; the form
  copies it into its own fields and starts again from it whenever the saved choices or the default change (not when
  only the token's state or the server's answer does, so typing isn't lost). Emits `saved` with the state the API
  answers a save with, and `reload` when the page should read /sharing again (the token changed, or config.yml
  changed under a save). With `firstRun`, the button reads "Save and finish": the first-run steps reuse this form.
  On the Sharing page the form is the content of the closed section "Sharing with a server", and mounts when it is
  first opened.
  The location is one choice for the device, for the server in use. It starts at the choice in force, or, with none,
  at the device's default (`state.default`, never the exact location): turning Share data off, or changing the
  server, puts it back there. The control shows its value as a line with a box, "Different for this server"; the
  choices show when the box is ticked, which is decided when the control appears (so it gets a new `:key` whenever
  the form starts over or the start value is set again). With the upload on and no choice in force the form says so,
  while its own Share data box is ticked: the server then receives the location as the database stores it (an
  approximate location of size 8), which is also the level the notice rule measures a choice against, whatever the
  default is. The control is off while Share data is off, and its exact choice is off for an own server over http.
  The public map box is offered for both servers (an own server's gets only approximate locations, in its own
  words). Once the map is live and the box is ticked, the form shows the control for the place in use under it
  (`PlaceMapChoice`, headed with the place's name, which the form reads from `GET /surveys` once for each place in use, along with the place's
  widths; a failed read is shown and the control works with `state.download.areas`). The control starts at
  `state.map_place` (or, after the server is changed, at the device's default) held to the limit of the server's choice
  as the form has it, saved or not (`limitFor`, `held`), and a coarser server choice moves it, with a sentence that says
  so. Ticking the box again, or any new start, gives the control a new `:key`. The save's `place_map` names the place
  (`map_place.survey_id`) and is sent only while the box is ticked and a place is in use; a 409 `places_change` opens
  a dialog with the counts of other places the save changes, whose Save sends the same body with `confirm_places`, and a
  409 `place_changed` shows its message and asks the page to read the state again.
  The notice is needed when a save turns Share data on or the map on or chooses a more exact level than the one in
  force, and only while the notice has changed since it was read (or Share data is being turned on); a save that
  keeps or coarsens never needs it. The control's closed section, "What is sent", asks GET /sharing/preview when it
  is opened and whenever the choice changes while it is open, and shows what the upload would carry of the location
  for the choice on the form, from this device's stored rows. A failed read is shown in the section and the rest of
  the form works. The widths are `state.download.areas`, which only an admin gets.
  By file ("I send my data by file", `target` `file`) is the third choice of server, offered while the public map is live
  and also whenever it is in force (so it can be turned off on a device whose map is no longer live), and never in first
  run. Nothing is uploaded, so `state.enabled` is false by file: the form reads a state as sharing when the upload is
  on or by file is in force. By file changes what each section shows and adds none: no token section, and Share data
  is never greyed for a missing token; under the heading "Location", one sentence in place of the control, because
  each copy carries the location chosen when it is downloaded, and nothing asks GET /sharing/preview; the public map
  box and the place's control as for Traffic Monitor's server, the street block offered (no server's level holds it,
  so the limit is the exact one); the notice as for Traffic Monitor's server, with no location to measure, since by
  file has none to choose. The save sends `target` `file`, no host, https, no port, and the device's default as the location and
  size, which a by-file save ignores. A change to or from by file is a change of server, and asks as one. Turning by
  file off (Share data unticked, by file still chosen) leaves Traffic Monitor's server in force, so the save clears
  every place's choice for the map too: with the map on, a place shown, or a place holding a choice for by file
  (`map_places.stored`, which counts while the map is withdrawn or no longer live), Save asks first, "Turn off sharing
  by file?", with its own words and the button "Turn it off".
-->
<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { ApiError, api, messageOf } from '../../api/client'
import type { components } from '../../api/schema'
import ConfirmDialog from '../../components/ConfirmDialog.vue'
import EnteredSecret from '../../components/EnteredSecret.vue'
import EulaText from '../../components/EulaText.vue'
import ConsentBox from './ConsentBox.vue'
import LocationChoice from '../../components/LocationChoice.vue'
import PlaceMapChoice from '../location/PlaceMapChoice.vue'
import { held, limitFor, type MapChoice } from '../location/placeMap'
import { agoAt } from '../../components/relative-time'
import { areaWords, exactness, type Choice } from '../../components/areas'
import { savedUnit } from '../location/lengths'
import { PUBLIC_MAP_EXAMPLE, SHARE_DATA_EXAMPLE } from './examples'

type SharingState = components['schemas']['SharingState']
type ConsentOut = components['schemas']['ConsentOut']
type Notice = components['schemas']['NoticeOut']
type SentPreview = components['schemas']['SentPreview']
type Target = 'maintainer' | 'own' | 'file'
type PlacesState = components['schemas']['PlacesState']

const props = defineProps<{ state: SharingState; firstRun?: boolean }>()
const emit = defineEmits<{ saved: [state: SharingState]; reload: [] }>()

const NOT_ON: ConsentOut = { granted: false, at: null, notice_version: null }
// What the server receives when nothing is chosen: the database's own rounding, as an approximate location of size 8.
// This is the level the notice rule measures against; the device's default is only where the control starts.
const DATABASE_CHOICE: Choice = { location: 'approximate', size: 8 }
// Whether a state shares: the upload is on, or by file is in force (with the upload off, since nothing is uploaded)
const sharing = (state: SharingState) => state.enabled || state.target === 'file'
// The targets the maintainer's notice applies to
const noticed = (target: Target) => target !== 'own'
// What a place's map choice is held to by file: nothing but each copy's own choice, so the street block is offered
const BY_FILE: Choice = { location: 'exact', size: 1 }
const kept = (state: SharingState) => state.enabled && state.location.recorded
// The choice in force for the server, or the database's level when none is (or the upload is off)
const choiceOf = (state: SharingState): Choice =>
  kept(state) ? { location: state.location.location, size: state.location.size } : { ...DATABASE_CHOICE }
// Where the control starts: the choice in force, or the device's default when none is
const startOf = (state: SharingState): Choice => (kept(state) ? choiceOf(state) : { ...state.default })
const normalize = (host: string | null) => (host ?? '').trim().toLowerCase()

// The form's own fields. They start as the saved state and change as the person edits.
const target = ref<Target>('maintainer')
const host = ref('')
const protocol = ref<'https' | 'http'>('https')
const port = ref('')
const shareData = ref(false)
const choice = ref<Choice>({ ...DATABASE_CHOICE })
// A new value makes the control decide again whether its box is ticked: bumped whenever the start value is set again
const controlKey = ref(0)
const publicMap = ref(false)
const noticeRead = ref(false)
// The place in use's choice for the public map, and what restarts the control for it
const placeChoice = ref<MapChoice>({ display: 'off', size: 8 })
const placeKey = ref(0)
const placeMoved = ref(false)

function startOver(start: Choice) {
  choice.value = start
  controlKey.value += 1
}

function load(state: SharingState) {
  target.value = state.target === 'own' || state.target === 'file' ? state.target : 'maintainer'
  host.value = state.target === 'own' ? (state.host ?? '') : ''
  protocol.value = state.protocol
  port.value = state.port === null ? '' : String(state.port)
  shareData.value = sharing(state)
  startOver(startOf(state))
  publicMap.value = sharing(state) && state.public_map.granted
  noticeRead.value = false
}
load(props.state)

// Starts the fields again when the saved choices change, and only then
const saved = computed(() => {
  const { enabled, target, host, protocol, port, share_data, location, public_map, notice_version } = props.state
  return JSON.stringify([
    enabled,
    target,
    host,
    protocol,
    port,
    share_data,
    location,
    public_map,
    notice_version,
    props.state.default,
    props.state.map_place,
  ])
})
watch(saved, () => {
  load(props.state)
  startPlace()
})

// Changing the server (the maintainer's, or an own server's host) ends the choices made for the old one
const serverChanged = computed(() => {
  if (props.state.target === null) return false
  if (target.value !== props.state.target) return true
  return target.value === 'own' && normalize(host.value) !== normalize(props.state.host)
})
const recorded = (consent: ConsentOut) => (serverChanged.value ? NOT_ON : consent)
// The choice in force for the server in use: none while the server is being changed, the choices having been made
// for the old one
const inForce = computed<Choice>(() => (serverChanged.value ? { ...DATABASE_CHOICE } : choiceOf(props.state)))
// When the choice in force was made, for "Chosen ... ago." Not while the server is being changed.
const chosenAt = computed(() => {
  const { recorded: kept, at } = props.state.location
  return props.state.enabled && kept && at && !serverChanged.value ? at : null
})
watch(serverChanged, (changed) => {
  startOver(changed ? { ...props.state.default } : startOf(props.state))
  publicMap.value = !changed && sharing(props.state) && props.state.public_map.granted
})

// By file is offered while the public map is live, and whenever it is in force, so it can always be turned off
const fileOffered = computed(() => !props.firstRun && (props.state.public_map_live || props.state.target === 'file'))
const byFile = computed(() => target.value === 'file')

// The public map's control is open while the map is live and its box is ticked, which needs Share data
const mapOpen = computed(() => props.state.public_map_live && shareData.value && publicMap.value)
// What the server's choice, as the form has it, lets the map show
const limit = computed(() => (byFile.value ? limitFor(BY_FILE, 'file') : limitFor(choice.value, target.value)))
// The server's choice for the place's preview: by file, no location limits the place
const mapServer = computed(() => (byFile.value ? BY_FILE : choice.value))

// Where the place's choice starts: its own display, or the device's default after the server is changed, held to the
// limit; a place with no location shows nothing
function startPlace() {
  placeKey.value += 1
  placeMoved.value = false
  const place = props.state.map_place
  if (!place) return
  let chosen: MapChoice = { display: place.display, size: place.size }
  if (serverChanged.value) {
    const { location, size } = props.state.default
    chosen = location === 'approximate' ? { display: 'area', size } : { display: 'off', size: 8 }
  }
  if (!place.has_location) chosen = { display: 'off', size: chosen.size }
  placeChoice.value = held(chosen, limit.value)
}

// The place's name and widths come from the places, read once for each place in use, when the control first opens: a
// new place in use (the page read the state again after a 409 `place_changed`) is read again, and only the latest
// read is kept
const places = ref<PlacesState | null>(null)
const placesError = ref('')
let readingFor: string | null = null
let reads = 0

async function readPlaces() {
  const id = props.state.map_place?.survey_id
  if (!id || places.value || readingFor === id) return
  readingFor = id
  const mine = ++reads
  placesError.value = ''
  try {
    const { data } = await api.GET('/api/v1/surveys')
    if (mine === reads) places.value = (data as PlacesState | undefined) ?? null
  } catch (failure) {
    if (mine === reads) placesError.value = messageOf(failure)
  } finally {
    if (mine === reads) readingFor = null
  }
}

watch(
  () => props.state.map_place?.survey_id,
  () => {
    reads += 1
    readingFor = null
    places.value = null
    placesError.value = ''
    if (mapOpen.value) void readPlaces()
  },
)

watch(mapOpen, (open) => {
  if (!open) return
  startPlace()
  void readPlaces()
})

// A pick in the place's control: what it says now is the admin's, so the note about a move goes
function pickPlace(next: MapChoice) {
  placeChoice.value = next
  placeMoved.value = false
}

// A coarser server choice moves the place's choice with it; a finer one leaves it. A place that isn't shown only
// has its kept size raised, which the control doesn't show, so that says nothing changed.
watch(limit, (next) => {
  if (!mapOpen.value || !props.state.map_place) return
  const kept = held(placeChoice.value, next)
  if (kept.display === placeChoice.value.display && kept.size === placeChoice.value.size) return
  const shownMoved = kept.display !== placeChoice.value.display || kept.display !== 'off'
  placeChoice.value = kept
  if (shownMoved) placeMoved.value = true
})

const inUse = computed(() => places.value?.surveys.find((one) => one.id === props.state.map_place?.survey_id))
const placeName = computed(() => {
  // Until the places are read, or when the read failed, the name isn't known: that isn't a place with no description
  if (!places.value) return 'The place in use'
  return inUse.value?.description ?? 'No description'
})
// A place with no location has no widths, which is how the control knows it has nothing to show
const placeAreas = computed(() => {
  if (!props.state.map_place?.has_location) return []
  return inUse.value?.areas ?? props.state.download?.areas ?? []
})

// Why a box can't be ticked now, or ''. A box that is already ticked stays enabled, so it can always be withdrawn.
const shareDataReason = computed(() => (byFile.value || props.state.token?.set ? '' : 'Set the access token first.'))
const locationReason = computed(() => (shareData.value ? '' : 'Turn on Share data first.'))
// The exact location goes only over https; an own server may be set up for http
const exactOff = computed(() =>
  target.value === 'own' && protocol.value === 'http' ? 'The exact location is only sent over https.' : undefined,
)
const mapReason = computed(() => {
  if (!props.state.public_map_live) return 'Not live yet.'
  return shareData.value ? '' : 'Turn on Share data first.'
})
// What the other choices need ends with them: no Share data, no map, and the location goes back to the device's default
watch(shareData, (on) => {
  if (on) return
  publicMap.value = false
  startOver({ ...props.state.default })
})

// The notice (the maintainer's server only). It is needed when the save adds something to what is shared: Share data
// turned on, the server just changed to the maintainer's, or a choice added under a notice that has changed (the map
// turned on, or a location more exact than the one in force). A save that only keeps or coarsens never needs it. It
// is offered, though not needed, whenever sharing is on under a notice that has changed, so an admin can read it and
// have the grants recorded under it.
// By file has no location of its own to add: each copy chooses one.
const addsChoice = computed(
  () =>
    (!byFile.value && exactness(choice.value) > exactness(inForce.value)) ||
    (publicMap.value && !props.state.public_map.granted),
)
const noticeNeeded = computed(
  () =>
    noticed(target.value) &&
    shareData.value &&
    (!sharing(props.state) ||
      !props.state.share_data.granted ||
      props.state.target !== target.value ||
      (!props.state.notice_current && addsChoice.value)),
)
const noticeOffered = computed(
  () => noticeNeeded.value || (noticed(target.value) && shareData.value && !props.state.notice_current),
)
// A box that goes away comes back unticked: the notice is read again each time it is asked for
watch(noticeOffered, (offered) => {
  if (!offered) noticeRead.value = false
})
const noticeOpen = ref(false)
const notice = ref<Notice | null>(null)
const noticeError = ref('')

async function toggleNotice() {
  noticeOpen.value = !noticeOpen.value
  if (!noticeOpen.value || notice.value) return
  noticeError.value = ''
  try {
    const { data } = await api.GET('/api/v1/sharing/notice')
    notice.value = data as Notice
  } catch (failure) {
    noticeError.value = messageOf(failure)
  }
}

// No part of the token is drawn, whatever the answer carries
const tokenLine = computed(() => (props.state.token?.set ? 'Set.' : 'Not set.'))
const tokenShown = computed(() => (props.state.token ? { ...props.state.token, ends_with: null } : null))

// A port is a whole number from 1 to 65535, or empty
const portNumber = computed(() => (port.value.trim() === '' ? null : Number(port.value.trim())))
const portError = computed(() => {
  const number = portNumber.value
  if (number === null || (Number.isInteger(number) && number >= 1 && number <= 65535)) return ''
  return 'Enter a port from 1 to 65535, or leave this empty.'
})

const saving = ref(false)
const error = ref('')
const hostError = ref('')
const done = ref(false)
const confirmOpen = ref(false)
const turnOffOpen = ref(false)

watch(host, () => (hostError.value = ''))
// "Saved." describes the form as it was saved
watch([target, host, protocol, port, shareData, choice, publicMap, placeChoice], () => (done.value = false), {
  deep: true,
})

function ask() {
  // A choice of location and the public map were made for the server in use; a new server starts without them
  const mapChosen = props.state.public_map.granted || props.state.map_places.shown > 0
  const given = (props.state.enabled && props.state.location.recorded) || mapChosen
  // Turning by file off leaves Traffic Monitor's server in force, so the places' choices for the map go too, also the
  // choices stored while the map is withdrawn or no longer live, which no place shows
  const turningOff = props.state.target === 'file' && byFile.value && !shareData.value
  if (serverChanged.value && given) confirmOpen.value = true
  else if (turningOff && (mapChosen || props.state.map_places.stored > 0)) turnOffOpen.value = true
  else void save()
}

// The widths the control offers, and the unit they are said in: miles first for feet, metric first for metres. Without
// the download facts there are no widths and no knowing whether a place has a location, so the control shows no sizes
// and no note, and keeps the size in force.
const areas = computed(() => props.state.download?.areas ?? [])
const unit = savedUnit()
const NONE_NOTE = "Sent without coordinates; this device's database still stores about 1 km, or 0.6 mi."
const AREA_NOTE =
  "The server receives an area this size for the place in use. The device is somewhere in it, and can be near its edge. Widths are for this device's latitude."
const NO_AREA = 'No place this device has been at has a location yet, so no area is sent.'
const NOT_CHOSEN = 'Not chosen yet. Until you save, the server receives the location as the database stores it.'
// The upload is on and no choice is in force for the server, which is not being changed on the form. Not while the
// form's own Share data box is unticked: the note says what happens "until you save", and that save stops the upload.
const notChosen = computed(
  () => props.state.enabled && !props.state.location.recorded && !serverChanged.value && shareData.value,
)
const NO_PLACE = 'Nothing is sent until the place in use has a location.'
const MAP_TEXT =
  'Each place you choose, as an approximate location or as its street block. You choose them on the Location page.'
const OWN_MAP_TEXT = 'Each place you choose, as an approximate location. What your server does with it is up to you.'
const FILE_MAP_TEXT = `${MAP_TEXT} A copy lists them no more exactly than its own location.`
const SHARE_DATA_TEXT =
  'Counts, speeds, radar and air-quality readings, and whether each sensor was working. Turning this off stops all uploads.'
const FILE_SHARE_DATA_TEXT =
  'The data in each copy you send: counts, speeds, radar and air-quality readings, and whether each sensor was working. Nothing is uploaded.'
const BY_FILE_TEXT =
  'Nothing is uploaded, and no access token is needed. You download a copy of your data and send it yourself. Each copy carries the location you choose when you download it.'
const FILE_LOCATION = 'Each copy carries the location you choose when you download it.'
const mapText = computed(() => (target.value === 'own' ? OWN_MAP_TEXT : byFile.value ? FILE_MAP_TEXT : MAP_TEXT))
const NO_PLACE_IN_USE = 'No place is in use, so nothing shows yet. You choose each place when you deploy it.'
const KINDS =
  "An approximate location shows this place's counts and no street. The exact location names the street, shows the road's details such as its speed limit, and is what a neighbour looking for their street will find."
const MOVED = "The place's choice changed to match what the server receives."
const ROUNDED = "This place's location rounded to about 1 km (0.6 mi)"
const detailsOpen = ref(false)

// What is sent, in one sentence for the choice. The area is "a {width} area", the width in both units, or "an area"
// when the form has no width for the size (the download facts are missing).
function sentence(shown: SentPreview): string {
  if (!shown.has_location) return 'The place in use has no location, so none is sent.'
  const { location, size } = choice.value
  const known = areas.value.find((a) => a.size === size)
  const area = known ? `a ${areaWords(known.across_m, unit)} area` : 'an area'
  if (location === 'none') return "This place's data, with no latitude or longitude."
  if (location === 'exact') return `${ROUNDED}, and its exact location.`
  if (size === 8) return `${ROUNDED}, as the database stores it.`
  if (size === 32) return `${area.charAt(0).toUpperCase()}${area.slice(1)} that holds the device, and no rounded location.`
  return `${ROUNDED}, and ${area} that holds the device.`
}

// What the upload would carry for the choice. Only the latest answer is kept, so a slow answer to an earlier choice
// never replaces it.
const sent = ref<SentPreview | null>(null)
const sentError = ref('')
const reading = ref(false)
let latest = 0

async function readSent() {
  const mine = ++latest
  const { location, size } = choice.value
  sent.value = null
  sentError.value = ''
  reading.value = true
  try {
    const { data } = await api.GET('/api/v1/sharing/preview', { params: { query: { location, size } } })
    if (mine === latest && data) sent.value = data
  } catch (failure) {
    if (mine === latest) sentError.value = messageOf(failure)
  } finally {
    if (mine === latest) reading.value = false
  }
}

// Asked when the section opens and when the choice changes while it is open; closed, nothing is asked. The answer is
// for the choice alone, as Traffic Monitor's server is sent it: the exact choice is off for an own server over http.
watch([detailsOpen, () => choice.value.location, () => choice.value.size], ([open]) => {
  if (open) void readSent()
})
// By file there is no control and nothing is sent: the section closes, so neither the change to by file nor coming
// back to a server asks what is sent
watch(byFile, (file) => {
  if (file) detailsOpen.value = false
})

// Other places a save would change, which the API answers with 409 `places_change`
const placesOpen = ref(false)
const counts = ref({ shown: 0, resized: 0, turned_off: 0 })
const saveButton = ref<{ $el: HTMLElement } | null>(null)
let focusAfterSave = false

function focusSave() {
  void nextTick(() => saveButton.value?.$el.focus())
}
// A dialog took the focus; Save gets it back when the dialog closes, or after the save it started
watch([placesOpen, confirmOpen, turnOffOpen], ([places, server, turnOff]) => {
  const open = places || server || turnOff
  if (open) return
  if (saving.value) focusAfterSave = true
  else focusSave()
})

const placesLines = computed(() => {
  const { shown, resized, turned_off } = counts.value
  const known = areas.value.find((a) => a.size === choice.value.size)
  const size = known ? `${areaWords(known.across_m, unit)} across` : 'that size'
  const lines: string[] = []
  if (shown > 0) {
    lines.push(shown === 1 ? '1 place you chose before will show again.' : `${shown} places you chose before will show again.`)
  }
  if (resized > 0) {
    lines.push(
      resized === 1
        ? `1 place's area becomes ${size}, the size the server receives.`
        : `${resized} places' areas become ${size}, the size the server receives.`,
    )
  }
  // With No location every shown place goes, areas too; otherwise only the street blocks do
  if (turned_off > 0 && choice.value.location === 'none') {
    lines.push(
      turned_off === 1
        ? "1 place is turned off, because the server won't receive a location."
        : `${turned_off} places are turned off, because the server won't receive a location.`,
    )
  } else if (turned_off > 0) {
    lines.push(
      turned_off === 1
        ? "1 place shown as its street block is turned off, because the server won't receive the exact location."
        : `${turned_off} places shown as their street block are turned off, because the server won't receive the exact location.`,
    )
  }
  return lines
})

async function save(confirm = false) {
  if (portError.value) return
  saving.value = true
  error.value = ''
  hostError.value = ''
  done.value = false
  const own = target.value === 'own'
  const place = mapOpen.value ? props.state.map_place : null
  // By file the location is each copy's own: the body's is the device's default, which the API ignores
  const location = byFile.value ? props.state.default : choice.value
  const body = {
    target: target.value,
    host: own ? host.value.trim() : null,
    protocol: own ? protocol.value : ('https' as const),
    port: own ? portNumber.value : null,
    enabled: shareData.value,
    location: location.location,
    size: location.size,
    public_map: shareData.value && publicMap.value,
    notice_version: noticeOffered.value && noticeRead.value ? props.state.notice_version : null,
    confirm_places: confirm,
    ...(place
      ? { place_map: { survey_id: place.survey_id, display: placeChoice.value.display, size: placeChoice.value.size } }
      : {}),
  }
  try {
    const { data } = await api.PUT('/api/v1/sharing', { body })
    emit('saved', data as SharingState)
    await nextTick() // the fields start again from the saved state first, which would clear the note
    done.value = true
    placeMoved.value = false // the move is saved; a refused or cancelled save keeps saying it
  } catch (failure) {
    if (failure instanceof ApiError && failure.code === 'places_change') {
      const detail = (failure.detail ?? {}) as Record<string, unknown>
      counts.value = {
        shown: Number(detail.shown) || 0,
        resized: Number(detail.resized) || 0,
        turned_off: Number(detail.turned_off) || 0,
      }
      placesOpen.value = true
      return
    }
    const field = failure instanceof ApiError ? (failure.detail as { field?: string } | null)?.field : undefined
    if (field === 'host') hostError.value = messageOf(failure)
    else error.value = messageOf(failure)
    // The file was edited by hand, or the place in use changed, while this page was open: show what it says now
    if (failure instanceof ApiError && (failure.code === 'config_changed' || failure.code === 'place_changed')) {
      emit('reload')
    }
  } finally {
    saving.value = false
    if (focusAfterSave) {
      focusAfterSave = false
      // A save answered places_change opened that question, which has the focus until it closes
      if (!placesOpen.value) focusSave()
    }
  }
}

startPlace()
if (mapOpen.value) void readPlaces()
</script>

<template>
  <div>
    <section>
      <h2 class="text-h6 mb-2">Server</h2>
      <v-radio-group v-model="target" aria-label="Server" hide-details>
        <v-radio value="maintainer" :label="`Traffic Monitor's server (${state.maintainer_host})`" />
        <v-radio value="own" label="Your own ThingsBoard server" />
        <v-radio v-if="fileOffered" value="file" label="I send my data by file" />
      </v-radio-group>
      <p v-if="byFile" class="text-body-1 mt-2">{{ BY_FILE_TEXT }}</p>
      <template v-if="target === 'own'">
        <v-text-field
          v-model="host"
          label="Host"
          hint="The server's name or address, with no https://, no port, and no path."
          persistent-hint
          :error-messages="hostError"
          autocomplete="off"
          autocapitalize="none"
          spellcheck="false"
          class="mt-4"
        />
        <v-select v-model="protocol" :items="['https', 'http']" label="Protocol" variant="outlined" class="mt-4" hide-details />
        <v-text-field
          v-model="port"
          label="Port (optional)"
          inputmode="numeric"
          :error-messages="portError"
          autocomplete="off"
          class="mt-4"
        />
        <p class="text-body-1 mt-2">
          Your own server is yours to run. The notice below doesn't apply to it, and once data leaves this device,
          making sure that server honours the choices you make here is your responsibility.
        </p>
      </template>
    </section>

    <section v-if="!byFile" id="token" class="mt-10 token">
      <h2 class="text-h6 mb-1">Access token</h2>
      <p class="text-body-2 text-secondary mb-3">{{ tokenLine }}</p>
      <p class="text-body-1 mb-4">
        The server gives each device a token. Saving it restarts Node-RED, which takes about thirty seconds.
      </p>
      <!-- The token has a Save of its own, apart from the form's: its name and the border keep the two apart -->
      <v-sheet v-if="tokenShown" border rounded="lg" color="surface" class="pa-4">
        <EnteredSecret :secret="tokenShown" hide-title save-text="Save token" @changed="emit('reload')" />
      </v-sheet>
    </section>

    <section class="mt-10">
      <h2 class="text-h6 mb-2">What this device shares</h2>
      <ConsentBox
        v-model="shareData"
        title="Share data"
        :text="byFile ? FILE_SHARE_DATA_TEXT : SHARE_DATA_TEXT"
        :example="SHARE_DATA_EXAMPLE"
        :disabled="!!shareDataReason && !shareData"
        :disabled-reason="shareDataReason"
        :recorded="state.share_data"
      />
      <!-- By file each copy carries the location chosen when it is downloaded: a sentence stands in for the control -->
      <div v-if="byFile" data-part="file-location" class="mt-6">
        <h3 class="text-subtitle-1 font-weight-medium mb-1">Location</h3>
        <p class="text-body-1 mb-0">{{ FILE_LOCATION }}</p>
      </div>
      <div v-else data-part="server-location" class="mt-6">
        <h3 class="text-subtitle-1 font-weight-medium mb-1">Location the server receives</h3>
        <p v-if="locationReason" class="text-body-1 font-weight-medium mb-1">{{ locationReason }}</p>
        <p v-if="notChosen" class="text-body-1 mb-2">{{ NOT_CHOSEN }}</p>
        <LocationChoice
          :key="controlKey"
          v-model="choice"
          v-model:details-open="detailsOpen"
          label="Location the server receives"
          :areas="areas"
          :unit="unit"
          :none-note="NONE_NOTE"
          :area-note="AREA_NOTE"
          :no-sizes-note="state.download ? NO_AREA : undefined"
          :exact-off="exactOff"
          details-title="What is sent"
          :default-choice="state.default"
          different-label="Different for this server"
          :disabled="!!locationReason"
        >
          <v-progress-linear v-if="reading" indeterminate color="primary" aria-label="Reading what is sent" />
          <v-alert v-else-if="sentError" type="error" density="compact">{{ sentError }}</v-alert>
          <template v-else-if="sent">
            <p class="text-body-2 mb-3">{{ sentence(sent) }}</p>
            <v-sheet border rounded="lg" color="surface" class="pa-4 overflow-x-auto">
              <pre class="text-body-2">{{ JSON.stringify(sent.payload, null, 2) }}</pre>
            </v-sheet>
          </template>
        </LocationChoice>
        <p v-if="!state.has_location" class="text-body-1 mt-2 mb-0">{{ NO_PLACE }}</p>
        <p v-if="chosenAt" class="text-body-2 text-secondary mt-2 mb-0">Chosen {{ agoAt(chosenAt) }}.</p>
      </div>
      <ConsentBox
        v-model="publicMap"
        class="mt-6"
        title="Show this device on the public map"
        :text="mapText"
        :example="PUBLIC_MAP_EXAMPLE"
        :disabled="!!mapReason && !publicMap"
        :disabled-reason="mapReason"
        :recorded="recorded(state.public_map)"
      />
      <!-- Indented by the checkbox's width, as the box's own sentences are -->
      <div v-if="mapOpen" class="ms-10">
        <p v-if="!state.map_place" class="text-body-1 mb-0">{{ NO_PLACE_IN_USE }}</p>
        <div v-else data-part="public-map-place">
          <v-alert v-if="placesError" type="error" density="compact" class="mb-3">{{ placesError }}</v-alert>
          <h3 class="text-subtitle-1 font-weight-medium text-break mb-2">{{ placeName }}</h3>
          <PlaceMapChoice
            :key="placeKey"
            :model-value="placeChoice"
            :place-id="state.map_place.survey_id"
            :areas="placeAreas"
            :limit="limit"
            :unit="unit"
            :target="target"
            :server="mapServer"
            :server-changing="serverChanged"
            no-server-link
            @update:model-value="pickPlace"
          />
          <p v-if="placeMoved" role="status" class="text-body-1 mt-3 mb-0">{{ MOVED }}</p>
          <!-- An own server is offered no exact choice, which this sentence describes -->
          <p v-if="target !== 'own'" class="text-body-2 mt-3 mb-0">{{ KINDS }}</p>
        </div>
      </div>
    </section>

    <section v-if="noticed(target)" class="mt-10">
      <h2 class="text-h6 mb-2">The notice</h2>
      <v-btn
        variant="text"
        color="primary"
        size="large"
        class="ms-n4"
        :aria-expanded="noticeOpen"
        @click="toggleNotice"
      >
        Read the sharing notice (version {{ state.notice_version }})
      </v-btn>
      <v-alert v-if="noticeError" type="error" class="mb-2">{{ noticeError }}</v-alert>
      <EulaText v-else-if="noticeOpen && notice" :markdown="notice.markdown" />
      <v-progress-linear v-else-if="noticeOpen" indeterminate color="primary" />
      <v-checkbox
        v-if="noticeOffered"
        v-model="noticeRead"
        label="I've read the notice"
        color="primary"
        hide-details
        class="mt-2"
      />
    </section>

    <v-alert v-if="error" type="error" class="mt-6">{{ error }}</v-alert>
    <div class="mt-8 d-flex flex-wrap align-center ga-4">
      <v-btn
        ref="saveButton"
        color="primary"
        size="large"
        :loading="saving"
        :disabled="saving || (noticeNeeded && !noticeRead)"
        @click="ask"
      >
        {{ firstRun ? 'Save and finish' : 'Save' }}
      </v-btn>
      <p v-if="done" role="status" class="text-body-1">Saved.</p>
    </div>

    <ConfirmDialog
      v-model="confirmOpen"
      title="Change the server?"
      text="Changing the server starts its choices again, and each place's choice for the public map."
      confirm-text="Change the server"
      confirm-color="primary"
      @confirm="save()"
    />
    <ConfirmDialog
      v-model="turnOffOpen"
      title="Turn off sharing by file?"
      text="Turning it off clears each place's choice for the public map. A street block can be chosen again only while the device is at the place."
      confirm-text="Turn it off"
      confirm-color="primary"
      @confirm="save()"
    />
    <ConfirmDialog
      v-model="placesOpen"
      title="This changes what the public map shows"
      :paragraphs="placesLines"
      confirm-text="Save"
      confirm-color="primary"
      @confirm="save(true)"
    />
  </div>
</template>

<style scoped>
/* Clear the app bar when a link (the Status page's "Check the token") scrolls to the section */
.token {
  scroll-margin-top: 80px;
}
</style>
