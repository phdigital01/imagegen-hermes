"""Checks an AI rewrite of an image prompt against the text it came from.

The Optimize, refine and direction rewrites all pass through :func:`check_rewrite`
before the user sees them. A rewrite fails when it drops or changes text the image must
show, loses a negation, adds markdown or an explanation, has an unreasonable length,
adds Midjourney flags, or contradicts the chosen style. :func:`clean_rewrite` removes
the harmless wrapping a model sometimes adds (surrounding quotes, a "Prompt:" label).
"""
from __future__ import annotations

import re
from typing import List

QUOTED = re.compile(r'"([^"\n]{1,200})"|“([^”\n]{1,200})”|«([^»\n]{1,200})»')
FLAGS = re.compile(r"(?:^|\s)--(?:ar|no|s|iw|guidance|v|style)\b")
MARKDOWN = re.compile(r"^\s*(?:#{1,6}\s|[-*•]\s|\d+[.)]\s)|\*\*|```|__", re.MULTILINE)
PREAMBLE = re.compile(r"^\s*(?:here(?:'s| is)|sure\b|certainly\b|of course\b|i (?:have|'ve)\b|this prompt\b)", re.IGNORECASE)
LABEL = re.compile(r"^\s*(?:optimized |final |improved |refined )?prompt\s*:\s*", re.IGNORECASE)
PHOTO_TERMS = re.compile(r"\b\d+\s?mm\b|\bf/\d|\blens\b|\bphotograph|\bphoto\b|\bbokeh\b|depth of field|\bdslr\b", re.IGNORECASE)
# Negation words per language. "no" is a negation in English and Spanish but "in the" in
# Portuguese, so the original's language decides which list applies to it.
NEGATIONS = {
    "en": r"\b(?:no|not|without|never|avoid|free of|none)\b",
    "pt": r"\b(?:sem|não|nunca|nenhum|nenhuma|jamais|evite|evitar|nada de|livre de)\b",
    "es": r"\b(?:sin|no|nunca|ningún|ninguna|ninguno|jamás|evita|evitar|nada de|libre de)\b",
    "zh": r"不要|没有|无|不|别",
}
ANY_NEGATION = re.compile("|".join(NEGATIONS.values()), re.IGNORECASE)
# English negations name the excluded thing right after them, so that word must stay.
NEGATED_EN = re.compile(r"\b(?:no|not|without|never|avoid|free of)\s+(?:any\s+|a\s+|an\s+|the\s+)?([a-z][a-z-]{2,})", re.IGNORECASE)
STOPWORDS = {
    "en": r"\b(?:the|a|an|with|of|and|on|in|at|is|for)\b",
    "pt": r"\b(?:um|uma|com|do|da|dos|das|em|na|nos|nas|para|que|não|ao)\b",
    "es": r"\b(?:un|una|con|del|el|los|las|en|para|que|y|al)\b",
}

# A marker the rewrite must keep for each style the user or the AI chose. The English marker comes
# first (it names the problem); the others cover a rewrite left in the user's language (pt, es, zh)
# when translation is off.
STYLE_MARKERS = {
    "Fotorrealista": ("photo", "foto", "摄影", "照片"), "Cinematográfico": ("cinematic", "film still", "cinemat", "电影"),
    "Ilustração Digital": ("illustration", "ilustra", "插画"), "3D Render": ("3d",),
    "Minimalista": ("minimal", "极简"), "Luxo": ("luxur", "luxo", "lujo", "奢华"), "Anime": ("anime", "动漫", "动画"),
    "Aquarela": ("watercolor", "watercolour", "aquarela", "acuarela", "水彩"),
    "Flat/Vetor": ("vector", "flat", "vetor", "矢量", "扁平"), "Pixel Art": ("pixel", "像素"),
    "Pintura a Óleo": ("oil paint", "óleo", "oleo", "油画"), "Cyberpunk": ("cyberpunk", "赛博朋克"),
    "Arte Fantasia": ("fantasy", "fantasia", "fantasía", "奇幻"), "Retrô/Vintage": ("retro", "retrô", "vintage", "复古"),
    "Pop Art": ("pop art", "arte pop", "波普"), "Surreal": ("surreal", "超现实"), "Editorial": ("editorial", "编辑"),
    "Concept Art": ("concept art", "arte conceitual", "arte conceptual", "概念"),
}
NON_PHOTO_STYLES = {"Ilustração Digital", "3D Render", "Anime", "Aquarela", "Flat/Vetor", "Pixel Art",
                    "Pintura a Óleo", "Arte Fantasia", "Pop Art", "Concept Art"}
MAX_LENGTH = 4000


def _language(text: str) -> str:
    if re.search(r"[一-鿿]", text):
        return "zh"
    scores = {lang: len(re.findall(pattern, text, re.IGNORECASE)) for lang, pattern in STOPWORDS.items()}
    return max(scores, key=lambda lang: (scores[lang], lang == "en"))


def clean_rewrite(text: str) -> str:
    out = LABEL.sub("", (text or "").strip()).strip()
    if len(out) >= 2 and out[0] == out[-1] and out[0] in "\"'" and out.count(out[0]) == 2:
        out = out[1:-1].strip()
    return out


def quoted_texts(text: str) -> List[str]:
    return [next(group for group in match.groups() if group) for match in QUOTED.finditer(text or "")]


def check_rewrite(original: str, result: str, *, style: str = "", keep_quotes: bool = True,
                  keep_negations: bool = True, keep_length: bool = True) -> List[str]:
    """Return what is wrong with ``result`` as a rewrite of ``original`` (empty when it passes).

    A refine may remove a quoted text, a negation or most of the prompt on request, so it
    turns those checks off with ``keep_quotes``, ``keep_negations`` and ``keep_length``.
    """
    problems: List[str] = []
    if not result.strip():
        return ["the answer is empty"]
    if len(result) > MAX_LENGTH:
        problems.append(f"the prompt is longer than {MAX_LENGTH} characters")
    if keep_length and len(original) >= 60 and len(result) < len(original) * 0.5:
        problems.append("the prompt dropped most of the original text")
    if MARKDOWN.search(result) or PREAMBLE.search(result):
        problems.append("the answer has markdown or an explanation instead of only the prompt")
    if FLAGS.search(result) and not FLAGS.search(original):
        problems.append("the prompt has Midjourney flags such as --ar")
    if keep_quotes:
        missing = [text for text in quoted_texts(original) if text not in result]
        if missing:
            problems.append("text the image must show was changed or dropped: " + ", ".join(f'"{text}"' for text in missing))
    language = _language(original)
    if keep_negations and re.search(NEGATIONS[language], original, re.IGNORECASE):
        named = NEGATED_EN.findall(original) if language == "en" else []
        lost = sorted({word.lower() for word in named if not re.search(rf"\b{re.escape(word)}", result, re.IGNORECASE)})
        if lost or not ANY_NEGATION.search(result):
            problems.append("a negation from the original was lost" + (f": {', '.join(lost)}" if lost else ""))
    markers = STYLE_MARKERS.get(style)
    if markers and not any(marker in result.lower() for marker in markers):
        problems.append(f"the chosen style ({markers[0]}) is missing")
    if style in NON_PHOTO_STYLES:
        added = sorted({term.lower() for term in PHOTO_TERMS.findall(result)} - {term.lower() for term in PHOTO_TERMS.findall(original)})
        if added:
            problems.append(f"photography terms on a non-photographic style: {', '.join(added)}")
    return problems
