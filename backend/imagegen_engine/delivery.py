"""Local product preflight. Sheet text stays in the viewer and out of generation payloads."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from imagegen_engine import image_input, store
from imagegen_engine.errors import ImageGenError


def sheets(client: str, selected: str = "") -> dict:
    """Read a single named workspace, never search across clients or follow links outside it."""
    empty = {"items": [], "text": "", "revision": ""}
    source = store.data_dir() / "product-sheets.json"
    if not client or not source.is_file() or not re.fullmatch("[a-z0-9][a-z0-9-]{0,79}", client):
        return empty
    try:
        settings = json.loads(source.read_text(encoding="utf-8-sig"))
        root = Path(settings["root"]).resolve(strict=True)
        folder = root / client / "knowledge" / "produtos"
        if not folder.exists():
            return empty
        if folder.resolve() != folder:
            raise ValueError
        items = []
        for path in sorted(folder.glob("*.md")):
            if path.stem.lower() == "readme" or path.stem.startswith(("_", ".")) or not path.is_file():
                continue
            if path.resolve() != path or path.stat().st_size > 512_000:
                raise ValueError
            items.append(path.stem)
            if path.stem == selected:
                text = path.read_text(encoding="utf-8-sig")
                body = re.sub(r"\A---\n.*?\n---\n", "", text, count=1, flags=re.S)
                section = re.search(r"^## Imagem[^\n]*\n(.*?)(?=^## |\Z)", body, re.M | re.S)
                body = (section.group(1) if section else body).strip()
                if not body:
                    raise ValueError
                digest = hashlib.sha256(f"{client}\0{selected}\0{body}".encode()).hexdigest()
                empty.update(text=body, revision=digest)
        return {**empty, "items": items}
    except (ValueError, KeyError, OSError, TypeError) as exc:
        raise ImageGenError("delivery.unavailable", "Could not read product sheets for this client.") from exc


def sources(body):
    if body.get("images"):
        return body["images"]
    base = body.get("baseImage") or body.get("image")
    return ([base] if base else []) + list(body.get("referenceImages") or [])


def preflight(body):
    work = body.get("delivery", {})
    if not isinstance(work, dict) or any(not isinstance(work.get(k, ""), str) or len(work.get(k, "")) > 255
                                         for k in ("client", "campaign", "sheet", "revision")):
        raise ImageGenError("delivery.invalid", "Invalid delivery settings.")
    refs = sources(body)
    config = body.get("config") or {}
    metadata = config.get("referencesV4") if isinstance(config, dict) else None
    fixed = [r for r in (metadata or []) if isinstance(r, dict) and r.get("fixedProduct")]
    for item in fixed:
        src = item.get("localPath") or item.get("url") or item.get("imageDataUrl")
        if not src or src not in refs:
            raise ImageGenError("delivery.reference", "A fixed product reference is missing.")
        try:
            image_input.resolve_image_source(src)
        except (OSError, ValueError) as exc:
            raise ImageGenError("delivery.reference", "A fixed product reference is unreadable.") from exc
    if work.get("desktop") is not True and not work.get("sheet"):
        return
    name = work.get("sheet", "")
    data = sheets(work.get("client", ""), name)
    if name and (not data["revision"] or data["revision"] != work.get("revision")):
        raise ImageGenError("delivery.changed", "Check the current product sheet before generating.")
    if name:
        if not any(refs):
            raise ImageGenError("delivery.reference", "Attach the product photo before generating.")
        try:
            for src in refs:
                image_input.resolve_image_source(src)
        except (OSError, TypeError, ValueError) as exc:
            raise ImageGenError("delivery.reference", "A product photo is unreadable.") from exc
    if (name or fixed or data["items"]) and work.get("confirmed") is not True:
        raise ImageGenError("delivery.confirm", "Check the product and references in Delivery first.")
