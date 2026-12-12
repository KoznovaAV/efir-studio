"""Fixed inputs for the local TTS experiment."""

import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parent
DATA = json.loads((ROOT / "corpus.json").read_text(encoding="utf-8"))
ORIGINAL = json.loads((ROOT / DATA["baseline"]).read_text(encoding="utf-8"))
EXTENSION = {case["id"]: case for case in DATA["cases"]}
CASES = ORIGINAL | {key: case["text"] for key, case in EXTENSION.items()}
QUICK = ("T01", "H05", "H06", "D02", "D03", "P03", "P04", "P05")
MANUAL = tuple(key for key in EXTENSION if key.startswith("H")) + ("D01",)

# Reviewed expansions for this corpus, shared across engines. This is a fixture.
EXPANSIONS = {
    "33,3 МГц": "тридцать три целых три десятых мегагерца",
    "03:33": "три часа тридцать три минуты",
    "12,5 процента": "двенадцать целых пять десятых процента",
    "3,75": "трёх целых семидесяти пяти сотых",
    "2,5 процента": "двух целых пяти десятых процента",
    "−12,6 °C": "минус двенадцати целых шести десятых градуса Цельсия",
    "15:05": "пятнадцать часов пять минут",
    "28.11.2026": "двадцать восьмого ноября две тысячи двадцать шестого года",
    "1 января 2027 года": "первого января две тысячи двадцать седьмого года",
    "ВГТРК": "вэ гэ тэ эр ка", "HDMI": "эйч ди эм ай", "МЧС": "эм чэ эс",
    "USB": "ю эс би", "DJI": "ди джей ай", "SSD": "эс эс ди",
    "№ 47": "номер сорок семь", "1,25 км": "одна целая двадцать пять сотых километра",
    "45 921 рубль": "сорок пять тысяч девятьсот двадцать один рубль",
}
PATTERN = re.compile("|".join(map(re.escape, sorted(EXPANSIONS, key=len, reverse=True))))


def normalized(case):
    return PATTERN.sub(lambda match: EXPANSIONS[match.group()], CASES[case])


def overrides(case):
    if case == "D01":
        return {"Щербакова": "Щерба́кова", "Пшибышевский": "Пшибыше́вский", "Гордеева": "Горде́ева"}
    record = EXTENSION[case]
    return {record["token"]: record["stress"]}


def apply_overrides(text, corrections, *, remove_model_marks=False):
    for token, accented in corrections.items():
        marked = re.sub(r"(.)\u0301", r"+\1", accented)
        spelling = r"\+?" + r"\+?".join(map(re.escape, token)) if remove_model_marks else re.escape(token)
        text, count = re.subn(r"(?<!\w)" + spelling + r"(?!\w)", lambda _: marked, text)
        if count != 1:
            raise ValueError(f"Expected exactly one token to override: {token}")
    return text
