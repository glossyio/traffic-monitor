// One run at a time in an output folder. A second one would replace the copy the first is serving and the pictures it is
// taking, and until the first has a server up, the ports can't tell the second that it is there.
import fs from 'node:fs'
import path from 'node:path'

// Whether a process with this number is running. A number that can't be read is one being written, so: yes.
function alive(pid) {
  if (!Number.isInteger(pid) || pid < 1) return true
  try {
    process.kill(pid, 0)
    return true
  } catch (error) {
    return error.code === 'EPERM'
  }
}

// Runs `fn` while holding `<out>/lock`, which holds this process's number. A lock whose process is gone was left by a
// run that was killed, and is taken over.
export async function locked(out, fn) {
  const file = path.join(out, 'lock')
  fs.mkdirSync(out, { recursive: true })
  for (let tries = 0; ; tries++) {
    try {
      fs.writeFileSync(file, String(process.pid), { flag: 'wx' })
      break
    } catch (error) {
      if (error.code !== 'EEXIST') throw error
      const holder = fs.existsSync(file) ? Number(fs.readFileSync(file, 'utf8')) : NaN
      if (tries || alive(holder)) {
        throw new Error(`Another run is using ${out}. Wait for it, or give this one its own folder (--out). If none is going, delete ${file}.`)
      }
      fs.rmSync(file, { force: true })
    }
  }
  const release = () => fs.rmSync(file, { force: true })
  process.once('exit', release) // a run that is interrupted ends with process.exit(), which skips the `finally`
  try {
    return await fn()
  } finally {
    process.removeListener('exit', release)
    release()
  }
}
