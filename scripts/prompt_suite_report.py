#!/usr/bin/env python3
"""Run Optimize on the fixed prompt suite with the user's real Hermes model and report before and after.

    python scripts/prompt_suite_report.py [--only <case id> ...] [--out report.md]

Each case of ``backend/tests/prompt_suite/cases.json`` is built the way the Create screen builds it
and sent to Optimize (``suggest_direction``) the way the screen sends it. The report lists the
prompt before, the proposal after, the direction the AI picked, and any rewrite check that failed.
Run it with the Python of the Hermes dependency environment
(``%LOCALAPPDATA%\\hermes\\installs\\<id>\\environments\\<id>\\venv\\Scripts\\python.exe``), the installed
Hermes checkout on ``PYTHONPATH`` after ``backend``, and ``HERMES_DISABLE_LAZY_INSTALLS=1`` (otherwise
importing the host relaunches this script under another interpreter). The user's ``imagegen_prompt``
model then answers. It makes one or two text calls per case on that model and never generates an image.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from imagegen_engine import llm_service, presets as P  # noqa: E402
from imagegen_engine.errors import ImageGenError  # noqa: E402
from imagegen_engine.prompt_check import check_rewrite  # noqa: E402
from imagegen_engine.prompt_builder import build_prompt, format_for_tool  # noqa: E402

SUITE = json.loads((ROOT / "backend/tests/prompt_suite/cases.json").read_text(encoding="utf-8"))
CASES, SCREEN_DEFAULTS = SUITE["cases"], SUITE["screen_defaults"]


def _bind_host_llm() -> None:
    """Outside the Desktop no plugin context is bound; use the host facade with the plugin's identity."""
    from imagegen_engine import host_llm

    if host_llm.get() is not None:
        return
    from agent.plugin_llm import PluginLlm

    class _Context:
        llm = PluginLlm(plugin_id="imagegen")

    host_llm.bind(_Context())


def _choices() -> dict:
    return {
        "subject": [item["value"] for item in P.SUBJECT_TYPES if item["value"] != "livre"],
        "style": list(P.VISUAL_STYLES), "lighting": list(P.LIGHTING_OPTIONS), "angle": list(P.ANGLE_OPTIONS),
        "distance": [item["value"] for item in P.SUBJECT_DISTANCES], "lens": list(P.LENSES),
        "aperture": list(P.APERTURES), "mood": list(P.MOOD_OPTIONS),
        "format": [item["value"] for item in P.V4_ASPECT_RATIOS if item["value"] != "auto"],
    }


def _manual(config: dict) -> dict:
    visual = config["globalDirection"]
    picks = {"subject": "" if config["subjectType"] == "livre" else config["subjectType"], "style": visual["style"],
             "lighting": ", ".join(visual["lighting"]), "angle": visual["angle"], "distance": config["subjectDistance"],
             "lens": visual["lens"], "aperture": visual["aperture"], "mood": config["mood"]}
    return {key: value for key, value in picks.items() if value}


def run_case(case: dict) -> dict:
    given = case["config"]
    config = {**SCREEN_DEFAULTS, **given, "provider": case["provider"], "selectedModel": case["model"],
              "globalDirection": {**SCREEN_DEFAULTS["globalDirection"], **(given.get("globalDirection") or {})}}
    # The same two steps as POST /prompt/build.
    built = format_for_tool(build_prompt(config), case["model"], config, provider=case["provider"])
    before = built["prompt"] if isinstance(built, dict) else built
    description = config["description"] or before
    manual = _manual(config)
    started = time.monotonic()
    try:
        out = llm_service.suggest_direction(description, before, case["model"], _choices(), manual)
    except ImageGenError as exc:
        return {"id": case["id"], "before": before, "after": "", "direction": {}, "error": f"{exc.code}: {exc.message}",
                "seconds": round(time.monotonic() - started, 1)}
    style = manual.get("style") or out["direction"].get("style", "")
    return {"id": case["id"], "before": before, "after": out["result"], "direction": out["direction"],
            "problems": check_rewrite(description, out["result"], style=style), "seconds": round(time.monotonic() - started, 1)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", nargs="*", default=[], help="case ids to run")
    parser.add_argument("--out", type=Path, help="write the report as Markdown here")
    args = parser.parse_args()
    _bind_host_llm()
    cases = [case for case in CASES if not args.only or case["id"] in args.only]
    rows = []
    for case in cases:
        row = run_case(case)
        rows.append(row)
        verdict = "error" if row.get("error") else "problems" if row.get("problems") else "ok"
        print(f"{row['id']}: {verdict} ({row['seconds']}s)", flush=True)
    lines = ["# Optimize report", ""]
    for row in rows:
        lines += [f"## {row['id']}", "", f"- Before: {row['before']}", f"- After: {row['after'] or '(kept the original)'}",
                  f"- Direction: {json.dumps(row['direction'], ensure_ascii=False)}"]
        if row.get("error"):
            lines.append(f"- Refused: {row['error']}")
        for problem in row.get("problems") or []:
            lines.append(f"- Check failed: {problem}")
        lines.append("")
    ok = sum(1 for row in rows if not row.get("error") and not row.get("problems"))
    lines.append(f"{ok} of {len(rows)} proposals passed the checks; the rest kept the original text and said why.")
    report = "\n".join(lines)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
