# DeepSeek Harness long-term memory plugin

English | [中文](README.zh.md)

The Windows x64 desktop app loads the bundled plugin by default at startup. During ordinary chats it archives messages, tool calls, tool results and computer operations initiated by Harness. Go to **Plugins → Built-in → Long-term memory** to change settings or select **Manage memories**. **Application → Long-term memory** also opens the manager.

## Organize and recall

- **Organize automatically** is on by default. Send a separate plain text message in the local working directory, for example “Project rule: Release checks: Run tests before packaging”. Local rules recognize explicit statements of preferences, agreements, decisions and workflows and keep one summary of up to 360 characters. The plugin continues to archive ordinary chats, attachments, model replies and computer actions. It leaves previous records unchanged.
- **Recall automatically** is on by default. In a new session in the same directory, ask “What are our release checks?” The plugin matches active summaries by keyword and by local vectors when available. It sends up to 3 summaries totaling at most 720 characters to the current model before it replies. Consecutive identical results enter the same session once. Chat continues if retrieval exceeds the 1500 ms timeout in desktop.cordis.yml.
- Treat summaries as historical references. Verify current code, settings, prices, dates and permissions before acting. Disabling a summary stops future automatic recall. Existing session history retains previous references. The two switches operate independently and leave the original archive and manual search available.
- Choose **Manage memories → 可复用记忆** to inspect sources, correct a summary or clear “允许自动召回” and save. A new version replaces an entry with the same directory, category and title. Decisions expire after 90 days and procedures after 180. Review them before reactivation. Preferences and agreements remain active until replaced or disabled.
- You can also select an original record in “全部记录” to write a summary. Enabling one without a directory makes it available in all local working directories. Imported summaries and model proposals with `category` and `summary` from `memory_remember` start disabled for review. Calls with only `name` and `data` continue to save business records.

## Browse and transfer memories

- Search conversations, tool results, OCR text and other records. Select a record to see its full contents and original image. Choose “查看同一时间线” to review the same session. Deleting an individual record requires confirmation.
- “导出记忆” exports all records currently in the database and their original attachments to an unencrypted ZIP file. Choose a suitable location for the conversation text and screenshots. The interface reports the number of attachments still pending.
- “导入记忆” merges records into the local database by stable ID. Repeated imports skip existing records. A failed attachment check rolls back the entire import. Imported steps are available for review as history. Application grants, executable jobs and database passwords are local settings.
- Use “桌面技能” to authorize windows, demonstrate actions and schedule tasks. F12 stops subsequent skill actions. Resume from the skills panel. Semantic search uses a local 384-dimensional pgvector index. Text search works while the model and index are being prepared.

## Data and runtime

The plugin writes session events atomically to a local inbox and removes them after successful processing. The plugin subscribes to the [Computer Use event](../../../docs/subsystems/computer-use.md#cua-events) `cua/operation-history` to receive each parsed method and parameters before authorization, followed by the result or error. The `operationId` links the corresponding native submit, prepare and result events. The plugin deduplicates attachments by content digest and retries missing originals using saved references. The archive covers Harness sessions and operations performed through Harness. Recognized credential fields and internal reasoning blocks are masked. Ordinary conversations, attachments and screenshots may contain personal information.

The plugin connects to local PostgreSQL. It uses the `zbrain` database by default and upgrades the existing `zbrain_desktop` schema in place. It supports PGUSER, PGPORT, ZBRAIN_DB and local libpq credentials. Create the database first and ensure the vector extension is available. The “本机数据库连接” section can validate a password and store it with DPAPI for the current Windows user. Calling memory tools in chat returns the selected results to the current model.

## Build and verify

From the repository root, use the Tk tool in alltools and click “开始打包”. The Windows x64 installer includes the plugin, pinned dependencies and the Python runtime bundled with Harness. The first build tries the Tsinghua mirror first. Initial semantic indexing downloads a model and verifies its digest.

```powershell
python .\apps\desktop\automation\tests\smoke.py
pwsh -File .\apps\desktop\automation\check-upstream.ps1
```

The smoke test selects the latest unpacked build by default, or accepts an absolute path to DeepSeek Harness.exe. Tests use isolated local databases. The desktop Host loads desktop.cordis.yml over the standard desktop profile. The plugin organizes and retrieves summaries in notes.py. The Electron entry point is src/automation.ts. The built-in page registers in packages/client/ui-plugin-manager/src/client/LongTermMemory.tsx. Use check-upstream.ps1 to preview how the working tree merges with upstream/master.
