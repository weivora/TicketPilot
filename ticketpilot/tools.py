"""All execution paths share the same input checks and per-turn evidence."""
import re
import time
from .store import CATEGORIES, KB, SLA, STATES, select, summarize


def field(description, choices=None, **kwargs):
    result = {"type": "string", "description": description, **kwargs}
    if choices:
        result["enum"] = choices
    return result


FILTERS = {
    "status": field("筛选状态。列表默认未解决，统计默认全部。", ["全部", "未解决", "超时", *STATES]),
    "category": field("业务类别", ["全部", *CATEGORIES]),
    "priority": field("优先级", ["全部", *SLA]),
    "days": field("最近多少天内创建，0 表示不限", type="integer", minimum=0, maximum=365),
}
TICKET = field("工单号，例如 WO-1024", pattern=r"^WO-[0-9]{4}$")
ARTICLE = field("本轮检索返回的文档编号", pattern=r"^KB-[0-9]{2}$")
REGISTRY = {
    "list_tickets": ("筛选工单", "查询工单，先按优先级再按超时长降序。", FILTERS, []),
    "summarize": ("统计工单", "按条件统计数量、解决率和分类分布。", FILTERS, []),
    "get_ticket": ("读取工单", "读取一条工单的描述和处理时限。", {"ticket_id": TICKET}, ["ticket_id"]),
    "search_kb": ("检索知识库", "输入具体故障描述，查找处理步骤与回复依据。",
                  {"query": field("故障现象", minLength=1, maxLength=600)}, ["query"]),
    "draft_reply": ("生成草稿", "根据本轮已读取的工单及已检索的知识生成回复，绝不发送。",
                    {"ticket_id": TICKET, "article_id": ARTICLE}, ["ticket_id", "article_id"]),
}
SCHEMAS = [{"type": "function", "function": {
    "name": name, "description": desc,
    "parameters": {"type": "object", "properties": props, "required": required,
                   "additionalProperties": False}}}
    for name, (_, desc, props, required) in REGISTRY.items()]


class ToolError(ValueError):
    pass


def validate(name, args):
    if not isinstance(name, str) or name not in REGISTRY:
        raise ToolError("没有这个工具")
    _, _, props, required = REGISTRY[name]
    if type(args) is not dict or set(args) - props.keys() or not set(required) <= args.keys():
        raise ToolError("请检查参数名称和必填项")
    for key, value in args.items():
        spec = props[key]
        if spec["type"] == "integer":
            ok = type(value) is int and spec["minimum"] <= value <= spec["maximum"]
        else:
            ok = (isinstance(value, str) and bool(value.strip())
                  and len(value) <= spec.get("maxLength", 600)
                  and re.fullmatch(spec.get("pattern", r"[\s\S]+"), value)
                  and ("enum" not in spec or value in spec["enum"]))
        if not ok:
            raise ToolError("参数不符合要求 " + key)


class Turn:
    def __init__(self, con):
        self.con = con
        self.trace, self.rows, self.docs = [], [], []
        self.ticket, self.stats, self.draft = None, None, None
        self.filters = {}
        self.listed = False

    def execute(self, name, **args):
        start = time.perf_counter()
        try:
            validate(name, args)
            result, label = self._dispatch(name, args)
        except ToolError as exc:
            result, label = {"error": str(exc)}, str(exc)
        self.trace.append({"tool": name, "title": REGISTRY.get(name, ("未知工具",))[0],
                           "args": args, "summary": label, "ok": "error" not in result,
                           "ms": round((time.perf_counter() - start) * 1000, 2)})
        return result

    def _dispatch(self, name, args):
        if name == "list_tickets":
            self.filters = {"status": "未解决", **args}
            self.rows = select(self.con, **self.filters)
            self.listed = True
            return {"items": self.rows}, f"找到 {len(self.rows)} 条工单"
        if name == "summarize":
            self.filters = {"status": "全部", **args}
            self.stats = summarize(select(self.con, **self.filters))
            return self.stats, f'统计 {self.stats["total"]} 条工单'
        if name == "get_ticket":
            row = self.con.execute("SELECT * FROM desk WHERE id=?", (args["ticket_id"],)).fetchone()
            self.ticket, self.draft, self.docs = None, None, []
            if not row:
                raise ToolError("没有找到该工单，请核对编号")
            self.ticket = dict(row)
            return self.ticket, row["id"] + " · " + row["team"]
        if name == "search_kb":
            self.draft = None
            self.docs = KB.search(args["query"])
            return {"matches": self.docs}, "、".join(d["id"] for d in self.docs) or "无匹配文档"
        if name == "draft_reply":
            doc = next((d for d in self.docs if d["id"] == args["article_id"]), None)
            if not self.ticket or args["ticket_id"] != self.ticket["id"] or not doc:
                raise ToolError("请先读取目标工单并检索关联知识")
            if self.ticket["status"] == "已解决":
                raise ToolError("该工单已解决，不生成催办回复")
            if doc["id"] not in [d["id"] for d in KB.search(symptoms(self.ticket))]:
                raise ToolError("文档与工单现象不匹配，无法生成草稿")
            self.draft = f'您好，关于您反馈的“{self.ticket["title"]}”（{self.ticket["id"]}），{doc["reply"]}感谢您的配合。'
            return {"draft": self.draft, "source": doc["id"]}, "仅供人工审核，未发送"
        raise ToolError("不支持的操作")

    def result(self, answer, mode, notice=""):
        return {"answer": answer, "mode": mode, "notice": notice, "trace": self.trace,
                "rows": self.rows, "ticket": self.ticket, "articles": self.docs,
                "stats": self.stats, "draft": self.draft, "filters": self.filters}


def symptoms(ticket):
    return ticket["title"] + " " + ticket["description"]
