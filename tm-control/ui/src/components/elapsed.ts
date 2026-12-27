// A length of time as minutes and seconds, for a countdown or a wait: the Wi-Fi join and the waiting line.

// "3:12". Never negative, and never seconds alone.
export function clock(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds))
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`
}
