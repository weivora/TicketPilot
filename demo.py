"""Replay a deterministic conversation in a terminal, without API calls."""
from ticketpilot.agent import ask

QUESTIONS = ["列出超时工单，按优先级排序", "第一条怎么处理？", "给它写一段回复草稿", "统计近 7 天工单"]


def main():
    memory = {}
    for number, q in enumerate(QUESTIONS, 1):
        r = ask(q, memory, use_model=False)
        memory = r["memory"]
        print(f"\n{number}. {q}")
        print(" → ".join(item["tool"] for item in r["trace"]))
        print(r["answer"])
        for row in r["rows"]:
            print(f'  {row["id"]}  {row["priority"]}  超时 {row["overdue_hours"]}h  {row["title"]}')
        for doc in r["articles"]:
            print(f'  {doc["id"]}  {doc["title"]}')
            if not r["draft"]:
                for s in doc["steps"]:
                    print("  ·", s)
        if r["draft"]:
            print(r["draft"])
        if r["stats"]:
            print(f'  解决率 {r["stats"]["resolution_rate"]}%')


if __name__ == "__main__":
    main()
