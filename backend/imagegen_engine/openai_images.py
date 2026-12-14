"""Explicit model selection for the paid Images API only. Never use Codex credentials."""
from __future__ import annotations

import sys

from imagegen_engine import catalog_sync
from imagegen_engine.errors import ImageGenError, MODEL_NO_IMAGE, PROVIDER_FAILED, PROVIDER_UNAVAILABLE


def models():
    return tuple(catalog_sync.snapshot("openai").get("models", catalog_sync.GPT))


def generate(provider, *, model, prompt, aspect_ratio, image_url=None, reference_image_urls=None, **kwargs):
    # Hermes' current generate() ignores kwargs.model. Reuse its credential, proxy,
    # size and reference adapters without mutating process-wide settings.
    host = sys.modules.get(type(provider).__module__)
    if not all(callable(getattr(host, name, None)) for name in
               ("_resolve_endpoint", "_build_client", "_named_bytes_io", "size_for")):
        raise ImageGenError(PROVIDER_UNAVAILABLE, "This Hermes version cannot select an explicit OpenAI image model",
                            provider="openai")
    tier = getattr(host, "MODELS", {}).get(model, {})
    if not tier.get("api_model") and model not in models():
        raise ImageGenError(PROVIDER_UNAVAILABLE, "Selected OpenAI image model is unavailable", provider="openai")
    base_url, key = host._resolve_endpoint()
    if not key:
        raise ImageGenError(PROVIDER_UNAVAILABLE, "OpenAI API key required", provider="openai")
    refs = ([image_url] if image_url else []) + list(reference_image_urls or [])
    try:
        import openai

        request = {"model": tier.get("api_model", model), "prompt": prompt, "size": host.size_for(aspect_ratio), "n": 1}
        if tier.get("quality") is not None:
            request["quality"] = tier["quality"]
        if refs:
            request["image"] = [host._named_bytes_io(ref) for ref in refs]
        with host._build_client(openai, base_url, key).with_options(max_retries=0) as client:
            response = client.images.edit(**request) if refs else client.images.generate(**request)
        if callable(getattr(host, "record_token_usage", None)):
            host.record_token_usage(getattr(response, "usage", None), model=request["model"], provider="openai")
        encoded = response.data[0].b64_json if response.data else None
    except Exception as exc:
        raise ImageGenError(PROVIDER_FAILED, "OpenAI Images request failed; no automatic retry",
                            provider="openai", model=model) from exc
    if not encoded:
        raise ImageGenError(MODEL_NO_IMAGE, "OpenAI returned no image", provider="openai", model=model)
    return {"success": True, "image": "data:image/png;base64," + encoded, "model": model, "provider": "openai",
            "modality": "image" if refs else "text", "input_image_count": len(refs)}
