# ZBrain 智能桌面自动化

在 Windows 11 x64 上启动工作台。已打包的入口为 `zbrain\out\ZBrain\ZBrain.exe`，同目录的 `_internal` 提供运行库。源码入口为 `zbrain\.venv\Scripts\pythonw.exe zbrain\studio.py`。选择目标窗口并点击“授权”，点击“观察窗口”即可在“长期记忆”看到这次观察的控件、截图和 OCR。普通授权按应用可执行文件路径保存。

## 长期记忆的范围

| 来源 | 持久化内容 |
| --- | --- |
| 桌面操作 | 选中的应用和窗口、操作请求、确认或拒绝、实际派发结果、中止原因。每个自动写操作都会尝试记录操作前后的控件树、控件值、PNG 原图、OCR 原文和词框 |
| 演示与排程 | 已示范的动作、定位符、批准保存的常规填写值、不可变技能版本、到期时间、每次执行的完整时间线和终态。重复任务保存前次运行编号 |
| 文件与业务数据 | 通过“关联文件”选择的原件、大小、名称和类型。UTF-8 文本同时参与检索。Harness 的 memory_remember 工具可直接保存结构化业务数据 |
| ZBrain 专用 Harness profile | 自动收集官方 Session 发布的用户消息、助手答复、工具参数、工具结果、错误和状态事件。收集器从官方本地附件存储按摘要复制仍可读取的附件，并明确记录源缺失。事件保留来源会话、序号和原始时间 |
| 历史查询 | 工作台支持字面及语义查询、历史分页、查看所属时间线、查看原文、预览截图和导出附件。Harness 可调用 memory_search、memory_read、skills_list 和 skill_schedule |

原文、JSON 和原始二进制保存在本机 PostgreSQL 的 `zbrain_desktop` schema。相同附件按摘要去重；每次操作都有独立记录。向量索引异步按词元分段生成，使用固定版本的多语 MiniLM 模型和 pgvector 的 384 维余弦距离。第一次启动后，最近的原文可先于语义结果出现。数据库和本地模型负责检索，通过 Harness 调用记忆工具时，选中的结果会交给当前 Harness 会话使用。

工作台只读取选定窗口或用户关联的数据。应用内部未向 ZBrain 展示的数据库、从其他入口执行的操作，以及系统安装前的历史不在采集范围内。普通截图和文件原件可含个人信息。密码控件及识别出的令牌字段会被遮盖；识别到受保护控件时整张截图和 OCR 跳过。对应用未标记的敏感内容，请在观察或操作前勾选“隐私步骤”。该模式省略本步的窗口内容、参数值和原图，后续普通步骤可再次观察当前窗口。会话观察器遮盖明确的凭据字段、常见凭据格式和推理内容；任意正文和文件中的隐私信息需要在提交给 Harness 前处理。

## 演示、回放与急停

1. 选择窗口，授权后点击“开始演示”。在目标窗口逐步点击，或将鼠标停在目标上按 F8 标记一个动作。后台控件优先记录 UI Automation 定位符；自绘区域使用相对坐标。填写文本时，在工作台选择控件并点击“填写选中控件”。演示器只监看显式演示期间的左键或 F8，不记录全局键入文本。
2. 点击“结束演示”和“保存为技能”。输入能说明用途的名称。保存时可审阅并授权常规控件步骤。敏感名称的操作、坐标点击和按键仍需现场确认。语义模型可以根据新描述找到已演示的流程；回放按已保存的步骤执行。
3. 在“技能与任务”选择技能，设置本地日期时间和重复间隔。相同桌面串行派发输入，避免并发争抢窗口。工作台需保持运行，目标窗口须打开且标题唯一。执行优先使用 UI Automation 的 Invoke 和 Value 模式；按键、坐标点击及恢复窗口使用官方 cua-mcp。
4. F12 或“紧急停止”阻止后续派发，停止状态在重启后保留。已被目标程序接收的动作可能已经生效。恢复前可取消队列中的任务。执行进程意外退出后，运行中的任务会被标为中断，重新执行需人工核对。

## 安装与 Harness 接入

本机需要 PostgreSQL 数据库 `zbrain`、可用的 pgvector 扩展和 Windows OCR 语言包。支持 `ZBRAIN_DB`、`PGUSER`、`PGPORT`、`PGPASSWORD` 或 libpq 密码文件。连接地址固定为回环地址。首次连接时可输入密码，由 Windows DPAPI 按当前用户保存。数据库密码不进入源码。首次打包需要 uv、Python 3.12 及网络。原生 CUA 调用需要 Node 和按仓库文档编译过的 Harness，外置工作台可设置 `ZBRAIN_HARNESS_ROOT` 指向该项目。

```powershell
pwsh -File .\zbrain\build.ps1
pwsh -File .\zbrain\harness-profile.ps1
.\zbrain\out\ZBrain\ZBrain.exe
```

打包脚本通过国内 PyPI 源恢复锁定的依赖。工作台首次运行会在后台下载缺少的模型，优先使用国内镜像并校验固定 SHA-256。模型缓存位于 `%LOCALAPPDATA%\ZBrain\models\minilm-2c4055b`。复制发行目录到另一台机器时，同时准备数据库、已构建的 Harness 和 Node。离线部署可复制模型缓存。

专用 profile 在 `$DSH_HOME\profiles\zbrain`（默认 `%USERPROFILE%\.dsh\profiles\zbrain`）。运行 `node .\apps\cli\lib\bin.js --profile zbrain "任务说明"` 使用其记忆工具和自动会话归档。AI 对话使用 Harness 的模型凭据。Studio 关闭时，官方会话事件暂存在 `%LOCALAPPDATA%\ZBrain\studio\inbox`；再次启动工作台或调用记忆工具时补录。原有 desktop、headless 和 cua-mcp profile 可独立使用。备份长期记忆时备份数据库，尚未入库的事件需一并备份收件箱。

## 官方更新与验证

所有 ZBrain 扩展放在本目录。原生连接使用公开的 cua-mcp 协议，会话观察使用官方 Cordis Session 事件。上游新增代码可沿现有公共 Git 历史合并。本地的打包和 CUA 授权修改仍应在合并后回归。

```powershell
pwsh -File .\zbrain\check-upstream.ps1
.\zbrain\.venv\Scripts\python.exe .\zbrain\tests\smoke.py
```

试合并脚本获取 upstream/master 并在临时索引中包含当前已跟踪文件及 alltools、zbrain 内未忽略的新文件，返回 0 表示无文本冲突，1 表示需要处理冲突。正式升级时先提交当前工作，再执行 `git fetch upstream` 和 `git merge upstream/master`。测试会新建唯一命名的本地数据库和独立窗口，检查 UIA、官方 CUA、OCR、长期记忆、技能调度、MCP、工作台及已构建的 EXE，结束时清理测试库。

模型与组件资料见 [多语 MiniLM 模型](https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2)、[pgvector](https://github.com/pgvector/pgvector) 和 [官方 CUA 接口说明](../packages/computer-use/cua-mcp/README.md)。
