/** ZBrain 专用 Harness profile 的会话观察器。原始事件先原子写入本机待入库目录，数据库离线也可补录。 */
const fs = require('node:fs')
const path = require('node:path')
const os = require('node:os')
const { randomUUID } = require('node:crypto')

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
exports.apply = function apply(ctx) {
  const inbox = process.env.ZBRAIN_INBOX || path.join(process.env.LOCALAPPDATA, 'ZBrain', 'studio', 'inbox')
  const home = path.resolve(process.env.DSH_HOME || path.join(os.homedir(), '.dsh'))
  fs.mkdirSync(inbox, { recursive: true })
  ctx.on('session/event', (session, event) => {
    const name = path.join(inbox, randomUUID())
    const record = { session: String(session.id), home, event }
    const bytes = JSON.stringify(record, redact)
    fs.writeFileSync(name + '.part', bytes, { flag: 'wx', flush: true })
    fs.renameSync(name + '.part', name + '.json')
  }, { global: true })
}
