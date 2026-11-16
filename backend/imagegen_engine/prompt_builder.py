"""Prompt builder.

The person's own text is the prompt. The builder only appends English phrases
for choices the person made on screen (style, light, angle, framing, camera,
mood, subject details, clean zones, accent colors) and the role instructions of
attached references. It never adds quality tags, default lenses, automatic
negatives, aspect-ratio flags or words from the translated UI labels.

Two paths:
1. Confirmed composition (suggestedPrompt from the reference analysis) plus its reinforcements.
2. The person's description plus the phrases of their choices.

``format_for_tool`` serializes the person's negative prompt per model family
(``model_profiles.resolve_family``): a separate field where the family takes
one, otherwise an ``Avoid:`` sentence.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .presets import (
    ANGLE_PHRASES,
    FIELD_PHRASES,
    INTENSITY_MAP,
    MOOD_PHRASES,
    OPTION_PHRASES,
    STYLE_PHRASES,
    SUBJECT_DISTANCES,
    TONE_MAP,
)


# ---------------------------------------------------------------------------
# Family serialization
# ---------------------------------------------------------------------------

def _family_for_config(config: Dict[str, Any] | None, model_id: str = "", provider: str = "") -> Dict[str, Any]:
    from imagegen_engine.model_profiles import resolve_family

    cfg = config or {}
    prov = str(provider or cfg.get("provider") or cfg.get("selectedProvider") or "").strip()
    mod = str(model_id or cfg.get("model") or cfg.get("selectedModel") or cfg.get("toolTarget") or "").strip()
    return resolve_family(prov, mod)


def _serialize_by_family(prompt_body: str, negative: str, family: Dict[str, Any]) -> Dict[str, str]:
    """A separate negative field where the family takes one; otherwise the person's
    negative becomes an ``Avoid:`` sentence, because a typed negative is never dropped."""
    prompt_body, negative = prompt_body.strip(), negative.strip()
    if not negative or str(family.get("negative_mode") or "separate") == "separate":
        return {"prompt": prompt_body, "negative_prompt": negative}
    if "avoid:" in prompt_body.lower():
        return {"prompt": prompt_body, "negative_prompt": ""}
    return {"prompt": f"{prompt_body.rstrip(' ,;:.')}. Avoid: {negative}", "negative_prompt": ""}


# ---------------------------------------------------------------------------
# Public
# ---------------------------------------------------------------------------

def build_prompt(config: Dict[str, Any]) -> Dict[str, str]:
    """Build ``{prompt, negative_prompt}`` for the configured model family."""
    composed = _build_from_composition_intent(config)
    if composed is not None:
        body = composed
    else:
        effective = dict(config)
        intent = config.get("compositionIntent") or {}
        if not str(effective.get("description") or "").strip() and str(intent.get("userIntent") or "").strip():
            effective["description"] = intent["userIntent"].strip()
        body = _build_advanced_prompt(effective)

    negative = str(config.get("negativePrompt") or "")
    return _serialize_by_family(body, negative, _family_for_config(config))


def format_for_tool(base_prompt: Any, model_id: str = "", config: Dict[str, Any] | None = None, provider: str = "") -> Any:
    """Serialize a prompt for the target model: ``{prompt, negative_prompt}`` when the
    family takes a separate negative and one is present, otherwise the prompt string."""
    cfg = config or {}
    if isinstance(base_prompt, dict):
        prompt = str(base_prompt.get("prompt") or "")
        negative = str(base_prompt.get("negative_prompt") or "")
    else:
        prompt = str(base_prompt or "")
        negative = str(cfg.get("negativePrompt") or "")
    out = _serialize_by_family(prompt, negative, _family_for_config(cfg, model_id, provider))
    return out if out["negative_prompt"] else out["prompt"]


# ---------------------------------------------------------------------------
# Choice phrases
# ---------------------------------------------------------------------------

def _join(parts: List[str]) -> str:
    """Join the person's text and phrases with commas, without doubling punctuation."""
    out = ""
    for part in (str(p).strip() for p in parts):
        if not part:
            continue
        if not out:
            out = part
        elif part.startswith("[") or out.endswith("]"):
            # Bracketed reference instructions read as their own sentences.
            out = f"{out} {part}" if out.endswith((".", "!", "?", "]")) else f"{out}. {part}"
        else:
            out = f"{out} {part}" if out.endswith((".", "!", "?", ",", ";", ":")) else f"{out}, {part}"
    return out


def _option(value: Any) -> str:
    text = str(value or "").strip()
    return OPTION_PHRASES.get(text, text)


def _field_phrases(config: Dict[str, Any]) -> List[str]:
    """Subject detail fields; typed text stays as written, chips become their English phrase."""
    phrases: List[str] = []
    for key, value in (config.get("structuredFields") or {}).items():
        values = [_option(v) for v in value] if isinstance(value, list) else [str(value or "").strip()]
        values = [v for v in values if v]
        if values:
            phrases.append(FIELD_PHRASES.get(key, "{}").format(" and ".join(values)))
    return phrases


def _direction_phrases(config: Dict[str, Any]) -> List[str]:
    """Style, light, angle, framing, camera and mood, only as chosen."""
    gd = config.get("globalDirection") or {}
    phrases: List[str] = []
    if STYLE_PHRASES.get(gd.get("style") or ""):
        phrases.append(STYLE_PHRASES[gd["style"]])
    lighting = [str(item).strip().lower() for item in (gd.get("lighting") or []) if str(item).strip()]
    if lighting:
        phrases.append(f"{' and '.join(lighting)} lighting")
    if ANGLE_PHRASES.get(gd.get("angle") or ""):
        phrases.append(ANGLE_PHRASES[gd["angle"]])
    if gd.get("useReferenceAngle"):
        phrases.append("matching the reference camera angle")
    dist = next((d for d in SUBJECT_DISTANCES if d["value"] == config.get("subjectDistance")), None)
    if dist:
        phrases.append(dist["prompt_phrase"])
    if gd.get("lens"):
        phrases.append(f"shot on a {gd['lens']} lens")
    if gd.get("aperture"):
        phrases.append(f"at {gd['aperture']}")
    if MOOD_PHRASES.get(config.get("mood") or ""):
        phrases.append(MOOD_PHRASES[config["mood"]])
    return phrases


def _clean_zone_sentence(config: Dict[str, Any]) -> str:
    cz = config.get("cleanZones") or {}
    zones = [str(zone) for zone in (cz.get("zones") or []) if str(zone).strip()]
    if not cz.get("enabled") or not zones:
        return ""
    intensity = INTENSITY_MAP.get(str(cz.get("intensity") or ""), "completely clean and empty")
    tone = TONE_MAP.get(str(cz.get("tone") or ""), "")
    area = "area" if len(zones) == 1 else "areas"
    phrase = f"leave the {', '.join(zones)} {area} {intensity} for text"
    return f"{phrase}, in a {tone} tone" if tone else phrase


def _palette_phrase(config: Dict[str, Any]) -> str:
    colors = [str(value) for value in (config.get("colorAccents") or []) if isinstance(value, str)]
    return f"accent color palette: {', '.join(colors)}" if colors and config.get("colorAccentsEnabled") is not False else ""


# ---------------------------------------------------------------------------
# References
# ---------------------------------------------------------------------------

def _refs_with_image(config: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return refs that have an image (hasImage/imageDataUrl/localPath/url) or text instructions.

    After frontend refsToMeta, imageDataUrl is stripped to hasImage+localPath/url.
    The builder must not require imageDataUrl.
    """
    out: List[Dict[str, Any]] = []
    for r in config.get("referencesV4", []) or []:
        if not isinstance(r, dict):
            continue
        if r.get("hasImage") or r.get("imageDataUrl") or r.get("localPath") or r.get("url") or (r.get("instructions") or "").strip():
            out.append(r)
    return out

def _reference_instruction(ref: Dict[str, Any], index: int = 1) -> str:
    role = ref.get("semanticRole", "")
    label = ref.get("label") or str(index)
    ref_parts: List[str] = []
    if role == "object_primary":
        ref_parts.append(f'Use Reference "{label}" as the PRIMARY OBJECT with authoritative visual fidelity.')
        ref_parts.append("Preserve its exact design, shape, material, and proportions.")
        if ref.get("userNotes"):
            ref_parts.append(f"User note: {ref['userNotes']}")
    elif role == "context_application":
        ref_parts.append(f'Use Reference "{label}" ONLY for CONTEXT: position, scale, scene integration, and environment.')
        ref_parts.append("Ignore any objects in this reference that resemble the primary subject — replace them with the primary object.")
        if ref.get("userNotes"):
            ref_parts.append(f"User note: {ref['userNotes']}")
    elif role == "style_reference":
        ref_parts.append(f'Use Reference "{label}" as STYLE guide only: visual language, color palette, rendering approach, artistic technique.')
        if ref.get("userNotes"):
            ref_parts.append(f"User note: {ref['userNotes']}")
    elif role == "lighting_reference":
        ref_parts.append(f'Use Reference "{label}" for LIGHTING and MOOD guidance only: light direction, intensity, color temperature, atmosphere.')
        if ref.get("userNotes"):
            ref_parts.append(f"User note: {ref['userNotes']}")
    else:
        if ref.get("purposes"):
            ref_parts.append(f"use for: {', '.join(ref['purposes'])}")
        if ref.get("fixedProduct"):
            ref_parts.append("fixed product (95% fidelity)")
        else:
            ref_parts.append(f"fidelity: {ref.get('fidelity', 70)}%")
        if ref.get("keep"):
            ref_parts.append(f"keep: {', '.join(ref['keep'])}")
        if ref.get("vary"):
            ref_parts.append(f"vary: {', '.join(ref['vary'])}")
        if (ref.get("instructions") or "").strip():
            ref_parts.append(f"instructions: {ref['instructions'].strip()}")
        weights = ref.get("granularWeights") or {}
        wp = []
        if weights.get("colors", 70) != 70:
            wp.append(f"colors {weights['colors']}%")
        if weights.get("lighting", 70) != 70:
            wp.append(f"lighting {weights['lighting']}%")
        if weights.get("composition", 70) != 70:
            wp.append(f"composition {weights['composition']}%")
        if weights.get("textures", 70) != 70:
            wp.append(f"textures {weights['textures']}%")
        if wp:
            ref_parts.append(f"weights: {', '.join(wp)}")
    if role in ("object_primary", "context_application", "style_reference", "lighting_reference"):
        if ref.get("keep"):
            ref_parts.append(f"Preserve within this role: {', '.join(ref['keep'])}.")
        if ref.get("vary"):
            ref_parts.append(f"Allow variation in: {', '.join(ref['vary'])}.")
        if ref.get("fidelity") is not None:
            ref_parts.append(f"Requested fidelity priority: {ref['fidelity']}/100.")
        if (ref.get("instructions") or "").strip():
            ref_parts.append(ref["instructions"].strip())
        weights = ref.get("granularWeights") or {}
        if weights:
            ref_parts.append("Visual priorities: " + ", ".join(f"{key} {value}/100" for key, value in weights.items()) + ".")
    if ref_parts:
        return f"[Reference {label}: {' '.join(ref_parts)}]"
    return ""

def _reference_phrases(config: Dict[str, Any]) -> List[str]:
    refs = _refs_with_image(config)
    if not refs:
        return []
    parts = [
        "[IMPORTANT: Use reference images only as guidance. Generate a new original image. "
        "Do NOT do cut-and-paste collage. Do NOT paste subjects into another scene. "
        "Avoid a composited overlay look. Keep lighting and shadows coherent.]"
    ]
    parts.extend(instruction for instruction in (_reference_instruction(ref, i) for i, ref in enumerate(refs, 1)) if instruction)
    roles = {ref.get("semanticRole") for ref in refs}
    if {"object_primary", "context_application"} <= roles:
        parts.append(
            "[SUBSTITUTION RULE: If the context reference contains an object similar to the "
            "primary object, IGNORE the context object and REPLACE it with the primary object. "
            "The primary object has absolute visual authority.]"
        )
    return parts


# ---------------------------------------------------------------------------
# Path 1: confirmed composition
# ---------------------------------------------------------------------------

def _build_from_composition_intent(config: Dict[str, Any]) -> Optional[str]:
    intent = config.get("compositionIntent") or {}
    if intent.get("status") != "confirmed" or not intent.get("suggestedPrompt"):
        return None

    composed: str = intent["suggestedPrompt"]
    refs = _refs_with_image(config)

    # Reference tokens (fallback if the analysis forgot them)
    if refs:
        missing = [i for i in range(1, len(refs) + 1) if f"[image {i}]" not in composed.lower()]
        if missing:
            interps = intent.get("interpretations") or []

            def _interpretation_role(index: int) -> str:
                return (interps[index - 1] if index - 1 < len(interps) else {}).get("role", "")

            role_labels = {
                "object_primary": "main subject/product",
                "context_application": "environment/scene",
                "style_reference": "style guide",
                "lighting_reference": "lighting reference",
            }
            mapping = ", ".join(
                f"[Image {i}] = {role_labels.get(_interpretation_role(i), 'reference')}" for i in missing
            )
            composed += f". Reference mapping: {mapping}"

    # Granular fidelity (keep/vary/weights)
    for index, ref in enumerate(refs, 1):
        instr = _reference_instruction(ref, index)
        if instr and instr not in composed:
            composed += f" {instr}"

    preserve = intent.get("preserveElements") or []
    modify = intent.get("modifyElements") or []
    if preserve and "preserve" not in composed.lower():
        composed += f". Preserve from original scene: {', '.join(preserve)}"
    if modify and "modify" not in composed.lower():
        composed += f". Modify: {'; '.join(modify)}"

    interps = intent.get("interpretations") or []
    primary = next((i for i in interps if i.get("role") == "object_primary"), None)
    if primary and primary.get("interactionPoints") and "interaction" not in composed.lower():
        composed += f". Physical integration: {'; '.join(primary['interactionPoints'])}"

    geometry = intent.get("objectGeometry") or {}
    if geometry.get("geometryKeywords"):
        missing_kw = [k for k in geometry["geometryKeywords"] if k.lower() not in composed.lower()]
        if missing_kw:
            composed += f", {', '.join(missing_kw)} form"

    mt = intent.get("materialTransition") or {}
    if mt.get("scenarioType") and mt["scenarioType"] != "none":
        has_terms = any(k.lower() in composed.lower() for k in (mt.get("transitionKeywords") or []))
        if not has_terms and mt.get("seamDescription"):
            composed += f". {mt['seamDescription']}"

    sa = intent.get("spatialAnchoring") or {}
    if sa.get("contactDescription"):
        surface = (sa.get("contactSurface") or "___never___").lower()
        if surface not in composed.lower():
            composed += f", {sa['contactDescription']}"

    phrases = [p for p in _direction_phrases(config) if p.lower() not in composed.lower()]
    composed = _join([composed, *phrases])

    # Clean zones are suppressed for complex scenes and architecture.
    if intent.get("sceneComplexity") != "complex" and config.get("subjectType") != "ambiente_arquitetura":
        composed = _join([composed, _clean_zone_sentence(config)])
    composed = _join([composed, _palette_phrase(config)])
    if refs:
        composed = _join([composed, "consistent perspective and lighting throughout, no visible compositing edges"])
    return composed


# ---------------------------------------------------------------------------
# Path 2: the person's description plus their choices
# ---------------------------------------------------------------------------

def _build_advanced_prompt(config: Dict[str, Any]) -> str:
    gd = config.get("globalDirection") or {}
    parts: List[str] = [str(config.get("description") or "").strip()]
    if config.get("subjectType") not in ("", None, "livre"):
        parts.extend(_field_phrases(config))
    parts.extend(_direction_phrases(config))
    if gd.get("fidelityMode") == "faithful":
        parts.append("exact faithful reproduction, high fidelity")
    elif gd.get("fidelityMode") == "creative":
        parts.append("creative reinterpretation, artistic freedom")
    parts.append(_clean_zone_sentence(config))
    parts.append(_palette_phrase(config))
    parts.extend(_reference_phrases(config))
    if str(config.get("overflowReferenceText") or "").strip():
        parts.append(f"[Text-only references: {config['overflowReferenceText'].strip()}]")
    return _join(parts)

