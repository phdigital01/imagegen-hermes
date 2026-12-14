"""Read-only checks against the loaded Hermes runtime. Never resolve a credential or call a provider."""
from __future__ import annotations

import inspect
from importlib import import_module


def diagnose():
    try:
        version = str(import_module("hermes_cli").__version__)
    except Exception:
        version = "unknown"
    checks = {}
    contracts = (
        ("agent.secret_scope", "get_secret", 1, ()),
        ("plugins.plugin_storage", "plugin_data_dir", 1, ()),
        ("agent.image_gen_registry", "list_providers", 0, ()),
        ("agent.image_gen_registry", "get_provider", 1, ()),
        ("agent.image_gen_provider", "ImageGenProvider.generate", 2, ("aspect_ratio", "image_url", "reference_image_urls", "model")),
        ("agent.image_gen_provider", "success_response", 0, ("image", "model", "prompt", "aspect_ratio", "provider", "modality", "extra")),
        ("plugins.image_gen.openai", "_resolve_endpoint", 0, ()),
        ("plugins.image_gen.openai", "_build_client", 3, ()),
        ("plugins.image_gen.openai", "_named_bytes_io", 1, ()),
        ("plugins.image_gen.openai", "size_for", 1, ()),
    )
    for module, symbol, args, kwargs in contracts:
        try:
            fn = import_module(module)
            for part in symbol.split("."):
                fn = getattr(fn, part)
            inspect.signature(fn).bind(*([None] * args), **dict.fromkeys(kwargs))
            checks[symbol] = True
        except Exception:
            checks[symbol] = False
    try:
        checks["FAL_MODELS"] = bool(import_module("tools.image_generation_tool").FAL_MODELS)
    except Exception:
        checks["FAL_MODELS"] = False
    return {"hermes": version, "ok": all(checks.values()) and version != "unknown",
            "failed": [key for key, ok in checks.items() if not ok], "checked": len(checks)}
