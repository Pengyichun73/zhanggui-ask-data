"""Compare no-rerank and fixed rerank budgets on the independent corpus."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import statistics
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_json(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def load_env_values() -> dict[str, str]:
    values = dict(os.environ)
    for filename in (".env.docker", ".env"):
        path = ROOT / filename
        if not path.is_file():
            continue
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key in values:
                continue
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
            values[key] = value
    return values


def load_retrieval_helpers():
    path = Path(__file__).with_name("evaluate-thesis-generalization.py")
    spec = importlib.util.spec_from_file_location("thesis_generalization", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("无法加载泛化评测器")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rerank(query: str, documents: list[str], values: dict[str, str], model: str, timeout: int) -> tuple[list[int], float]:
    base_url = values.get("RERANK_BASE_URL", "").rstrip("/")
    api_key = values.get("SILICONFLOW_API_KEY") or values.get("RERANK_API_KEY")
    if not base_url or not api_key:
        raise RuntimeError("缺少 RERANK_BASE_URL 或 Reranker API Key；未发起请求")
    payload = json.dumps({"model": model, "query": query, "documents": documents,
                          "top_n": len(documents), "return_documents": False}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        f"{base_url}/rerank", data=payload, method="POST",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Reranker 请求失败：{type(error).__name__}") from error
    results = body.get("results", [])
    if len(results) != len(documents):
        raise RuntimeError("Reranker 返回条数与候选数不匹配")
    ranked = sorted(results, key=lambda item: float(item["relevance_score"]), reverse=True)
    return [int(item["index"]) for item in ranked], round((time.perf_counter() - started) * 1000, 2)


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, round((len(ordered) - 1) * fraction))
    return round(ordered[index], 2)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path("evaluation/knowledge/generalization-v1.json"))
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--retrieval-report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--execute", action="store_true", help="显式允许调用 Reranker API")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--timeout", type=int, default=60)
    args = parser.parse_args()
    paths = []
    for path in (args.dataset, args.corpus, args.retrieval_report, args.output, args.cache):
        paths.append((ROOT / path).resolve() if not path.is_absolute() else path.resolve())
    dataset_path, corpus_path, retrieval_path, output, cache_path = paths
    if output.exists():
        raise RuntimeError(f"报告已存在，选择新路径：{output}")
    dataset = read_json(dataset_path)
    corpus = read_json(corpus_path)
    retrieval = read_json(retrieval_path)
    chunks = corpus["chunks"]
    by_id = {chunk["chunk_id"]: chunk for chunk in chunks}
    cases = {case["id"]: case for case in dataset["cases"]}
    values = load_env_values()
    model = values.get("RERANK_MODEL")
    profiles = [("no_rerank", 0), ("rerank_budget_4", 4), ("rerank_budget_8", 8), ("rerank_current_20", 20)]
    cache = read_json(cache_path) if cache_path.is_file() else {"schema_version": "thesis-rerank-cache.v1", "items": {}}
    cache.setdefault("items", {})
    helpers = load_retrieval_helpers()
    rows: list[dict[str, Any]] = []
    api_calls = 0
    for retrieval_case in retrieval["cases"]:
        case = cases[retrieval_case["id"]]
        if not case.get("evidence"):
            rows.append({
                "id": case["id"],
                "category": case["category"],
                "profiles": {
                    profile: {"evaluated": False, "reason": "boundary_case_without_positive_evidence"}
                    for profile, _ in profiles
                },
            })
            continue
        candidate_ids = retrieval_case.get("hybrid_ids", [])
        if not candidate_ids:
            continue
        candidate_chunks = [by_id[chunk_id] for chunk_id in candidate_ids if chunk_id in by_id]
        case_row = {"id": case["id"], "category": case["category"], "profiles": {}}
        for profile, budget in profiles:
            started = time.perf_counter()
            if budget == 0:
                selected_ids = [chunk["chunk_id"] for chunk in candidate_chunks[:args.top_k]]
                api_ms = 0.0
                cache_key = None
            else:
                pool = candidate_chunks[:budget]
                cache_key = sha256_json({"model": model, "case": case["id"], "profile": profile,
                                         "candidate_ids": [chunk["chunk_id"] for chunk in pool]})
                cached = cache["items"].get(cache_key)
                if cached:
                    ordered = cached["ordered_indices"]
                    api_ms = cached["api_ms"]
                else:
                    if not args.execute:
                        raise RuntimeError("缺少 Reranker 缓存；需要显式传入 --execute 才会调用模型接口")
                    ordered, api_ms = rerank(case["question"], [chunk["content"] for chunk in pool], values, model, args.timeout)
                    cache["items"][cache_key] = {"ordered_indices": ordered, "api_ms": api_ms}
                    api_calls += 1
                selected_ids = [pool[index]["chunk_id"] for index in ordered[:args.top_k]]
            selected_indices = [next(index for index, chunk in enumerate(chunks) if chunk["chunk_id"] == chunk_id)
                                for chunk_id in selected_ids]
            metric = helpers.metrics(selected_indices, chunks, case)
            allowed = {case["document_id"]}
            scope_mismatch = any(by_id[chunk_id]["document_id"] not in allowed for chunk_id in selected_ids)
            case_row["profiles"][profile] = {
                **metric,
                "candidate_count": min(budget or args.top_k, len(candidate_chunks)),
                "selected_ids": selected_ids,
                "scope_mismatch": scope_mismatch,
                "api_ms": api_ms,
                "selection_ms": round((time.perf_counter() - started) * 1000, 2),
                "cache_key": cache_key,
            }
        rows.append(case_row)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summaries = []
    for profile, _ in profiles:
        profile_rows = [row["profiles"][profile] for row in rows if row["profiles"][profile].get("evaluated")]
        latencies = [item["api_ms"] for item in profile_rows]
        summaries.append({
            "profile": profile,
            "positive_cases": len(profile_rows),
            "all_evidence_cases": sum(item["all_reference_chunks"] for item in profile_rows),
            "all_evidence_rate": round(sum(item["all_reference_chunks"] for item in profile_rows) / len(profile_rows), 6) if profile_rows else None,
            "scope_mismatch_count": sum(item["scope_mismatch"] for item in profile_rows),
            "api_latency_ms": {"p50": percentile(latencies, 0.5), "p95": percentile(latencies, 0.95),
                               "mean": round(statistics.mean(latencies), 2) if latencies else 0.0},
            "boundary_cases_excluded": len(rows) - len(profile_rows),
        })
    report = {
        "schema_version": "thesis-generalization-rerank-ablation.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "rerank_ablation_complete_human_answer_review_pending",
        "dataset_path": dataset_path.relative_to(ROOT).as_posix(),
        "dataset_sha256": sha256_json(dataset),
        "corpus_path": corpus_path.relative_to(ROOT).as_posix(),
        "retrieval_report_path": retrieval_path.relative_to(ROOT).as_posix(),
        "rerank_model": model,
        "profiles": [profile for profile, _ in profiles],
        "top_k": args.top_k,
        "api_calls": api_calls,
        "cache_reused": api_calls == 0,
        "summaries": summaries,
        "cases": rows,
        "limitations": [
            "候选池来自固定 Hybrid 检索结果，未重算全库召回。",
            "重排候选使用页面级语料，预算 4/8/20 对应候选条数，不等同生产窗口数。",
            "无正向证据边界题不计入证据召回分母。",
            "题集仍需真人完成独立人工金标复核。",
        ],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "cases": len(rows), "api_calls": api_calls}, ensure_ascii=False))


if __name__ == "__main__":
    main()
