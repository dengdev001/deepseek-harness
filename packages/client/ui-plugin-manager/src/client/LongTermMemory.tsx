/** Windows 安装版的长期记忆设置。只向内置插件列表贡献一个条目，不改变其他插件的排序与导航。 */
import type { Context } from '@deepseek-ai/cordis'
import { createSnapshotStore, type ObservableSnapshot } from '@deepseek-ai/dsh-client-store'
import { Button, Switch } from '@deepseek-ai/dsh-client-ui-primitives/client'
import type { InjectFace, PropsLocale, PropsRuntime } from '@deepseek-ai/dsh-client-ui-slots/client'
import * as labels from './memory-locales.ts'
import css from './LongTermMemory.module.css'

declare module '@deepseek-ai/dsh-client-ui-slots/client' {
  interface LocaleNamespaceMap {
    /** 只在桌面记忆桥可用时加载。 */
    'pluginManager.memory': keyof typeof labels.zh
  }
}

const NS = 'pluginManager.memory'

/** 两个开关独立保存。关闭整理或召回不会停止原始会话归档。 */
interface Preferences {
  learn: boolean
  recall: boolean
}

/** 主窗口只能读写策略并打开受信窗口，不能通过此接口获取历史正文或数据库凭据。 */
interface MemoryBridge {
  read(): Promise<Preferences>
  change(key: keyof Preferences, value: boolean): Promise<Preferences>
  open(): Promise<void>
}

/** 写入完成后才展示新值。连接失败时保留管理入口，以便用户修复连接。 */
interface State {
  settings: Preferences | null
  busy: boolean
  failed: boolean
}

/** 控件仅依赖设置快照和三个窄操作，IPC 的生命周期由注册方管理。 */
interface Controls {
  hooks: { memorySettings: ObservableSnapshot<State> }
  learn(value: boolean): void
  recall(value: boolean): void
  retry(): void
  open(): void
}

type Page = PropsRuntime<'plugins.item'> & PropsLocale<typeof NS> & InjectFace<Controls>

/**
 * 摘要行复用插件详情页标题。仅正文订阅数据库设置，避免侧栏搜索触发本机连接。
 * @param props 由插件列表提供的视图、文案和操作。
 * @returns 简介或完整设置区。
 */
function LongTermMemory(props: Page) {
  return props.view === 'summary' ? props.t('summary') : <MemoryControls {...props} />
}

/**
 * 设置项即时保存，错误时允许重新读取数据库中的真实状态。
 * @param props 内置插件页绑定的设置和翻译。
 * @returns 自动整理、召回和原始数据管理入口。
 */
function MemoryControls({ useMemorySettings, learn, recall, open, retry, t }: Page) {
  const { settings, busy, failed } = useMemorySettings(state => state)
  return <div className={css.panel}>
    {settings && <>
      <div className={css.row}>
        <div><strong>{t('learn')}</strong><p>{t('learnHint')}</p></div>
        <Switch label={t('learn')} checked={settings.learn} disabled={busy} onChange={learn} />
      </div>
      <div className={css.row}>
        <div><strong>{t('recall')}</strong><p>{t('recallHint')}</p></div>
        <Switch label={t('recall')} checked={settings.recall} disabled={busy} onChange={recall} />
      </div>
    </>}
    {!settings && !failed && <div className={css.row} role="status">{t('loading')}</div>}
    {failed && <div className={css.row} role="alert">
      <p>{t('failed')}</p>
      <Button variant="outline" size="sm" onClick={retry}>{t('retry')}</Button>
    </div>}
    <div className={css.row}>
      <div><strong>{t('manage')}</strong><p>{t('manageHint')}</p></div>
      <Button variant="primary" size="md" onClick={open}>{t('open')}</Button>
    </div>
  </div>
}

/**
 * 仅当 Electron 在主框架暴露本机记忆接口时注册。网页和其他平台保持原有列表。
 * @param ctx 管理器的浏览器插件上下文，负责释放字典和插槽注册。
 */
export function registerLongTermMemory(ctx: Context): void {
  const bridge = (globalThis as typeof globalThis & { dshDesktop?: { memory?: MemoryBridge } }).dshDesktop?.memory
  if (!bridge) return
  ctx.effect(() => ctx.locale.register(NS, labels), 'desktop-memory: dictionaries')
  const t = ctx.locale.bind(NS)
  const store = createSnapshotStore<State>({ settings: null, busy: false, failed: false })

  /** 只允许一个写请求在途，切换页面时仍以数据库事务结果为准。 */
  function update(action: () => Promise<Preferences>): void {
    const state = store.getSnapshot()
    if (state.busy) return
    store.set({ ...state, busy: true, failed: false })
    void action().then(
      (settings) => { store.set({ settings, busy: false, failed: false }) },
      () => { store.set({ settings: null, busy: false, failed: true }) },
    )
  }

  const controls: Controls = {
    hooks: { memorySettings: {
      getSnapshot: () => store.getSnapshot(),
      subscribe(listener) {
        const dispose = store.subscribe(listener)
        update(() => bridge.read())
        return dispose
      },
    } },
    retry: () => { update(() => bridge.read()) },
    learn: (value) => { update(() => bridge.change('learn', value)) },
    recall: (value) => { update(() => bridge.change('recall', value)) },
    open: () => {
      void bridge.open().catch(() => { store.update((state) => { state.failed = true }) })
    },
  }
  ctx.effect(() => ctx.slots.inject('plugins.item', () => ctx.slots.register({
    name: 'plugins.item', id: 'long-term-memory', order: 60, locale: NS,
    label: () => t('title'), inject: () => controls,
  }, LongTermMemory)), 'desktop-memory: settings')
}
