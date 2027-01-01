"""只读 PDF 来源的持久化自动入库引擎。"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from zhanggui.knowledge.ingestion.repository import IngestionRepository, Repository

__all__ = ["IngestionRepository", "Repository"]


def __getattr__(name: str):
    # 可见性规则只需加载 models。按需导出仓储，避免 Worker 启动时反向导入尚未初始化的可见性模块。
    if name in __all__:
        from zhanggui.knowledge.ingestion import repository

        return getattr(repository, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
