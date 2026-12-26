/** Windows 桌面版对内置 ZBrain 运行时的所有权。会话工具与调度器均使用安装包自带的 Python。 */
import { spawn, type ChildProcess } from 'node:child_process'
import { BrowserWindow, dialog, ipcMain } from 'electron'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

export class DesktopAutomation {
  private worker: ChildProcess | undefined
  private window: BrowserWindow | undefined
  readonly environment

  /** 根据当前构建定位扩展；Electron 的 ASAR 路径只交给 Electron 自己运行的 CLI。 */
  constructor(directory: string, primary: string, dsh: string, developmentRoot?: string) {
    this.environment = {
      ZBRAIN_DESKTOP_DIR: directory,
      ZBRAIN_DESKTOP_PYTHON: join(primary, 'dependencies', 'python', 'python.exe'),
      ZBRAIN_DESKTOP_EXECUTABLE: process.execPath,
      ZBRAIN_DESKTOP_CLI: join(dsh, 'node_modules', '@deepseek-ai', 'dsh-desktop-host', 'lib', 'cli.js'),
      ZBRAIN_DESKTOP_VENDOR: join(directory, 'vendor'),
    }
    if (developmentRoot) {
      const digest = createHash('sha256').update(readFileSync(join(directory, 'requirements.lock'))).digest('hex')
      this.environment.ZBRAIN_DESKTOP_VENDOR = join(developmentRoot, '.desktop-build', 'targets', 'win-x64', 'automation-python', digest)
    }
  }


  /** 从原应用菜单打开插件页；只向本地页面的顶层框架提供有限的管理命令。 */
  open(environment: NodeJS.ProcessEnv): void {
    if (this.window) {
      this.window.show()
      this.window.focus()
      return
    }
    const directory = this.environment.ZBRAIN_DESKTOP_DIR
    const win = new BrowserWindow({
      width: 1050, height: 740, minWidth: 600, minHeight: 470, autoHideMenuBar: true,
      title: 'DeepSeek Harness · 长期记忆', backgroundColor: '#f6f7fa',
      webPreferences: { preload: join(directory, 'ui', 'preload.cjs'), sandbox: true, contextIsolation: true, nodeIntegration: false },
    })
    this.window = win
    win.removeMenu()
    win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
    win.webContents.on('will-navigate', event => event.preventDefault())
    ipcMain.handle('harness:memory', async (event, request) => {
      if (event.sender !== win.webContents || event.senderFrame !== win.webContents.mainFrame) throw new Error('无权访问记忆')
      const { action } = request
      if (action === 'skills') {
        this.skills(environment)
        return true
      }
      if (action === 'export' || action === 'import') {
        const filters = [{ name: 'DeepSeek Harness 记忆包', extensions: ['zip'] }]
        const selected = action === 'export'
          ? (await dialog.showSaveDialog(win, { filters, defaultPath: 'Harness-memory-' + new Date().toISOString().slice(0, 10) + '.zip' })).filePath
          : (await dialog.showOpenDialog(win, { filters, properties: ['openFile'] })).filePaths[0]
        if (!selected) return null
        return this.manage(environment, { action, path: selected })
      }
      if (action === 'detail' || action === 'delete') {
        if (!Number.isSafeInteger(request.id) || request.id <= 0) throw new Error('记录编号无效')
        if (action === 'delete') {
          const answer = await dialog.showMessageBox(win, { type: 'warning', message: '删除所选记忆？',
            detail: '将删除这条记录及其独占的附件。已有的导出包仍可用于恢复。', buttons: ['取消', '删除记忆'], cancelId: 0, defaultId: 0 })
          if (answer.response !== 1) return null
        }
        return this.manage(environment, { action, id: request.id })
      }
      if (action === 'configure') return this.manage(environment, { action, password: request.password })
      if (action === 'list') return this.manage(environment, { action, query: request.query, before: request.before, trace: request.trace })
      throw new Error('未知操作')
    })
    win.once('closed', () => {
      ipcMain.removeHandler('harness:memory')
      this.window = undefined
    })
    void win.loadFile(join(directory, 'ui', 'index.html'))
  }

  /** 调用安装包内的解释器，密码、正文与文件选择均经匿名管道传输。 */
  private manage(environment: NodeJS.ProcessEnv, request: Record<string, unknown>): Promise<unknown> {
    const directory = this.environment.ZBRAIN_DESKTOP_DIR
    return new Promise((resolve, reject) => {
      const child = spawn(this.environment.ZBRAIN_DESKTOP_PYTHON, ['-I', '-X', 'utf8', join(directory, 'entry.py'), 'manage'], {
        cwd: directory, env: { ...environment, ...this.environment }, windowsHide: true, stdio: ['pipe', 'pipe', 'ignore'],
      })
      let response = ''
      child.stdout.setEncoding('utf8').on('data', chunk => { response += chunk })
      child.once('error', reject)
      child.stdin.on('error', reject)
      child.once('close', code => {
        try {
          if (code !== 0) throw new Error('记忆服务退出，代码 ' + code)
          const reply = JSON.parse(response)
          if (!reply.ok) throw new Error(reply.error)
          resolve(reply.data)
        } catch (error) { reject(error) }
      })
      child.stdin.end(JSON.stringify(request), 'utf8')
    })
  }

  /** 用户点开桌面技能时才创建演示面板，普通记忆管理及自动归档均由插件独立完成。 */
  private skills(environment: NodeJS.ProcessEnv): void {
    if (!this.worker) {
      const directory = this.environment.ZBRAIN_DESKTOP_DIR
      const child = spawn(this.environment.ZBRAIN_DESKTOP_PYTHON, ['-I', '-X', 'utf8', join(directory, 'entry.py'), 'skills'], {
        cwd: directory, env: { ...environment, ...this.environment }, windowsHide: true, stdio: ['pipe', 'ignore', 'inherit'],
      })
      this.worker = child
      child.on('error', error => console.error('桌面技能面板', error.message))
      child.stdin.on('error', error => console.error('桌面技能管道', error.message))
      child.once('close', () => { if (this.worker === child) this.worker = undefined })
    }
    this.worker.stdin?.write('show\n')
  }

  /** 桌面应用退出时关闭由其打开的演示窗口。 */
  stop(): void {
    this.worker?.stdin?.end()
  }
}
