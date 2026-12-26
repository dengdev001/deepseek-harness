/** 在隔离的已打包 Electron 中点击桌面应用菜单及记忆页，仅替代平台原生文件选择与确认框。 */
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { join } from 'node:path'
import { startMockLlmServer } from '../../../../packages/test-support/llm-mock-server/lib/index.js'

const { _electron } = createRequire(new URL('../../../web/package.json', import.meta.url))('playwright')
const directory = process.argv[2]
const model = await startMockLlmServer({ sequence: ['success'], successText: 'fixture' })
let application
try {
  application = await _electron.launch({ executablePath: process.env.ZBRAIN_DESKTOP_EXECUTABLE,
    args: ['--user-data-dir=' + join(directory, 'browser')], timeout: 90000,
    env: { ...process.env, DSH_HOME: join(directory, 'home'), DSH_TELEMETRY_DISABLED: '1',
      DEEPSEEK_API_KEY: 'local-integration-fixture', DEEPSEEK_BASE_URL: model.baseURL } })
  const workspace = await application.firstWindow()
  // 首次启动可能先显示加载窗；找到真实工作区标题栏之后再打开原生应用菜单。
  const end = Date.now() + 90000
  let menuButton
  while (Date.now() < end && !menuButton) {
    for (const page of application.windows()) {
      const button = page.locator('[data-windows-menu] [role=menuitem]').first()
      if (await button.isVisible().catch(() => false)) { menuButton = button; break }
    }
    if (!menuButton) await new Promise(resolve => setTimeout(resolve, 250))
  }
  assert.ok(menuButton, '未找到工作区标题栏 ' + workspace.url())
  await application.evaluate(({ Menu, dialog }, path) => {
    Menu.prototype.popup = function (options) {
      const item = this.items.find(item => ['长期记忆','Long-term memory'].includes(item.label))
      if (!item) throw Error('应用菜单缺少记忆入口')
      item.click()
      options.callback()
    }
    dialog.showSaveDialog = async () => ({ filePath: path, canceled: false })
    dialog.showOpenDialog = async () => ({ filePaths: [path], canceled: false })
    dialog.showMessageBox = async () => ({ response: 1, checkboxChecked: false })
  }, join(directory, 'ui-memory.zip'))
  const opening = application.waitForEvent('window')
  await menuButton.click()
  const manager = await opening
  await manager.locator('#query').fill('年度结算原件')
  await manager.locator('#search button').first().click()
  await manager.locator('.record').first().click()
  await manager.locator('#actions:visible').waitFor()
  await manager.locator('#timeline').click()
  await manager.getByRole('heading', { name: '同一时间线' }).waitFor()
  await manager.locator('#export').click()
  await manager.locator('#status').filter({ hasText:'已导出' }).waitFor({ timeout:60000 })
  await manager.locator('#import').click()
  await manager.locator('#status').filter({ hasText:'跳过已有' }).waitFor({ timeout:60000 })
  // 使用刚才的归档恢复删除的单条样例，以免影响本次后续数据库断言。
  await manager.locator('.record').first().click()
  await manager.locator('#remove').click()
  await manager.locator('#status').filter({ hasText:'已删除' }).waitFor()
  await manager.locator('#import').click()
  await manager.locator('#status').filter({ hasText:'已导入 1 条' }).waitFor({ timeout:60000 })
  console.log('packaged application menu, search, timeline, export, import and delete: OK')
} finally {
  if (application) {
    // 测试拥有独立实例，跳过应用退出前可能弹出的交互确认。
    await application.evaluate(({ app }) => app.exit(0)).catch(() => {})
    await application.close().catch(() => {})
  }
  await model.close()
}
