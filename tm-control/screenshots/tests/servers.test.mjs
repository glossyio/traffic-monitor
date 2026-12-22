// The tool's ports: it starts nothing while another program holds one of them.
import assert from 'node:assert/strict'
import net from 'node:net'
import test from 'node:test'
import { portsFree } from '../lib/servers.mjs'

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
