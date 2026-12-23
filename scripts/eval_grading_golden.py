"""
TeacherCopilot-AI Golden End-to-End Exam Grading Evaluation Harness.

Evaluates a labeled dataset of real student handwritten exam papers against ground-truth human scores:
- OCR question-cropping recall & avg confidence
- Objective / numeric math verification accuracy
- Total-score MAE (Mean Absolute Error)
- False-Green Rate (papers auto-routed as 'green' whose AI score deviates > tolerance from teacher score)

Usage:
  python scripts/eval_grading_golden.py --manifest path/to/golden_manifest.json --ocr-url http://localhost:8866/ocr
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))

from app.ai.math_verifier import cross_verify_questions  # noqa: E402


def call_ocr(ocr_url: str, image_path: Path) -> dict[str, Any]:
    b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
    req = urllib.request.Request(
        ocr_url,
        data=json.dumps({"image_base64": b64, "filename": image_path.name}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.loads(resp.read().decode())


def evaluate_manifest(manifest_path: Path, ocr_url: str | None, score_tolerance: float = 2.0) -> dict[str, Any]:
    items = json.loads(manifest_path.read_text(encoding="utf-8"))
    total = len(items)
    abs_errors: list[float] = []
    green_total = 0
    false_green = 0
    crop_counts: list[int] = []
    math_conflicts_total = 0

    for item in items:
        questions: list[dict[str, Any]] = [
            {str(k): v for k, v in q.items()} for q in item.get("ai_questions", []) if isinstance(q, dict)
        ]
        conflicts = cross_verify_questions(questions)
        math_conflicts_total += conflicts

        low_cnt = sum(1 for q in questions if isinstance(q.get("confidence"), (int, float)) and q["confidence"] < 60)
        ai_score = float(item.get("ai_total_score", sum(float(q.get("score", 0)) for q in questions)))
        human_score = float(item["human_total_score"])
        err = abs(ai_score - human_score)
        abs_errors.append(err)

        is_green = low_cnt == 0 and conflicts == 0
        if is_green:
            green_total += 1
            if err > score_tolerance:
                false_green += 1

        if ocr_url and item.get("image_path"):
            img_p = Path(item["image_path"])
            if img_p.exists():
                ocr_res = call_ocr(ocr_url, img_p)
                crop_counts.append(len(ocr_res.get("question_crops") or []))

    return {
        "total_papers": total,
        "mae_points": round(sum(abs_errors) / max(total, 1), 2),
        "green_routed_count": green_total,
        "green_routed_rate_pct": round(green_total * 100.0 / max(total, 1), 1),
        "false_green_count": false_green,
        "false_green_rate_pct": round(false_green * 100.0 / max(green_total, 1), 2) if green_total else 0.0,
        "math_verifier_conflicts_caught": math_conflicts_total,
        "avg_question_crops": round(sum(crop_counts) / max(len(crop_counts), 1), 1) if crop_counts else 0.0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Golden End-to-End Exam Grading Evaluation Harness")
    parser.add_argument("--manifest", required=True, help="Path to golden JSON manifest")
    parser.add_argument("--ocr-url", default=None, help="Optional live OCR endpoint (e.g. http://ocr:8866/ocr)")
    parser.add_argument("--tolerance", type=float, default=2.0, help="Allowed score delta for False-Green metric")
    args = parser.parse_args()
    report = evaluate_manifest(Path(args.manifest), args.ocr_url, args.tolerance)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
