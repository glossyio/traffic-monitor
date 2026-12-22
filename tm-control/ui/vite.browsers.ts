// The oldest browsers that can open the pages. Both builds write scripts and styles these can read. Set here because
// Vite's own default moves with each major version: Vite 8's leaves out iOS 16.0 to 16.3, where the pages would lose
// their phone layout and the map wouldn't load. tests/browsers-build.spec.ts checks what a build writes.
export const BROWSERS = ['chrome107', 'edge107', 'firefox104', 'safari16.0']
