"""Delivery review, product isolation, spend and host API regressions."""
import io
import json

import pytest
from PIL import Image

from imagegen_engine import billing, compatibility, delivery, generation_artifacts, jobs, llm_service, quality, store
from imagegen_engine.errors import ImageGenError


@pytest.fixture
def profile(tmp_path, monkeypatch):
    data = tmp_path / "profile"
    data.mkdir()
    monkeypatch.setattr(store, "data_dir", lambda: data)
    monkeypatch.setattr(store, "jobs_file", lambda: data / "jobs.json")
    monkeypatch.setattr(store, "get_output_dir", lambda: None)
    return data


def pixels(flat=False):
    stream = io.BytesIO()
    image = Image.new("RGB", (64, 80), "white")
    if not flat:
        image.putpixel((0, 0), (10, 30, 50))
    image.save(stream, format="PNG")
    return stream.getvalue()


def test_sheet_scope_and_reload_before_queue(profile, tmp_path):
    root = tmp_path / "clients"
    (profile / "product-sheets.json").write_text(json.dumps({"root": str(root)}))
    for name in ("one", "two"):
        directory = root / name / "knowledge" / "produtos"
        directory.mkdir(parents=True)
        (directory / "bottle.md").write_text(f"---\ninternal: hidden\n---\n## Imagem\n{name}\n## Other\nhidden")
    sheet = delivery.sheets("one", "bottle")
    assert sheet["text"] == "one" and not delivery.sheets("../two", "bottle")["items"]
    assert delivery.sheets("two", "bottle")["revision"] != sheet["revision"]
    work = {"desktop": True, "client": "one", "sheet": "bottle", "revision": sheet["revision"]}
    src = str(store.save_reference(pixels()))
    body = {"delivery": work, "referenceImages": [src],
            "config": {"referencesV4": [{"localPath": src, "fixedProduct": True}]}}
    with pytest.raises(ImageGenError, match="Delivery"):
        delivery.preflight(body)
    work["confirmed"] = True
    delivery.preflight(body)
    with pytest.raises(ImageGenError, match="missing"):
        delivery.preflight({**body, "referenceImages": []})
    (root / "one/knowledge/produtos/bottle.md").write_text("new revision")
    with pytest.raises(ImageGenError, match="current"):
        jobs.JobManager().submit("generate", lambda _: pytest.fail("must never submit"), payload=body)
    assert not store.load_job_records()


def test_local_checks_and_vision_opt_in(profile, monkeypatch):
    calls = []
    def review(messages, **kw):
        calls.append(messages)
        assert kw["task"] == "imagegen_vision"
        return '{"issues":["geometry"]}'
    monkeypatch.setattr(llm_service, "_complete", review)
    src = str(store.save_reference(pixels()))
    body = {"prompt": "blue cap", "referenceImages": [src], "aspectRatio": "1:1"}
    assert set(quality.inspect_output(pixels(True), body, "1:1", "first")["issues"]) == {"ratio", "flat"}
    assert not calls
    body["delivery"] = {"vision": True, "client": "sample", "sheet": "private"}
    monkeypatch.setattr(store, "fetch_image_bytes", lambda *a, **k: pixels())
    result = generation_artifacts.save_generation_artifacts(body, {"images": ["mock"]})
    check = result["deliveries"][0]["review"]
    assert check["references_checked"] == 1 and "geometry" in check["issues"]
    assert "private" not in str(calls) and len(calls[0][1]["content"]) == 3
    entry = store.gallery_metadata(result["gallery_ids"][0])
    assert entry["review"] == check
    quality.inspect_output(pixels(), body, "1:1", entry["id"])
    assert len(calls) == 1
    monkeypatch.setattr(llm_service, "_complete", lambda *a, **k: "malformed")
    other = generation_artifacts.save_generation_artifacts(body, {"images": ["mock"]})
    assert other["gallery_ids"] and other["deliveries"][0]["review"]["vision"] == "unavailable"


def test_spend_follows_worker_and_actual_model(profile):
    def run(job):
        billing.run("provider", "selected", 0.125, lambda: {"model": "actual"})
        billing.run("provider", "other", None, lambda: {"success": False})
        return {}
    job = jobs.JobManager().submit("generate", run, payload={"delivery": {"client": "studio", "campaign": "winter"}})
    job.thread.join(5)
    report = store.spend_report()
    assert report["total"] == 0.125
    first, second = report["breakdown"]
    assert (first["client"], first["campaign"], first["model"]) == ("studio", "winter", "actual")
    assert first["images"] == 1 and second["unknown_costs"] == second["failed_attempts"] == 1
    assert not store.spend_campaign.get()


def test_doctor_detects_breakage_without_invoking_provider(monkeypatch):
    from types import SimpleNamespace

    def never(*args, **kwargs):
        pytest.fail("diagnostics cannot invoke the host")
    class Host:
        __version__ = "next"
        FAL_MODELS = {"example": {}}
        ImageGenProvider = SimpleNamespace(generate=never)
        def __getattr__(self, key):
            return never
    host = Host()
    monkeypatch.setattr(compatibility, "import_module", lambda _: host)
    assert compatibility.diagnose()["ok"]
    host._build_client = lambda mandatory: None
    assert compatibility.diagnose()["failed"] == ["_build_client"]
