-- ZBrain 独占此 schema。迁移和版本记录同事务，已有业务表不参与升级。
CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS zbrain_desktop;
SET LOCAL search_path TO zbrain_desktop, public;
CREATE TABLE IF NOT EXISTS migrations(version integer PRIMARY KEY, installed_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS apps(path text PRIMARY KEY, granted boolean NOT NULL);
-- 停止闩在重启后仍生效，恢复派发必须由用户显式点击。
CREATE TABLE IF NOT EXISTS control_state(singleton boolean PRIMARY KEY CHECK(singleton), paused boolean NOT NULL);
INSERT INTO control_state VALUES(true,false) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS skills(
    id uuid PRIMARY KEY, name text NOT NULL, app text NOT NULL, title text NOT NULL,
    steps jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
-- 每次排程复制独立技能标识；技能版本只新增，使历史任务始终引用原始步骤。
CREATE TABLE IF NOT EXISTS jobs(
    id uuid PRIMARY KEY, skill uuid NOT NULL REFERENCES skills, due_at timestamptz NOT NULL,
    state text NOT NULL CHECK (state IN ('queued','running','done','failed','cancelled','interrupted')),
    repeat_seconds integer NOT NULL DEFAULT 0 CHECK (repeat_seconds >= 0)
);
CREATE INDEX IF NOT EXISTS jobs_due ON jobs(due_at) WHERE state='queued';
-- 相同截图只存一份；多个观察事件保留各自的时间、来源和任务归属。
CREATE TABLE IF NOT EXISTS blobs(digest text PRIMARY KEY, mime text NOT NULL, body bytea NOT NULL);
CREATE TABLE IF NOT EXISTS events(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    trace uuid NOT NULL, app text NOT NULL, kind text NOT NULL, body json NOT NULL,
    searchable text NOT NULL, blob text REFERENCES blobs, indexed boolean NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS events_trace ON events(trace,id);
CREATE INDEX IF NOT EXISTS events_pending ON events(id) WHERE NOT indexed;
-- 官方 Session 序号在会话内唯一；重启补录同一事件时复用原记忆。
CREATE TABLE IF NOT EXISTS harness_events(trace uuid NOT NULL, seq bigint NOT NULL, PRIMARY KEY(trace,seq));
-- Session 先到、附件稍后可读时，重试队列保留原引用；同一事件中的同一附件只归档一次。
CREATE TABLE IF NOT EXISTS pending_files(
    trace uuid NOT NULL, seq bigint NOT NULL, digest text NOT NULL, source_home text NOT NULL, ref jsonb NOT NULL,
    next_attempt timestamptz NOT NULL DEFAULT now(), last_error text, PRIMARY KEY(trace,seq,digest)
);
CREATE TABLE IF NOT EXISTS passages(
    event_id bigint NOT NULL REFERENCES events, part integer NOT NULL, embedding public.vector(384) NOT NULL,
    PRIMARY KEY(event_id,part)
);
INSERT INTO migrations(version) VALUES (1) ON CONFLICT DO NOTHING;
-- Harness 使用 U+0000 分隔部分内部作用域。json 类型可逐字保留合法 JSON 转义，jsonb 会拒绝该数据。
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid='events'::regclass
               AND attname='body' AND atttypid='jsonb'::regtype) THEN
        ALTER TABLE events ALTER COLUMN body TYPE json USING body::json;
    END IF;
END $$;
INSERT INTO migrations(version) VALUES (2) ON CONFLICT DO NOTHING;

-- 跨数据库交换时保留不可变的公开编号；本库自增编号继续服务已有会话及查询。
ALTER TABLE events ADD COLUMN IF NOT EXISTS memory_id uuid NOT NULL DEFAULT gen_random_uuid();
CREATE UNIQUE INDEX IF NOT EXISTS events_memory_id ON events(memory_id);
-- 原生操作没有 Harness 会话序号；首次落库即分配负序号，重放时复用首次接收凭证。
CREATE TABLE IF NOT EXISTS native_receipts(receipt uuid PRIMARY KEY, seq bigint GENERATED ALWAYS AS IDENTITY UNIQUE);
INSERT INTO migrations(version) VALUES (3) ON CONFLICT DO NOTHING;

-- 每条整理结果依附一条原始记录。删除原文一并移除摘要，修正摘要不改写历史或附件。
CREATE TABLE IF NOT EXISTS recall_notes(
    event_id bigint PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
    category text NOT NULL CHECK(category IN ('偏好','约定','结论','流程')),
    workspace text NOT NULL, topic text NOT NULL, content text NOT NULL,
    enabled boolean NOT NULL, changed_at timestamptz NOT NULL, expires_at timestamptz,
    terms text[] NOT NULL, embedding public.vector(384)
);
-- 同一工作区、同一类别与主题只保留一个生效版本；其他版本仍可在管理页查看。
CREATE UNIQUE INDEX IF NOT EXISTS recall_current ON recall_notes(workspace,category,topic) WHERE enabled;
CREATE INDEX IF NOT EXISTS recall_pending ON recall_notes(event_id) WHERE enabled AND embedding IS NULL;
-- 本机开关不随记忆包迁移，导入别人的备份无法修改本机的召回策略。
CREATE TABLE IF NOT EXISTS recall_settings(
    singleton boolean PRIMARY KEY CHECK(singleton), learn boolean NOT NULL, recall boolean NOT NULL
);
INSERT INTO recall_settings VALUES(true,true,true) ON CONFLICT DO NOTHING;
INSERT INTO migrations(version) VALUES (4) ON CONFLICT DO NOTHING;
