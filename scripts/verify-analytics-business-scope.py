"""校验冻结的问数评估范围与来源指纹，不访问数据库或模型。"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def literal_assignments(path: Path, names: set[str]) -> dict[str, Any]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    values: dict[str, Any] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id in names:
                values[target.id] = ast.literal_eval(node.value)
    missing = names - values.keys()
    if missing:
        raise ValueError(f"{path} 缺少冻结题集声明：{sorted(missing)}")
    return values


def verify(manifest: dict[str, Any]) -> dict[str, Any]:
    if manifest.get("schema_version") != "analytics-approved-business-scope.v1":
        raise ValueError("题集清单版本不匹配")
    scope = manifest.get("scope", {})
    if scope.get("full_business_question_set") is not False:
        raise ValueError("清单必须明确声明不是全量业务题集")
    if scope.get("production_enablement") is not False:
        raise ValueError("冻结清单不能开启生产开关")
    if scope.get("read_only_only") is not True:
        raise ValueError("冻结清单必须限制为只读")

    checked: list[dict[str, Any]] = []
    for suite in manifest.get("source_suites", []):
        path = ROOT / suite["path"]
        if not path.is_file():
            raise ValueError(f"来源文件不存在：{suite['path']}")
        actual_hash = sha256(path)
        if actual_hash != suite["sha256"]:
            raise ValueError(f"来源指纹不匹配：{suite['path']}")
        result = {"id": suite["id"], "path": suite["path"], "sha256": actual_hash}
        if suite["id"] == "analytics-l1-fixed-v1":
            values = literal_assignments(path, {"SUPPORTED_CASES", "UNSUPPORTED_CASES"})
            supported = values["SUPPORTED_CASES"]
            unsupported = values["UNSUPPORTED_CASES"]
            if len(supported) != suite["case_groups"]["supported"]:
                raise ValueError("L1 支持题数量不匹配")
            if len(unsupported) != suite["case_groups"]["unsupported_or_ambiguous"]:
                raise ValueError("L1 回退题数量不匹配")
            result.update({"supported": len(supported), "unsupported_or_ambiguous": len(unsupported)})
        elif suite["id"] == "analytics-l2-fixed-v3":
            values = literal_assignments(path, {"CASES"})
            cases = values["CASES"]
            ids = [case["id"] for case in cases]
            if len(cases) != suite["case_count"] or len(set(ids)) != len(ids):
                raise ValueError("L2 固定题数量或 ID 不匹配")
            result.update({"cases": len(cases), "case_ids": ids})
        else:
            raise ValueError(f"未知来源题集：{suite['id']}")
        checked.append(result)

    optional_evidence = []
    for artifact in manifest.get("observed_extensions", []):
        path = ROOT / artifact["path"]
        status = "available"
        actual_hash = None
        if path.is_file():
            actual_hash = sha256(path)
            if actual_hash != artifact["sha256"]:
                raise ValueError(f"补充证据指纹不匹配：{artifact['path']}")
        else:
            status = "not_available_in_clean_checkout"
            if artifact.get("required_for_verification"):
                raise ValueError(f"必需补充证据不存在：{artifact['path']}")
        optional_evidence.append({"id": artifact["id"], "path": artifact["path"], "status": status, "sha256": actual_hash})

    return {
        "version": "analytics-business-scope-verification.v1",
        "status": "frozen_scope_verified",
        "source_suites": checked,
        "optional_evidence": optional_evidence,
        "full_business_question_set": False,
        "quality_acceptance": "pending",
        "production_enablement": False,
        "model_calls": 0,
        "database_writes": 0,
        "ready": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=ROOT / "evaluation/analytics/approved-business-scope-v1.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = verify(read_json(args.manifest))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
