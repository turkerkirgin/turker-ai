"""Stand-in for llama-server: same addresses, scripted answers, starts in a moment."""

import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer

ARGS = sys.argv[1:]


def option(name, default=""):
    return ARGS[ARGS.index(name) + 1] if name in ARGS else default


def delta(**values):
    return {"choices": [{"delta": values, "finish_reason": None}]}


def answer(body):
    messages = body["messages"]
    last = messages[-1]
    text = last["content"] if isinstance(last["content"], str) else last["content"][-1]["text"]
    if text.startswith("Write a title"):
        return [delta(content="Kısa Başlık")]
    if last["role"] == "tool":
        return [delta(content=f"Sonuç: {text}")]
    if "ARAÇ" in text and body.get("tools"):
        return [delta(tool_calls=[{"index": 0, "id": "c1", "function": {"name": "calculate", "arguments": '{"expr'}}]),
                delta(tool_calls=[{"index": 0, "function": {"arguments": 'ession": "6*7"}'}}])]
    if "SIZINTI" in text:
        return [delta(content="Cevap <tool_call>\n<function=x>"), delta(content="</function></tool_call>")]
    if "DÖNGÜ" in text:
        return [delta(content="aynı cümle tekrar. ") for _ in range(200)]
    if "DÜŞÜN" in text:
        return [delta(reasoning_content="hmm"), delta(content="<think>içeride</think>cevap")]
    if "ÇÖK" in text:
        os._exit(3)
    if "SİSTEM" in text:
        return [delta(content=messages[0]["content"])]
    if "YANKI" in text:
        return [delta(content=text)]
    return [delta(content="Merha"), delta(content="ba")]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def _json(self, status, value):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._json(200, {"status": "ok"})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("Authorization") != f"Bearer {os.environ['LLAMA_API_KEY']}":
            return self._json(401, {"error": "key"})
        if self.path.endswith("/embeddings"):
            return self._json(200, {"data": [{"embedding": self._vector(text)} for text in body["input"]]})
        text = json.dumps(body["messages"], ensure_ascii=False)
        if "TAŞ" in text:
            return self._json(400, {"error": {"message": "request exceeds the available context size"}})
        if not body.get("stream"):
            return self._json(200, {"choices": [{"message": {"role": "assistant", "content": "Merhaba"}}]})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for event in answer(body):
            self._event(event)
            if "YAVAŞ" in text:
                time.sleep(1.5)
        self._event({"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"completion_tokens": 50, "prompt_tokens": 9},
                     "timings": {"predicted_n": 50, "predicted_ms": 1000, "predicted_per_second": 50.0}})
        self.wfile.write(b"data: [DONE]\n\n")

    @staticmethod
    def _vector(text):
        return [1.0, 0.0] if "yağ" in text or "bakım" in text else [0.0, 1.0]

    def _event(self, value):
        self.wfile.write(f"data: {json.dumps(value, ensure_ascii=False)}\n\n".encode())
        self.wfile.flush()


if "bellek" in option("-m") and int(option("-c")) > 4096:
    print("ggml: out of memory")
    sys.exit(1)
if "yabanci" in option("-m"):
    print("error: unknown model architecture: 'x'")
    sys.exit(1)

class Server(ThreadingHTTPServer):
    def server_bind(self):
        """Skip the name lookup of HTTPServer, which takes half a minute on some Macs."""
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


Server((option("--host"), int(option("--port"))), Handler).serve_forever()
