import vue from '@vitejs/plugin-vue'
import vuetify from 'vite-plugin-vuetify'
import { defineConfig } from 'vitest/config'
import { BROWSERS } from './vite.browsers.ts'
import { chartsLibrary } from './vite.charts.ts'

// `npm run dev` and `npm run preview` send API calls to a tm-control backend on this machine, usually one in fake
// mode (see README.md). changeOrigin: false keeps the browser's Host header, which the backend's cross-site check
// compares with Origin, as nginx does on a device. (Vite's 'path': 'url' shorthand would change it.)
const target = { target: 'http://127.0.0.1:8090', changeOrigin: false }
const backend = { '/api': target, '/logout': target }

export default defineConfig({
  plugins: [
    vue(),
    // Imports only the Vuetify components the pages use, with the SASS settings in src/styles/settings.scss
    vuetify({ autoImport: true, styles: { configFile: 'src/styles/settings.scss' } }),
    chartsLibrary,
  ],
  // Writes the license texts of the libraries bundled into the pages to dist/third-party-licenses.txt, which the
  // About page links to. The build tool makes it, so it can't drift from what ships. (nginx serves it as UTF-8.)
  build: { target: BROWSERS, license: { fileName: 'third-party-licenses.txt' } },
  server: { proxy: backend },
  preview: { proxy: backend },
  test: {
    environment: 'jsdom',
    setupFiles: ['tests/setup.ts'],
    server: { deps: { inline: ['vuetify'] } },
    // A test's time goes mostly into drawing pages in jsdom, and a CI runner can be several times slower than a
    // developer's machine: the Mounting page's slowest tests take 2.5 s on one and timed out at Vitest's default 5 s
    // on GitHub's. The limit is there to catch a test that hangs, not one that runs on a slow machine.
    testTimeout: 20_000,
  },
})
