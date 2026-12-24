import math
import re
import tomllib
from pathlib import Path

import numpy as np

from .studio import MODELS, PROFILES


def profile(name: str) -> dict:
    path = Path(name) if name.endswith(".toml") else PROFILES / (name + ".toml")
    p = tomllib.loads(path.read_text(encoding="utf8"))
    strings = "id name description language accent status".split()
    pauses = "sentence_ms paragraph_ms chapter_ms".split()
    required = set(strings + pauses + ["voices", "speed", "genres"])
    if set(p) - {"dictionary"} != required or not all(
        isinstance(p[k], str) and p[k].strip() for k in strings
    ):
        raise ValueError("Check profile fields against the stock TOML")
    if (
        not re.fullmatch("[a-z][a-z0-9_-]*", p["id"])
        or p["status"] not in ("experimental", "tested")
        or p["language"] not in ("en-us", "en-gb")
    ):
        raise ValueError("Invalid profile ID, status or language")
    if not isinstance(p["genres"], list) or not all(
        isinstance(g, str) for g in p["genres"]
    ):
        raise ValueError("Expected genre list")
    if (
        any(type(p[k]) is not int or not 0 <= p[k] <= 10000 for k in pauses)
        or type(p["speed"]) not in (int, float)
        or not 0.5 <= p["speed"] <= 2
    ):
        raise ValueError("Invalid pauses or speed")
    voices = p["voices"]
    if (
        not isinstance(voices, dict)
        or not all(
            re.fullmatch("[ab][fm]_[a-z]+", v) and type(w) in (float, int) and w > 0
            for v, w in voices.items()
        )
        or not math.isclose(sum(voices.values()), 1)
    ):
        raise ValueError("English voice weights must be positive and sum to 1")
    d = p.get("dictionary", {})
    if not isinstance(d, dict) or any(
        not k.strip() or not isinstance(v, str) or not v.strip() for k, v in d.items()
    ):
        raise ValueError("Expected nonempty pronunciations")
    return p


def available():
    with np.load(MODELS / "voices-v1.0.bin") as library:
        return library.files
