/** 管理页只以文本节点显示历史数据；附件原图仅由受信主进程按 MIME 类型返回。 */
const el = id => document.getElementById(id)
const api = (action, fields = {}) => window.memory.request({ action, ...fields })
let selected, trace, before, search = '', notesOnly = false

/** 串行处理用户操作，避免慢查询回写到新的选择，并为取消和数据库错误保留上下文。 */
async function run(action) {
  if (document.body.ariaBusy === 'true') return
  document.body.ariaBusy = 'true'
  const controls = [...document.querySelectorAll('button, #noteForm input, #noteForm select')]
  controls.forEach(button => { button.disabled = true })
  el('status').textContent = '正在处理…'
  try { el('status').textContent = await action() || '' }
  catch (error) { el('status').textContent = '操作失败。' + error.message }
  finally {
    controls.forEach(button => { button.disabled = false })
    document.body.ariaBusy = 'false'
  }
}

/** 清除过期选择，切换搜索条件或删除时不继续显示旧正文与截图。 */
function clearDetail() {
  selected = null
  el('title').textContent = '记录详情'
  el('metadata').textContent = '从列表中选择一条记录。'
  el('body').textContent = ''
  el('picture').removeAttribute('src')
  el('picture').hidden = el('actions').hidden = el('editor').hidden = true
}

/** 查询 51 条、展示 50 条；按主键游标加载，在新数据写入时仍可翻看早期记录。 */
async function list(append = false) {
  const rows = await api('list', { query: search, trace, notesOnly, before: append ? before : undefined })
  el('all').setAttribute('aria-pressed', String(!notesOnly))
  el('notes').setAttribute('aria-pressed', String(notesOnly))
  if (!append) { el('items').replaceChildren(); clearDetail() }
  el('scope').textContent = trace ? '同一时间线' : search ? '搜索结果' : notesOnly ? '可复用记忆' : '全部记录'
  el('reset').hidden = !trace && !search
  el('more').hidden = rows.length < 51
  for (const row of rows.slice(0, 50)) {
    before = row.id
    const button = document.createElement('button')
    button.className = 'record'
    button.setAttribute('aria-pressed','false')
    const heading = row.category ? row.category + ' · ' + row.status : row.kind
    for (const [tag, value] of [['strong', heading], ['small', new Date(row.occurred_at).toLocaleString()], ['span', row.preview]]) {
      const line = document.createElement(tag)
      line.textContent = value
      button.append(line)
    }
    button.onclick = () => run(async () => {
      const data = await api('detail', { id: row.id })
      selected = data
      const note = data.note
      // 历史消息只能作为只读来源。手动整理时从空摘要开始，用户核对后再启用。
      el('editor').hidden = false
      el('editor').open = Boolean(note)
      el('editLabel').textContent = note ? '编辑可复用记忆' : '整理为可复用记忆'
      el('category').value = note?.category || '偏好'
      el('content').value = note?.content || ''
      el('enabled').checked = Boolean(note?.enabled && !note.expired)
      const workspace = note?.workspace ?? data.body?.workspace
      el('range').textContent = workspace ? '仅用于 ' + workspace : '启用后可在所有本机工作目录中召回。'
      el('expiry').textContent = note?.expires_at
        ? (note.expired ? '已过期，重新启用前请先核实内容。' : '有效期至 ' + new Date(note.expires_at).toLocaleDateString())
        : '结论保留 90 天，流程保留 180 天。过期后仅供查阅。'
      document.querySelector('.record[aria-pressed=true]')?.setAttribute('aria-pressed','false')
      button.setAttribute('aria-pressed','true')
      el('title').textContent = data.kind
      el('metadata').textContent = [new Date(data.occurred_at).toLocaleString(), data.app, data.mime, data.bytes && data.bytes + ' 字节'].filter(Boolean).join(' · ')
      el('body').textContent = JSON.stringify(data.body, null, 2)
      el('actions').hidden = false
      el('picture').hidden = !data.image
      if (data.image) el('picture').src = data.image
      else el('picture').removeAttribute('src')
    })
    el('items').append(button)
  }
  if (!el('items').childElementCount && notesOnly && !search) return '暂无摘要。试着在聊天中说“项目约定：发布前先跑测试”，或从全部记录中选择一条整理。'
  if (!el('items').childElementCount) return trace || search ? '没有匹配记录。可以调整搜索内容或查看全部。' : '暂无记忆。使用 Harness 开始对话后，记录会出现在这里。'
}
/** 切换范围时清空时间线和旧关键词，避免把其他视图的空结果当作没有记忆。 */
function switchView(onlyNotes) {
  return run(() => {
    notesOnly = onlyNotes
    trace = null
    search = el('query').value = ''
    return list()
  })
}
el('all').onclick = () => switchView(false)
el('notes').onclick = () => switchView(true)
el('noteForm').onsubmit = event => {
  event.preventDefault()
  run(async () => {
    const enabled = el('enabled').checked
    await api('saveNote', { id: selected.id, category: el('category').value, content: el('content').value.trim(), enabled })
    await list()
    return enabled ? '已保存，开启自动召回后可用于相关任务。' : '已保存，此摘要不会自动召回。'
  })
}
el('search').onsubmit = event => { event.preventDefault(); run(() => { search = el('query').value.trim(); return list() }) }
el('reset').onclick = () => switchView(false)
el('timeline').onclick = () => run(() => { trace = selected.trace; notesOnly = false; search = el('query').value = ''; return list() })
el('more').onclick = () => run(() => list(true))
el('remove').onclick = () => run(async () => {
  if (!await api('delete', { id: selected.id })) return '已取消删除。'
  await list(); return '已删除所选记忆。'
})
el('export').onclick = () => run(async () => {
  const data = await api('export')
  return data ? '已导出 ' + data.records + ' 条记录、' + data.attachments + ' 个附件。' + (data.pending ? '另有 ' + data.pending + ' 个附件尚待补录。' : '') : '已取消导出。'
})
el('import').onclick = () => run(async () => {
  const data = await api('import')
  if (!data) return '已取消导入。'
  await list()
  return '已导入 ' + data.records + ' 条，跳过已有 ' + data.skipped + ' 条，已校验 ' + data.attachments + ' 个附件。新导入的摘要需手动启用。'
})
el('skills').onclick = () => run(async () => { await api('skills'); return '已请求打开桌面技能面板。' })
el('settings').onsubmit = event => {
  event.preventDefault()
  run(async () => {
    const password = el('password').value
    el('password').value = ''
    await api('configure', { password }); await list()
    return '已验证并保存本机连接。'
  })
}
run(() => list())
