// The copy's fake unit: its backend and its Vite dev server, each on a port of the tool's own. Stops what it started and
// nothing else, also when the script is interrupted or fails.
import { execFile, spawn } from 'node:child_process'
import fs from 'node:fs'
import net from 'node:net'
import path from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'
import { promisify } from 'node:util'

const HOST = '127.0.0.1'
const STOP_WAIT = 5_000

const listening = (port) =>
  new Promise((resolve) => {
    const socket = net.connect({ port, host: HOST })
    const end = (answer) => {
      socket.destroy()
      resolve(answer)
    }
    socket.once('connect', () => end(true))
    socket.once('error', () => end(false))
  })

export async function portsFree(ports) {
  for (const port of ports) {
    if (await listening(port)) {
      throw new Error(`Port ${port} is in use. Stop the program on it, or choose another port (--backend-port, --ui-port).`)
    }
  }
}

// The caller's environment without its own fake-mode settings and state folders, which would reach the fake unit
function cleanEnv(more) {
  const kept = Object.entries(process.env).filter(([name]) => !/^TM_|^(STATE|RUNTIME)_DIRECTORY$/.test(name))
  return { ...Object.fromEntries(kept), ...more }
}

// config.yml with an id for the place in it. The app makes up a random one for a place that has none, and it shows on
// three pages, so two runs of one tree would differ there.
export function nameThePlace(config) {
  if (/^ +survey_id:/m.test(config)) return config
  return config.replace(/^deployment:\n( +)/m, 'deployment:\n$1survey_id: 0a1b2c3d-si\n$1')
}

const running = (child) => child && child.exitCode === null && child.signalCode === null

export class Servers {
  #children = new Map()

  constructor({ tree, runDir, python, backendPort, uiPort }) {
    Object.assign(this, { tree, runDir, python, backendPort, uiPort })
    this.base = `http://${HOST}:${uiPort}`
    fs.mkdirSync(runDir, { recursive: true })
    for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) {
      process.once(signal, () => this.stopAll().finally(() => process.exit(1)))
    }
    // The last resort: nothing can be waited for here
    process.once('exit', () => {
      for (const child of this.#children.values()) if (running(child)) child.kill('SIGKILL')
    })
  }

  #backendEnv(more = {}) {
    return cleanEnv({
      TM_CONTROL_FAKE: '1',
      TM_CONTROL_BIND: `${HOST}:${this.backendPort}`,
      PYTHONPATH: this.tree.backend,
      ...more,
    })
  }

  // Starts `name` on `port`, which is looked at once more first: a run's ports are checked when it begins, and making
  // the copy can take minutes. On a port another program took since, the first answer would be that program's.
  async #start(name, port, command, args, options) {
    await portsFree([port])
    const log = fs.openSync(path.join(this.runDir, `${name}.log`), 'a')
    const child = spawn(command, args, { ...options, stdio: ['ignore', log, log] })
    fs.closeSync(log)
    child.once('error', (error) => fs.appendFileSync(path.join(this.runDir, `${name}.log`), `${error}\n`))
    this.#children.set(name, child)
    return child
  }

  async #answers(name, url, seconds) {
    const child = this.#children.get(name)
    const until = Date.now() + seconds * 1000
    while (Date.now() < until && child.pid && running(child)) {
      const answer = await fetch(url, { signal: AbortSignal.timeout(2_000) }).catch(() => null)
      if (answer?.ok && running(child)) return
      await sleep(150)
    }
    throw new Error(`The ${name} didn't start. Its log: ${path.join(this.runDir, `${name}.log`)}`)
  }

  async #stop(name) {
    const child = this.#children.get(name) // it stays listed until it is gone, for the last resort above
    if (!running(child) || !child.pid) return
    const exited = new Promise((resolve) => child.once('exit', resolve))
    child.kill('SIGTERM')
    const timer = setTimeout(() => child.kill('SIGKILL'), STOP_WAIT)
    await exited
    clearTimeout(timer)
  }

  // A new, unclaimed fake unit; answers its setup code. Its whole folder goes: fake-reset alone keeps some of it.
  async reset() {
    await this.stopBackend()
    fs.rmSync(path.join(this.runDir, '.tm-control-fake'), { recursive: true, force: true })
    const { stdout } = await promisify(execFile)(this.python, ['-m', 'tm_control', 'fake-reset'], {
      cwd: this.runDir,
      env: this.#backendEnv(),
    })
    const code = stdout.match(/[A-Z0-9]{4}-[A-Z0-9]{4}/)?.[0]
    if (!code) throw new Error('fake-reset printed no setup code')
    const config = path.join(this.runDir, '.tm-control-fake/node-red-tm/config/config.yml')
    if (fs.existsSync(config)) fs.writeFileSync(config, nameThePlace(fs.readFileSync(config, 'utf8')))
    return code
  }

  async startBackend(env = {}) {
    const options = { cwd: this.runDir, env: this.#backendEnv(env) }
    await this.#start('backend', this.backendPort, this.python, ['-m', 'tm_control', 'serve'], options)
    await this.#answers('backend', `http://${HOST}:${this.backendPort}/api/v1/setup/status`, 30)
  }

  async startUi() {
    const vite = ['node_modules/vite/bin/vite.js', '--port', String(this.uiPort), '--strictPort', '--host', HOST]
    await this.#start('vite', this.uiPort, process.execPath, vite, { cwd: this.tree.ui, env: cleanEnv() })
    await this.#answers('vite', this.base, 60)
  }

  stopBackend() {
    return this.#stop('backend')
  }

  async stopAll() {
    await Promise.all([...this.#children.keys()].map((name) => this.#stop(name)))
  }
}
