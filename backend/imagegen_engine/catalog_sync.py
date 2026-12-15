"""Read-only model discovery. No provider creates an image during refresh."""
from __future__ import annotations

import contextvars
import json
import os
import re
import threading
import time
from urllib.request import Request, urlopen

from imagegen_engine import credentials, fal_catalog, store
from imagegen_engine.events import announce

DAY = 86400
MAGNIFIC_SPEC = "https://docs.magnific.com/openapi/magnific-api-v2-projects-openapi.yaml"
MAGNIFIC_PRICES = "https://api.magnific.com/v2/credit-prices"
VERTEX = "https://docs.cloud.google.com/gemini/platform/models/capabilities/image-generation"
OPENAI = "https://developers.openai.com/api/reference/resources/images/methods/"
_lock = threading.RLock()
_states = {}


def _get(url, key=""):
    headers = {"x-magnific-api-key": key} if key else {}
    with urlopen(Request(url, headers=headers), timeout=45 if key else 20) as response:
        raw = response.read(10_000_001)
    if len(raw) > 10_000_000:
        raise ValueError("Oversized model catalog")
    return raw.decode("utf-8")


def _credit_ranges(data):
    prices = {}
    prefix = "/v2/images/generate/"
    for row in data["endpoints"]:
        if not row["path"].startswith(prefix):
            continue
        amounts = [v.get("credits") for v in [row, *row.get("variants", [])]]
        if all(isinstance(n, (int, float)) and n >= 0 for n in amounts):
            lo, hi = min(amounts), max(amounts)
            prices[row["path"][len(prefix):]] = (str(lo) if lo == hi else f"{lo}–{hi}") + " cr"
    if not prices:
        raise ValueError("Missing image prices")
    return prices


def _magnific():
    from hermes_yaml import safe_load
    from imagegen_engine.magnific_catalog import MODELS, OPERATIONS, V2_MODELS

    text = _get(MAGNIFIC_SPEC)
    # Load only individual request schemas, never the full multi-MB documentation tree.
    blocks = dict(re.findall(r"^    GenerateImages_([a-z0-9.-]+):\n((?:      .*\n|\n)+)", text, re.M))
    ids = set(re.findall(r"^  /v2/images/generate/([a-z0-9.-]+):$", text, re.M))
    if not blocks or not ids or not ids.intersection(V2_MODELS) or not ids.issubset(blocks):
        raise ValueError("Unrecognized Magnific schema")
    # Keep existing v1 ids and their editing contracts as the canonical choices.
    aliases = {"seedream-4", "seedream-4-5", "seedream-5-lite", "seedream-5-pro", "flux-2",
               "flux-kontext", "flux-kontext-high", "imagen-nano-banana-2-1", "runway-gen4", "gpt-2"}
    models, review = {}, []
    for slug in sorted(ids - MODELS.keys() - OPERATIONS.keys() - aliases):
        if slug in V2_MODELS:
            continue
        if slug not in blocks or not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,79}", slug) or ".." in slug:
            review.append(slug)
            continue
        # Hermes accepts YAML 1.1, where an unquoted 16:9 is the integer 969.
        schema = re.sub(r"(?m)(^\s*-\s+|[\[,]\s*)([1-9]\d?:[1-9]\d?)(?=\s*(?:[,\]]|$))",
                        r'\1"\2"', blocks[slug])
        doc = safe_load(schema)
        fields = doc.get("properties", {})
        ratios = [v for v in fields.get("aspect_ratio", {}).get("enum", []) if isinstance(v, str) and re.fullmatch(r"[1-9]\d?:[1-9]\d?", v)]
        sizes = [v.upper() for v in fields.get("resolution", {}).get("enum", []) if isinstance(v, str) and re.fullmatch(r"\d(?:\.\d)?k", v)]
        if (set(doc.get("required", [])) != {"prompt"} or fields.get("prompt", {}).get("type") != "string"
                or not ratios or "count" not in fields or ("resolution" in fields and not sizes)):
            review.append(slug)
            continue
        refs = fields.get("references", {})
        props = refs.get("items", {}).get("properties", {})
        inline = "base64" in props and "image" in props.get("type", {}).get("enum", [])
        models[slug] = {"display": slug.replace("-", " ").title(), "ratios": ratios, "sizes": sizes,
                        "limit": int(fields["prompt"].get("maxLength", 10000)), "seed": "seed" in fields,
                        "refs": min(6, int(refs.get("maxItems", 1))) if inline else 0}
    return {"models": models, "ids": sorted(ids), "review": sorted(set(review) | (V2_MODELS.keys() - ids))}


def _vertex():
    from imagegen_engine.vertex_api import MODELS

    ids = set(re.findall(r"\b(?:gemini-nano-banana-[\d.]+|gemini-[.0-9]+-[a-z-]*image)\b", _get(VERTEX)))
    ids.discard("gemini-2.5-flash-image")  # retired
    if not ids.intersection(MODELS):
        raise ValueError("Unrecognized Google image catalog")
    # A new Gemini name alone doesn't certify resolutions, token cost or reference limits.
    return {"ids": sorted(ids), "review": sorted(ids.symmetric_difference(MODELS))}


def _openai():
    pattern = r"\bgpt-image-[\w.-]+\b"
    generate = set(re.findall(pattern, _get(OPENAI + "generate")))
    edits = set(re.findall(pattern, _get(OPENAI + "edit")))
    if not any(mid.startswith("gpt-image-2") for mid in generate & edits):
        raise ValueError("Unrecognized OpenAI image catalog")
    ids = {m for m in generate if not re.search(r"-\d{4}-\d\d-\d\d$", m) and not m.startswith("gpt-image-1")}
    # Discovery is advisory until Hermes supports selecting a model per request.
    return {"ids": sorted(ids), "review": sorted(ids - {"gpt-image-2"})}


def _state():
    root = store.data_dir()
    with _lock:
        if root not in _states:
            path = root / "model-catalog-v1.json"
            try:
                saved = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(saved, dict) or any(not isinstance(v, dict) for v in saved.values()):
                    saved = {}
            except (OSError, ValueError):
                saved = {}
            _states[root] = {"file": path, "data": saved, "running": set(), "failed": {}}
        return _states[root]


def snapshot(provider):
    return _state()["data"].get(provider, {})


def _refresh(state, name, fetch):
    try:
        data = fetch()
        now = time.time()
        with _lock:
            old = state["data"].get(name, {})
            new = {k: v for k, v in old.get("new", {}).items() if now - v < 14 * DAY}
            if old.get("models"):
                removed = set(old["models"]) - set(data.get("models", []))
                data["review"] = sorted(set(data.get("review", [])) | removed)
            if old.get("ids"):
                new.update(dict.fromkeys(set(data["ids"]) - set(old["ids"]), now))
            data.update(at=now, first=old.get("first", now), new=new)
            updated = {**state["data"], name: data}
            path = state["file"]
            tmp = path.with_suffix(f".{os.getpid()}.tmp")
            try:
                tmp.write_text(json.dumps(updated), encoding="utf-8")
                tmp.replace(path)
            finally:
                tmp.unlink(missing_ok=True)
            state["data"] = updated
            state["failed"].pop(name, None)
    except Exception:  # Keep the last complete snapshot. Never expose URLs, headers or response bodies.
        with _lock:
            state["failed"][name] = time.time()
    finally:
        with _lock:
            state["running"].discard(name)
        announce("providers.changed", {"provider": name})


def synchronize(force=False):
    """Start at most one job per source per profile; never wait for a remote server."""
    from imagegen_engine import local_api

    state = _state()
    fal_catalog.sync_status(force)
    if force:
        local_api.models(force=True)
    sources = {"magnific": _magnific, "openai": _openai, "vertex": _vertex}
    key = credentials.magnific_key()
    if key:
        sources["magnificPrices"] = lambda: {"prices": _credit_ranges(json.loads(_get(MAGNIFIC_PRICES, key))["data"])}
    with _lock:
        for name, fetch in sources.items():
            now = time.time()
            expired = now - state["data"].get(name, {}).get("at", 0) >= DAY
            retry = now - state["failed"].get(name, 0) >= 1800
            if name not in state["running"] and (force or (expired and retry)):
                state["running"].add(name)
                ctx = contextvars.copy_context()
                threading.Thread(target=ctx.run, args=(_refresh, state, name, fetch),
                                 name="imagegen-sync-" + name, daemon=True).start()


def decorate(providers):
    state = _state()
    from imagegen_engine.magnific_catalog import V2_MODELS

    bundled = {"magnific": set(V2_MODELS), "vertex": {"gemini-nano-banana-3"}}
    with _lock:
        running, failed = set(state["running"]), set(state["failed"])
        sync = state["data"]
    fal = fal_catalog.sync_status()
    now = time.time()
    for provider in providers:
        name = provider["name"]
        data = fal if name == "fal" else sync.get(name, {})
        if name == "local":
            from imagegen_engine.local_api import sync_status

            data = sync_status()
        sources = {name, "magnificPrices"} if name == "magnific" else {name}
        provider["sync"] = {"at": data.get("at", 0), "failed": bool(sources & failed or data.get("failed")),
                            "syncing": bool(sources & running or data.get("syncing")), "review": data.get("review", [])}
        for model in provider["models"] + provider.get("edit_models", []):
            mid = model.get("id") or model.get("model")
            since = data.get("first", now) if mid in bundled.get(name, ()) else data.get("new", {}).get(mid, 0)
            if now - since < 14 * DAY:
                model["isNew"] = True
    return providers
