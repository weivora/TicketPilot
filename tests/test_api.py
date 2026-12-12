import http.client
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from run import Handler
from ticketpilot.agent import ask


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()

    def request(self, path, body=None, **headers):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        try:
            if isinstance(body, dict):
                body = json.dumps(body).encode()
            headers.setdefault("Content-Type", "application/json")
            conn.request("POST" if body is not None else "GET", path, body, headers)
            resp = conn.getresponse()
            return resp.status, resp.read()
        finally:
            conn.close()

    def test_static(self):
        for path in ["/", "/app.js", "/style.css", "/mark.svg"]:
            status, content = self.request(path)
            self.assertEqual(status, 200)
            self.assertTrue(content)
        self.assertEqual(self.request("/data/tickets.csv")[0], 404)

    def test_overview(self):
        code, response = self.request("/api/overview")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(response)["overdue"], 4)

    def test_multi_turn_api(self):
        mem = {}
        for q in ["列出超时工单", "第一条怎么处理", "生成回复草稿"]:
            code, response = self.request("/api/ask", {"question": q, "local": True, "memory": mem})
            self.assertEqual(code, 200)
            result = json.loads(response)
            mem = result["memory"]
        self.assertIn("WO-1024", result["draft"])

    def test_errors(self):
        for body, status in [({}, 400), (b"not-json", 400), ({"question": 6}, 400),
                             ({"question": "x" * 601}, 400), (b"a" * 18000, 413)]:
            self.assertEqual(self.request("/api/ask", body)[0], status)
        self.assertEqual(self.request("/api/ask", b"{}", **{"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.request("/api/ask", {}, Origin="https://example.org")[0], 403)
        self.assertEqual(self.request("/api/overview", Host="example.org")[0], 403)

    def test_model_http_contract(self):
        history = []

        class FakeProvider(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                history.append((self.path, body))
                if len(history) == 1:
                    answer = {"tool_calls": [{"id": "s1", "type": "function", "function": {
                        "name": "summarize", "arguments": '{"days":7}'}}]}
                else:
                    answer = {"content": "近七天共 18 条。"}
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"choices": [{"message": answer}]}).encode())

        with ThreadingHTTPServer(("127.0.0.1", 0), FakeProvider) as stub:
            worker = threading.Thread(target=stub.serve_forever, daemon=True)
            worker.start()
            try:
                base = f"http://127.0.0.1:{stub.server_port}/v1"
                with patch.dict(os.environ, {"TP_BASE_URL": base, "TP_MODEL": "stub", "TP_API_KEY": "",
                                             "NO_PROXY": "127.0.0.1"}):
                    result = ask("统计近 7 天")
            finally:
                stub.shutdown()
                worker.join()
        self.assertEqual(result["mode"], "model")
        self.assertEqual(history[0][0], "/v1/chat/completions")
        self.assertEqual(len(history[0][1]["tools"]), 5)
        tool_message = history[1][1]["messages"][-1]
        self.assertEqual(tool_message["tool_call_id"], "s1")
        self.assertEqual(json.loads(tool_message["content"])["total"], 18)
