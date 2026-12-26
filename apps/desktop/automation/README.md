# DeepSeek Harness long-term memory plugin

English | [中文](README.zh.md)

The Windows x64 desktop app loads the bundled plugin by default at startup. During ordinary chats it archives messages, tool calls, tool results and computer operations initiated by Harness. Open **Long-term memory** in the application menu to manage these records. The plugin uses the existing desktop profile and installation.

## Browse and transfer memories

- Search conversations, tool results, OCR text and other records. Select a record to see its full contents and original image. Choose “查看同一时间线” to review the same session. Deleting an individual record requires confirmation.
- “导出记忆” exports all records currently in the database and their original attachments to an unencrypted ZIP file. Choose a suitable location for the conversation text and screenshots. The interface reports the number of attachments still pending.
- “导入记忆” merges records into the local database by stable ID. Repeated imports skip existing records. A failed attachment check rolls back the entire import. Imported steps are available for review as history. Application grants, executable jobs and database passwords are local settings.
- Use “桌面技能” to authorize windows, demonstrate actions and schedule tasks. F12 stops subsequent skill actions. Resume from the skills panel. Semantic search uses a local 384-dimensional pgvector index. Text search works while the model and index are being prepared.

## Data and runtime

The plugin writes session events atomically to a local inbox and removes them after successful processing. Each Computer Use request has an operation ID that links the native dispatch, actual input, and result or error. The plugin deduplicates attachments by content digest and retries missing originals using saved references. The archive covers Harness sessions and operations performed through Harness. Recognized credential fields and internal reasoning blocks are masked. Ordinary conversations, attachments and screenshots may contain personal information.

The plugin connects to local PostgreSQL. It uses the `zbrain` database by default and upgrades the existing `zbrain_desktop` schema in place. It supports PGUSER, PGPORT, ZBRAIN_DB and local libpq credentials. Create the database first and ensure the vector extension is available. The “本机数据库连接” section can validate a password and store it with DPAPI for the current Windows user. Calling memory tools in chat returns the selected results to the current model.

## Build and verify

From the repository root, use the Tk tool in alltools and click “开始打包”. The Windows x64 installer includes the plugin, pinned dependencies and the Python runtime bundled with Harness. The first build tries the Tsinghua mirror first. Initial semantic indexing downloads a model and verifies its digest.

```powershell
python .\apps\desktop\automation\tests\smoke.py
pwsh -File .\apps\desktop\automation\check-upstream.ps1
```

The smoke test selects the latest unpacked build by default, or accepts an absolute path to DeepSeek Harness.exe. Tests use isolated local databases. The desktop Host loads desktop.cordis.yml over the standard desktop profile. Plugin logic lives in this directory, and the Electron entry point is src/automation.ts. Use check-upstream.ps1 to preview how the working tree merges with upstream/master.
