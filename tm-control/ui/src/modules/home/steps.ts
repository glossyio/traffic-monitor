// The setup steps the home page lists, drawn from GET /status: which steps there are, their order, and their words
// are the API's. This file only looks each step's check up and shapes it into a row.
import type { components } from '../../api/schema'
import type { CheckStatus } from '../../components/status'

type Report = components['schemas']['Report']
type Check = components['schemas']['Check']

export interface StepRow {
  id: string
  title: string // the step's title; an optional step's ends " (optional)"
  optional: boolean
  status: CheckStatus | 'missing' // 'missing': no check with this id in the report
  detail: string // the check's detail, or "Couldn't be checked."
  link: { to: string; text: string; external: boolean } | null
}

export function stepRows(report: Report | null): StepRow[] {
  if (!report) return []
  const checks = new Map<string, Check>()
  for (const group of report.groups) for (const check of group.checks) checks.set(check.id, check)
  return (report.steps ?? []).map((step) => {
    const check = checks.get(step.check)
    const fix = check?.fix
    const page = check?.page
    let link: StepRow['link'] = null
    if (check && step.optional) {
      if (page) link = { to: page.href, text: `Open the ${page.text} page`, external: page.external === true }
    } else if (fix?.kind === 'link' && fix.href) {
      link = { to: fix.href, text: fix.text, external: fix.external === true }
    }
    return {
      id: step.check,
      title: step.optional ? `${step.title} (optional)` : step.title,
      optional: step.optional === true,
      status: check ? check.status : 'missing',
      detail: check ? check.detail : "Couldn't be checked.",
      link,
    }
  })
}

// The rows that count toward "n of m done": the steps that aren't optional
export function stepsDone(rows: StepRow[]): { done: number; of: number } {
  const counted = rows.filter((row) => !row.optional)
  return { done: counted.filter((row) => row.status === 'ok').length, of: counted.length }
}

// Whether a step that counts isn't done: only then is there a list to show, or to hide
export function stepsLeft(report: Report | null): boolean {
  return stepRows(report).some((row) => !row.optional && row.status !== 'ok')
}

export function showSteps(report: Report | null, admin: boolean): boolean {
  return admin && report !== null && !report.steps_hidden && stepsLeft(report)
}
