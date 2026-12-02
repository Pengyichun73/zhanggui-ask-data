from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from dotenv import dotenv_values


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    source = root / ".env"
    if not source.is_file():
        raise SystemExit("请先由 .env.example 配置根目录 .env。")
    values = dotenv_values(source)
    for key in (
        "PLATFORM_DATABASE_URL", "ANALYTICS_META_DATABASE_URL", "ANALYTICS_DW_DATABASE_URL",
        "CUSTOMER_DATABASE_URL", "MILVUS_URI", "ELASTICSEARCH_URL", "LLM_BASE_URL",
    ):
        value = values.get(key)
        if not value:
            continue
        parsed = urlsplit(value)
        if parsed.hostname not in {"127.0.0.1", "localhost"}:
            continue
        credentials = parsed.netloc.rpartition("@")[0]
        endpoint = "host.docker.internal" + (f":{parsed.port}" if parsed.port else "")
        authority = (credentials + "@" if credentials else "") + endpoint
        values[key] = urlunsplit((parsed.scheme, authority, parsed.path, parsed.query, parsed.fragment))
    if str(values.get("KNOWLEDGE_INGEST_ENABLED") or "false").lower() == "true":
        directory = Path(values.get("KNOWLEDGE_SOURCE_HOST_DIR") or "")
        if not values.get("KNOWLEDGE_SOURCE_HOST_DIR") or not directory.is_dir():
            raise SystemExit("KNOWLEDGE_SOURCE_HOST_DIR 必须是已存在的 PDF 来源目录。")
    values["ZHANGGUI_ENV_FILE"] = ".env.docker"
    values["KNOWLEDGE_SOURCE_DIR"] = "/data/knowledge-source"
    values["KNOWLEDGE_ARTIFACTS_DIR"] = "/data/knowledge-artifacts"
    def quote(value: str | None) -> str:
        return "'" + (value or "").replace("\\", "\\\\").replace("'", "\\'") + "'"
    destination = root / ".env.docker"
    destination.write_text("\n".join(f"{key}={quote(value)}" for key, value in values.items()) + "\n", encoding="utf-8")
    print("已从根 .env 生成被 Git 忽略的容器配置；未输出凭据。")


if __name__ == "__main__":
    main()
