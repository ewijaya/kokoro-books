import hashlib
import json
import os

import numpy as np
import pytest

from kokoro_books import audio, studio
from kokoro_books.profiles import profile


def test_profiles(tmp_path):
    for f in studio.PROFILES.glob("*.toml"):
        assert profile(f.stem)["id"] == f.stem
    bad = tmp_path / "test.toml"
    bad.write_text(
        (studio.PROFILES / "heart.toml")
        .read_text()
        .replace("af_heart = 1.0", "af_heart = 0.9")
    )
    with pytest.raises(ValueError):
        profile(str(bad))


def test_cache(tmp_path):
    f = tmp_path / "item"
    data = np.ones(10, dtype="<f4").tobytes()
    studio.atomic(f, hashlib.sha256(data).digest() + data)
    assert len(studio.cached(f)) == 10
    f.write_bytes(f.read_bytes()[:-1])
    with pytest.raises(ValueError):
        studio.cached(f)


def test_split():
    s = "Listen. " * 26 + "Dr. Finch arrived and rang the bell."
    parts = list(studio.chunks(s))
    assert (
        " ".join(parts) == s
        and max(map(len, parts)) <= 220
        and not parts[0].endswith("Dr.")
    )


def test_keys(tmp_path, monkeypatch):
    monkeypatch.setattr(studio, "HOME", tmp_path)
    p = profile("heart")

    def keys(first):
        f = studio.plan(({}, [("One", [first, "Night fell."])], None), p)
        return [
            x["key"]
            for x in json.loads((f / "manifest.json").read_bytes())["chapters"][0][
                "parts"
            ]
        ]

    a, b = keys("A"), keys("B")
    assert a[0] != b[0] and a[1] == b[1]
    p["speed"] = 0.97
    assert keys("A")[1] != a[1]


@pytest.mark.parametrize("a", [[], [0], [np.nan], [np.inf]])
def test_invalid_audio(a):
    with pytest.raises(ValueError):
        studio.check(np.array(a), {}, 1)


@pytest.mark.skipif(
    not os.getenv("KOKORO_TEST_MODEL"), reason="requires installed models"
)
def test_roundtrip(monkeypatch, tmp_path):
    for module in (studio, audio):
        monkeypatch.setattr(module, "HOME", tmp_path)
    f = studio.plan(
        (
            {"title": "Small Hours"},
            [("One #1", ["The bell rang."]), ("Two", ["Day broke."])],
            None,
        ),
        profile("heart"),
    )
    j = json.loads((f / "manifest.json").read_bytes())
    studio.render(f, j)
    next((tmp_path / "cache").iterdir()).write_bytes(b"broken")
    studio.render(f, j)
    assert j["new_audio"] > 0
    studio.render(f, j)
    assert j["new_audio"] == 0
    audio.package(f, j)
    assert len(audio.verify(f / "book.m4b", j)["chapters"]) == 2
