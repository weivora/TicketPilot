"""A repeatable read-only SQLite snapshot and a small Chinese BM25 index."""
import csv
import json
import math
import re
import sqlite3
import unicodedata
from collections import Counter
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
SLA = {"P1": 2, "P2": 8, "P3": 24}
CATEGORIES = ["网络", "打印", "邮箱", "设备", "账号", "应用"]
STATES = ["待受理", "处理中", "已解决"]


def terms(text):
    text = unicodedata.normalize("NFKC", text).lower().replace("wi-fi", "wifi")
    for part in re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", text):
        if part.isascii():
            yield part
        else:
            for i in range(len(part) - 1):
                yield part[i:i + 2]


class Handbook:
    """Score word pairs in short Chinese documents. Ignore unseen terms."""
    def __init__(self, records):
        self.docs = {}
        self.index = {}
        self.keywords = {}
        self.df = Counter()
        for row in records:
            key = row["id"]
            self.docs[key] = {k: v for k, v in row.items() if k != "keywords"}
            tokens = Counter(terms(row["title"] + " " + row["keywords"]))
            self.index[key] = tokens
            self.keywords[key] = set(row["keywords"].lower().split())
            self.df.update(tokens.keys())
        self.avg = sum(sum(x.values()) for x in self.index.values()) / len(self.index)

    def search(self, query):
        scores = []
        n = len(self.index)
        wanted = set(terms(query))
        for key, tf in self.index.items():
            hits = wanted & tf.keys()
            # A single incidental title pair (e.g. 校园) is weak evidence.
            if len(hits) < 2 and not (hits & self.keywords[key]):
                continue
            norm = 1.2 * (0.25 + 0.75 * sum(tf.values()) / self.avg)
            score = sum(math.log1p((n - self.df[t] + 0.5) / (self.df[t] + 0.5))
                        * tf[t] * 2.2 / (tf[t] + norm) for t in sorted(hits))
            if score >= 1.25:
                scores.append((round(score, 3), key))
        scores.sort(key=lambda item: (-item[0], item[1]))
        if not scores:
            return []
        return [dict(self.docs[key], score=score) for score, key in scores[:2]
                if score >= scores[0][0] * 0.55]


KB = Handbook(json.loads((DATA / "knowledge.json").read_text(encoding="utf-8")))


def connect():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE tickets (
        id TEXT PRIMARY KEY, title TEXT, category TEXT, priority TEXT,
        status TEXT, team TEXT, age_hours INTEGER, description TEXT, sla_hours INTEGER
    )""")
    with (DATA / "tickets.csv").open(encoding="utf-8-sig", newline="") as f:
        for item in csv.DictReader(f):
            con.execute("""INSERT INTO tickets VALUES (
                :id,:title,:category,:priority,:status,:team,:age_hours,:description,:sla
            )""", {**item, "sla": SLA[item["priority"]]})
    con.execute("""CREATE VIEW desk AS SELECT *,
        CASE WHEN status != '已解决' THEN max(age_hours-sla_hours,0)
        ELSE 0 END AS overdue_hours FROM tickets""")
    con.commit()
    con.execute("PRAGMA query_only=ON")
    return con


def select(con, *, status="未解决", category="全部", priority="全部", days=0):
    conditions, values = [], []
    if status == "未解决":
        conditions.append("status != '已解决'")
    elif status == "超时":
        conditions.append("overdue_hours > 0")
    elif status != "全部":
        conditions.append("status = ?")
        values.append(status)
    for column, value in (("category", category), ("priority", priority)):
        if value != "全部":
            conditions.append(column + " = ?")
            values.append(value)
    if days:
        conditions.append("age_hours < ?")
        values.append(days * 24)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    return [dict(r) for r in con.execute(
        "SELECT * FROM desk" + where + " ORDER BY priority,overdue_hours DESC,age_hours DESC,id",
        values)]


def summarize(rows):
    total = len(rows)
    closed = sum(r["status"] == "已解决" for r in rows)
    return {"total": total, "open": total - closed, "closed": closed,
            "overdue": sum(r["overdue_hours"] > 0 for r in rows),
            "resolution_rate": round(100 * closed / total, 1) if total else None,
            "categories": dict(Counter(r["category"] for r in rows).most_common())}
