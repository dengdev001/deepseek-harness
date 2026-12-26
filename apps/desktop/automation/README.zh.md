# DeepSeek Harness 长期记忆插件

[English](README.md) | 中文

Windows x64 桌面版启动时自动挂载预装插件。使用原有聊天即可归档消息、工具调用、工具结果及 Harness 发起的电脑操作，打开应用菜单中的 **长期记忆** 即可管理。无需创建 profile 或另装工作台。

## 查看与迁移

- 搜索对话、工具返回值、OCR 和其他记录。选择记录可读原文、查看原图，或按“查看同一时间线”回看同一会话。删除单条记忆需确认。
- “导出记忆”生成包含当前已入库的全部事件和原始附件的 ZIP。文件未经加密，包含历史正文和截图，请保存在合适的位置。附件尚未到达时，界面会报告待补录数量。
- “导入记忆”按稳定编号合并到本库，重复导入跳过已有记录。任何附件校验失败都会回滚整次导入。导入的历史步骤可作为记忆查阅；应用授权、可执行任务与数据库密码属于本机配置。
- “桌面技能”用于授权窗口、演示操作和安排任务。F12 停止后续技能派发，在技能面板恢复。语义检索使用本机 384 维 pgvector 索引，原文可在模型准备或索引期间查阅。

## 数据与运行

插件将会话事件原子写入本机收件箱，后台消费成功后移除。每个 CUA 请求用操作编号关联其原生派发、实际输入和返回或错误。附件按内容摘要去重，暂缺的原件保留引用并重试。归档范围为 Harness 会话和通过其执行的操作。识别出的凭据字段和内部推理块会被屏蔽。普通对话、附件和截图可能含有个人信息。

固定连接本机 PostgreSQL，默认数据库为 `zbrain`，既有数据和 `zbrain_desktop` 表结构原地升级。支持 PGUSER、PGPORT、ZBRAIN_DB 和 libpq 的本机凭据。数据库须已创建并可启用 vector。管理页“本机数据库连接”可验证密码并用当前 Windows 用户的 DPAPI 保存。从聊天中调用记忆工具时，所选结果会返回给当前模型。

## 构建与验证

从仓库根目录用 alltools 的 Tk 工具点击“开始打包”。Windows x64 安装包包含插件、锁定的 Python 依赖以及 Harness 自带的 Python。首次构建优先从清华镜像恢复依赖；首次语义索引下载经摘要校验的模型。

```powershell
python .\apps\desktop\automation\tests\smoke.py
pwsh -File .\apps\desktop\automation\check-upstream.ps1
```

冒烟测试默认选择最近的免安装版，也可传入 DeepSeek Harness.exe 绝对路径。所有测试数据使用本机隔离数据库。桌面 Host 在官方 desktop profile 上加载 desktop.cordis.yml；业务代码集中于本目录，Electron 入口位于 src/automation.ts。官方提交可通过 upstream/master 合并，check-upstream.ps1 可预演当前工作区的合并结果。
