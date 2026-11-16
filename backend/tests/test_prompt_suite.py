"""Fixed prompt suite: what the Create screen sends must stay what the person asked for.

Each case in ``prompt_suite/cases.json`` goes through ``POST /prompt/build`` the way the
screen calls it; the prompt the screen sends is ``formatted.prompt`` (or ``formatted``
when it is a string). Global rules apply to every case:

- the person's own text reaches the model verbatim, and alone when nothing was chosen;
- no Midjourney flags (``--ar``, ``--no``, ``--s``, ``--iw``, ``--guidance``) in the text;
- no Portuguese option label or value outside the person's own text;
- no generic quality tags the person did not write;
- no photography terms on a non-photographic style.
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any, Dict, Tuple

import pytest

from imagegen_engine import presets as P
from imagegen_engine.routes import llm as llm_routes

SUITE = json.loads((Path(__file__).parent / "prompt_suite" / "cases.json").read_text(encoding="utf-8"))
CASES = SUITE["cases"]
# The fields of DEFAULT_CONFIG in frontend/presets.ts that reach the builder.
SCREEN_DEFAULTS: Dict[str, Any] = SUITE["screen_defaults"]

FLAGS = re.compile(r"(?:^|\s)--(?:ar|no|s|iw|guidance)\b")
QUALITY_TAGS = ("highly detailed", "sharp focus", "professional photography", "masterpiece", "ultra realistic")
PHOTO_TERMS = re.compile(r"photo|\blens\b|\b\d+mm\b|\bf/\d|depth of field|bokeh", re.IGNORECASE)
# Option words that are spelled the same in English are not leaks.
SAME_IN_ENGLISH = {
    "Natural", "Editorial", "Surreal", "Anime", "Cyberpunk", "Pop Art", "Pixel Art", "3D Render", "Concept Art",
    "Metal", "Animal", "Studio", "Casual", "Formal", "Streetwear", "Streetstyle", "Haute Couture", "Resort",
    "Denim", "Golden Hour", "Blue Hour", "Snack", "Glitch", "Fractal", "Mood", "Close-up", "Material", "Neon",
}


def _portuguese_tokens() -> set[str]:
    words = {item["label"] for item in P.SUBJECT_TYPES} | set(P.VISUAL_STYLES) | set(P.MOOD_OPTIONS)
    for fields in P.STRUCTURED_FIELDS.values():
        for field in fields:
            words.add(field["label"])
            words.update(field.get("options") or [])
    words.add("referência")
    return {word for word in words if word not in SAME_IN_ENGLISH and len(word) >= 4}


PT_TOKENS = _portuguese_tokens()


def _send(case: Dict[str, Any]) -> Tuple[str, str]:
    given = case["config"]
    config = {**SCREEN_DEFAULTS, **given, "provider": case["provider"], "selectedModel": case["model"],
              "globalDirection": {**SCREEN_DEFAULTS["globalDirection"], **(given.get("globalDirection") or {})}}
    out = asyncio.run(llm_routes.prompt_build({"config": config}))
    formatted = out.get("formatted")
    if isinstance(formatted, dict):
        return str(formatted.get("prompt") or ""), str(formatted.get("negative_prompt") or "")
    return str(formatted or ""), ""


def _added(prompt: str, source: str) -> str:
    """The text the plugin added around the person's own words."""
    return prompt.replace(source, " ") if source else prompt


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_prompt_suite(case: Dict[str, Any]) -> None:
    prompt, negative = _send(case)
    source = case.get("verbatim_source") or case["config"].get("description", "")
    added = _added(prompt, source)
    problems = []

    if source and source not in prompt:
        problems.append("the person's text was changed")
    if case.get("exact") and prompt != source:
        problems.append(f"text was added to a request with no choices: {added.strip()!r}")
    if FLAGS.search(prompt):
        problems.append("Midjourney flags in the prompt")
    leaked = sorted(token for token in PT_TOKENS if re.search(rf"(?<!\w){re.escape(token)}(?!\w)", added, re.IGNORECASE))
    if leaked:
        problems.append(f"Portuguese option words: {leaked}")
    tags = [tag for tag in QUALITY_TAGS if tag in added.lower()]
    if tags:
        problems.append(f"generic quality tags: {tags}")
    if case.get("non_photo") and PHOTO_TERMS.search(added):
        problems.append(f"photography terms on a non-photographic style: {PHOTO_TERMS.findall(added)}")
    for expected in case.get("contains", []):
        if expected.lower() not in prompt.lower():
            problems.append(f"missing {expected!r}")
    for unexpected in case.get("not_contains", []):
        if unexpected.lower() in added.lower():
            problems.append(f"unexpected {unexpected!r}")
    kept = case.get("negative_kept")
    if kept and kept not in prompt and kept not in negative:
        problems.append("the person's negative prompt was dropped")

    assert not problems, f"{case['id']}: {'; '.join(problems)}\nprompt: {prompt}\nnegative: {negative}"
