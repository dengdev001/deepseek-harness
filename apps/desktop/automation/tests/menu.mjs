/** 在隔离的已打包 Electron 中点击桌面应用菜单及记忆页，仅替代平台原生文件选择与确认框。 */
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { join } from 'node:path'
import { startMockLlmServer } from '../../../../packages/test-support/llm-mock-server/lib/index.js'

const { _electron } = createRequire(new URL('../../../web/package.json', import.meta.url))('playwright')
const directory = process.argv[2]
const review = process.env.HARNESS_MEMORY_REVIEW_DIR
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
  // 通过真实的内置插件列表进入。只有打开该项时才会读取两个开关。
  const page = menuButton.page()
  if (review) {
    // 仅调整本次测试的 Electron 实例，按用户常用视口查看内置列表和详情的相对位置。
    await page.emulateMedia({ colorScheme: 'dark' })
    await page.setViewportSize({ width: 1270, height: 817 })
  }
  const pluginButton = page.getByRole('button', { name: /^(插件|Plugins)$/ }).first()
  await pluginButton.click({ timeout: 30000 })
  const entry = page.locator('[data-mine-group="builtin"] [data-plugin-item="long-term-memory"]')
  await entry.getByRole('button', { name: /^(长期记忆|Long-term memory)$/ }).click({ timeout: 30000 })
  const panel = page.locator('[data-plugin-item-detail="long-term-memory"]')
  const toggles = panel.getByRole('switch')
  await toggles.nth(1).waitFor()
  assert.equal(await toggles.count(), 2)
  if (review) {
    await page.screenshot({ path: join(review, 'memory-plugin.png') })
    await page.setViewportSize({ width: 390, height: 780 })
    await page.screenshot({ path: join(review, 'memory-plugin-small.png') })
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
    await page.setViewportSize({ width: 1270, height: 817 })
  }
  // 关闭、切换到其他插件、重新打开，必须从数据库读回用户选择。
  await toggles.nth(1).click()
  await panel.locator('[role=switch][aria-checked=false]:enabled').waitFor()
  await page.locator('[data-plugin-item="agent-loop"] button').first().click()
  await page.locator('[data-plugin-item-detail="agent-loop"]').waitFor()
  await entry.getByRole('button').click()
  await panel.locator('[role=switch][aria-checked=false]:enabled').waitFor()
  assert.equal(await toggles.first().getAttribute('aria-checked'), 'true')
  await toggles.nth(1).click()
  await panel.locator('[role=switch][aria-checked=true]:enabled').nth(1).waitFor()
  const opening = application.waitForEvent('window')
  await panel.getByRole('button', { name: /^(管理记忆|Manage memories)$/ }).click()
  const manager = await opening
  await manager.locator('#notes').click()
  await manager.locator('.record').filter({ hasText: '核对青竹编号' }).first().click()
  await manager.locator('#editor[open] #category:enabled').waitFor()
  assert.equal(await manager.locator('#category').inputValue(), '约定')
  assert.ok(await manager.locator('#enabled').isChecked())
  if (review) {
    await manager.screenshot({ path: join(review, 'memory-notes.png') })
    await manager.setViewportSize({ width: 600, height: 720 })
    assert.ok(await manager.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
    await manager.setViewportSize({ width: 1050, height: 740 })
  }
  await manager.locator('#content').fill('修改后的编号核对约定')
  await manager.locator('#enabled').uncheck()
  await manager.locator('#noteForm button').click()
  await manager.locator('#status').filter({ hasText: '不会自动召回' }).waitFor()
  await manager.locator('.record').filter({ hasText: '修改后的编号核对约定' }).click()
  await manager.locator('#editor[open] #enabled:enabled').waitFor()
  assert.ok(!await manager.locator('#enabled').isChecked())
  await manager.close()
  // 保留原有应用菜单入口，两条路径使用相同的管理窗口和数据库。
  const reopening = application.waitForEvent('window')
  await menuButton.click()
  const reopened = await reopening
  await reopened.locator('#query').fill('年度结算原件')
  await reopened.locator('#search button').first().click()
  await reopened.locator('.record').first().click()
  await reopened.locator('#actions:visible').waitFor()
  await reopened.locator('#timeline').click()
  await reopened.getByRole('heading', { name: '同一时间线' }).waitFor()
  await reopened.locator('#export').click()
  await reopened.locator('#status').filter({ hasText:'已导出' }).waitFor({ timeout:60000 })
  await reopened.locator('#import').click()
  await reopened.locator('#status').filter({ hasText:'跳过已有' }).waitFor({ timeout:60000 })
  // 使用刚才的归档恢复删除的单条样例，以免影响本次后续数据库断言。
  await reopened.locator('.record').first().click()
  await reopened.locator('#remove').click()
  await reopened.locator('#status').filter({ hasText:'已删除' }).waitFor()
  await reopened.locator('#import').click()
  await reopened.locator('#status').filter({ hasText:'已导入 1 条' }).waitFor({ timeout:60000 })
  console.log('packaged built-in memory, settings persistence, note editing, application menu, search, timeline, export, import and delete: OK')
} catch (error) {
  // 仅在显式指定的测试输出目录留存隔离窗口，方便定位打包环境与页面布局的差异。
  if (review && application) {
    for (const [index, page] of application.windows().entries()) {
      await page.screenshot({ path: join(review, 'memory-error-' + index + '.png') })
    }
  }
  throw error
} finally {
  if (application) {
    // 测试拥有独立实例，跳过应用退出前可能弹出的交互确认。
    await application.evaluate(({ app }) => app.exit(0)).catch(() => {})
    await application.close().catch(() => {})
  }
  await model.close()
}
