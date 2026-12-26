/** 使用仓库自带的回环模型测试实际 Harness、Cordis 会话事件、专用 profile 与 MCP 组合。 */
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import { fileURLToPath } from 'node:url'
import { startMockLlmServer } from '../../../../packages/test-support/llm-mock-server/lib/index.js'

const run = promisify(execFile)
const root = fileURLToPath(new URL('../../../../', import.meta.url))
const model = await startMockLlmServer({ sequence: ['success'], successText: 'ZBrain offline receipt' })
try {
  const env = { ...process.env, DSH_TELEMETRY_DISABLED: '1', DEEPSEEK_BASE_URL: model.baseURL,
    DEEPSEEK_API_KEY: 'local-integration-fixture' }
  // 同一份安装版叠加层在回环模型会话中产生真实事件，避免要求测试账号登录。
  const { stdout } = await run(env.ZBRAIN_DESKTOP_EXECUTABLE,
    ['--expose-internals', env.ZBRAIN_DESKTOP_CLI, '--profile', 'headless',
    '--patch', env.ZBRAIN_DESKTOP_DIR + '/desktop.cordis.yml',
    '--json', 'ZBrain offline purchase record'], { cwd: root, env: { ...env, ELECTRON_RUN_AS_NODE: '1' }, timeout: 90000, maxBuffer: 1 << 22 })
  if (!stdout.includes('ZBrain offline receipt') || !model.requests.length) {
    throw new Error('本地模型的回复未到达 Harness')
  }
} finally {
  await model.close()
}
