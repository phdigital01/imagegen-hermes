"""Catalog refresh and dispatch regressions. No billable calls."""
import io
import json
import sys
import time
from types import SimpleNamespace

import pytest

from imagegen_engine import catalog_sync as sync, fal_catalog as fal, magnific_api, gen_service, providers_catalog, vertex_api
from imagegen_engine.errors import ImageGenError


def test_fal_alias_only_accepts_a_unique_operation_for_the_requested_model():
    schema = {"properties": {"prompt": {"type": "string"}}}
    post = {"post": {"requestBody": {"content": {"application/json": {"schema": schema}}}}}
    paths = {"/fal-ai/internal": post, "/queue": {"get": {}}}
    doc = {"endpoint_id": "google/nano-banana-3", "openapi": {"paths": paths}}
    assert "prompt" in fal._parse_schema(doc["endpoint_id"], doc)["properties"]
    with pytest.raises(ValueError):
        fal._parse_schema("another/model", doc)
    paths["/unknown"] = post
    with pytest.raises(ValueError):
        fal._parse_schema(doc["endpoint_id"], doc)


@pytest.mark.parametrize("tier,suffix", [("sunburst", "edit"), ("fast", "edit-image"), ("klein", "edit-image")])
def test_fal_reference_keeps_the_exact_variant(tier, suffix):
    base = "vendor/model/" + tier
    mid = base + "/text-to-image"
    other = "vendor/model/flare"
    fal._state()["catalog"] = {
        "at": time.time(), "text-to-image": [{"id": m, "group": "family"} for m in (mid, other + "/text-to-image")],
        "image-to-image": [{"id": m, "group": "family"} for m in (other + "/edit", base + "/" + suffix)]}
    assert fal.edit_sibling(mid) == base + "/" + suffix
    fal._state()["catalog"]["image-to-image"].pop()
    fal._state().pop("index")
    assert fal.edit_sibling(mid) == ""


def test_magnific_v2_references_and_polling(monkeypatch):
    requests = []
    results = iter([[{"creation_id": "a/b", "status": "queued"}],
                    {"creation_id": "a/b", "status": "processing"},
                    {"creation_id": "a/b", "status": "completed", "url": "https://example.test/ok.png"}])

    def send(request, timeout):
        requests.append(request)
        return io.BytesIO(json.dumps({"data": next(results)}).encode())

    from imagegen_engine import billing
    monkeypatch.setattr(magnific_api, "api_key", lambda: "test")
    monkeypatch.setattr(magnific_api, "_base64_image", lambda *a, **kw: "AAAA")
    monkeypatch.setattr(magnific_api, "urlopen", send)
    monkeypatch.setattr(billing, "run", lambda p, m, cost, run: run())
    result = magnific_api.generate("seedream-5-5", "boat", resolution="1.5K", reference_images=["a"],
                                   check_cancel=lambda: None, sleep=lambda _: None)
    assert result["images"] == ["https://example.test/ok.png"]
    assert requests[0].full_url.endswith("/v2/images/generate/seedream-5-5")
    assert json.loads(requests[0].data) == {"prompt": "boat", "resolution": "1.5k", "aspect_ratio": "1:1",
                                            "count": 1, "references": [{"type": "image", "base64": "AAAA"}]}
    assert all(r.method == "GET" and r.full_url.endswith("/v2/creations/a%2Fb") for r in requests[1:])
    with pytest.raises(ImageGenError):
        magnific_api.generate("qwen-image-3-0", "boat", reference_images=["r"] * 4,
                               check_cancel=lambda: None, sleep=lambda _: None)


def test_sync_preserves_last_good_profile_snapshot_and_marks_only_additions(tmp_path, monkeypatch):
    monkeypatch.setattr(sync.store, "data_dir", lambda: tmp_path)
    state = sync._state()
    sync._refresh(state, "vertex", lambda: {"ids": ["one"]})
    sync._refresh(state, "vertex", lambda: {"ids": ["one", "two"]})
    assert list(sync.snapshot("vertex")["new"]) == ["two"]
    sync._refresh(state, "vertex", lambda: 1 / 0)
    assert "vertex" in state["failed"]
    assert sync.snapshot("vertex")["ids"] == ["one", "two"]
    monkeypatch.setattr(sync.store, "data_dir", lambda: tmp_path / "other")
    assert sync.snapshot("vertex") == {}


def test_unknown_model_never_falls_back_to_paid_provider(monkeypatch):
    monkeypatch.setattr(providers_catalog, "available_providers", lambda: [
        {"name": "fal", "recommended": True, "default_model": "paid", "models": [{"id": "paid"}]}])
    assert providers_catalog.resolve_target("gone") is None
    assert providers_catalog.resolve_target() == ("fal", "paid")


def test_openai_only_uses_public_provider_and_reports_its_model(monkeypatch):
    from unittest.mock import Mock

    generate = Mock(return_value={"success": True, "image": "https://example.test/result.png",
                                  "model": "gpt-image-2-high"})
    provider = SimpleNamespace(name="openai", generate=generate, is_available=lambda: True,
                               list_models=lambda: [{"id": "gpt-image-2-high"}],
                               capabilities=lambda: {"modalities": ["text", "image"], "max_reference_images": 16})
    monkeypatch.setitem(sys.modules, "agent.image_gen_registry", SimpleNamespace(get_provider=lambda _: provider))
    monkeypatch.setattr(providers_catalog, "_ensure_providers_registered", lambda: None)
    monkeypatch.setattr(gen_service, "prepare_reference_sources", lambda p, m, refs, **kw: refs)
    charge = Mock(side_effect=lambda p, m, cost, run: run())
    monkeypatch.setattr(gen_service.billing, "run", charge)
    for name, stale in (("openai", "gpt-image-2.6-sunburst"), (" openai ", "gpt-image-2-high")):
        with pytest.raises(ImageGenError) as exc:
            gen_service.generate_text_to_image(name, stale, "a")
        assert exc.value.code == gen_service.MODEL_INVALID
    charge.assert_not_called()
    result = gen_service.generate_text_to_image("openai", gen_service.OPENAI_CONFIGURED, "a",
                                                 reference_images=["one", "two"])
    generate.assert_called_once()
    assert "model" not in generate.call_args.kwargs
    assert generate.call_args.kwargs["image_url"] == "one"
    assert generate.call_args.kwargs["reference_image_urls"] == ["two"]
    assert result["model"] == "gpt-image-2-high" and result["cost_estimate"] is None


def test_magnific_refresh_uses_hermes_yaml_without_pyyaml(monkeypatch):
    pytest.importorskip("hermes_yaml")
    monkeypatch.setitem(sys.modules, "yaml", None)
    spec = """  /v2/images/generate/seedream-5-5:
  /v2/images/generate/new-model:
    GenerateImages_seedream-5-5:
      type: object
    GenerateImages_new-model:
      required: [prompt]
      properties:
        prompt: {type: string}
        count: {type: integer}
        aspect_ratio:
          enum: [1:1, 16:9, '9:16']
"""
    monkeypatch.setattr(sync, "_get", lambda _: spec)
    assert sync._magnific()["models"]["new-model"]["ratios"] == ["1:1", "16:9", "9:16"]


def test_vertex_new_model_preserves_default_and_8k():
    assert vertex_api.DEFAULT_MODEL == "gemini-nano-banana-2.1"
    body = vertex_api.build_body("gemini-nano-banana-3", "cat", "4:5", "8K", [])
    assert body["generationConfig"]["imageConfig"] == {"aspectRatio": "4:5", "imageSize": "8K"}


def test_duplicate_openai_id_prefers_configured_subscription(monkeypatch):
    model = "gpt-image-2-high"
    providers = [{"name": name, "available": True, "models": [{"id": model}]}
                 for name in ("openai", "openai-codex")]
    monkeypatch.setattr(providers_catalog, "_hermes_image_setting", lambda k: model if k == "model" else "imagegen")
    providers_catalog._mark_recommended(providers, {})
    monkeypatch.setattr(providers_catalog, "available_providers", lambda: providers)
    assert providers_catalog.resolve_target(model) == ("openai-codex", model)


def test_future_models_require_compatible_contracts(monkeypatch):
    monkeypatch.setattr(sync, "_get", lambda url: "gpt-image-2.6-flare gpt-image-2.7-flare gpt-image-3" +
                        (" gpt-image-2.7-sunburst" if url.endswith("generate") else ""))
    data = sync._openai()
    assert "models" not in data and "gpt-image-2.7-flare" in data["review"]
    assert {"gpt-image-3", "gpt-image-2.7-sunburst"} <= set(data["review"])
    monkeypatch.setattr(sync, "_get", lambda url: "gemini-nano-banana-3 gemini-nano-banana-4")
    assert "gemini-nano-banana-4" in sync._vertex()["review"]


def test_magnific_credit_variants_are_not_dollar_prices():
    data = {"endpoints": [{"path": "/v2/images/generate/new", "credits": 40, "variants": [{"credits": 25}]},
                          {"path": "/v2/images/generate/runtime", "variants": []}]}
    assert sync._credit_ranges(data) == {"new": "25–40 cr"}


def test_fal_incomplete_catalog_keeps_last_copy(monkeypatch):
    old = fal._state()["catalog"]
    monkeypatch.setattr(fal, "_get", lambda p: {"models": [{"endpoint_id": "one"}], "has_more": True})
    assert not fal.refresh()
    assert fal._state()["catalog"] is old


def test_job_workers_keep_profile_and_do_not_share_jobs(tmp_path, monkeypatch):
    import contextvars
    from imagegen_engine import jobs, store

    profile = contextvars.ContextVar("profile", default="default")
    for name in ("default", "design"):
        (tmp_path / name).mkdir()
    monkeypatch.setattr(store, "data_dir", lambda: tmp_path / profile.get())
    monkeypatch.setattr(store, "jobs_file", lambda: store.data_dir() / "jobs.json")
    manager = jobs.JobManager()
    profile.set("design")
    job = manager.submit("generate", lambda j: {"profile": profile.get()})
    job.thread.join(5)
    assert job.result == {"profile": "design"}
    assert manager.get(job.id) is job
    profile.set("default")
    assert manager.get(job.id) is None
