import json
import unittest
from unittest.mock import Mock, call

from efir.api import film_response
from efir.cinema import film_duration, validate_film
from efir.project import EfirError, FPS


def request(prompt):
    return json.dumps({"prompt": prompt}).encode()


def story():
    scene = {"title": "Дверь", "speech": "Кто оставил дверь открытой?", "camera": "walk",
             "speaker": "operator", "voice_id": "ru_m5", "emotion": "uneasy", "sound": "steps"}
    return {"title": "Дверь", "scenes": [scene.copy() for _ in range(3)]}


def engine_with(*replies):
    engine = Mock(model="qwen3:4b")
    engine.request.side_effect = [{"models": [{"name": engine.model, "size": 1}]}, *replies]
    return engine


def model_reply():
    return {"message": {"content": json.dumps(story())}}


class FilmApiTests(unittest.TestCase):
    def test_valid_plan_calls_local_model_and_returns_timeline(self):
        engine = engine_with(model_reply())
        status, body = film_response(request("Короткий хоррор на 12 секунд"), engine)
        self.assertEqual((status, body["seconds"], body["title"], len(body["scenes"])), (200, 12, "Дверь", 3))
        self.assertEqual(sum(scene["frames"] for scene in body["scenes"]), 12 * FPS)
        self.assertEqual(engine.request.call_args_list[0], call("/api/tags"))
        route, payload = engine.request.call_args.args
        self.assertEqual((route, payload["model"], payload["stream"]), ("/api/chat", "qwen3:4b", False))

    def test_invalid_model_json_retries_once(self):
        engine = engine_with({"message": {"content": "{"}}, model_reply())
        status, body = film_response(request("Хоррор на 12 секунд"), engine)
        self.assertEqual((status, body["title"]), (200, "Дверь"))
        self.assertEqual([entry.args[0] for entry in engine.request.call_args_list], ["/api/tags", "/api/chat", "/api/chat"])

    def test_missing_model_never_calls_chat(self):
        engine = Mock(model="qwen3:4b")
        engine.request.return_value = {"models": []}
        status, body = film_response(request("Хоррор на 12 секунд"), engine)
        self.assertEqual(status, 502)
        self.assertIn("локальная модель", body["error"])
        engine.request.assert_called_once_with("/api/tags")

    def test_offline_ollama_returns_upstream_error(self):
        engine = Mock(model="qwen3:4b")
        engine.request.side_effect = EfirError("Локальный Ollama недоступен")
        status, body = film_response(request("Хоррор на 12 секунд"), engine)
        self.assertEqual((status, body), (502, {"error": "Локальный Ollama недоступен"}))
        engine.request.assert_called_once_with("/api/tags")

    def test_invalid_duration_does_not_use_model(self):
        engine = Mock()
        status, body = film_response(request("Хоррор на 61 секунду"), engine)
        self.assertEqual(status, 422)
        self.assertIn("от 10 до 60", body["error"])
        engine.request.assert_not_called()

    def test_truncated_json_returns_bad_request(self):
        status, body = film_response(b'{"prompt":', None)
        self.assertEqual((status, body), (400, {"error": "Ожидается корректный JSON в UTF-8."}))

    def test_numeric_prompt_returns_bad_request(self):
        status, body = film_response(b'{"prompt":12}', None)
        self.assertEqual(status, 400)
        self.assertIn("строковым полем prompt", body["error"])

    def test_blank_prompt_returns_semantic_error(self):
        status, body = film_response(request("   "), None)
        self.assertEqual(status, 422)
        self.assertIn("Введите промпт", body["error"])

    def test_implicit_duration_is_forty_seconds(self):
        self.assertEqual(film_duration("Пустой коридор"), 40)

    def test_non_divisible_frame_budget_is_preserved(self):
        plan = validate_film(story(), 11, "illustrated")
        self.assertEqual([scene["frames"] for scene in plan["scenes"]], [91, 92, 92])
