"""Launch the local demo or run one request directly from the command line."""
import argparse
import json
import os
import threading
import webbrowser
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ticketpilot import planner
from ticketpilot.agent import ask
from ticketpilot.store import KB, connect, select, summarize

WEB = Path(__file__).resolve().parent / "web"
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css"), "/mark.svg": ("mark.svg", "image/svg+xml")}


class Handler(BaseHTTPRequestHandler):
    server_version = "TicketPilot"

    def log_message(self, format, *args):
        pass  # Keep questions and request paths out of logs.

    def send_body(self, payload, kind, code=200):
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def reply(self, obj, code=200):
        self.send_body(json.dumps(obj, ensure_ascii=False).encode(), "application/json", code)

    def allowed(self):
        port = self.server.server_port
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        return (self.headers.get("Host") in hosts and
                self.headers.get("Origin") in {None, *("http://" + host for host in hosts)})

    def do_GET(self):
        if not self.allowed():
            return self.reply({"error": "仅支持本机访问"}, 403)
        if self.path in ASSETS:
            filename, kind = ASSETS[self.path]
            return self.send_body((WEB / filename).read_bytes(), kind)
        if self.path == "/api/overview":
            with closing(connect()) as con:
                info = summarize(select(con, status="全部"))
                info.update({"kb_count": len(KB.docs), "model": planner.enabled(),
                             "recent": select(con)[:4]})
            return self.reply(info)
        self.reply({"error": "没有这个地址"}, 404)

    def do_POST(self):
        if not self.allowed():
            return self.reply({"error": "仅支持本机访问"}, 403)
        if self.path != "/api/ask":
            return self.reply({"error": "没有这个地址"}, 404)
        if self.headers.get_content_type() != "application/json":
            return self.reply({"error": "请提交 JSON 数据"}, 415)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384:
                return self.reply({"error": "请求大小超出限制"}, 413)
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict) or not isinstance(body.get("question"), str):
                raise ValueError()
            # Startup example never sends data to a model or incurs API costs.
            mode = False if body.get("local") is True else None
            result = ask(body["question"], body.get("memory"), use_model=mode)
        except (ValueError, UnicodeError, RecursionError):
            return self.reply({"error": "请提交 1 至 600 字的问题及有效的 JSON 数据"}, 400)
        except Exception:
            return self.reply({"error": "服务暂时不可用，请检查本地样例数据"}, 500)
        self.reply(result)


def main():
    parser = argparse.ArgumentParser(description="TicketPilot | 智维工单助手")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="自动打开浏览器")
    parser.add_argument("--ask", help="单次提问，输出 JSON")
    parser.add_argument("--local", action="store_true", help="强制使用本地模式")
    args = parser.parse_args()
    if args.local:
        os.environ.pop("TP_MODEL", None)
    if args.ask:
        print(json.dumps(ask(args.ask), indent=2, ensure_ascii=False))
        return
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        parser.exit(1, "端口不可用，请尝试 python run.py --port 8877 --open\n")
    url = f"http://127.0.0.1:{server.server_port}/"
    print("TicketPilot  " + url + "   按 Ctrl+C 退出", flush=True)
    if args.open:
        threading.Timer(0.4, webbrowser.open, args=(url,)).start()
    with server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
