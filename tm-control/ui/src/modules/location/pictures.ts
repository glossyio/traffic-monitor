// A stored reference picture's words and addresses: where its two frames are, why it was taken, the line for its mark,
// and the note for the first picture after a restart. The rules about which pictures exist are the backend's.
import type { components } from '../../api/schema'

export type PictureOut = components['schemas']['PictureOut']
export type WaitingOut = components['schemas']['WaitingOut']
export type StoredFrame = 'clean.jpg' | 'zones.jpg'

// The device's address for one of a picture's frames; the session cookie authorizes it and the page keeps no copy
export function storedUrl(id: string, picture: StoredFrame): string {
  return `/api/v1/pictures/${encodeURIComponent(id)}/${picture}`
}

// When a picture was taken, as its rows show it
export function pictureTime(picture: Pick<PictureOut, 'taken_at'>): string {
  return new Date(picture.taken_at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

const REASONS: Record<PictureOut['reason'], string> = {
  deployed: 'The unit was deployed here',
  opted_in: 'Pictures were turned on for this place',
  mounting: "The camera's mounting changed",
  setup: "The camera's setup changed in Frigate",
  daylight: 'Taken again in daylight',
  manual: 'Kept by an administrator',
}

export function reasonWords(reason: PictureOut['reason']): string {
  return REASONS[reason]
}

// The line for a picture's mark: a warning for a person, information for a picture the device couldn't check, and
// none for a clear one. A restart never changes it.
export function markLine(picture: Pick<PictureOut, 'mark'>): { type: 'warning' | 'info'; text: string } | null {
  if (picture.mark === 'person') {
    return { type: 'warning', text: 'Frigate was tracking a person. Blur them before you share it, or leave it out.' }
  }
  if (picture.mark === 'unchecked') {
    return { type: 'info', text: "The device couldn't check for people. Look closely before you share it." }
  }
  return null
}

// Plain text under the reason, never an alert: the first picture after a restart may not show this place
export function restartNote(picture: Pick<PictureOut, 'after_restart'>): string | null {
  return picture.after_restart ? 'The unit restarted before this picture, so it may not show this place.' : null
}

// What a take that waits is waiting for, by the camera's key as the API gives it. The 10 minutes, the 5 minutes, and the
// hours of daylight are the device's own and are said as the device keeps them; the page works none of them out.
export function waitingLine(take: Pick<WaitingOut, 'camera' | 'state'>): string {
  const camera = take.camera
  switch (take.state) {
    case 'waiting':
      return `A picture of ${camera} is due about 10 minutes after the last change.`
    case 'person':
      return `Someone was in view of ${camera}. The device tries again every 5 minutes.`
    case 'no_picture':
      return `${camera} gave no picture. The device tries again every 5 minutes, for a day.`
    case 'daylight':
      return `${camera}'s picture will be taken again between 10:00 and 14:00.`
    case 'gave_up':
      return `The device stopped trying for a picture of ${camera}. Change something, or take one yourself.`
  }
}
