// A full browser load of the current address. One function, so a test can replace it: jsdom's `location.reload` can't be
// spied on.
export function reloadPage() {
  window.location.reload()
}
