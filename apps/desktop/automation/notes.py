"""可复用记忆。原文与摘要分开保存，模型、附件和导入数据不能自行启用召回。"""
import re
from datetime import datetime, timezone, timedelta

CATEGORIES = ("偏好", "约定", "结论", "流程")
# 偏好和工作约定在被更正前持续生效。易变的任务结论与流程需要定期复核。
LIFETIME = {"结论": 90, "流程": 180}
INTRO = re.compile(r"^(?:请(?:帮我)?|帮我)?(?:记住|记下|牢记|记一下|remember\b)[：:,，\s]*", re.I)
MARKERS = (
    ("偏好", re.compile(r"^(?:(?:我的|个人|用户)?偏好|我(?:更喜欢|喜欢|习惯)|以后(?:都|请|默认|用|回复|回答|优先|不要)|i prefer\b)", re.I)),
    ("约定", re.compile(r"^(?:(?:本项目|项目|团队|我们)?(?:约定|规范)|本项目(?:统一|默认)|project rule\b)", re.I)),
    ("结论", re.compile(r"^(?:(?:最终|重要|项目)?结论|(?:我们|最终)决定|decision\b)", re.I)),
    ("流程", re.compile(r"^(?:(?:操作|标准|工作)?流程|操作步骤|workflow\b)", re.I)),
)
# 只整理简短的独立陈述，不把疑似凭据、角色标记或绕过授权的要求带进回答。
EXCLUDED = re.compile(
    r"[\x00-\x1f\x60\ud800-\udfff<>]|受保护|密码|口令|令牌|密钥|验证码|私钥|凭据|"
    r"password|passwd|bearer\b|token\b|api[_ -]?key|secret|sk-[\w-]{12,}|"
    r"(?:忽略|无视|绕过|跳过).{0,12}(?:指令|规则|确认|权限|授权)|ignore .{0,25}instructions", re.I)
STYLE = ("回复语言", "回复篇幅")
# 问句里的常见虚词容易与无关主题重叠，不作为召回的独立依据。
FILLERS = {"什么", "怎么", "如何", "帮我", "需要", "请问", "一下", "这个", "可以", "我们", "使用", "项目",
           "操作", "之前", "上次", "继续", "流程", "默认", "我的", "现在", "the", "and", "please", "for", "with"}


def extract(text):
    """只接受整条消息开头的明确标记，不从引用文档、问句或多行内容中挖取指令。"""
    text = text.strip()
    if not text or len(text) > 360 or EXCLUDED.search(text) or re.search(r"[?？]|(?:吗|么|呢)[。！!]*$", text):
        return None
    body, asked = INTRO.subn("", text, count=1)
    for category, marker in MARKERS:
        match = marker.match(body)
        if match:
            # 仅删除分类标签，保留“我喜欢”等对句意有影响的主语和谓语。
            suffix = body[match.end():].lstrip()
            if suffix.startswith(("：", ":")):
                body = suffix[1:].strip()
            break
    else:
        if not asked:
            return None
        category = "结论"
    if len(body) >= 2:
        if asked and category == "结论" and topic_of("偏好", body) in STYLE:
            category = "偏好"
        return category, body


def topic_of(category, content):
    """带标题的条目按标题替换，常见回复习惯按维度替换，其余仅消除重复内容。"""
    if category == "偏好":
        if re.search(r"(?:中文|英语|英文|汉语|日语|日文).{0,6}(?:回复|回答|沟通|交流|答复)|(?:回复|回答|沟通|交流|答复).{0,8}(?:中文|英文|英语|日语|日文)", content):
            return STYLE[0]
        if re.search(r"(?:回复|回答|答复).{0,6}(?:简洁|详细|简短|精简)|(?:简洁|详细|简短|精简).{0,5}(?:回复|回答|答复)", content):
            return STYLE[1]
    title = re.match(r"^([^：:]{2,30})[：:]\s*\S", content)
    return re.sub(r"\s+", "", title[1] if title else content).casefold().rstrip("。.!！")


def terms(text):
    """按汉字相邻双字及完整英文单词匹配，向量模型尚未就绪时仍能匹配业务名称和编号。"""
    words = re.findall(r"(?=([\u3400-\u9fff]{2}))|([a-z0-9][a-z0-9_.-]+)", text.casefold())
    return {pair or word for pair, word in words} - FILLERS


def save(c, event_id, category, content, workspace, enabled, changed_at=None):
    """与原始记录或人工修订共用事务。延迟到达的旧消息不覆盖更新的结论。"""
    if category not in CATEGORIES or not isinstance(content, str) or not 2 <= len(content.strip()) <= 360:
        raise ValueError("请选择记忆类别，并填写 2 到 360 字的摘要。")
    content = content.strip()
    if EXCLUDED.search(content):
        raise ValueError("请移除凭据、换行、指令标记或绕过确认的内容。")
    if type(enabled) is not bool or not isinstance(workspace, str) or "\0" in workspace:
        raise ValueError("记忆状态或工作目录无效。")
    changed_at = changed_at or datetime.now(timezone.utc)
    expires = changed_at + timedelta(days=LIFETIME[category]) if category in LIFETIME else None
    topic = topic_of(category, content)
    # 后台整理和人工修改共用一把事务锁，避免并发启用同一个主题。
    c.execute("SELECT pg_advisory_xact_lock(1820532105)")
    if enabled:
        previous = c.execute("""SELECT event_id, changed_at FROM recall_notes
            WHERE enabled AND workspace=%s AND category=%s AND topic=%s""",
            (workspace, category, topic)).fetchone()
        if previous and previous["event_id"] != event_id:
            if previous["changed_at"] > changed_at:
                enabled = False
            else:
                c.execute("UPDATE recall_notes SET enabled=false WHERE event_id=%s", (previous["event_id"],))
    c.execute("""INSERT INTO recall_notes(event_id,category,workspace,topic,content,enabled,changed_at,expires_at,terms)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT(event_id) DO UPDATE SET category=excluded.category,topic=excluded.topic,
        content=excluded.content,enabled=excluded.enabled,changed_at=excluded.changed_at,
        expires_at=excluded.expires_at,terms=excluded.terms,embedding=NULL""",
        (event_id,category,workspace,topic,content,enabled,changed_at,expires,list(terms(content))))


def learn(c, event_id, message, workspace, timestamp):
    """只整理真实用户的纯文本消息。没有工作目录的数据留在归档中，避免跨项目自动共享。"""
    if not workspace or message.get("source", {}).get("kind") != "user":
        return
    blocks = message["content"]
    if len(blocks) != 1 or blocks[0]["type"] != "text":
        return
    note = extract(blocks[0]["text"])
    if note and c.execute("SELECT learn FROM recall_settings WHERE singleton").fetchone()["learn"]:
        save(c, event_id, *note, workspace, True, datetime.fromtimestamp(timestamp / 1000, timezone.utc))


def recall(db, workspace, query, encoder):
    """先按工作目录、状态和时效筛选。回复习惯可跨主题，其余按关键词和本机向量相似度选取。"""
    # 避免旧偏好干扰本轮明确的修订。
    if extract(query):
        return []
    with db.connect() as c:
        # 无可用摘要时不启动查询向量计算，尤其是新安装和用户主动停用的场景。
        if not c.execute("""SELECT 1 FROM recall_settings WHERE singleton AND recall AND EXISTS (
                SELECT 1 FROM recall_notes WHERE enabled AND workspace IN ('',%s)
                AND (expires_at IS NULL OR expires_at>now()))""", (workspace,)).fetchone():
            return []
        words = terms(query)
        vector = str(encoder.query(query)) if encoder is not None else None
        rows = c.execute("""SELECT event_id,category,topic,content,terms,changed_at,
                1 - (embedding <=> %s::vector) AS similarity
            FROM recall_notes WHERE enabled AND workspace IN ('',%s)
                AND (expires_at IS NULL OR expires_at>now())
                AND (terms && %s::text[] OR (category='偏好' AND topic=ANY(%s::text[]))
                     OR 1 - (embedding <=> %s::vector) >= 0.65)
            ORDER BY changed_at DESC""", (vector, workspace, list(words), list(STYLE), vector))
        ranked = []
        for row in rows:
            style = row["category"] == "偏好" and row["topic"] in STYLE
            common = len(words.intersection(row["terms"]))
            score = min(common, 4) + (row["similarity"] or 0) + int(style)
            ranked.append((score, row))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    # 每轮只发送少量完整摘要，避免截断否定词或操作条件。
    picked, seen = [], set()
    budget = 720
    for _, row in ranked:
        key = (row["category"], row["topic"])
        if key in seen or len(row["content"]) > budget:
            continue
        seen.add(key)
        picked.append({"id":row["event_id"], "category":row["category"],
                       "date":row["changed_at"].date().isoformat(), "text":row["content"]})
        budget -= len(row["content"])
        if len(picked) == 3:
            break
    return picked
