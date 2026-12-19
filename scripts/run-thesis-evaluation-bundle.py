"""Run the project evaluation bundle without model calls unless explicitly requested."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]


def run_step(name: str, command: list[str]) -> dict[str, Any]:
    result = subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return {"name": name, "command": command[1:], "stdout": result.stdout.strip(), "status": "completed"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute-generalization-retrieval", action="store_true")
    parser.add_argument("--execute-generalization-rerank", action="store_true")
    parser.add_argument("--output", type=Path, default=Path(".deploy/thesis-evaluation/bundle-run-v1.json"))
    args = parser.parse_args()
    output = (ROOT / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()
    if ROOT not in output.parents:
        parser.error("输出必须位于项目根目录内")
    run_dir = ROOT / ".deploy" / "thesis-generalization" / "runs" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    retrieval_output = run_dir / "retrieval-ablation.json"
    rerank_output = run_dir / "rerank-ablation.json"
    steps: list[dict[str, Any]] = []
    python = sys.executable
    steps.append(run_step("baseline-report", [python, "scripts/build-thesis-evaluation-report.py",
        "--json-out", ".deploy/thesis-evaluation/baseline-v2.json",
        "--markdown-out", ".deploy/thesis-evaluation/baseline-v2.md", "--overwrite"]))
    steps.append(run_step("runtime-context", [python, "scripts/capture-thesis-runtime-context.py",
        "--output", ".deploy/thesis-evaluation/runtime-context-v1.json", "--overwrite"]))
    steps.append(run_step("text2sql-metadata", [python, "scripts/build-thesis-text2sql-metadata.py",
        "--runtime-context", ".deploy/thesis-evaluation/runtime-context-v1.json",
        "--output", "evaluation/thesis/text2sql-reproducibility-v1.json", "--overwrite"]))
    steps.append(run_step("generalization-corpus", [python, "scripts/prepare-thesis-generalization.py",
        "--output", ".deploy/thesis-generalization/corpus-v1.json", "--overwrite"]))
    steps.append(run_step("generalization-review-pack", [python, "scripts/build-thesis-generalization-review-pack.py",
        "--output", ".deploy/thesis-generalization/human-review-pack.md", "--overwrite"]))
    steps.append(run_step("generalization-review-validation", [python, "scripts/validate-thesis-generalization-review.py",
        "--output", ".deploy/thesis-generalization/review-validation-v1.json"]))
    if args.execute_generalization_retrieval:
        run_dir.mkdir(parents=True, exist_ok=True)
        steps.append(run_step("generalization-retrieval", [python, "scripts/evaluate-thesis-generalization.py",
            "--corpus", ".deploy/thesis-generalization/corpus-v1.json",
            "--output", str(retrieval_output.relative_to(ROOT)),
            "--embedding-cache", ".deploy/thesis-generalization/embedding-cache-v1.json", "--execute"]))
    if args.execute_generalization_rerank:
        retrieval_report = retrieval_output if args.execute_generalization_retrieval else ROOT / ".deploy/thesis-generalization/retrieval-ablation-v2.json"
        if not retrieval_report.is_file():
            parser.error("重排消融需要已有泛化检索报告，或同时传入 --execute-generalization-retrieval")
        run_dir.mkdir(parents=True, exist_ok=True)
        steps.append(run_step("generalization-rerank", [python, "scripts/evaluate-thesis-rerank-ablation.py",
            "--corpus", ".deploy/thesis-generalization/corpus-v1.json",
            "--retrieval-report", str(retrieval_report.relative_to(ROOT)),
            "--output", str(rerank_output.relative_to(ROOT)),
            "--cache", ".deploy/thesis-generalization/rerank-cache-v1.json", "--execute"]))
    steps.append(run_step("reproducibility-pack", [python, "scripts/build-thesis-reproducibility-pack.py",
        "--runtime-context", ".deploy/thesis-evaluation/runtime-context-v1.json",
        "--json-out", ".deploy/thesis-evaluation/reproducibility-v1.json",
        "--markdown-out", ".deploy/thesis-evaluation/reproducibility-v1.md", "--overwrite"]))
    steps.append(run_step("completion-audit", [python, "scripts/audit-thesis-project-completion.py",
        "--json-out", ".deploy/thesis-evaluation/completion-audit-v1.json",
        "--markdown-out", ".deploy/thesis-evaluation/completion-audit-v1.md"]))
    bundle = {
        "schema_version": "thesis-evaluation-bundle-run.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model_calls_requested": bool(args.execute_generalization_retrieval or args.execute_generalization_rerank),
        "steps": steps,
        "outputs": {
            "baseline_report": ".deploy/thesis-evaluation/baseline-v2.json",
            "reproducibility_pack": ".deploy/thesis-evaluation/reproducibility-v1.json",
            "completion_audit": ".deploy/thesis-evaluation/completion-audit-v1.json",
            "text2sql_metadata": "evaluation/thesis/text2sql-reproducibility-v1.json",
            "generalization_corpus": ".deploy/thesis-generalization/corpus-v1.json",
            "generalization_review_pack": ".deploy/thesis-generalization/human-review-pack.md",
            "generalization_review_validation": ".deploy/thesis-generalization/review-validation-v1.json",
            "generalization_retrieval": str(retrieval_output.relative_to(ROOT)) if args.execute_generalization_retrieval else None,
            "generalization_rerank": str(rerank_output.relative_to(ROOT)) if args.execute_generalization_rerank else None,
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "steps": len(steps), "model_calls_requested": bundle["model_calls_requested"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
