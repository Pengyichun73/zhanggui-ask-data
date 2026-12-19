"""Capture a redacted, read-only runtime context for thesis reproducibility."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
ALLOWED_ENV_KEYS = {
    "AI_MAX_MODEL_CALLS",
    "ANALYTICS_COMPACT_CONTEXT_ENABLED",
    "ANALYTICS_DETERMINISTIC_ENABLED",
    "ANALYTICS_LLM_MODEL",
    "EMBEDDING_DIMENSIONS",
    "EMBEDDING_MODEL",
    "KNOWLEDGE_EMBEDDING_MODEL",
    "KNOWLEDGE_HYBRID_RETRIEVAL_ENABLED",
    "KNOWLEDGE_INGEST_ENABLED",
    "KNOWLEDGE_LLM_MODEL",
    "KNOWLEDGE_MODEL_STREAMING_ENABLED",
    "KNOWLEDGE_NATIVE_BM25_ENABLED",
    "KNOWLEDGE_RERANK_BUDGET_ENABLED",
    "KNOWLEDGE_RERANK_CONCURRENCY",
    "KNOWLEDGE_RERANK_MAX_WINDOWS",
    "KNOWLEDGE_RERANK_TIMEOUT_SECONDS",
    "KNOWLEDGE_RERANK_WINDOWS_PER_CHUNK",
    "LLM_MODEL",
    "LLM_PROVIDER",
    "RERANK_MODEL",
}


def run(command: list[str]) -> str:
    result = subprocess.run(
        command,
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return (result.stdout or "").strip()


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def inspect_container(name: str) -> dict[str, Any]:
    payload = json.loads(run(["docker", "inspect", name]))[0]
    labels = payload.get("Config", {}).get("Labels") or {}
    raw_env = payload.get("Config", {}).get("Env") or []
    selected_env: dict[str, str] = {}
    for entry in raw_env:
        key, separator, value = entry.partition("=")
        if separator and key in ALLOWED_ENV_KEYS:
            selected_env[key] = value
    return {
        "name": name,
        "image": payload.get("Config", {}).get("Image"),
        "image_id": payload.get("Image"),
        "status": payload.get("State", {}).get("Status"),
        "health": (payload.get("State", {}).get("Health") or {}).get("Status"),
        "compose_project": labels.get("com.docker.compose.project"),
        "compose_service": labels.get("com.docker.compose.service"),
        "compose_config_hash": labels.get("com.docker.compose.config-hash"),
        "image_revision": labels.get("org.opencontainers.image.revision"),
        "config": dict(sorted(selected_env.items())),
    }


def capture_containers(prefix: str) -> list[dict[str, Any]]:
    names = [name for name in run(["docker", "ps", "--format", "{{.Names}}"]).splitlines() if name.startswith(prefix)]
    return [inspect_container(name) for name in sorted(names)]


def capture_git() -> dict[str, Any]:
    try:
        head = run(["git", "rev-parse", "HEAD"])
        dirty = bool(run(["git", "status", "--porcelain"]))
        return {"head": head, "working_tree_dirty": dirty}
    except (OSError, subprocess.CalledProcessError):
        return {"head": None, "working_tree_dirty": None}


def build_context(prefix: str) -> dict[str, Any]:
    containers = capture_containers(prefix)
    config_values: dict[str, str] = {}
    for container in containers:
        if container.get("compose_service") in {"api", "worker"}:
            config_values.update(container.get("config", {}))
    config_text = json.dumps(config_values, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "schema_version": "thesis-runtime-context.v1",
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "capture_scope": "running Docker containers with the selected compose project prefix; secrets excluded",
        "git": capture_git(),
        "model": {
            "provider": config_values.get("LLM_PROVIDER"),
            "llm_alias": config_values.get("LLM_MODEL"),
            "knowledge_llm_model": config_values.get("KNOWLEDGE_LLM_MODEL"),
            "analytics_llm_model": config_values.get("ANALYTICS_LLM_MODEL"),
            "embedding_model": config_values.get("EMBEDDING_MODEL") or config_values.get("KNOWLEDGE_EMBEDDING_MODEL"),
            "rerank_model": config_values.get("RERANK_MODEL"),
        },
        "non_secret_config": config_values,
        "non_secret_config_sha256": sha256_text(config_text),
        "containers": containers,
        "secrets_included": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--container-prefix", default="zhanggui-offline-")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    output = (ROOT / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()
    if output.exists() and not args.overwrite:
        parser.error(f"输出已存在：{output}；如需覆盖请传入 --overwrite")
    if ROOT not in output.parents:
        parser.error("输出必须位于项目根目录内")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(build_context(args.container_prefix), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "secrets_included": False}, ensure_ascii=False))


if __name__ == "__main__":
    main()
