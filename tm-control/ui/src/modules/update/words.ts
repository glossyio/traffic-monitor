// The Software update page's words for what the device reports as codes: the run's stages and the reasons a run or a
// start failed. The device never sends a sentence for these (docs/development/software-update.md), so the words live
// here. A later version may write a stage or a reason this one doesn't know: a stage then shows by its id, and a reason
// as the generic failure, so the page never breaks on one.

import { agoAt } from '../../components/relative-time'
import type { Notice, PastRun } from './update'

const STAGE_TITLES: Record<string, string> = {
  fetch: 'Download',
  verify: 'Check',
  prepare: 'Prepare',
  images: 'Build',
  restore_point: 'Restore point',
  switch: 'Switch',
  reboot: 'Restart',
  health: 'Verify',
  cleanup: 'Clean up',
}

// The stages in the order a run goes through them. The page lists the ones after the current stage as not started yet.
// `reboot` is left out of that list: a run restarts the device only when the installer asks for it. During a restart
// the stages still to come are the ones after the switch.
export const STAGE_ORDER = ['fetch', 'verify', 'prepare', 'images', 'restore_point', 'switch', 'health', 'cleanup']

// Stages before the switch, when nothing in use has changed yet
export const BEFORE_SWITCH = new Set(['fetch', 'verify', 'prepare', 'images', 'restore_point'])

export function stageTitle(id: string): string {
  return Object.hasOwn(STAGE_TITLES, id) ? STAGE_TITLES[id] : id
}

// The two stages in which this page stops answering, with a note beside the row so the silence isn't a surprise
const STAGE_NOTES: Record<string, string> = {
  switch: '(the device stops answering for about 3 minutes)',
  reboot: '(a few more minutes while it restarts)',
}

export function stageNote(id: string): string | null {
  return Object.hasOwn(STAGE_NOTES, id) ? STAGE_NOTES[id] : null
}

export const GENERIC_FAILURE = 'The update failed. The log below has the details.'

const INSTALLER = 'Update it with the installer.'
const STATUS_PAGE = 'The device may be on the new version, so look at the Status page.'

const REASONS: Record<string, string> = {
  busy: 'Another install or update is running on this device. Wait for it to end.',
  needs_manual_update: `This device can't be updated from here. ${INSTALLER}`,
  addon_needs_installer: `The Plate Recognizer add-on is installed, and an update from here doesn't rebuild it. ${INSTALLER}`,
  reboot_pending: 'The device has a restart waiting from an earlier change. Restart it on the Device page, then try again.',
  low_space: "There isn't enough free storage for the update. Free some space, then try again.",
  hardware_needs_installer: `A detector on this device needs a driver that only the installer adds. ${INSTALLER}`,
  no_internet: "The device couldn't reach the internet. Connect it, then try again.",
  settings_need_attention:
    "The update couldn't carry this device's settings over to the new version, so nothing was changed. The log below has the details.",
  prepare_failed: 'The update failed while it prepared the new version, so nothing was changed. The log below has the details.',
  build_failed: "The new version's images didn't build, so nothing was changed. The log below has the details.",
  switch_failed: `The update failed while it switched to the new version, and the apps were started again. ${STATUS_PAGE}`,
  health_failed: `The new version didn't answer in time after the switch. ${STATUS_PAGE}`,
  fetch_failed: "The device couldn't download the new version from GitHub. Check its internet connection, then try again.",
  stale_check: "The version the last check found isn't offered any more. Check again.",
  not_forward: "That version isn't newer than the one installed, so it wasn't installed.",
  target_not_updatable: `That version can't be installed from here. ${INSTALLER}`,
  schema_newer: "The device's data comes from a newer version than that one, so it wasn't installed.",
}

export function reasonWords(code: string | null): string {
  return code !== null && Object.hasOwn(REASONS, code) ? REASONS[code] : GENERIC_FAILURE
}

// The reasons for which the same start would be refused the same way, so a failed run with one gets no Try again. Any
// other reason keeps it, a code this version doesn't know included.
const SAME_AGAIN = new Set([
  'needs_manual_update',
  'target_not_updatable',
  'addon_needs_installer',
  'hardware_needs_installer',
  'stale_check',
  'not_forward',
  'schema_newer',
])

export function retryCanHelp(code: string | null): boolean {
  return code === null || !SAME_AGAIN.has(code)
}

// The link that goes with a reason's words: the docs on updating with the installer, the Status page after a switch, or
// the Device page's Power section for a waiting restart
export interface ReasonLink {
  href: string
  text: string
  external: boolean
}

// The two docs addresses are a contract with every released control app, which links them under /latest/:
// script/tests/test_docs_addresses.py holds each to a page of the docs.
export const INSTALLER_DOCS = 'https://docs.trafficmonitor.ai/latest/build-your-own-device-diy/update-with-the-installer/'
export const BACKUP_DOCS = 'https://docs.trafficmonitor.ai/latest/use/backup/'
const DOCS_LINK: ReasonLink = { href: INSTALLER_DOCS, text: 'How to update with the installer', external: true }
const STATUS_LINK: ReasonLink = { href: '/status', text: 'Status page', external: false }
const POWER_LINK: ReasonLink = { href: '/device#power', text: 'Device page', external: false }

const NEEDS_INSTALLER = new Set(['needs_manual_update', 'addon_needs_installer', 'hardware_needs_installer', 'target_not_updatable'])
const AFTER_SWITCH = new Set(['switch_failed', 'health_failed'])

export function reasonLink(code: string | null): ReasonLink | null {
  if (code !== null && NEEDS_INSTALLER.has(code)) return DOCS_LINK
  if (code !== null && AFTER_SWITCH.has(code)) return STATUS_LINK
  if (code === 'reboot_pending') return POWER_LINK
  return null
}

// One line for a past run in the history, from its status and reason. A start the job turned away has no stages and
// only `busy` as a reason it names; any other reason is the plain "didn't start".
export function historyWords(row: PastRun): string {
  switch (row.status) {
    case 'ok':
      return 'Updated'
    case 'failed':
      return reasonWords(row.reason)
    case 'interrupted':
      return 'Stopped before it finished'
    case 'cut_off':
      return 'Cut off while switching'
    case 'refused':
      return row.reason === 'busy' ? "Didn't start: another install or update was running" : "Didn't start"
    default:
      return GENERIC_FAILURE // a status a later version adds
  }
}

// The home page's line about an update (GET /update/notice): what is running, or how the last run ended within a day.
// The words name the version, else the commit, else nothing. A status a later version adds reads as an update that
// didn't finish, so the banner never shows nothing for a run it can't name.
function target(notice: Notice): string {
  if (notice.version) return notice.version
  return notice.commit ? `commit ${notice.commit}` : ''
}

export function noticeLine(notice: Notice, now: number): string {
  const name = target(notice)
  switch (notice.status) {
    case 'running':
      return `An update${name ? ` to ${name}` : ''} is running. The device stops answering for a few minutes while it switches.`
    case 'ok':
      return `Updated${name ? ` to ${name}` : ''} ${agoAt(notice.at, now)}.`
    case 'interrupted':
      return 'An update stopped before it finished.'
    case 'cut_off':
      return 'An update was cut off while it was switching.'
    default:
      return "The last update didn't finish." // failed, or a status a later version adds
  }
}
