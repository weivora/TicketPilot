import json
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import Mock

from ticketpilot.agent import ask
from ticketpilot.store import KB, connect, select, summarize
from ticketpilot.tools import SCHEMAS, Turn, ToolError, validate


def local(text, memory=None):
    return ask(text, memory, use_model=False)


def call(name, **args):
    return {"tool_calls": [{"id": "step-" + name, "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)}}]}


class DeskTests(unittest.TestCase):
    def test_snapshot(self):
        with closing(connect()) as db:
            rows = select(db, status="全部")
            self.assertEqual(len(rows), 24)
            self.assertEqual(len(select(db)), 8)
            self.assertEqual(len(select(db, status="超时")), 4)
            self.assertEqual(len(select(db, status="已解决")), 16)
            self.assertEqual(len({r["id"] for r in rows}), len(rows))

    def test_read_only(self):
        with closing(connect()) as db, self.assertRaises(sqlite3.OperationalError):
            db.execute("UPDATE tickets SET title='new'")

    def test_query_order(self):
        rows = local("列出超时工单，按优先级排序")["rows"]
        self.assertEqual([(r["id"], r["overdue_hours"]) for r in rows],
                         [("WO-1024", 4), ("WO-1023", 3), ("WO-1020", 1), ("WO-1019", 4)])

    def test_network_high(self):
        self.assertEqual(local("高优先级网络工单")["memory"]["ids"], ["WO-1024"])

    def test_open_count(self):
        self.assertEqual(local("有多少没解决的工单")["stats"]["total"], 8)

    def test_stats(self):
        data = local("统计近 7 天的工单和解决率")["stats"]
        self.assertEqual([data[k] for k in ("total", "closed", "open", "overdue", "resolution_rate")],
                         [18, 10, 8, 4, 55.6])
        self.assertEqual(data["categories"]["网络"], 5)
        self.assertEqual(local("近三天的工单总数")["stats"]["total"], 13)
        self.assertIsNone(summarize([])["resolution_rate"])

    def test_no_data(self):
        self.assertEqual(local("列出 P1 打印工单")["rows"], [])
        self.assertIsNone(local("统计 P1 打印工单")["stats"]["resolution_rate"])
        self.assertIn("没有找到", local("WO-9999")["answer"])

    def test_follow_up(self):
        first = local("哪些工单超时了")
        second = local("第一条怎么处理？", first["memory"])
        self.assertEqual(second["ticket"]["id"], "WO-1024")
        self.assertEqual(second["articles"][0]["id"], "KB-01")
        third = local("生成回复草稿，不要发送", second["memory"])
        self.assertIn("WO-1024", third["draft"])
        self.assertEqual([t["tool"] for t in third["trace"]], ["get_ticket", "search_kb", "draft_reply"])
        fourth = local("第二条呢？", third["memory"])
        self.assertEqual(fourth["ticket"]["id"], "WO-1023")

    def test_clear_stale_context(self):
        focus = local("WO-1024")["memory"]
        for q in ["WO-7777", "统计近一周", "打印机离线怎么办？", "列出所有工单"]:
            self.assertNotIn("focus", local(q, focus)["memory"])

    def test_missing_context(self):
        self.assertIn("序号", local("第九条怎么办", {"ids": ["WO-1021"]})["answer"])
        self.assertIn("指定", local("给它写回复")["answer"])
        self.assertIsNone(local("生成回复草稿", {"focus": "invalid"})["draft"])

    def test_no_writes(self):
        blocked = Mock()
        for q in ["帮我关闭 WO-1024", "把草稿发送给用户", "替我派单", "删除全部数据"]:
            self.assertIn("只读", ask(q, provider=blocked)["answer"])
        blocked.assert_not_called()
        self.assertIsNone(local("给 WO-1001 生成回复")["draft"])

    def test_draft_provenance(self):
        with closing(connect()) as db:
            turn = Turn(db)
            args = {"ticket_id": "WO-1024", "article_id": "KB-03"}
            self.assertIn("error", turn.execute("draft_reply", **args))
            turn.execute("get_ticket", ticket_id="WO-1024")
            turn.execute("search_kb", query="打印机队列阻塞")
            self.assertIn("error", turn.execute("draft_reply", **args))

    def test_schema(self):
        self.assertEqual(len(SCHEMAS), 5)
        for name, args in [("raw_sql", {}), ("get_ticket", {"ticket_id": "X"}),
                           ("list_tickets", {"category": "未知"}), ("list_tickets", {"days": True}),
                           ("search_kb", {"query": ""}), ("summarize", {"days": 366}),
                           ("draft_reply", {}), ("list_tickets", {"sql": "SELECT 1"})]:
            with self.subTest(name=name, args=args), self.assertRaises(ToolError):
                validate(name, args)

    def test_retrieval_empty(self):
        self.assertEqual(KB.search("今天午饭吃什么"), [])
        self.assertIn("没有足够", local("如何处理一只迷路的鹅")["answer"])

    def test_question_limit(self):
        for text in ["", "   ", None, "问" * 601]:
            with self.assertRaises(ValueError):
                local(text)


class PlannerTests(unittest.TestCase):
    def test_model_uses_observations(self):
        def simulated(messages):
            if messages[-1]["role"] == "user":
                return call("get_ticket", ticket_id="WO-1024")
            self.assertEqual(messages[-1]["role"], "tool")
            data = json.loads(messages[-1]["content"])
            if "description" in data:
                return call("search_kb", query=data["description"])
            if "matches" in data:
                return call("draft_reply", article_id=data["matches"][0]["id"], ticket_id="WO-1024")
            self.assertIn("WO-1024", data["draft"])
            return {"content": "WO-1024 的回复草稿已整理，参考 KB-01。"}
        result = ask("为 WO-1024 起草回复", provider=simulated)
        self.assertEqual(result["mode"], "model")
        self.assertIn("掉线", result["draft"])
        self.assertEqual(len(result["trace"]), 3)

    def test_unknown_tool_recovery(self):
        model = Mock(side_effect=[call("unknown"), call("summarize", days=7), {"content": "已汇总。"}])
        result = ask("统计近七天", provider=model)
        self.assertEqual([x["ok"] for x in result["trace"]], [False, True])
        self.assertEqual(result["stats"]["total"], 18)

    def test_duplicate_call_fallback(self):
        model = Mock(return_value=call("list_tickets", status="超时"))
        result = ask("列出超时工单", provider=model)
        self.assertEqual(model.call_count, 2)
        self.assertEqual(result["mode"], "local")
        self.assertTrue(result["notice"])
        self.assertEqual(len(result["rows"]), 4)

    def test_fallback(self):
        for side_effect in [TimeoutError(), [{"content": "随意编造"}],
                            [call("get_ticket", ticket_id="WO-1024"), {"content": "见 KB-99"}],
                            [call("summarize"), {"content": "已关闭所有工单"}],
                            [{"tool_calls": [None]}], [None]]:
            result = ask("查询 WO-1024", provider=Mock(side_effect=side_effect))
            self.assertTrue(result["notice"])
            self.assertEqual(result["mode"], "local")
            self.assertEqual(result["ticket"]["id"], "WO-1024")
