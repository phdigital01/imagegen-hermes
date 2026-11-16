"""Every AI rewrite is checked before the user sees it, retried once, and otherwise refused with the reason."""
import json

import pytest

from imagegen_engine import llm_service
from imagegen_engine.errors import LLM_REWRITE_REJECTED, ImageGenError
from imagegen_engine.prompt_check import check_rewrite, clean_rewrite


@pytest.mark.parametrize("original, result, style, expected", [
    ('A neon sign that reads "OPEN 24H"', 'A wet brick wall at night with a neon sign reading "OPEN 24H"', "", []),
    ('A neon sign that reads "OPEN 24H"', "A wet brick wall at night with a neon sign reading OPEN 24 HOURS", "", ["text the image"]),
    ("A red scooter, no text, no logos", "A red vintage scooter in a bright studio, without text or logos", "", []),
    ("A red scooter, no text, no logos", "A red vintage scooter in a bright studio, clean label", "", ["negation"]),
    ("Um gato no telhado ao pôr do sol", "An orange cat on a tiled roof at sunset", "", []),
    ("Um gato sem coleira", "An orange cat resting on a windowsill", "", ["negation"]),
    ("A cozy cabin", "A cozy cabin in the snow, soft watercolor washes", "Aquarela", []),
    ("A cozy cabin", "A cozy cabin in the snow, shot on a 35mm lens, watercolor", "Aquarela", ["photography terms"]),
    ("A cozy cabin", "A cozy cabin in the snow at dusk", "Aquarela", ["style"]),
    # Translation off: the rewrite stays in the user's language and names the style there.
    ("Um gato numa janela, aquarela suave", "Pintura em aquarela suave de um gato laranja numa janela", "Aquarela", []),
    ("A cozy cabin", "Here is your prompt: a cozy cabin", "", ["markdown"]),
    ("A cozy cabin", "- a cozy cabin\n- snow", "", ["markdown"]),
    ("A cozy cabin", "A cozy cabin in the snow --ar 16:9", "", ["Midjourney"]),
])
def test_check_rewrite(original, result, style, expected):
    problems = check_rewrite(original, result, style=style)
    assert len(problems) == len(expected), problems
    for problem, word in zip(problems, expected):
        assert word in problem


def test_clean_rewrite_removes_harmless_wrapping():
    assert clean_rewrite('Prompt: "A cozy cabin in the snow"') == "A cozy cabin in the snow"


def _answers(monkeypatch, *answers):
    calls = []

    def fake(system, user):
        calls.append(user)
        return answers[len(calls) - 1]

    monkeypatch.setattr(llm_service, "_llm_call", fake)
    return calls


def test_optimize_retries_once_with_the_reason(monkeypatch):
    calls = _answers(monkeypatch, 'A sign that reads "OPEN"', 'A glowing neon sign that reads "OPEN 24H" on brick')
    result = llm_service.llm_optimize_prompt('A neon sign that reads "OPEN 24H"', tool_target="gpt-image-2")
    assert result == 'A glowing neon sign that reads "OPEN 24H" on brick'
    assert len(calls) == 2 and "OPEN 24H" in calls[1] and "rejected because" in calls[1]


def test_optimize_refuses_after_two_bad_answers(monkeypatch):
    _answers(monkeypatch, "A cabin, 50mm lens", "A cabin, 85mm lens")
    with pytest.raises(ImageGenError) as caught:
        llm_service.llm_optimize_prompt("A cozy cabin", style="Aquarela")
    assert caught.value.code == LLM_REWRITE_REJECTED
    assert "watercolor" in caught.value.params["detail"]


def test_optimize_rules_never_ask_for_photography(monkeypatch):
    seen = {}

    def fake(system, user):
        seen["system"] = system
        return "A cozy cabin in the snow, soft watercolor washes"

    monkeypatch.setattr(llm_service, "_llm_call", fake)
    llm_service.llm_optimize_prompt("A cozy cabin", tool_target="fal-ai/flux-2-pro", style="Aquarela")
    assert "photorealistic renderer" not in seen["system"] and "--ar" not in seen["system"].replace("such as --ar", "")
    assert "Do not force photography" in seen["system"]


def test_direction_checks_the_rewrite_against_the_description(monkeypatch):
    options = {"style": ["Aquarela", "Anime"], "format": ["1:1", "16:9"]}
    bad = json.dumps({"prompt": "A knight, no dragon", "direction": {"style": "Anime"}})
    good = json.dumps({"prompt": "A knight facing a dragon, anime style", "direction": {"style": "Anime", "format": "16:9"}})
    calls = _answers(monkeypatch, bad, good)
    out = llm_service.suggest_direction("A knight fighting a dragon", "A knight fighting a dragon", "gpt-image-2", options, {})
    assert out == {"result": "A knight facing a dragon, anime style", "direction": {"style": "Anime", "format": "16:9"}}
    assert "anime" in calls[1]


def test_refine_may_remove_what_the_change_asks_for(monkeypatch):
    _answers(monkeypatch, "A red scooter in a studio with a small logo on the side")
    out = llm_service.llm_refine_prompt("A red scooter in a studio, no logos", "drop the no-logos part and add a small logo")
    assert "logo" in out
