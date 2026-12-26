/** 使用仓库自带的回环模型测试实际 Harness、Cordis 会话事件、专用 profile 与 MCP 组合。 */
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import { fileURLToPath } from 'node:url'
import { startMockLlmServer } from '../../packages/test-support/llm-mock-server/lib/index.js'

const run = promisify(execFile)
const root = fileURLToPath(new URL('../../', import.meta.url))
const model = await startMockLlmServer({ sequence: ['success'], successText: 'ZBrain offline receipt' })
try {
  const env = { ...process.env, DSH_TELEMETRY_DISABLED: '1', DEEPSEEK_BASE_URL: model.baseURL,
    DEEPSEEK_API_KEY: 'local-integration-fixture' }
  await run('pwsh', ['-NoProfile', '-File', 'zbrain/harness-profile.ps1'], { cwd: root, env })
  const { stdout } = await run(process.execPath, ['apps/cli/lib/bin.js', '--profile', 'zbrain',
    '--json', 'ZBrain offline purchase record'], { cwd: root, env, timeout: 90000, maxBuffer: 1 << 22 })
  if (!stdout.includes('ZBrain offline receipt') || !model.requests.length) {
    throw new Error('本地模型的回复未到达 Harness')
  }
} finally {
  await model.close()
}
