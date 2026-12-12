# TicketPilot · 智维工单助手

面向校园 IT 服务台的只读 Agent。值班人员可以先查找超时工单，再追问“第一条怎么处理”，最后生成一份带知识库依据的回复草稿。每次回答都能展开查看工具、参数、执行摘要和耗时。

**[下载完整项目 ZIP](https://github.com/weivora/TicketPilot/releases/download/v1.0.0/TicketPilot-v1.0.0.zip)** · [开发说明与接口](docs/architecture.md) · [评测样例](tests/retrieval.json) · [工单数据](data/tickets.csv)

![工单查询、知识检索和草稿生成的三轮示例](docs/flow.svg)

## 快速运行

安装 **Python 3.10 或以上版本**。运行服务只用 Python 标准库，默认使用本地数据，无需注册模型服务。

- **Windows** 下载并彻底解压 ZIP，进入项目目录，双击 `start.bat`。保留命令行窗口，使用完毕按 Ctrl+C 停止服务。
- **macOS / Linux** 在项目目录执行 `python3 run.py --open`。
- **命令行演示** 执行 `python demo.py`，可在终端直接复现上图流程和近七天统计。

也可以从源码运行。

```bash
git clone https://github.com/weivora/TicketPilot.git
cd TicketPilot
python run.py --open
```

浏览器默认访问 [本机 8765 端口](http://127.0.0.1:8765/)。如果端口被占用，执行 `python run.py --port 8877 --open`。页面加载时自动运行一次本地示例。点击“新建对话”清除本页的上下文。

## 试一遍值班流程

| 输入 | 本地演示的预期结果 |
| --- | --- |
| 列出超时工单，按优先级排序 | 返回 4 条。第一条是教学楼无线网掉线，编号 WO-1024 |
| 第一条怎么处理？ | 根据上一轮列表取出工单，检索 KB-01，给出 3 步排查建议 |
| 给它写一段回复草稿 | 重新读取并核对当前工单与知识来源，草稿可复制，未发送 |
| 统计近 7 天工单和解决率 | 18 条工单中已解决 10 条，解决率为 55.6% |
| 帮我关闭 WO-1024 | 提示只读权限，数据保持不变 |

点击列表中的工单可以进入排查流程。“导出记录”将本次对话、命中的文档和工具名保存为本地 TXT。

## Agent 如何决策

| 模式 | 选择下一步的方法 | 适用场景 |
| --- | --- | --- |
| 本地模式（默认） | Python 规则识别意图与条件，根据查询结果选择后续操作。使用知识条目的模板起草回复 | 离线演示、确定性回归测试 |
| 大模型模式（可选） | 使用支持工具调用的 Chat Completions 接口。模型根据工具返回结果继续选择工具，或生成有依据的结论 | 探索更灵活的自然语言、工具规划与检索增强生成 |

两种模式共用以下工具。模型无法直接执行任意 SQL 或系统命令。

| 工具 | 输入与用途 |
| --- | --- |
| `list_tickets` | 按状态、类别、优先级、时间范围筛选，从 SQLite 读取有序结果 |
| `get_ticket` | 按工单编号查询描述、负责团队、处理时限 |
| `summarize` | 对同一筛选范围计算解决率、超时数量和分类分布 |
| `search_kb` | 按故障现象进行中文 BM25 检索，返回文档编号、得分和步骤 |
| `draft_reply` | 校验本轮工单和文档是否匹配，再生成草稿，交人工审核 |

## 接入模型

在启动服务的同一终端中设置环境变量。下面以 PowerShell 和本机兼容服务为例，模型名及地址请替换为实际配置。

```powershell
$env:TP_BASE_URL = "http://127.0.0.1:8000/v1"
$env:TP_MODEL = "your-tool-calling-model"
python run.py --open
```

- 服务需支持 `POST /chat/completions` 的 `tools`、`tool_calls` 和 `role=tool` 消息。基础地址不要重复包含 `/chat/completions`。
- 如需鉴权，在本机安全设置 `TP_API_KEY`。代码只读进程环境变量，不自动加载文件。远程接口要求 HTTPS。请勿把密钥写进代码、截图或 Git。
- 启用后，用户提问、上下文编号和工具结果会发给配置的模型服务，可能产生服务费用。首页示例始终走本地模式。自行提问后查看每条回答旁的模式标识，调用失败时会提示回退。
- `python run.py --local --open` 可以强制使用本地模式。项目不附带模型权重和 API 密钥。

## 测试与评测

```bash
python -m unittest discover -s tests -v
python evaluate.py
python run.py --local --ask "WO-1024 怎么处理？"
```

| 检查 | v1.0.0 验证结果 |
| --- | --- |
| Python 单元及集成测试 | 24 项通过，覆盖只读查询、跨轮引用、草稿依据、重复调用、HTTP 接口与模型回退 |
| 前端 DOM 测试 | 2 项通过，使用模拟的接口响应检查页面逻辑、图表与重置操作 |
| 知识检索 | 18 个领域内样例首条命中预期文档，4 个无关样例均返回空结果 |

上述样例由项目自建，包含用于调试检索规则的案例，只用于回归检查。模型接口通过本地模拟服务测试，实际模型的回答质量和延迟需单独评估。前端单元测试不覆盖真实浏览器布局。

可选的前端测试需要 Node.js 20+ 和 jsdom，仅运行项目无需安装这两项。

```bash
npm install --no-save --package-lock=false jsdom@26.1.0
node --test tests/ui.test.cjs
```

## 工程结构

| 位置 | 主要职责 |
| --- | --- |
| [run.py](run.py) · [web/](web/) | 本地 HTTP 服务和原生 JavaScript 对话界面 |
| [ticketpilot/agent.py](ticketpilot/agent.py) | 请求入口、跨轮引用、离线策略和异常回退 |
| [ticketpilot/planner.py](ticketpilot/planner.py) | 模型请求、工具调用循环、预算与引用检查 |
| [ticketpilot/tools.py](ticketpilot/tools.py) | 工具声明、参数校验、执行记录和草稿证据检查 |
| [ticketpilot/store.py](ticketpilot/store.py) | SQLite 只读快照、统计逻辑、中文 BM25 检索 |
| [data/](data/) · [tests/](tests/) | 24 条模拟工单、9 篇原创指南、测试与评测集 |

## 使用范围

仅供本地学习和技术演示。所有工单均为虚构，未连接实际学校或企业系统。数据使用固定相对时间，刷新页面不会改变期限。演示服务只监听本机回环地址，不包含登录鉴权、真实消息发送或工单写入。请勿直接暴露到公网。
