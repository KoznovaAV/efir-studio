import contextlib
import http.client
from http.server import HTTPServer
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import Mock, patch

import numpy as np

from efir.__main__ import main
from efir.api import FilmHandler
from efir.cinema import generate_film, media_runtime
from efir.cinema_visual import frame, illustrated
from efir.project import EfirError, digest_file
from efir.store import open_project


def raw_story():
    return {"title": "Коридор", "scenes": [
        {"title": title, "speech": sentence, "camera": camera, "speaker": role,
         "voice_id": voice, "emotion": mood, "sound": sound}
        for title, sentence, camera, role, voice, mood, sound in (
            ("Пульт", "Сигнал идёт из закрытой комнаты.", "portrait", "operator", "ru_m5", "calm", "steps"),
            ("Рация", "Я слышу тебя за дверью.", "watch", "radio", "ru_m5", "uneasy", "radio"),
            ("Поворот", "Беги к лестнице пока свет горит.", "turn", "visitor", "ru_f2", "urgent", "impact"),
        )
    ]}


def local_engine():
    engine = Mock(model="qwen3:4b")
    engine.request.side_effect = [
        {"models": [{"name": engine.model, "size": 1}]},
        {"message": {"content": json.dumps(raw_story())}},
    ]
    return engine


class FilmHTTPTests(unittest.TestCase):
    def setUp(self):
        self.api = HTTPServer(("127.0.0.1", 0), FilmHandler)
        self.api.engine = local_engine()
        self.worker = Thread(target=self.api.serve_forever, kwargs={"poll_interval": .02})
        self.worker.start()
        self.addCleanup(self.api.server_close)
        self.addCleanup(self.worker.join)
        self.addCleanup(self.api.shutdown)

    def send(self, method, path, body=None, headers=None):
        client = http.client.HTTPConnection(*self.api.server_address, timeout=5)
        try:
            client.request(method, path, body, headers or {})
            response = client.getresponse()
            self.assertEqual(response.getheader("Content-Type"), "application/json; charset=utf-8")
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return response.status, json.loads(response.read())
        finally:
            client.close()

    def test_server_returns_health_and_a_plan(self):
        status, health = self.send("GET", "/api/health")
        self.assertEqual((status, health["service"], health["status"]), (200, "efir-studio", "ok"))
        status, plan = self.send("POST", "/api/film/plan", '{"prompt":"Хоррор на 10 секунд"}'.encode("utf-8"),
                                 {"Content-Type": "application/json"})
        self.assertEqual((status, plan["seconds"], len(plan["scenes"])), (200, 10, 3))

    def test_server_rejects_bad_routes_origins_and_bodies(self):
        path = "/api/film/plan"
        mime = {"Content-Type": "application/json"}
        checks = [
            ("GET", "/missing", None, {}, 404),
            ("GET", "/api/health", None, {"Host": "example.test:8765"}, 403),
            ("POST", path, None, {"Origin": "http://example.test"}, 403),
            ("POST", "/missing", "{}", mime, 404),
            ("POST", path, "{}", {}, 415),
            ("POST", path, None, {**mime, "Content-Length": "-1"}, 400),
            ("POST", path, None, {**mime, "Content-Length": "64001"}, 413),
            ("POST", path, '{"prompt":', mime, 400),
        ]
        for method, route, body, headers, expected in checks:
            with self.subTest(method=method, route=route, headers=headers):
                status, error = self.send(method, route, body, headers)
                self.assertEqual(status, expected)
                self.assertTrue(error["error"])
        self.api.engine.request.assert_not_called()

    def test_cli_starts_loopback_server_for_the_chosen_model(self):
        with patch("efir.api.HTTPServer") as server_type, contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(["serve-api", "--model", "demo:latest"]), 0)
        server_type.assert_called_once_with(("127.0.0.1", 8765), FilmHandler)
        server = server_type.return_value.__enter__.return_value
        self.assertEqual(server.engine.model, "demo:latest")
        server.serve_forever.assert_called_once_with()
        self.assertIn("127.0.0.1:8765", output.getvalue())


class FilmMediaTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.release = self.root / "tera"
        model = self.release / "models" / "vocoder.onnx"
        model.parent.mkdir(parents=True)
        model.touch()
        shutil.copyfile(Path(__file__).parent / "fixtures" / "teratts.py", self.release / "teratts.py")
        self.environment = {"EFIR_CINEMA_PYTHON": sys.executable, "EFIR_TERA_ROOT": str(self.release)}

    def test_generates_editable_project_with_synchronized_video_and_sound(self):
        stages = []
        with patch.dict(os.environ, self.environment):
            destination = generate_film(local_engine(), "Хоррор на 10 секунд", progress=stages.append,
                                        parent=self.root / "films")
        plan = json.loads((destination / "script.json").read_text(encoding="utf-8"))
        project = open_project(destination)
        self.assertEqual([scene.title for scene in project.scenes], ["Пульт", "Рация", "Поворот"])
        self.assertEqual(sum(scene.frames for scene in project.scenes), 250)
        self.assertTrue(project.background)
        self.assertTrue(all(scene.voice is not None and scene.visual for scene in project.scenes))
        self.assertTrue(plan["export"]["audio_verified"])
        self.assertGreaterEqual(min(plan["export"]["voice_correlation"]), .7)
        self.assertEqual(plan["export"]["sha256"], digest_file(destination / "film.mp4"))
        self.assertIn("Поворот", "\n".join(stages))
        self.assertIn("субтитры", "\n".join(stages))
        self.assertGreater((destination / "captions.ass").read_text(encoding="utf-8").count("Dialogue:"), 3)

    def test_failed_runtime_does_not_publish_partial_projects(self):
        self.release.joinpath("teratts.py").write_text("raise RuntimeError('test model failure')\n", encoding="utf-8")
        parent = self.root / "films"
        with patch.dict(os.environ, self.environment), self.assertRaisesRegex(EfirError, "test model failure"):
            generate_film(local_engine(), "Хоррор на 10 секунд", progress=lambda _message: None, parent=parent)
        self.assertEqual(list(parent.iterdir()), [])
        self.release.joinpath("models", "vocoder.onnx").unlink()
        with patch.dict(os.environ, self.environment), self.assertRaisesRegex(EfirError, "TeraTTSv2"):
            media_runtime()

    def test_camera_animation_and_lip_motion_are_visible_in_actual_frames(self):
        walk = frame(1, .2, 3)
        closer = frame(1, 1.8, 3)
        self.assertEqual(walk.shape, (640, 360, 3))
        self.assertGreater(np.mean(np.abs(walk.astype(float) - closer)), 3)
        self.assertFalse(frame(3, 2.98, 3).any())
        closed = illustrated(walk, .2, "visitor", "urgent", close=True, amplitude=0)
        opened = illustrated(walk, .2, "visitor", "urgent", close=True, amplitude=.19)
        self.assertGreater(np.count_nonzero(closed != opened), 100)
