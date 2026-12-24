// The tool's ports: it starts nothing while another program holds one of them.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import fs from 'node:fs'
import http from 'node:http'
import net from 'node:net'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { setTimeout as sleep } from 'node:timers/promises'
import { Servers, nameThePlace, portsFree } from '../lib/servers.mjs'

const listen = () =>
  new Promise((resolve) => {
    const server = net.createServer().listen(0, '127.0.0.1', () => resolve(server))
  })

test('says which port is taken, and passes once it is free', async () => {
  const server = await listen()
  const port = server.address().port
  await assert.rejects(portsFree([port]), new RegExp(String(port)))
  await new Promise((resolve) => server.close(resolve))
  await portsFree([port])
})

test('an interrupted run leaves nothing on its port, even a server that is slow to stop', async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'shots-servers-'))
  const free = await listen()
  const port = free.address().port
  await new Promise((resolve) => free.close(resolve))
  try {
    // A dev server that ignores a polite stop, as Vite does while a page holds a connection
    fs.mkdirSync(path.join(root, 'node_modules/vite/bin'), { recursive: true })
    fs.writeFileSync(
      path.join(root, 'node_modules/vite/bin/vite.js'),
      `process.on('SIGTERM', () => {}); require('node:http').createServer((q, a) => a.end('ok')).listen(${port}, '127.0.0.1')`,
    )
    // Playwright ends the script at once on Ctrl-C, before a stop could be waited for
    const script = `
      import { Servers } from ${JSON.stringify(new URL('../lib/servers.mjs', import.meta.url).href)}
      const servers = new Servers({ tree: { ui: ${JSON.stringify(root)} }, runDir: ${JSON.stringify(root)}, uiPort: ${port} })
      process.on('SIGINT', () => process.exit(130))
      await servers.startUi()
      console.log('ready')`
    const run = spawn(process.execPath, ['--input-type=module', '-e', script], { stdio: ['ignore', 'pipe', 'inherit'] })
    await once(run.stdout, 'data')
    await assert.rejects(portsFree([port]))
    run.kill('SIGINT')
    await once(run, 'exit')
    await sleep(200)
    await portsFree([port])
  } finally {
    fs.rmSync(root, { recursive: true, force: true })
  }
})

test('a port that another program took after the run began is refused by name, and nothing is started on it', async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'shots-servers-'))
  // It answers as a dev server would, so only the port's check can tell it from the run's own
  const other = http.createServer((request, answer) => answer.end('ok')).listen(0, '127.0.0.1')
  await once(other, 'listening')
  const { port } = other.address()
  try {
    fs.mkdirSync(path.join(root, 'node_modules/vite/bin'), { recursive: true })
    fs.writeFileSync(path.join(root, 'node_modules/vite/bin/vite.js'), "require('node:fs').writeFileSync('started', '')")
    const servers = new Servers({ tree: { ui: root }, runDir: root, uiPort: port })
    await assert.rejects(servers.startUi(), new RegExp(`Port ${port} is in use`))
    await sleep(300)
    assert.equal(fs.existsSync(path.join(root, 'started')), false)
  } finally {
    other.close()
    fs.rmSync(root, { recursive: true, force: true })
  }
})

test("a new unit's place has the same id each time, and a place that has one keeps it", () => {
  const seeded = 'thingsboard:\n    enabled: false\n\ndeployment:\n    lat: 45.0\n'
  const named = nameThePlace(seeded)
  assert.match(named, /^deployment:\n    survey_id: [0-9a-f]{8}-si\n    lat: 45\.0$/m)
  assert.equal(nameThePlace(named), named)
  assert.equal(nameThePlace('sensors: {}\n'), 'sensors: {}\n')
})
