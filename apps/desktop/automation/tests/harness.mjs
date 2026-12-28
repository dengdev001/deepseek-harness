/** 使用仓库自带的回环模型测试实际 Harness、Cordis 会话事件、专用 profile 与 MCP 组合。 */
import assert from 'node:assert/strict'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import { fileURLToPath } from 'node:url'
import { startMockLlmServer } from '../../../../packages/test-support/llm-mock-server/lib/index.js'

const run = promisify(execFile)
const root = fileURLToPath(new URL('../../../../', import.meta.url))
const model = await startMockLlmServer({ sequence: ['success'], repeatLast: true, successText: 'ZBrain offline receipt' })
try {
  const env = { ...process.env, DSH_TELEMETRY_DISABLED: '1', DEEPSEEK_BASE_URL: model.baseURL,
    DEEPSEEK_API_KEY: 'local-integration-fixture' }
  // 同一份安装版叠加层在回环模型会话中产生真实事件，避免要求测试账号登录。
  async function chat(query) {
    const before = model.requests.length
    const { stdout } = await run(env.ZBRAIN_DESKTOP_EXECUTABLE,
      ['--expose-internals', env.ZBRAIN_DESKTOP_CLI, '--profile', 'headless',
      '--patch', env.ZBRAIN_DESKTOP_DIR + '/desktop.cordis.yml', '--json', query],
      { cwd: root, env: { ...env, ELECTRON_RUN_AS_NODE: '1' }, timeout: 90000, maxBuffer: 1 << 22 })
    assert.ok(stdout.includes('ZBrain offline receipt') && model.requests.length > before, '本地模型的回复未到达 Harness')
    return JSON.stringify(model.requests.slice(before).map(record => record.body))
  }
  // 每次都启动独立 Host，证明实际发给模型的内容来自上次会话持久化的摘要。
  await chat('项目约定：ZBrain offline purchase record 必须核对青竹编号')
  const answer = await chat('ZBrain offline purchase record')
  assert.ok(answer.includes('核对青竹编号') && answer.includes('先核实当前状态和权限'), '未收到长期记忆与核实提示')
  assert.ok(!(await chat('讲解恒星的形成过程')).includes('核对青竹编号'), '无关问题不应带上项目约定')
} finally {
  await model.close()
}
