/** DeepSeek Harness 预装长期记忆插件 的会话观察器。原始事件先原子写入本机待入库目录，数据库离线也可补录。 */
const fs = require('node:fs')
const path = require('node:path')
const { spawn } = require('node:child_process')
const os = require('node:os')
const { randomUUID } = require('node:crypto')

// Cordis 诊断和桌面发行清单使用相同名称，便于对照启动日志定位插件。
exports.name = 'harness-long-term-memory'
const secret = /password|passwd|secret|token$|api[_-]?key|private[_-]?key|authorization|密码|令牌|密钥/i

/** 屏蔽明确的凭据字段和推理块；业务文本、工具参数、状态与结果保持结构。 */
function redact(key, value) {
  if (secret.test(key) || /^(thinking|reasoning|reasoningContent)$/i.test(key)) return '[受保护]'
  if (value && typeof value === 'object' && ['thinking', 'reasoning'].includes(value.type)) return { type: value.type }
  if (typeof value === 'string') {
    if (['arguments','args'].includes(key)) {
      try { return JSON.parse(JSON.stringify(JSON.parse(value), redact)) }
      catch (error) { if (!(error instanceof SyntaxError)) throw error }
    }
    return value.replace(/\bBearer\s+[A-Za-z0-9._~+/-]+/gi, 'Bearer [受保护]')
      .replace(/\bsk-[A-Za-z0-9_-]{12,}/g, '[受保护]')
  }
  return value
}

/** 每个完整事件一个文件，Windows 重启后工作台从已完成的文件继续入库。 */
exports.apply = function apply(ctx, config = {}) {
  const inbox = process.env.ZBRAIN_INBOX || path.join(process.env.LOCALAPPDATA, 'ZBrain', 'studio', 'inbox')
  const home = path.resolve(process.env.DSH_HOME || path.join(os.homedir(), '.dsh'))
  fs.mkdirSync(inbox, { recursive: true })
  // 主 profile 持有后台任务；仅用于原生操作的辅助 profile 共享收件箱。
  if (config.worker) ctx.effect(() => {
    const child = spawn(process.env.ZBRAIN_DESKTOP_PYTHON, ['-I', '-X', 'utf8', path.join(__dirname, 'entry.py'), 'worker'], {
      windowsHide: true, stdio: ['pipe', 'ignore', 'inherit'],
    })
    child.on('error', error => ctx.logger.warn('长期记忆后台启动失败：%s', error.message))
    child.stdin.on('error', error => ctx.logger.warn('长期记忆后台管道：%s', error.code))
    return () => child.stdin.end()
  })
  // 同一投递编号同时用于落盘和原生事件去重；宿主故障恢复时可再次投递。
  function save(session, event, receipt) {
    const name = path.join(inbox, randomUUID())
    const record = { session: String(session), home, event, receipt,
      parentTrace: receipt ? process.env.HARNESS_MEMORY_PARENT_TRACE : undefined }
    const bytes = JSON.stringify(record, redact)
    fs.writeFileSync(name + '.part', bytes, { flag: 'wx', flush: true })
    fs.renameSync(name + '.part', name + '.json')
  }
  ctx.on('session/event', (session, event) => save(session.id, event), { global: true })
  // 同时保留通过应用授权的目标、实际输入路径与原生坐标，便于区分请求和实际派发。
  ctx.on('cua/operation-submit', ({ sessionId, finished, ...data }) => {
    save(sessionId, { type: 'cua/submitted', time: Date.now(), data }, randomUUID())
  }, { global: true })
  ctx.on('cua/operation-prepare', ({ sessionId, ...data }) => {
    save(sessionId, { type: 'cua/prepared', time: Date.now(), data }, randomUUID())
  }, { global: true })
  ctx.on('cua/operation-history', ({ sessionId, ...operation }) => {
    // 截图正文在 Harness 的不可变附件库中，复用同一原件，避免双写 base64。
    if (operation.method === 'screenshot' && operation.data?.attachment && operation.data.data) {
      const { data, ...reference } = operation.data
      operation.data = reference
    }
    save(sessionId, { type: 'cua/' + operation.phase, time: Date.now(), data: operation }, randomUUID())
  }, { global: true })
}
