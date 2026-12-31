from pathlib import Path
from ipaddress import IPv4Address
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, case_sensitive=False, extra="ignore")

    environment: Literal["local", "staging", "production"] = Field("production", validation_alias="APP_ENV")
    source_sha: str = Field("unknown", validation_alias="APP_SOURCE_SHA")
    image_tag: str = Field("unknown", validation_alias="APP_REVISION")
    trusted_gateway_secret: SecretStr | None = Field(None, validation_alias="TRUSTED_GATEWAY_SECRET")
    app_auth_enabled: bool = Field(False, validation_alias="APP_AUTH_ENABLED")
    app_auth_require_gateway: bool = Field(True, validation_alias="APP_AUTH_REQUIRE_GATEWAY")
    app_auth_cookie_secure: bool = Field(True, validation_alias="APP_AUTH_COOKIE_SECURE")
    app_auth_origins: str = Field("", validation_alias="APP_AUTH_ORIGINS")
    app_auth_session_ttl_seconds: int = Field(24 * 3600, ge=300, le=30 * 24 * 3600, validation_alias="APP_AUTH_SESSION_TTL_SECONDS")
    app_auth_session_max_lifetime_seconds: int = Field(7 * 24 * 3600, ge=300, le=90 * 24 * 3600, validation_alias="APP_AUTH_SESSION_MAX_LIFETIME_SECONDS")
    app_auth_session_cache_ttl_seconds: float = Field(300.0, ge=0, le=3600, validation_alias="APP_AUTH_SESSION_CACHE_TTL_SECONDS")
    mcp_enabled: bool = Field(False, validation_alias="MCP_ENABLED")
    mcp_key_management_enabled: bool = Field(False, validation_alias="MCP_KEY_MANAGEMENT_ENABLED")
    mcp_management_origins: str = Field("", validation_alias="MCP_MANAGEMENT_ORIGINS")
    mcp_container_gateway: IPv4Address | None = Field(None, validation_alias="MCP_CONTAINER_GATEWAY")
    mcp_external_enabled: bool = Field(False, validation_alias="MCP_EXTERNAL_ENABLED")
    mcp_external_kms_key: SecretStr | None = Field(None, validation_alias="MCP_EXTERNAL_KMS_KEY")
    mcp_external_allow_cidrs: str = Field("", validation_alias="MCP_EXTERNAL_ALLOW_CIDRS")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        "INFO", validation_alias="LOG_LEVEL"
    )
    log_format: Literal["json", "console"] = Field("json", validation_alias="LOG_FORMAT")
    ai_max_model_calls: int = Field(12, ge=0, validation_alias="AI_MAX_MODEL_CALLS")
    ai_max_total_tokens: int = Field(32000, ge=0, validation_alias="AI_MAX_TOTAL_TOKENS")
    ai_run_timeout_seconds: float = Field(180, ge=0, validation_alias="AI_RUN_TIMEOUT_SECONDS")
    ai_tracing_enabled: bool = Field(False, validation_alias="AI_TRACING_ENABLED")
    ai_trace_project: str = Field("zhanggui", validation_alias="AI_TRACE_PROJECT")
    cors_allow_origins: str = Field("", validation_alias="CORS_ALLOW_ORIGINS")
    platform_database_url: SecretStr | None = Field(None, validation_alias="PLATFORM_DATABASE_URL")
    catalog_copilot_enabled: bool = Field(False, validation_alias="CATALOG_COPILOT_ENABLED")
    admin_governance_enabled: bool = Field(False, validation_alias="ADMIN_GOVERNANCE_ENABLED")
    admin_ai_mutations_enabled: bool = Field(False, validation_alias="ADMIN_AI_MUTATIONS_ENABLED")
    catalog_management_enabled: bool = Field(False, validation_alias="CATALOG_MANAGEMENT_ENABLED")
    catalog_media_enabled: bool = Field(False, validation_alias="CATALOG_MEDIA_ENABLED")
    catalog_admin_owner_ids: str = Field("", validation_alias="CATALOG_ADMIN_OWNER_IDS")
    catalog_admin_origins: str = Field("", validation_alias="CATALOG_ADMIN_ORIGINS")
    catalog_minio_endpoint: str = Field("", validation_alias="CATALOG_MINIO_ENDPOINT")
    catalog_minio_access_key: SecretStr | None = Field(None, validation_alias="CATALOG_MINIO_ACCESS_KEY")
    catalog_minio_secret_key: SecretStr | None = Field(None, validation_alias="CATALOG_MINIO_SECRET_KEY")
    catalog_minio_bucket: str = Field("zg-catalog-media", pattern=r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$", validation_alias="CATALOG_MINIO_BUCKET")
    catalog_minio_secure: bool = Field(True, validation_alias="CATALOG_MINIO_SECURE")
    catalog_minio_region: str = Field("us-east-1", validation_alias="CATALOG_MINIO_REGION")
    database_pool_size: int = Field(10, ge=1, validation_alias="APP_DATABASE_POOL_SIZE")
    database_max_overflow: int = Field(10, ge=0, validation_alias="APP_DATABASE_MAX_OVERFLOW")
    database_pool_timeout_seconds: float = Field(30, gt=0, validation_alias="APP_DATABASE_POOL_TIMEOUT_SECONDS")
    analytics_meta_database_url: SecretStr | None = Field(
        None, validation_alias="ANALYTICS_META_DATABASE_URL"
    )
    analytics_dw_database_url: SecretStr | None = Field(
        None, validation_alias="ANALYTICS_DW_DATABASE_URL"
    )
    analytics_pool_size: int = Field(5, ge=1, validation_alias="APP_ANALYTICS_POOL_SIZE")
    analytics_max_overflow: int = Field(5, ge=0, validation_alias="APP_ANALYTICS_MAX_OVERFLOW")
    customer_database_url: SecretStr | None = Field(
        None, validation_alias="CUSTOMER_DATABASE_URL"
    )
    customer_fallback_to_dw_instance: bool = Field(
        True, validation_alias="CUSTOMER_FALLBACK_TO_DW_INSTANCE"
    )
    customer_fallback_schema: str = Field(
        "ecs", validation_alias="CUSTOMER_FALLBACK_SCHEMA"
    )
    customer_pool_size: int = Field(5, ge=1, validation_alias="APP_CUSTOMER_POOL_SIZE")
    customer_max_overflow: int = Field(5, ge=0, validation_alias="APP_CUSTOMER_MAX_OVERFLOW")
    customer_default_user_id: str = Field(
        "1001", validation_alias="CUSTOMER_DEFAULT_USER_ID"
    )
    customer_postsale_window_days: int = Field(
        7, ge=0, le=365, validation_alias="CUSTOMER_POSTSALE_WINDOW_DAYS"
    )
    service_business_timezone: str = Field("Asia/Shanghai", validation_alias="SERVICE_BUSINESS_TIMEZONE")
    service_flows_dir: str = Field(
        str(PROJECT_ROOT / "backend/resources/service/flows"), validation_alias="SERVICE_FLOWS_DIR"
    )
    service_domains_dir: str = Field(
        str(PROJECT_ROOT / "backend/resources/service/domains"), validation_alias="SERVICE_DOMAINS_DIR"
    )
    service_flow_validate_on_startup: bool = Field(
        True, validation_alias="SERVICE_FLOW_VALIDATE_ON_STARTUP"
    )
    analytics_max_result_rows: int = Field(200, ge=1, le=5000, validation_alias="ANALYTICS_MAX_RESULT_ROWS")
    analytics_query_timeout_seconds: float = Field(
        30, gt=0, le=300, validation_alias="ANALYTICS_QUERY_TIMEOUT_SECONDS"
    )
    siliconflow_api_key: SecretStr | None = Field(None, validation_alias="SILICONFLOW_API_KEY")
    embedding_base_url: str = Field(
        "https://api.siliconflow.cn/v1", validation_alias="EMBEDDING_BASE_URL"
    )
    embedding_model: str = Field(
        "Qwen/Qwen3-Embedding-0.6B", validation_alias="EMBEDDING_MODEL"
    )
    embedding_dimensions: int = Field(1024, ge=1, validation_alias="EMBEDDING_DIMENSIONS")
    embedding_batch_size: int = Field(16, ge=1, le=64, validation_alias="EMBEDDING_BATCH_SIZE")
    rerank_base_url: str = Field(
        "https://api.siliconflow.cn/v1", validation_alias="RERANK_BASE_URL"
    )
    rerank_model: str = Field(
        "Qwen/Qwen3-Reranker-0.6B", validation_alias="RERANK_MODEL"
    )
    rerank_max_documents: int = Field(64, ge=1, le=500, validation_alias="RERANK_MAX_DOCUMENTS")
    inference_timeout_seconds: float = Field(
        180, gt=0, le=300, validation_alias="INFERENCE_TIMEOUT_SECONDS"
    )
    milvus_uri: str = Field("http://127.0.0.1:19530", validation_alias="MILVUS_URI")
    milvus_column_collection: str = Field(
        "zg_analytics_columns_v1", validation_alias="MILVUS_COLUMN_COLLECTION"
    )
    milvus_metric_collection: str = Field(
        "zg_analytics_metrics_v1", validation_alias="MILVUS_METRIC_COLLECTION"
    )
    suggestions_enabled: bool = Field(True, validation_alias="SUGGESTIONS_ENABLED")
    suggestion_model_name: str = Field("", validation_alias="SUGGESTION_MODEL_NAME")
    suggestion_timeout_seconds: float = Field(15.0, gt=0.1, le=30.0, validation_alias="SUGGESTION_TIMEOUT_SECONDS")
    autocomplete_llm_enabled: bool = Field(False, validation_alias="AUTOCOMPLETE_LLM_ENABLED")
    autocomplete_timeout_ms: int = Field(220, ge=50, le=5000, validation_alias="AUTOCOMPLETE_TIMEOUT_MS")
    elasticsearch_url: str = Field("http://127.0.0.1:19200", validation_alias="ELASTICSEARCH_URL")
    elasticsearch_value_index: str = Field(
        "zg-analytics-value", validation_alias="ELASTICSEARCH_VALUE_INDEX"
    )
    knowledge_chunks_collection: str = Field(
        "kb_chunks", validation_alias="KNOWLEDGE_CHUNKS_COLLECTION"
    )
    knowledge_ingest_collection: str = Field("zg_knowledge_chunks_v2", validation_alias="KNOWLEDGE_INGEST_COLLECTION")
    knowledge_source_dir: str = Field("/data/knowledge-source", validation_alias="KNOWLEDGE_SOURCE_DIR")
    knowledge_artifacts_dir: str = Field("/data/knowledge-artifacts", validation_alias="KNOWLEDGE_ARTIFACTS_DIR")
    knowledge_original_enabled: bool = Field(False, validation_alias="KNOWLEDGE_ORIGINAL_ENABLED")
    knowledge_original_allow_authenticated: bool = Field(False, validation_alias="KNOWLEDGE_ORIGINAL_ALLOW_AUTHENTICATED")
    knowledge_original_allowed_owners: str = Field("", validation_alias="KNOWLEDGE_ORIGINAL_ALLOWED_OWNERS")
    knowledge_original_dir: str = Field("/data/knowledge-originals", validation_alias="KNOWLEDGE_ORIGINAL_DIR")
    knowledge_original_max_bytes: int = Field(32 * 1024 * 1024, ge=1, le=128 * 1024 * 1024, validation_alias="KNOWLEDGE_ORIGINAL_MAX_BYTES")
    knowledge_original_concurrency: int = Field(2, ge=1, le=4, validation_alias="KNOWLEDGE_ORIGINAL_CONCURRENCY")
    knowledge_ingest_enabled: bool = Field(False, validation_alias="KNOWLEDGE_INGEST_ENABLED")
    knowledge_recovery_enabled: bool = Field(False, validation_alias="KNOWLEDGE_RECOVERY_ENABLED")
    knowledge_uploads_enabled: bool = Field(False, validation_alias="KNOWLEDGE_UPLOADS_ENABLED")
    knowledge_governance_read_enabled: bool = Field(False, validation_alias="KNOWLEDGE_GOVERNANCE_READ_ENABLED")
    knowledge_relations_enabled: bool = Field(True, validation_alias="KNOWLEDGE_RELATIONS_ENABLED")
    knowledge_figures_enabled: bool = Field(True, validation_alias="KNOWLEDGE_FIGURES_ENABLED")
    knowledge_async_media_patch_enabled: bool = Field(True, validation_alias="KNOWLEDGE_ASYNC_MEDIA_PATCH_ENABLED")
    knowledge_upload_dir: str = Field("/data/knowledge-uploads", validation_alias="KNOWLEDGE_UPLOAD_DIR")
    knowledge_figures_bucket: str = Field("kb-assets", validation_alias="KNOWLEDGE_FIGURES_BUCKET")
    knowledge_figures_access_key: SecretStr | None = Field(None, validation_alias="KNOWLEDGE_FIGURES_ACCESS_KEY")
    knowledge_figures_secret_key: SecretStr | None = Field(None, validation_alias="KNOWLEDGE_FIGURES_SECRET_KEY")
    knowledge_ingest_manifest: str = Field("/run/ingestion/manifest.json", validation_alias="KNOWLEDGE_INGEST_MANIFEST")
    knowledge_scan_interval_seconds: int = Field(300, ge=30, validation_alias="KNOWLEDGE_SCAN_INTERVAL_SECONDS")
    knowledge_file_stable_seconds: int = Field(15, ge=0, validation_alias="KNOWLEDGE_FILE_STABLE_SECONDS")
    knowledge_ingest_lease_seconds: int = Field(180, ge=30, validation_alias="KNOWLEDGE_INGEST_LEASE_SECONDS")
    knowledge_ingest_max_attempts: int = Field(3, ge=1, le=10, validation_alias="KNOWLEDGE_INGEST_MAX_ATTEMPTS")
    knowledge_ingest_retry_seconds: int = Field(300, ge=30, validation_alias="KNOWLEDGE_INGEST_RETRY_SECONDS")
    knowledge_chunk_chars: int = Field(1400, ge=200, le=6000, validation_alias="KNOWLEDGE_CHUNK_CHARS")
    knowledge_chunk_overlap: int = Field(120, ge=0, le=500, validation_alias="KNOWLEDGE_CHUNK_OVERLAP")
    knowledge_max_pdf_mb: int = Field(200, ge=1, le=1000, validation_alias="KNOWLEDGE_MAX_PDF_MB")
    knowledge_ocr_enabled: bool = Field(False, validation_alias="KNOWLEDGE_OCR_ENABLED")
    knowledge_ocr_device: Literal["auto", "gpu", "cpu"] = Field("auto", validation_alias="KNOWLEDGE_OCR_DEVICE")
    knowledge_ocr_base_url: str = Field("http://ocr:8080", validation_alias="KNOWLEDGE_OCR_BASE_URL")
    knowledge_ocr_model_version: str = Field("PP-OCRv6_small_det+PP-OCRv6_small_rec", min_length=1, validation_alias="KNOWLEDGE_OCR_MODEL_VERSION")
    knowledge_ocr_timeout_seconds: float = Field(60, gt=0, le=300, validation_alias="KNOWLEDGE_OCR_TIMEOUT_SECONDS")
    knowledge_ocr_max_pages: int = Field(100, ge=1, le=1000, validation_alias="KNOWLEDGE_OCR_MAX_PAGES")
    knowledge_ocr_min_score: float = Field(0.5, ge=0, le=1, validation_alias="KNOWLEDGE_OCR_MIN_SCORE")
    knowledge_item_collection: str = Field(
        "kb_item_names", validation_alias="KNOWLEDGE_ITEM_COLLECTION"
    )
    knowledge_embedding_model: str = Field(
        "BAAI/bge-m3", validation_alias="KNOWLEDGE_EMBEDDING_MODEL"
    )
    knowledge_top_k: int = Field(5, ge=1, le=20, validation_alias="KNOWLEDGE_TOP_K")
    knowledge_embedding_cache_ttl_seconds: float = Field(300, ge=0, le=3600, validation_alias="KNOWLEDGE_EMBEDDING_CACHE_TTL_SECONDS")
    cache_enabled: bool = Field(True, validation_alias="CACHE_ENABLED")
    cache_backend: Literal["memory", "redis"] = Field("memory", validation_alias="CACHE_BACKEND")
    redis_url: SecretStr | None = Field(None, validation_alias="REDIS_URL")
    cache_max_entries: int = Field(1024, ge=64, le=50000, validation_alias="CACHE_MAX_ENTRIES")
    knowledge_llm_model: str | None = Field(None, validation_alias="KNOWLEDGE_LLM_MODEL")
    knowledge_llm_reasoning_effort: Literal["none", "minimal", "low", "medium", "high", "xhigh"] | None = Field(None, validation_alias="KNOWLEDGE_LLM_REASONING_EFFORT")
    knowledge_first_text_timeout_seconds: float = Field(60, ge=0, le=180, validation_alias="KNOWLEDGE_FIRST_TEXT_TIMEOUT_SECONDS")
    knowledge_extractive_fallback_enabled: bool = Field(True, validation_alias="KNOWLEDGE_EXTRACTIVE_FALLBACK_ENABLED")
    knowledge_candidate_k: int = Field(20, ge=5, le=100, validation_alias="KNOWLEDGE_CANDIDATE_K")
    knowledge_hybrid_retrieval_enabled: bool = Field(False, validation_alias="KNOWLEDGE_HYBRID_RETRIEVAL_ENABLED")
    knowledge_hybrid_sparse_additions: int = Field(8, ge=0, le=32, validation_alias="KNOWLEDGE_HYBRID_SPARSE_ADDITIONS")
    knowledge_rrf_k: int = Field(60, ge=1, le=1000, validation_alias="KNOWLEDGE_RRF_K")
    knowledge_rrf_sparse_weight: float = Field(1.0, gt=0, le=10, validation_alias="KNOWLEDGE_RRF_SPARSE_WEIGHT")
    knowledge_native_bm25_enabled: bool = Field(False, validation_alias="KNOWLEDGE_NATIVE_BM25_ENABLED")
    knowledge_native_bm25_collection: str = Field("zg_knowledge_bm25_v1", validation_alias="KNOWLEDGE_NATIVE_BM25_COLLECTION")
    knowledge_native_bm25_timeout_seconds: float = Field(5.0, gt=0, le=15, validation_alias="KNOWLEDGE_NATIVE_BM25_TIMEOUT_SECONDS")
    mcp_external_allowed_env_prefixes: str = Field("FIRECRAWL_,EXT_MCP_", validation_alias="MCP_EXTERNAL_ALLOWED_ENV_PREFIXES")
    mcp_external_rate_limit_per_minute: int = Field(30, ge=1, le=600, validation_alias="MCP_EXTERNAL_RATE_LIMIT_PER_MINUTE")
    knowledge_rerank_budget_enabled: bool = Field(False, validation_alias="KNOWLEDGE_RERANK_BUDGET_ENABLED")
    knowledge_rerank_max_windows: int = Field(64, ge=20, le=256, validation_alias="KNOWLEDGE_RERANK_MAX_WINDOWS")
    knowledge_rerank_windows_per_chunk: int = Field(4, ge=1, le=16, validation_alias="KNOWLEDGE_RERANK_WINDOWS_PER_CHUNK")
    knowledge_rerank_timeout_seconds: float = Field(3, gt=0, le=30, validation_alias="KNOWLEDGE_RERANK_TIMEOUT_SECONDS")
    knowledge_min_chunk_chars: int = Field(
        30, ge=0, le=2000, validation_alias="KNOWLEDGE_MIN_CHUNK_CHARS"
    )
    knowledge_min_score: float = Field(
        0.25, ge=0, le=1, validation_alias="KNOWLEDGE_MIN_SCORE"
    )
    knowledge_max_context_chars: int = Field(
        12000, ge=1000, le=100_000, validation_alias="KNOWLEDGE_MAX_CONTEXT_CHARS"
    )
    worker_poll_interval_seconds: float = Field(0.1, gt=0, validation_alias="APP_WORKER_POLL_INTERVAL_SECONDS")
    worker_control_poll_interval_seconds: float = Field(1.0, ge=0.25, le=30, validation_alias="APP_WORKER_CONTROL_POLL_INTERVAL_SECONDS")
    commerce_expiry_scan_interval_seconds: float = Field(
        30.0, ge=1, le=3600, validation_alias="COMMERCE_EXPIRY_SCAN_INTERVAL_SECONDS"
    )
    analytics_fast_path_enabled: bool = Field(False, validation_alias="ANALYTICS_FAST_PATH_ENABLED")
    analytics_deterministic_enabled: bool = Field(False, validation_alias="ANALYTICS_DETERMINISTIC_ENABLED")
    analytics_compact_context_enabled: bool = Field(False, validation_alias="ANALYTICS_COMPACT_CONTEXT_ENABLED")
    analytics_context_max_chars: int = Field(18000, ge=4000, le=100000, validation_alias="ANALYTICS_CONTEXT_MAX_CHARS")
    analytics_llm_model: str | None = Field(None, validation_alias="ANALYTICS_LLM_MODEL")
    analytics_llm_reasoning_effort: Literal["none", "minimal", "low", "medium", "high", "xhigh"] | None = Field(None, validation_alias="ANALYTICS_LLM_REASONING_EFFORT")
    analytics_llm_max_output_tokens: int | None = Field(None, ge=128, le=8192, validation_alias="ANALYTICS_LLM_MAX_OUTPUT_TOKENS")
    analytics_batch_retrieval_enabled: bool = Field(True, validation_alias="ANALYTICS_BATCH_RETRIEVAL_ENABLED")
    progressive_delivery_enabled: bool = Field(False, validation_alias="PROGRESSIVE_DELIVERY_ENABLED")
    knowledge_token_delivery_enabled: bool = Field(False, validation_alias="KNOWLEDGE_TOKEN_DELIVERY_ENABLED")
    knowledge_model_streaming_enabled: bool = Field(True, validation_alias="KNOWLEDGE_MODEL_STREAMING_ENABLED")
    knowledge_rerank_concurrency: int = Field(2, ge=1, le=4, validation_alias="KNOWLEDGE_RERANK_CONCURRENCY")
    worker_lease_seconds: int = Field(60, ge=15, validation_alias="APP_WORKER_LEASE_SECONDS")
    worker_concurrency: int = Field(3, ge=1, le=16, validation_alias="APP_WORKER_CONCURRENCY")
    worker_health_file: str = Field("/tmp/zhanggui-worker-health.json", validation_alias="WORKER_HEALTH_FILE")
    llm_provider: str = Field("openai", validation_alias="LLM_PROVIDER")
    llm_model: str | None = Field(None, validation_alias="LLM_MODEL")
    llm_api_key: SecretStr | None = Field(None, validation_alias="LLM_API_KEY")
    llm_base_url: str | None = Field(None, validation_alias="LLM_BASE_URL")
    llm_fallback_provider: str = Field("openai", validation_alias="LLM_FALLBACK_PROVIDER")
    llm_fallback_model: str | None = Field(None, validation_alias="LLM_FALLBACK_MODEL")
    llm_fallback_api_key: SecretStr | None = Field(None, validation_alias="LLM_FALLBACK_API_KEY")
    llm_fallback_base_url: str | None = Field(None, validation_alias="LLM_FALLBACK_BASE_URL")
    llm_timeout_seconds: float = Field(180, gt=0, validation_alias="LLM_TIMEOUT_SECONDS")
    llm_request_streaming_enabled: bool = Field(True, validation_alias="LLM_REQUEST_STREAMING_ENABLED")
    auto_router_llm_model: str | None = Field(None, validation_alias="AUTO_ROUTER_LLM_MODEL")
    auto_router_timeout_seconds: float = Field(5, gt=0, le=15, validation_alias="AUTO_ROUTER_TIMEOUT_SECONDS")
    knowledge_nli_enabled: bool = Field(True, validation_alias="KNOWLEDGE_NLI_ENABLED")
    knowledge_nli_endpoint: str | None = Field(None, validation_alias="KNOWLEDGE_NLI_ENDPOINT")
    knowledge_nli_timeout_seconds: float = Field(4.0, gt=0.2, le=30.0, validation_alias="KNOWLEDGE_NLI_TIMEOUT_SECONDS")

    @property
    def database_dsn(self) -> str | None:
        return _secret_or_none(self.platform_database_url)

    @property
    def analytics_meta_dsn(self) -> str | None:
        return _secret_or_none(self.analytics_meta_database_url)

    @property
    def analytics_dw_dsn(self) -> str | None:
        return _secret_or_none(self.analytics_dw_database_url)

    @property
    def customer_dsn(self) -> str | None:
        """客服库连接串。

        未显式配置时回退到与 dw 同实例的 `ecs` 库：迁移期旧交易库仍在原实例，
        切换库名即可读取，无需复制口令。显式配置始终优先。
        """
        explicit = _secret_or_none(self.customer_database_url)
        if explicit:
            return explicit
        if not self.customer_fallback_to_dw_instance:
            return None
        dw = _secret_or_none(self.analytics_dw_database_url)
        if not dw:
            return None
        base, _, _ = dw.rpartition("/")
        return f"{base}/{self.customer_fallback_schema}"

    @property
    def siliconflow_key(self) -> str | None:
        return _secret_or_none(self.siliconflow_api_key)

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_allow_origins.split(",") if origin.strip()]


def _secret_or_none(value: SecretStr | None) -> str | None:
    if value is None:
        return None
    stripped = value.get_secret_value().strip()
    return stripped or None


def load_settings() -> Settings:
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    return Settings()
