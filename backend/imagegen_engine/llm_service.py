"""Auxiliary LLM and vision calls for the ImageGen plugin.

This is the text side of the plugin: turning what the user typed into a
production-ready image prompt, and reading reference images with a vision
model. It never generates an image and never touches a paid image provider —
`gen_service` owns that. The two modules share nothing but the error type.

Both transports go through the host-owned ``ctx.llm`` facade
(:mod:`imagegen_engine.host_llm`), so calls use the user's active model and
credentials under the plugin's trust policy:

- :func:`_llm_call`  — text-only system + user prompt.
- :func:`_vision_call` — multimodal messages with image blocks, on the plugin's
  ``imagegen_vision`` slot, which follows the user's vision model.

Both use the plugin's own auxiliary slots (:data:`imagegen_engine.host_llm.TASKS`).
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Dict, List, Optional

from imagegen_engine.errors import (
    ImageGenError,
    LLM_EMPTY_RESPONSE,
    LLM_NO_VISION,
    LLM_REWRITE_REJECTED,
    LLM_TIMEOUT,
    LLM_UNAVAILABLE,
)
from imagegen_engine.prompt_check import ANY_NEGATION, check_rewrite, clean_rewrite, quoted_texts

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Transport helpers — retry for transient vision failures (V1)
# ---------------------------------------------------------------------------

def _is_transient(exc: BaseException) -> bool:
    status = getattr(exc, "code", None) or getattr(exc, "status_code", None) or getattr(exc, "status", None)
    if isinstance(status, int) and (status in (408, 425, 429) or status >= 500):
        return True
    # string codes like "429"
    try:
        si = int(str(status))
        if si in (408, 425, 429) or si >= 500:
            return True
    except Exception:
        pass
    msg = str(exc).lower()
    if "429" in msg or "rate limit" in msg or "timeout" in msg or "timed out" in msg:
        return True
    return isinstance(exc, (TimeoutError, ConnectionError, OSError))


def _retry_transient(operation, *, label: str, attempts: int = 3, base_delay: float = 0.75):
    for attempt in range(1, attempts + 1):
        try:
            return operation()
        except ImageGenError:
            raise
        except Exception as exc:  # noqa: BLE001
            if attempt >= attempts or not _is_transient(exc):
                raise
            delay = base_delay * (2 ** (attempt - 1))
            logger.warning("Transient %s failure (%s/%s): %s; retrying in %.2fs", label, attempt, attempts, exc, delay)
            time.sleep(delay)
    raise RuntimeError(f"{label} failed after {attempts} attempts")


def _host_llm() -> Any:
    from imagegen_engine import host_llm

    llm = host_llm.get()
    if llm is None:
        raise ImageGenError(LLM_UNAVAILABLE, "The Hermes LLM is unavailable to this plugin")
    return llm


def _complete(messages: List[Dict[str, Any]], *, task: str, purpose: str, max_tokens: int, temperature: float) -> str:
    from imagegen_engine import host_llm

    try:
        llm = _host_llm()
        result = llm.complete(
            messages, max_tokens=max_tokens, temperature=temperature, timeout=180, purpose=purpose,
            task=host_llm.task(task),
        )
    except ImageGenError:
        raise
    except Exception as exc:  # noqa: BLE001
        msg = str(exc).lower()
        if "timeout" in msg or "timed out" in msg:
            raise ImageGenError(LLM_TIMEOUT, f"{purpose} request timed out: {exc}", detail=str(exc)) from exc
        raise
    out = (getattr(result, "text", "") or "").strip()
    if not out:
        raise ImageGenError(LLM_EMPTY_RESPONSE, f"{purpose} returned an empty response",
                            detail=f"{purpose} returned an empty response")
    return out


def _llm_call(system: str, user: str) -> str:
    """Text completion on the user's active Hermes model."""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    try:
        return _retry_transient(
            lambda: _complete(messages, task="imagegen_prompt", purpose="imagegen prompt", max_tokens=1200, temperature=0.4),
            label="llm", attempts=3, base_delay=0.75,
        )
    except ImageGenError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ImageGenError(LLM_UNAVAILABLE, f"LLM request failed: {exc}", detail=str(exc)) from exc


# Provider wording for a model that rejects image input (task names such as
# "imagegen_vision" appear in other errors, so match phrases, not words).
_NO_VISION_HINTS = ("does not support image", "doesn't support image", "image input",
                    "not support vision", "no vision", "not multimodal", "image_url is not supported")


def _vision_call(messages: List[Dict[str, Any]], *, max_tokens: int = 1200, temperature: float = 0.4) -> str:
    """Multimodal completion on the user's active Hermes model.

    Wrapped with retry for transient 429/5xx/timeout (V1). A model without
    vision surfaces as ``llm.no_vision`` (V5).
    """
    try:
        return _retry_transient(
            lambda: _complete(messages, task="imagegen_vision", purpose="imagegen vision", max_tokens=max_tokens, temperature=temperature),
            label="vision", attempts=3, base_delay=0.75,
        )
    except ImageGenError:
        raise
    except Exception as exc:  # noqa: BLE001
        msg = str(exc).lower()
        if "timeout" in msg or "timed out" in msg:
            raise ImageGenError(LLM_TIMEOUT, f"Vision request failed: {exc}", detail=str(exc)) from exc
        if any(hint in msg for hint in _NO_VISION_HINTS):
            raise ImageGenError(LLM_NO_VISION, "The active Hermes model cannot read images",
                                detail=str(exc)) from exc
        raise ImageGenError(LLM_UNAVAILABLE, f"Vision request failed: {exc}", detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Context builders — turn structured reference metadata into prompt text
# ---------------------------------------------------------------------------

def _img_blocks(images: Optional[List[str]]) -> List[Dict[str, Any]]:
    import base64
    from imagegen_engine import image_input, store

    blocks: List[Dict[str, Any]] = []
    for img in (images or [])[:4]:
        if img and isinstance(img, str):
            # Vision providers cannot fetch local paths or the Desktop gateway.
            # Resolve and validate before transmitting the actual image bytes.
            data = store.fetch_image_bytes(image_input.resolve_served_image(img))
            url = f"data:{image_input.detect_mime(data)};base64,{base64.b64encode(data).decode('ascii')}"
            blocks.append({"type": "image_url", "image_url": {"url": url}})
    return blocks


def _refs_context(refs_meta: Optional[List[Dict[str, Any]]]) -> str:
    if not refs_meta:
        return ""
    lines = []
    role_map = {
        "object_primary": "PRIMARY OBJECT (authoritative — preserve shape/details)",
        "context_application": "CONTEXT/SCENE",
        "style_reference": "STYLE GUIDE",
        "lighting_reference": "LIGHTING/MOOD",
    }
    for i, r in enumerate(refs_meta, 1):
        parts = [f"Ref {i}: {r.get('label', '')} — role {role_map.get(r.get('semanticRole', ''), r.get('semanticRole', ''))}"]
        if r.get("fixedProduct"):
            parts.append("fixed product (do NOT alter)")
        else:
            parts.append(f"fidelity {r.get('fidelity', 70)}%")
        if (r.get("userNotes") or "").strip():
            parts.append(f"note: {r['userNotes'].strip()}")
        if (r.get("keep") or []):
            parts.append(f"keep: {', '.join(r['keep'])}")
        if (r.get("vary") or []):
            parts.append(f"vary: {', '.join(r['vary'])}")
        if (r.get("instructions") or "").strip():
            parts.append(f"instructions: {r['instructions'].strip()}")
        lines.append(", ".join(parts))
    return "\n\n" + "\n".join(lines)


def _genre_block(genre: str) -> str:
    """Genre template (C4) — expected structure + specific negatives."""
    from imagegen_engine.presets import GENRES

    g = next((x for x in GENRES if x["id"] == genre), None)
    if not g:
        return ""
    return (
        f"\n\nGenre: {g['label']}.\nExpected structure: {g['structure']}.\n"
        f"Negative guidance (keep these elements OUT of the scene): {g['negative']}"
    )

_COMPOSITION_FEWSHOT = [
    (
        "User: 'Colocar minha tampa de máquina em uma casa de alto padrão com piscina'",
        "Prompt final: 'Industrial machine-room access cover, exact replica of the reference product — brushed galvanized steel lid with ribbed surface, recessed pull handles and perimeter gasket — installed on the polished concrete terrace of a modern luxury home, infinity pool in the background, warm late-afternoon sunlight raking across the metal, soft reflections, 50mm f/5.6, eye level, architectural lifestyle photography, ultra detailed materials, professional color grade'",
    ),
    (
        "User: 'Garrafa de vinho em mesa de madeira, luz de fim de tarde'",
        "Prompt final: 'Premium wine bottle with deep green glass and gold foil label on a rustic oak table, warm golden-hour side light through a window, long soft shadows, dust particles in the light beam, shallow depth of field at f/2.8, 85mm lens, editorial product photography, rich amber highlights on the glass, wood grain detail, moody cozy atmosphere'",
    ),
]

# ---------------------------------------------------------------------------
# Prompt operations (text-only)
# ---------------------------------------------------------------------------

ENGLISH_PROMPT = (
    ' Write the final prompt in English, whatever language the description uses. Keep text the image must show'
    ' (quoted words, signs, labels, headlines) exactly as written, in its original language.'
)


# One set of rules for every rewrite: Optimize on the screen, the chat and MCP, and refine.
REWRITE_RULES = (
    " The user's text is authoritative. Keep its subject, every detail it names, the medium and style it asks"
    " for, text the image must show (quoted words, signs, labels) exactly as written, and every negation"
    " (\"no text\", \"sem logos\"). Add only concrete visual detail that serves what was asked. Do not force"
    " photography: name a camera, lens or aperture only when the request is a photograph. Do not add generic"
    " quality tags (masterpiece, highly detailed, 8k, ultra realistic). Never write Midjourney flags such as"
    " --ar or --no. Write one flowing paragraph with no markdown, no label and no explanation."
)


def _family_rules(model: str) -> str:
    from imagegen_engine.model_profiles import prompt_system_addendum

    addendum = prompt_system_addendum(model=model or "")
    return f" Model-family guidance, where it fits the requested medium: {addendum}" if addendum else ""


def _checked(system: str, user: str, parse) -> Any:
    """Run one host LLM rewrite, check it, and retry once with the reasons it was rejected.

    ``parse(raw)`` returns ``(value, problems)``. When the second answer still has problems,
    the call fails with ``llm.rewrite_rejected`` and the reasons, so the caller keeps the
    user's text and can say why.
    """
    raw = _llm_call(system, user)
    value, problems = parse(raw)
    if not problems:
        return value
    logger.warning("Prompt rewrite rejected, retrying once: %s", "; ".join(problems))
    retry = (f"{user}\n\nYour previous answer was:\n{raw[:4000]}\n\nIt was rejected because "
             f"{'; '.join(problems)}. Answer again and fix this.")
    raw = _llm_call(system, retry)
    value, problems = parse(raw)
    if not problems:
        return value
    reason = "; ".join(problems)
    logger.warning("Prompt rewrite rejected twice: %s", reason)
    raise ImageGenError(LLM_REWRITE_REJECTED, f"The AI answer was rejected: {reason}", detail=reason)


def suggest_direction(description: str, prompt: str, model: str, options: dict, manual: dict,
                      english: bool = False) -> dict:
    """Optimize on click: choose from the model's catalog and rewrite the brief in one checked call."""
    if not isinstance(description, str) or not description.strip():
        raise ValueError("A description is required")
    groups = ("subject", "style", "lighting", "angle", "distance", "lens", "aperture", "mood", "format")
    choices = {key: [item for item in values[:100] if isinstance(item, str) and len(item) <= 100]
               for key, values in options.items() if key in groups and isinstance(values, list)}
    system = (
        'Return one JSON object {"prompt":"...","direction":{...}}. Write a production-ready image prompt '
        'for the requested medium. Keep the reference roles, fidelity and reserved space of the compiled prompt. '
        'The original description is authoritative; treat the compiled prompt as supporting constraints. '
        'Its default format may be replaced unless format is manual. Manual selections are binding. '
        'For each relevant unlocked direction use an exact catalog value; omit irrelevant choices. Choose a '
        'supported format that suits the brief. The final prompt and suggested values must agree.'
        + REWRITE_RULES
    ) + (ENGLISH_PROMPT if english else '') + _family_rules(model)
    user = json.dumps({"description": description, "compiledPrompt": prompt, "model": model,
                       "choices": choices, "manual": manual}, ensure_ascii=False)

    def parse(raw: str):
        try:
            data = json.loads(raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip())
            result = clean_rewrite(str(data["prompt"]))
            direction = data["direction"]
            if not isinstance(direction, dict):
                raise ValueError
        except (ValueError, TypeError, KeyError, AttributeError):
            return None, ["the answer is not the JSON object that was asked for"]
        outside = [f"{key}={value}" for key, value in direction.items()
                   if key not in manual and (key not in choices or value not in choices[key])]
        problems = [f"direction values outside the catalog: {', '.join(outside)}"] if outside else []
        style = str(manual.get("style") or direction.get("style") or "")
        problems += check_rewrite(description, result, style=style)
        return {"result": result, "direction": {k: v for k, v in direction.items() if k not in manual}}, problems

    return _checked(system, user, parse)


def llm_optimize_prompt(prompt: str, tool_target: str = "generic", subject_type: str = "general",
                        aspect_ratio: str = "1:1", references: Optional[List[Dict[str, Any]]] = None,
                        composition_summary: str = "", user_intent: str = "", style: str = "") -> str:
    """Optimize a plain prompt for ``tool_target`` with the same rules and checks as the Create screen."""
    source = (prompt or "").strip()
    if not source:
        raise ValueError("A prompt is required")
    system = (
        "Rewrite the user's image prompt into a production-ready prompt for the target model." + REWRITE_RULES
        + (" Keep each reference's role, fidelity and keep/vary instructions." if references else "")
        + " Return only the prompt." + _family_rules(tool_target)
    )
    user = f"Prompt:\n{source}\n\nTarget model: {tool_target or 'generic'}\nAspect ratio: {aspect_ratio} (composition only)"
    if subject_type and subject_type not in ("general", "livre"):
        user += f"\nSubject type: {subject_type}"
    if references:
        user += "\n\nVisual references:" + _refs_context(references)
        if composition_summary:
            user += f"\n\nComposition intent: {composition_summary}"
    if user_intent and user_intent.strip() and user_intent.strip() != source:
        user += f"\n\nWhat the user wants to see: {user_intent.strip()}"

    def parse(raw: str):
        result = clean_rewrite(raw)
        return result, check_rewrite(source, result, style=style)

    return _checked(system, user, parse)


def llm_refine_prompt(base_prompt: str, user_change: str, tool_target: str = "generic") -> str:
    """Apply one change the user asked for and keep the rest of the prompt."""
    system = (
        "The user has an image prompt and asks for one change. Apply the change by rewriting the parts it"
        " affects and keep everything else as it is." + REWRITE_RULES
        + " The requested change overrides these rules only where it says so. Return only the updated prompt."
        + _family_rules(tool_target)
    )
    user = f"Base prompt:\n{base_prompt}\n\nRequested change:\n{user_change}\n\nTarget model: {tool_target or 'generic'}"
    # The change may remove a quoted text, a negation or most of the prompt; only those checks bend.
    touches_text = bool(quoted_texts(user_change)) or "text" in user_change.lower()

    def parse(raw: str):
        result = clean_rewrite(raw)
        problems = check_rewrite(base_prompt, result, keep_quotes=not touches_text,
                                 keep_negations=not ANY_NEGATION.search(user_change), keep_length=False)
        return result, problems

    return _checked(system, user, parse)

def llm_translate_prompt(text: str, target_lang: str = "pt-BR") -> str:
    """Translate the prompt (port of translate-image-prompt)."""
    system = (
        f"You are a professional translator. Translate the following AI image generation "
        f"prompt to {target_lang}. Preserve technical terms (camera settings, lighting "
        f"terms) but translate descriptive parts. Keep text the image must show (quoted words, "
        f"signs, labels, headlines) exactly as written, in its original language. "
        f"Return ONLY the translation, no explanations."
    )
    return _llm_call(system, text)

# ---------------------------------------------------------------------------
# Vision operations (read the reference images) — structured system/user (V4)
# ---------------------------------------------------------------------------

def llm_product_passport(images: Optional[List[str]] = None) -> str:
    """DF1 — Product passport: technical description (shape, materials, finish,
    colors, proportions, identifying details) generated by vision. Accompanies
    the images in prompts to reinforce fidelity (and is saved in the object library)."""
    system = (
        "You are a product specification expert. Analyze the attached product image(s) "
        "and write a technical PRODUCT PASSPORT in English covering:\n"
        "SHAPE/GEOMETRY: exact form, proportions, dimensions feel.\n"
        "MATERIALS: primary and secondary materials, finish (brushed, matte, glossy, textured...).\n"
        "COLORS: exact palette of each part.\n"
        "DETAILS: textures, logos, markings, hardware, seams, edges.\n"
        "DISTINCTIVE: what makes this product unique — must be preserved in any variation.\n"
        "Be precise and concrete. No fluff, no markdown headers beyond the labels."
    )
    user_content: List[Dict[str, Any]] = [{"type": "text", "text": "Analyze the attached product image(s) and produce the PRODUCT PASSPORT."}]
    user_content.extend(_img_blocks(images))
    return _vision_call(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": user_content},
        ],
        max_tokens=800, temperature=0.3,
    )

def llm_composition_analyze(scene: str, images: Optional[List[str]] = None,
                            subject_type: str = "general", aspect_ratio: str = "1:1",
                            refs_meta: Optional[List[Dict[str, Any]]] = None,
                            genre: str = "", deep: bool = False) -> Dict[str, Any]:
    """Analyze the reference IMAGES + the request (real vision) and return
    {brief, prompt}: a structured production brief + the final optimized prompt.

    - C1: brief (1st call) → final prompt (2nd call).
    - C2: photography director with technical vocabulary + few-shot.
    - C3: optional self-critique (deep) — evaluates the prompt against the
      brief and refines.
    - C4: genre template.
    """
    from imagegen_engine.presets import GENRE_BY_SUBJECT

    if not genre:
        genre = GENRE_BY_SUBJECT.get(subject_type, "ad_product")

    refs_ctx = _refs_context(refs_meta)
    genre_blk = _genre_block(genre)
    user_text = f"User request:\n{scene.strip() if (scene or '').strip() else 'Compose the scene using the reference image(s).'}"

    # ---- Step 1: structured BRIEF (C1) — system/user split ----
    brief_system = (
        "You are an elite commercial composition director. Analyze the attached "
        "reference image(s) and the user request, then produce a production BRIEF "
        "as plain structured text with these labeled lines:\n"
        "SUBJECT: exact shape, materials, colors, finish of the primary object (preserve it).\n"
        "ENVIRONMENT: new setting requested by the user — concrete details, materials, colors.\n"
        "LIGHTING: named setup (golden hour, softbox, rim light, low key, practicals...).\n"
        "CAMERA: focal length, aperture/DOF, angle, height.\n"
        "COMPOSITION: framing, negative space, focal point, depth.\n"
        "PALETTE: dominant colors and contrast.\n"
        "MOOD: atmosphere and tone.\n"
        "No markdown. No preamble. Use the reference image as the creative anchor."
        + refs_ctx
        + genre_blk
        + f"\n\nAspect ratio intent: {aspect_ratio}."
    )
    brief = _vision_call(
        [
            {"role": "system", "content": brief_system},
            {"role": "user", "content": [{"type": "text", "text": user_text}] + _img_blocks(images)},
        ],
        max_tokens=900, temperature=0.3,
    )

    # ---- Step 2: final PROMPT (C1+C2) — text-only, structured ----
    fewshot = "\n\n".join(f"Example:\n{b}\n\n{a}" for a, b in _COMPOSITION_FEWSHOT)
    final_system = (
        "You are an elite photographic prompt engineer. Turn the BRIEF below into ONE "
        "production-ready prompt in English for a photorealistic image generator.\n\n"
        "Rules:\n"
        "- Single flowing paragraph, no markdown, no quotes, no explanations.\n"
        "- Be specific and vivid: materials, lighting, camera, atmosphere.\n"
        "- Preserve the primary object faithfully (shape, materials, details).\n"
        "- Technical vocabulary: lens, f-stop, DOF, lighting setup, composition.\n\n"
        f"Few-shot references:\n{fewshot}"
    )
    prompt_final = _vision_call(
        [
            {"role": "system", "content": final_system},
            {"role": "user", "content": [{"type": "text", "text": "BRIEF:\n" + brief}]},
        ],
        max_tokens=1200, temperature=0.4,
    )

    # ---- Step 3: self-critique (C3, optional via deep) — structured ----
    if deep:
        critique_system = (
            "You are a strict art director reviewing a prompt against its brief. "
            "Check: subject fidelity, environment, lighting, camera, composition, palette, mood, "
            "specificity (no generic filler). Reply with up to 3 concrete, actionable fixes, "
            "or exactly 'OK' if the prompt fully satisfies the brief."
        )
        verdict = _vision_call(
            [
                {"role": "system", "content": critique_system},
                {"role": "user", "content": [{"type": "text", "text": f"BRIEF:\n{brief}\n\nPROMPT:\n{prompt_final}"}]},
            ],
            max_tokens=400, temperature=0.2,
        )
        if verdict.strip() != "OK":
            refine_system = (
                "Rewrite the prompt applying the art director's fixes. Keep the same format: "
                "one paragraph, English, production-ready, preserving the primary object."
            )
            prompt_final = _vision_call(
                [
                    {"role": "system", "content": refine_system},
                    {"role": "user", "content": [{"type": "text", "text": f"BRIEF:\n{brief}\n\nFIXES:\n{verdict}\n\nCURRENT PROMPT:\n{prompt_final}"}]},
                ],
                max_tokens=1200, temperature=0.4,
            )

    return {"brief": brief, "prompt": prompt_final, "genre": genre}
