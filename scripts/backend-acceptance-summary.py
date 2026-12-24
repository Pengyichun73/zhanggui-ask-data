import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import xml.etree.ElementTree as ElementTree


ROOT = Path(__file__).resolve().parents[1]


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def junit_summary(path):
    root = ElementTree.parse(path).getroot()
    cases = list(root.iter("testcase"))
    failed = sum(case.find("failure") is not None for case in cases)
    errors = sum(case.find("error") is not None for case in cases)
    skipped = sum(case.find("skipped") is not None for case in cases)
    return {"total": len(cases), "passed": len(cases) - failed - errors - skipped,
            "failed": failed, "errors": errors, "skipped": skipped}


def build_summary(inventory, runtime, surface=None, ai=None, approved_review=None):
    summary = {"schema_version": "backend-acceptance-summary.v1", "status": "blocked",
               "source_commit": runtime["source_commit"], "source_sha256": runtime["source_sha256"],
               "http_operation_count": inventory["http_operation_count"],
               "runtime_checks": runtime["check_counts"], "modules": [],
               "ai_cases": [{**case, "status": "pending", "evidence": [], "attempts": [],
                             "human_review": {dimension: None for dimension in case["human_review"]}}
                            for case in inventory["ai_cases"]],
               "full_business_acceptance_completed": False, "historical_scores_reused": False,
               "public_deployment_executed": False, "image_task_executed": False}
    identity = runtime.get("runtime", {}).get("real_identity_verified", False)
    for module in inventory["modules"]:
        summary["modules"].append({"id": module["id"], "name": module["name"],
                                   "http_operations": module["http_operations"],
                                   "status": "pending" if identity else "blocked",
                                   "acceptance_evidence": [],
                                   "reason": "接口成功、参数错误、权限拒绝和业务闭环尚未逐项完成。" if identity else
                                             "缺少真实应用 HTTP 登录证据；内部数据库与机器凭据不能替代。"})
        if module["id"] == "M0":
            dependencies = [check for check in runtime.get("checks", []) if check["id"].startswith(("dependency.", "source.", "schema.", "openapi."))]
            summary["modules"][-1]["diagnostic_evidence"] = dependencies
            blocked = [check["id"] for check in dependencies if check["status"] in {"failed", "blocked"}]
            summary["modules"][-1].update(status="blocked" if blocked else "pending",
                                          reason="运行依赖未就绪：" + ", ".join(blocked) if blocked else
                                                 "基线依赖已读取；入库进程与完整生命周期未全部验收。")
        if module["id"] == "M1" and identity:
            lifecycle = runtime.get("runtime", {}).get("account_lifecycle")
            if lifecycle is not None:
                status = lifecycle["status"]
                if status not in {"passed", "failed", "blocked"}:
                    raise ValueError("M1 生命周期报告状态无效")
                clean = bool(lifecycle.get("mutations")) and all(
                    item.get("active_after_cleanup") is False and not item.get("avatar_cleanup_required")
                    for item in lifecycle["mutations"])
                if status == "passed" and (not lifecycle.get("checks") or
                                           any(check["status"] != "passed" for check in lifecycle["checks"]) or not clean):
                    status = "failed"
                summary["modules"][-1].update(status=status, acceptance_evidence=lifecycle["checks"],
                                              reason="隔离演示账号完成 HTTP 生命周期验收；不代表公网浏览器验收。" if status == "passed" else
                                                     "M1 仍有失败、阻塞或未清理的演示数据，见对应运行报告。")
    if surface is not None:
        summary["mcp_surface"] = {"status": surface["status"],
                                  "source_matches_runtime": surface.get("source_sha256") == runtime["source_sha256"],
                                  "checks": dict(Counter(check["status"] for check in surface["checks"])),
                                  "audit_count": surface.get("audit_count"),
                                  "temporary_credentials_revoked": all(item["revoked"] for item in surface["temporary_credentials"])}
    candidates = []
    if ai is not None:
        summary["mcp_ai_runtime"] = {key: ai.get(key) for key in
                                      ["passed", "passed_checks", "failed_checks", "contract_cases_passed",
                                       "contract_cases_failed", "model_usage", "cleanup", "fatal_error_type"]}
        summary["mcp_ai_runtime"]["business_data_unchanged"] = ai.get("business_data_snapshot", {}).get("unchanged")
        summary["mcp_ai_runtime"]["source_matches_runtime"] = ai.get("source_sha256") == runtime["source_sha256"]
        candidates = [{**candidate, "review": {dimension: None for dimension in candidate["review"]}}
                      for candidate in ai.get("model_review_candidates", []) if candidate.get("model_review_required")]
    review = {"schema_version": "backend-human-review.v1", "status": "pending", "answers": candidates,
              "instructions": "逐项阅读本轮问题、回答和引用，填写 pass / partial / fail / not_applicable；不得复用历史评分。"}
    imported = 0
    if approved_review is not None:
        if approved_review.get("schema_version") != "backend-human-review.v1" or approved_review.get("status") != "human_review_completed":
            raise ValueError("人工评分文件尚未完成审批")
        approved = {}
        for answer in approved_review["answers"]:
            identity = (answer["case_id"], answer["run_id"])
            if identity in approved:
                raise ValueError("人工评分包含重复回答")
            approved[identity] = answer
        matched = set()
        for candidate in candidates:
            identity = (candidate.get("case_id"), candidate.get("run_id"))
            answer = approved.get(identity)
            if answer is None:
                continue
            if any(candidate.get(field) != answer.get(field) for field in ["question", "sku_ids", "blocks", "answer_kind"]):
                raise ValueError("人工评分与当前回答或证据不一致")
            scores = answer["review"]
            if set(scores) != set(candidate["review"]) or any(value not in {"pass", "partial", "fail", "not_applicable"} for value in scores.values()):
                raise ValueError("人工评分维度不完整或无效")
            candidate["review"] = dict(scores)
            matched.add(identity)
            imported += 1
        if matched != set(approved):
            raise ValueError("人工评分包含非本轮模型回答")
        review["approval"] = approved_review.get("approval")
    review["status"] = "human_review_completed" if candidates and imported == len(candidates) else "pending"
    summary["human_review_pending_answers"] = len(candidates) - imported
    summary["human_review_approved_answers"] = imported
    summary["human_review_scores"] = dict(Counter(value for candidate in candidates for value in candidate["review"].values() if value is not None))
    if any(module["status"] == "failed" for module in summary["modules"]) or runtime.get("check_counts", {}).get("failed") or (surface is not None and surface.get("status") == "failed") or (ai is not None and not ai.get("passed", False)):
        summary["status"] = "failed"
    elif identity and not runtime.get("check_counts", {}).get("blocked"):
        summary["status"] = "pending"
    return summary, review


def main():
    parser = argparse.ArgumentParser(description="汇总本轮后端证据，不运行服务或提升未经闭环的模块状态")
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--surface", type=Path)
    parser.add_argument("--ai", type=Path)
    parser.add_argument("--junit", type=Path)
    parser.add_argument("--usage", type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    if arguments.output.exists():
        raise SystemExit("输出目录已存在，请使用新的批次路径以保留原始证据。")
    inventory = read_json(ROOT / "evaluation/backend/acceptance-v1.json")
    runtime = read_json(arguments.runtime)
    surface = read_json(arguments.surface) if arguments.surface else None
    ai = read_json(arguments.ai) if arguments.ai else None
    approved_review = read_json(arguments.review) if arguments.review else None
    summary, review = build_summary(inventory, runtime, surface, ai, approved_review)
    summary["observed_at"] = datetime.now(timezone.utc).isoformat()
    summary["evidence_files"] = {name: str(path.resolve()) for name, path in
                                 [("runtime", arguments.runtime), ("surface", arguments.surface),
                                  ("ai", arguments.ai), ("junit", arguments.junit), ("usage", arguments.usage),
                                  ("review", arguments.review), ("cache", arguments.cache)] if path is not None}
    if arguments.cache:
        cache = read_json(arguments.cache)
        summary["isolated_cache_runtime"] = {key: cache.get(key) for key in
                                             ["scope", "status", "checks", "business_cache_modified",
                                              "server_stopped", "temporary_keys_cleaned"]}
        if cache.get("status") != "passed":
            summary["status"] = "failed"
    if arguments.usage:
        usage = read_json(arguments.usage)
        summary["provider_observations"] = {key: usage.get(key) for key in ["status", "scope", "task_count", "counts"]}
        summary["provider_observations"]["source_matches_runtime"] = usage.get("source_sha256") == runtime["source_sha256"]
    if arguments.junit:
        summary["offline_regression"] = junit_summary(arguments.junit)
        if summary["offline_regression"]["failed"] or summary["offline_regression"]["errors"]:
            summary["status"] = "failed"
    folder = arguments.output
    folder.mkdir(parents=True)
    for filename, payload in [("summary.json", summary), ("human-review.json", review),
                               ("mutations.json", {"business_records_created": runtime.get("runtime", {}).get("business_mutations", []),
                                                    "mcp_credentials": surface.get("temporary_credentials", []) if surface else [],
                                                    "task_cleanup": ai.get("cleanup") if ai else None,
                                                    "retained_records": "业务记录按原始运行清单保留；演示账号清理状态以逐条回读证据为准，凭据撤销与调用审计分别保留。"})]:
        (folder / filename).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    openapi = runtime.get("runtime", {}).get("openapi")
    if openapi:
        (folder / "openapi.json").write_text(json.dumps(openapi, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = ["# 后端验收前端交接", "", "当前仅交接实际契约和有限运行证据，尚非全模块业务验收通过。", "",
             "| 模块 | 操作数 | 状态 |", "| --- | ---: | --- |"]
    lines += [f"| {module['id']} {module['name']} | {module['http_operations']} | {module['status']} |" for module in summary["modules"]]
    lines += ["", "## 接口清单", "", "请求字段和响应 Schema 以同目录 openapi.json 为准；Schema 不是实际成功响应。",
              "登录与只读基线已取得真实应用身份；其他接口仍须分别提供业务闭环证据。" if runtime.get("runtime", {}).get("real_identity_verified") else
              "未真实登录的接口暂无授权响应样例，不能据此模拟业务成功。", "",
              "| 模块 | 方法 | 路径 | 源码 |", "| --- | --- | --- | --- |"]
    lines += [f"| {operation['module']} | {operation['method']} | `{operation['path']}` | `{operation['source']}:{operation['line']}` |"
              for operation in inventory["http_operations"]]
    lines += ["", "## 交互约束", "", "- 应用 Cookie 与 MCP API Key 为不同认证入口，不得互相替代。",
              "- 公网 API 使用 /backend 前缀，独立 MCP 使用 /mcp；本批未发布公网。",
              "- 任务结果、SSE、补充输入、取消的数据结构查同版 OpenAPI；等待输入不是完成。",
              "- 本次导入的模型回答评分已完成；未来新回答仍须独立四维评分。" if review["status"] == "human_review_completed" else
              "- 模型回答需等待 human-review.json 四维评分，不继承旧版 pass。",
              "- 所有未知、失败、未启用和无候选状态须原样呈现，不展示为成功。", ""]
    (folder / "frontend-handoff.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"output": str(folder), "status": summary["status"],
                      "human_review_pending_answers": summary["human_review_pending_answers"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
