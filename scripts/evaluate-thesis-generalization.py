"""Evaluate an independent corpus with Dense, BM25 and RRF Hybrid retrieval."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import statistics
import time
import urllib.error
import urllib.request
from collections import Counter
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
            key = key.strip()
            if key in values:
                continue
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
            values[key] = value
    return values


def tokenize(text: str) -> list[str]:
    value = re.sub(r"\s+", " ", str(text)).casefold()
    tokens: list[str] = []
    for match in re.finditer(r"[a-z0-9]+(?:[-_./][a-z0-9]+)*|[\u3400-\u9fff]+", value):
        term = match.group(0)
        if "\u3400" <= term[0] <= "\u9fff":
            tokens.extend(term[index:index + 2] for index in range(len(term) - 1))
            if len(term) == 1:
                tokens.append(term)
        else:
            tokens.append(term)
            tokens.extend(part for part in re.split(r"[-_./]", term) if part and part != term)
    return tokens


def make_bm25(chunks: list[dict[str, Any]], k1: float = 1.2, b: float = 0.75) -> dict[str, Any]:
    token_rows = [tokenize(row["content"]) for row in chunks]
    document_frequency = Counter(token for row in token_rows for token in set(row))
    count = len(token_rows)
    average_length = sum(map(len, token_rows)) / max(count, 1)
    idf = {token: math.log1p((count - frequency + 0.5) / (frequency + 0.5))
           for token, frequency in document_frequency.items()}
    return {"tokens": token_rows, "idf": idf, "average_length": average_length, "k1": k1, "b": b}


def bm25_scores(query: str, model: dict[str, Any]) -> list[float]:
    query_terms = Counter(tokenize(query))
    scores = []
    for tokens in model["tokens"]:
        frequencies = Counter(tokens)
        length_norm = model["k1"] * (1 - model["b"] + model["b"] * len(tokens) / max(model["average_length"], 1))
        score = 0.0
        for term, query_frequency in query_terms.items():
            frequency = frequencies.get(term, 0)
            if frequency and term in model["idf"]:
                score += model["idf"][term] * frequency * (model["k1"] + 1) / (frequency + length_norm)
        scores.append(score * (1 + math.log1p(query_frequency)) if score else 0.0)
    return scores


def cosine(left: list[float], right: list[float]) -> float:
    numerator = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    return numerator / (left_norm * right_norm) if left_norm and right_norm else 0.0


def ranked_indices(scores: list[float], limit: int) -> list[int]:
    return sorted(range(len(scores)), key=lambda index: (-scores[index], index))[:limit]


def rrf_rank(dense: list[int], sparse: list[int], limit: int, k: int = 60) -> list[int]:
    scores: dict[int, float] = {}
    for rank, index in enumerate(dense, 1):
        scores[index] = scores.get(index, 0.0) + 1 / (k + rank)
    for rank, index in enumerate(sparse, 1):
        scores[index] = scores.get(index, 0.0) + 1 / (k + rank)
    return sorted(scores, key=lambda index: (-scores[index], index))[:limit]


def reference_chunk_ids(chunks: list[dict[str, Any]], case: dict[str, Any]) -> set[str]:
    references: set[str] = set()
    for evidence in case.get("evidence", []):
        quote = re.sub(r"\s+", " ", evidence.get("quote", "")).strip()
        for chunk in chunks:
            if chunk.get("document_id") != case.get("document_id"):
                continue
            if chunk.get("page_start") != evidence.get("page_start"):
                continue
            content = re.sub(r"\s+", " ", chunk.get("content", "")).strip()
            if quote and quote in content:
                references.add(chunk["chunk_id"])
                break
    return references


def metrics(indices: list[int], chunks: list[dict[str, Any]], case: dict[str, Any]) -> dict[str, Any]:
    references = reference_chunk_ids(chunks, case)
    if not references:
        return {"evaluated": False, "reason": "boundary_case_without_positive_evidence"}
    returned = [chunks[index]["chunk_id"] for index in indices]
    ranks = {chunk_id: rank for rank, chunk_id in enumerate(returned, 1)}
    hits = references.intersection(ranks)
    return {
        "evaluated": True,
        "reference_chunks": len(references),
        "hit_chunks": len(hits),
        "all_reference_chunks": references <= set(returned),
        "mrr": max((1 / ranks[chunk_id] for chunk_id in hits), default=0.0),
        "missing_chunk_ids": sorted(references - set(returned)),
    }


def summary(rows: list[dict[str, Any]], method: str) -> dict[str, Any]:
    evaluated = [row[method] for row in rows if row[method].get("evaluated")]
    return {
        "method": method,
        "positive_cases": len(evaluated),
        "all_evidence_cases": sum(item["all_reference_chunks"] for item in evaluated),
        "all_evidence_rate": round(sum(item["all_reference_chunks"] for item in evaluated) / len(evaluated), 6) if evaluated else None,
        "mean_mrr": round(statistics.mean(item["mrr"] for item in evaluated), 6) if evaluated else None,
        "boundary_cases_excluded_from_recall": len(rows) - len(evaluated),
    }


def embed(queries: list[str], values: dict[str, str], model: str, timeout: int) -> tuple[list[list[float]], float]:
    base_url = values.get("EMBEDDING_BASE_URL", "").rstrip("/")
    api_key = values.get("SILICONFLOW_API_KEY") or values.get("EMBEDDING_API_KEY")
    if not base_url or not api_key:
        raise RuntimeError("缺少 EMBEDDING_BASE_URL 或 Embedding API Key；未发起请求")
    payload = json.dumps({"model": model, "input": queries}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        f"{base_url}/embeddings",
        data=payload,
        method="POST",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Embedding 请求失败：{type(error).__name__}") from error
    data = sorted(result.get("data", []), key=lambda item: item.get("index", 0))
    vectors = [item.get("embedding") for item in data]
    if len(vectors) != len(queries) or any(not isinstance(vector, list) or not vector for vector in vectors):
        raise RuntimeError("Embedding 响应条数或向量格式不匹配")
    return vectors, round((time.perf_counter() - started) * 1000, 2)


def embed_batches(texts: list[str], values: dict[str, str], model: str, timeout: int,
                  batch_size: int) -> tuple[list[list[float]], float, int]:
    vectors: list[list[float]] = []
    total_ms = 0.0
    calls = 0
    for offset in range(0, len(texts), max(batch_size, 1)):
        batch_vectors, elapsed_ms = embed(texts[offset:offset + batch_size], values, model, timeout)
        vectors.extend(batch_vectors)
        total_ms += elapsed_ms
        calls += 1
    return vectors, round(total_ms, 2), calls


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path("evaluation/knowledge/generalization-v1.json"))
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--embedding-cache", type=Path)
    parser.add_argument("--execute", action="store_true", help="显式允许调用 Embedding API")
    parser.add_argument("--top-k", type=int, default=20)
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--embedding-batch-size", type=int, default=16)
    args = parser.parse_args()
    dataset_path = (ROOT / args.dataset).resolve() if not args.dataset.is_absolute() else args.dataset.resolve()
    corpus_path = (ROOT / args.corpus).resolve() if not args.corpus.is_absolute() else args.corpus.resolve()
    output = (ROOT / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()
    cache_path = ((ROOT / args.embedding_cache).resolve() if args.embedding_cache and not args.embedding_cache.is_absolute()
                  else args.embedding_cache.resolve() if args.embedding_cache else output.with_name("embedding-cache-v1.json"))
    if output.exists():
        raise RuntimeError(f"报告已存在，选择新路径：{output}")
    dataset = read_json(dataset_path)
    corpus = read_json(corpus_path)
    chunks = corpus.get("chunks", [])
    cases = dataset.get("cases", [])
    queries = [case["question"] for case in cases]
    values = load_env_values()
    model = values.get("EMBEDDING_MODEL") or values.get("KNOWLEDGE_EMBEDDING_MODEL")
    query_hash = sha256_json(queries)
    cache_reused = False
    embedding_ms = None
    chunk_texts = [chunk["content"] for chunk in chunks]
    if cache_path.is_file():
        cache = read_json(cache_path)
        if cache.get("corpus_sha256") == corpus.get("dataset_sha256") and cache.get("queries_sha256") == query_hash and cache.get("model") == model:
            query_vectors = cache.get("query_vectors", [])
            chunk_vectors = cache.get("chunk_vectors", [])
            cache_reused = True
        else:
            query_vectors = []
            chunk_vectors = []
    else:
        query_vectors = []
        chunk_vectors = []
    embedding_calls = 0
    if len(query_vectors) != len(queries) or len(chunk_vectors) != len(chunks):
        if not args.execute:
            raise RuntimeError("没有匹配的 Embedding 缓存；需要显式传入 --execute 才会调用模型接口")
        vectors, embedding_ms, embedding_calls = embed_batches(
            queries + chunk_texts, values, model, args.timeout, args.embedding_batch_size
        )
        query_vectors = vectors[:len(queries)]
        chunk_vectors = vectors[len(queries):]
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps({"schema_version": "thesis-generalization-embedding-cache.v1",
            "corpus_sha256": corpus.get("dataset_sha256"), "queries_sha256": query_hash,
            "model": model, "dimensions": len(vectors[0]), "query_vectors": query_vectors,
            "chunk_vectors": chunk_vectors, "embedding_calls": embedding_calls}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    bm25 = make_bm25(chunks)
    rows: list[dict[str, Any]] = []
    for case, vector in zip(cases, query_vectors, strict=True):
        dense_scores = [cosine(vector, chunk_vector) for chunk_vector in chunk_vectors]
        sparse_scores = bm25_scores(case["question"], bm25)
        dense_indices = ranked_indices(dense_scores, args.top_k)
        sparse_indices = ranked_indices(sparse_scores, args.top_k)
        hybrid_indices = rrf_rank(dense_indices, sparse_indices, args.top_k)
        rows.append({
            "id": case["id"],
            "category": case["category"],
            "dense": metrics(dense_indices, chunks, case),
            "bm25": metrics(sparse_indices, chunks, case),
            "hybrid": metrics(hybrid_indices, chunks, case),
            "dense_ids": [chunks[index]["chunk_id"] for index in dense_indices],
            "bm25_ids": [chunks[index]["chunk_id"] for index in sparse_indices],
            "hybrid_ids": [chunks[index]["chunk_id"] for index in hybrid_indices],
        })
    report = {
        "schema_version": "thesis-generalization-retrieval.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_path": dataset_path.relative_to(ROOT).as_posix(),
        "dataset_sha256": sha256_json(dataset),
        "corpus_path": corpus_path.relative_to(ROOT).as_posix(),
        "corpus_dataset_sha256": corpus.get("dataset_sha256"),
        "status": "retrieval_complete_human_answer_review_pending",
        "human_review_status": dataset.get("status"),
        "config": {"top_k": args.top_k, "bm25_k1": bm25["k1"], "bm25_b": bm25["b"],
                   "rrf_k": 60, "embedding_model": model, "embedding_cache_reused": cache_reused,
                   "embedding_batch_ms": embedding_ms, "embedding_calls": 0 if cache_reused else embedding_calls},
        "summaries": [summary(rows, method) for method in ("dense", "bm25", "hybrid")],
        "cases": rows,
        "limitations": [
            "本报告只评价证据召回，不评价最终生成答案事实正确性。",
            "无正向证据题单独作为边界题，不计入 Recall 分母。",
            "Dense 结果依赖固定 chunk embedding sidecar；Hybrid 使用 BM25 与 Dense 的 RRF 融合。",
            "题集仍需真人完成独立人工金标复核。",
        ],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "cases": len(rows), "embedding_calls": report["config"]["embedding_calls"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
