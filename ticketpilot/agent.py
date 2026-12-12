"""Request routing, compact reference memory and an offline policy."""
import re
from contextlib import closing
from http.client import HTTPException
from . import planner
from .store import CATEGORIES, STATES, connect
from .tools import Turn, symptoms

ID = re.compile(r"WO-[0-9]{4}")
TOPICS = {"网络": "网络|无线|wifi|网线|断网|掉线|上网", "设备": "设备|投影|hdmi",
          "账号": "账号|账户|密码|锁定|认证", "应用": "应用|平台|白屏|选课|附件|上传",
          "邮箱": "邮箱|邮件|收件|退信", "打印": "打印|脱机"}


def matches(pattern, text):
    return bool(re.search(pattern, text, re.I))


def clean_memory(value):
    if not isinstance(value, dict):
        return {}
    focus, ids = value.get("focus"), value.get("ids")
    result = {}
    if isinstance(focus, str) and ID.fullmatch(focus):
        result["focus"] = focus
    if isinstance(ids, list):
        result["ids"] = [i for i in ids[:50] if isinstance(i, str) and ID.fullmatch(i)]
    return result


def target(text, context):
    explicit = re.search(r"(?:wo[- ]?|#)?(?<![0-9])([0-9]{4})(?![0-9])", text, re.I)
    if explicit:
        return "WO-" + explicit[1]
    ordinal = re.search(r"第([一二三四五六七八九十两]|[0-9]{1,3})(?:条|个|单|笔)?|首条|最紧急的那条", text)
    if ordinal:
        digits = ordinal[1] or "一"
        n = int(digits) if digits.isdigit() else "一二三四五六七八九十".index(digits.replace("两", "二")) + 1
        ids = context.get("ids", [])
        return ids[n - 1] if 0 < n <= len(ids) else "missing"
    return None


def extract_filters(text, stats=False):
    filters = {"status": "全部" if stats else "未解决"}
    if matches("超时|逾期|超期|违约|超出时限", text):
        filters["status"] = "超时"
    elif matches("未解决|没解决|待处理|未处理|未完成|未关闭|积压|在办|未结|待办", text):
        filters["status"] = "未解决"
    else:
        for status in STATES + ["全部", "所有", "已完成", "待接单"]:
            if status in text:
                filters["status"] = {"所有": "全部", "已完成": "已解决",
                                     "待接单": "待受理"}.get(status, status)
                break
    level = re.search("P[123]", text.upper())
    if level or matches("紧急|高优先", text):
        filters["priority"] = level[0] if level else "P1"
    for category in CATEGORIES:
        if matches(TOPICS[category], text):
            filters["category"] = category
            break
    period = re.search(r"([0-9]{1,3})\s*天", text)
    if period:
        filters["days"] = int(period[1])
    elif matches("三天", text):
        filters["days"] = 3
    elif matches("两天|二天", text):
        filters["days"] = 2
    elif matches("七天|一周|近周|周报|本周", text):
        filters["days"] = 7
    elif matches(r"一天|24\s*小时|日报", text):
        filters["days"] = 1
    elif matches("三十天|月报|一个月", text):
        filters["days"] = 30
    return filters


def offline(text, ctx, turn):
    def done(answer):
        return turn.result(answer, "local")

    wants_draft = matches("回复|回信|答复|话术|草稿|怎么回", text)
    wants_help = matches("怎么|如何|方案|排查|建议|排障|解决办法|知识库|指引|诊断|处理步骤|怎么办", text)
    task = target(text, ctx)
    if task == "missing":
        return done("当前列表没有这个序号。请先查询工单，或直接输入工单号，例如 WO-1024。")
    related = matches("这条|这个|该单|该工单|它|继续|刚才|上一条|详情|这单", text)
    specific = any(matches(p, text) for p in TOPICS.values())
    if not task and (related or wants_draft or (wants_help and not specific)):
        task = ctx.get("focus")
    if task:
        row = turn.execute("get_ticket", ticket_id=task)
        if "error" in row:
            return done(f"没有找到 {task}。演示数据的工单号为 WO-1001 至 WO-1024。")
        if row["status"] == "已解决":
            lead = f"{task} 已解决。"
            if wants_draft:
                return done(lead + "不再生成待处理回复。")
        elif row["overdue_hours"]:
            lead = f'{task} 已超时 {row["overdue_hours"]} 小时，建议优先联系{row["team"]}。'
        else:
            lead = f'{task} 距处理时限还有 {row["sla_hours"]-row["age_hours"]} 小时。'
        if not (wants_draft or wants_help):
            return done(lead + "可以继续问“怎么处理”或“生成回复草稿”。")
        docs = turn.execute("search_kb", query=symptoms(row))["matches"]
        if not docs:
            return done(lead + "未找到匹配的排障指南，请交人工核实。")
        if wants_draft:
            draft = turn.execute("draft_reply", ticket_id=task, article_id=docs[0]["id"])
            if "error" in draft:
                return done(draft["error"])
            return done(lead + "已生成回复草稿，请核对后再使用。")
        return done(lead + "可按下方知识库步骤逐项排查。")
    if wants_draft or (related and not specific):
        return done("请先指定一条工单，例如“给 WO-1024 生成回复草稿”。")
    stats = matches("总数|数量|统计|报表|汇总|分析|日报|周报|月报|分布|占比|解决率|概览|趋势|最多|多少|几条", text)
    if stats and matches("趋势|环比|同比", text):
        return done("当前快照支持按创建时间汇总，暂不支持趋势对比。可以试试“统计近 7 天工单”。")
    search = (wants_help or (specific and matches("掉线|失败|离线|卡住|空白|锁定|断网|无信号|收不到|白屏|忘记|无法", text)))
    if search and not stats and not matches("哪些|列出|清单|列表|有啥", text):
        found = turn.execute("search_kb", query=text)["matches"]
        if not found:
            return done("知识库中没有足够匹配的记录。请补充设备类型、报错和影响范围，或转人工处理。")
        return done("找到相关排障指南。建议先核对现象，再按步骤处理。")
    if not (stats or specific or matches("工单|查询|待办|超时|逾期|未解决|待受理|处理中|P[123]|紧急|积压|超期", text)):
        return done("我可以查工单、统计解决率、检索排障方法或起草回复。试试“列出超时工单”。")
    filters = extract_filters(text, stats)
    if "days" in filters and not 1 <= filters["days"] <= 365:
        return done("请输入 1 至 365 天之间的查询范围。")
    if stats:
        data = turn.execute("summarize", **filters)
        if not data["total"]:
            return done("当前条件下没有工单，无法计算解决率。")
        prefix = f'近 {filters["days"]} 天创建的工单中，' if "days" in filters else ""
        category, count = next(iter(data["categories"].items()))
        leaders = "、".join(k for k, v in data["categories"].items() if v == count)
        return done(f'{prefix}符合条件的共 {data["total"]} 条，已解决 {data["closed"]} 条，仍有 {data["overdue"]} 条超时。'
                    + (f'数量最多的类别为{leaders}（{count} 条）。' if len(data["categories"]) > 1 else ""))
    items = turn.execute("list_tickets", **filters)["items"]
    if not items:
        return done("没有符合条件的工单。可以扩大时间范围，或去掉优先级限制。")
    first = items[0]
    if first["status"] != "已解决" and filters["status"] != "全部":
        lead = f'建议先跟进 {first["id"]}，由{first["team"]}负责。'
    else:
        lead = "点击工单可以查看详情。"
    return done(f'共找到 {len(items)} 条{filters["status"] if filters["status"] != "全部" else ""}工单。' + lead)


def ask(question, memory=None, *, provider=None, use_model=None):
    if not isinstance(question, str) or not 0 < len(question.strip()) <= 600:
        raise ValueError("问题长度需在 1 至 600 个字符之间")
    question = question.strip()
    ctx = clean_memory(memory)
    with closing(connect()) as db:
        turn = Turn(db)
        action_text = re.sub(r"未关闭|无法发送|发不出去|发送失败|(?:不要|不用|无需|别|不)(?:自动|直接|实际|真的)?发送", "", question)
        if matches(r"关闭|删除|取消工单|指派|转派|派单|发送|提交工单|重开|标记为|更新状态|清空|修改工单", action_text):
            response = turn.result("我只有只读权限，未对工单或消息做任何更改。可以查询处理进度，或生成供人工审核的回复草稿。", "local")
        elif (planner.enabled() if use_model is None else use_model) or provider:
            try:
                response = planner.run_model(question, ctx, turn, provider or planner.complete)
            except (planner.PlanError, OSError, HTTPException, KeyError, ValueError,
                    TypeError, IndexError, AttributeError, RecursionError):
                turn = Turn(db)
                response = offline(question, ctx, turn)
                response["notice"] = "本次模型调用失败或结果未通过校验，已用本地规则重新处理。"
        else:
            response = offline(question, ctx, turn)
        if turn.listed:
            ctx = {"ids": [r["id"] for r in turn.rows]}
        elif turn.stats is not None or (turn.docs and not turn.ticket):
            ctx = {}
        if turn.ticket:
            ctx["focus"] = turn.ticket["id"]
        elif any(t["tool"] == "get_ticket" for t in turn.trace):
            ctx.pop("focus", None)
        response["memory"] = ctx
        return response
