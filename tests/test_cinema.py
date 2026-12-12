from copy import deepcopy
import json
import unittest
from unittest.mock import Mock

from efir.cinema import apply_voice_preference, film_duration, plan_film, validate_film
from efir.project import EfirError


class CinemaPlanTests(unittest.TestCase):
    def setUp(self):
        self.scene = {
            "title": "Вход", "speech": "Я слышу шаги.", "camera": "walk",
            "speaker": "operator", "voice_id": "ru_f2", "emotion": "uneasy", "sound": "steps",
        }
        self.story = {"title": "Запасной ход", "scenes": [deepcopy(self.scene) for _ in range(3)]}

    def test_story_frames_and_voice_selection(self):
        plan = validate_film(self.story, 16, "illustrated")
        self.assertEqual([scene["frames"] for scene in plan["scenes"]], [133, 133, 134])
        self.assertEqual(plan["scenes"][0]["voice_id"], "ru_f2")
        self.assertNotIn("frames", self.story["scenes"][0])

    def test_duration_limits_and_rejects_spoken_directions(self):
        self.assertEqual(film_duration("Вертикальный хоррор"), 40)
        self.assertEqual(film_duration("Ролик на 16 секунд"), 16)
        with self.assertRaisesRegex(EfirError, "от 10 до 60"):
            film_duration("Сделай на 90 секунд")
        for speech in ("Следующая сцена. Я слышу шаги.", "Диспетчер: там кто-то есть."):
            self.story["scenes"][0]["speech"] = speech
            with self.assertRaisesRegex(EfirError, "монтажная ремарка"):
                validate_film(self.story, 16, "illustrated")

    def test_local_planner_retries_invalid_json_and_unloads_model(self):
        engine = Mock(model="qwen3:4b")
        engine.request.side_effect = [
            {"models": [{"name": "qwen3:4b", "size": 100}]},
            {"message": {"content": "[1,2]"}},
            {"message": {"content": json.dumps(self.story)}},
        ]
        plan = plan_film(engine, "Сделай на 16 секунд в стиле камеры наблюдения")
        self.assertEqual(plan["profile"], "surveillance")
        self.assertEqual(plan["planner"], "qwen3:4b")
        self.assertEqual([call.args[0] for call in engine.request.call_args_list],
                         ["/api/tags", "/api/chat", "/api/chat"])
        self.assertEqual(engine.request.call_args.args[1]["keep_alive"], 0)

    def test_explicit_shared_voice_overrides_model_cast(self):
        story = validate_film(self.story, 16, "illustrated")
        story["scenes"][1].update(speaker="radio", voice_id="ru_m5")
        apply_voice_preference(story, "Диспетчер и его двойник говорят одним женским голосом.")
        self.assertEqual([scene["voice_id"] for scene in story["scenes"]], ["ru_f2"] * 3)
        apply_voice_preference(story, "Добавь мужской голос и женский голос для разных персонажей.")
        self.assertEqual([scene["voice_id"] for scene in story["scenes"]], ["ru_f2"] * 3)
