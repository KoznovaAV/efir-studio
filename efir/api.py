"""Loopback-only HTTP interface to the EFIR film planner."""

import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

from . import __version__
from .assistant import Ollama
from .cinema import check_film_prompt, plan_film
from .project import EfirError

ADDRESS = ("127.0.0.1", 8765)
MAX_BODY = 64_000
PLAN_PATH = "/api/film/plan"


def film_response(body, engine):
    try:
        data = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):
        return 400, {"error": "Ожидается корректный JSON в UTF-8."}
    if not isinstance(data, dict) or set(data) != {"prompt"} or not isinstance(data["prompt"], str):
        return 400, {"error": "Ожидается объект с единственным строковым полем prompt."}
    try:
        prompt, _ = check_film_prompt(data["prompt"])
    except EfirError as error:
        return 422, {"error": str(error)}
    try:
        return 200, plan_film(engine, prompt)
    except EfirError as error:
        return 502, {"error": str(error)}


class FilmHandler(BaseHTTPRequestHandler):
    timeout = 5

    def reply(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        host, port = self.server.server_address
        if self.headers.get_all("Host") == [f"{host}:{port}"] and "Origin" not in self.headers:
            return True
        self.reply(403, {"error": "Используйте локальный клиент и адрес 127.0.0.1."})
        return False

    def do_GET(self):
        if not self.allowed():
            return
        if self.path == "/api/health":
            self.reply(200, {"status": "ok", "service": "efir-studio", "version": __version__})
        else:
            self.reply(404, {"error": "Маршрут не найден."})

    def do_POST(self):
        if not self.allowed():
            return
        if self.path != PLAN_PATH:
            self.reply(404, {"error": "Маршрут не найден."})
            return
        if self.headers.get_content_type() != "application/json":
            self.reply(415, {"error": "Укажите Content-Type: application/json."})
            return
        lengths = self.headers.get_all("Content-Length", [])
        if ("Transfer-Encoding" in self.headers or len(lengths) != 1
                or not lengths[0].isascii() or not lengths[0].isdecimal()):
            self.reply(400, {"error": "Нужен один корректный Content-Length."})
            return
        length = lengths[0].lstrip("0") or "0"
        if len(length) > len(str(MAX_BODY)) or int(length) > MAX_BODY:
            self.reply(413, {"error": "Тело запроса слишком большое."})
            return
        self.reply(*film_response(self.rfile.read(int(length)), self.server.engine))


def serve(model):
    engine = Ollama(model or os.environ.get("EFIR_OLLAMA_MODEL", "qwen3:4b"))
    with HTTPServer(ADDRESS, FilmHandler) as server:
        server.engine = engine
        print(f"EFIR API · http://{ADDRESS[0]}:{ADDRESS[1]} · Ctrl+C для остановки", flush=True)
        server.serve_forever()
