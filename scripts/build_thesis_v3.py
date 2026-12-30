from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties


ROOT = Path(__file__).resolve().parents[1]
DRAFT = ROOT / "deploy" / "thesis" / "draft"
FIGURE_DIR = DRAFT / "figure-data"
CN_FONT = FontProperties(fname=r"C:\Windows\Fonts\simsun.ttc")
SOURCE = DRAFT / "thesis-draft-v2-polished.md"
OUTPUT = DRAFT / "thesis-draft-v3.md"

METRICS = {
    "rq1": {"strategies": ["A 向量", "B BM25", "C RRF", "D RRF+重排", "E 范围约束"], "mrr": [0.1048, 0.1214, 0.0944, 0.2833, 0.6206], "ndcg": [0.0849, 0.1188, 0.0969, 0.2429, 0.6759]},
    "rq2": {"groups": ["baseline", "controlled"], "coverage": [40 / 60, 21 / 60], "evidence": [0.75, 0.9524]},
    "rq3": {"algorithms": ["equal", "weighted", "TOPSIS"], "ndcg": [0.654467, 0.658447, 0.658447]},
}


def save_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def bar_chart(path: Path, labels: list[str], values: list[float], title: str, ylabel: str, percent: bool = False) -> None:
    fig, ax = plt.subplots(figsize=(8.5, 4.8), dpi=180)
    bars = ax.bar(labels, values, color=["#6b7280", "#64748b", "#0f766e", "#2563eb", "#b45309"][:len(labels)])
    ax.set_title(title, fontproperties=CN_FONT)
    ax.set_ylabel(ylabel, fontproperties=CN_FONT)
    for tick in ax.get_xticklabels() + ax.get_yticklabels():
        tick.set_fontproperties(CN_FONT)
    ax.grid(axis="y", alpha=0.25)
    ax.set_axisbelow(True)
    for bar, value in zip(bars, values):
        label = f"{value * 100:.1f}%" if percent else f"{value:.4f}"
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height(), label, ha="center", va="bottom", fontsize=8, fontproperties=CN_FONT)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def insert_once(md: str, marker: str, label: str, content: str) -> str:
    if label in md or marker not in md:
        return md
    return md.replace(marker, marker + "\n\n" + content, 1)


def add_v3_sections(md: str) -> str:
    marker = "### 2.5 SSE、TOPSIS 与 MCP"
    if marker in md and "### 2.6 现有方法不足与本文切入点" not in md:
        insert = """

### 2.6 现有方法不足与本文切入点

现有 RAG 方法为外部知识接入提供了通用框架，但在商品场景中仍存在三个需要单独处理的问题。第一，检索对象通常以文档相关性为中心，未必能够保证文档属于当前商品和当前发布修订；第二，回答评价常停留在整体正确性，难以定位复合问题中哪一项事实缺少依据；第三，选型系统往往把属性匹配和自然语言解释合并处理，用户难以区分确定性筛选结果与模型推断。本文将商品身份、文档绑定和发布修订前置为硬过滤条件，以事实覆盖矩阵和结论级引用校验控制回答边界，并将硬条件过滤、证据覆盖率与多属性排序拆分为可回放步骤。

"""
        md = md.replace(marker, marker + insert, 1)
    md = insert_once(
        md,
        "每条商品规格除记录规范化值外，还关联来源标题、连续摘录、页码、文档标识与修订标识；缺少完整来源链路的属性仅标记为上下文参考或未知状态。",
        "表4-1 核心模块与职责",
        "| 表4-1 核心模块与职责 | 主要职责 | 关键状态或产物 |\n| --- | --- | --- |\n| 商品目录与规格 | 商品身份、属性字典、确定性规格读取 | 商品范围、规格状态、证据来源 |\n| 知识资料管理 | 资料上传、解析、发布与商品绑定 | 文档、发布修订、绑定关系 |\n| 检索与问答 | 范围过滤、混合召回、证据判断与回答 | 候选证据、引用、边界状态 |\n| 任务编排 | Worker 执行、SSE 续读、取消与终态快照 | run_id、事件序号、结果快照 |\n| 智能选型 | 硬条件过滤、偏好排序与解释 | 候选快照、算法版本、排序理由 |\n\n**表4-1 核心模块与职责。**\n\n| 表4-2 主要实体及关系 | 关系说明 |\n| --- | --- |\n| 商品—属性 | 一个商品对应多个类别属性值 |\n| 商品—文档 | 商品仅使用已绑定资料 |\n| 文档—发布修订 | 问答只读取当前发布修订 |\n| 规格—证据 | 规格值关联来源标题、摘录、页码和适用范围 |\n| 会话—任务—事件 | 会话包含任务，任务通过事件序号支持续读 |\n\n**表4-2 主要实体及关系。**",
    )
    md = insert_once(
        md,
        "图9-2 RQ1 各策略 nDCG@5 对比。",
        "表9-1 RQ1 检索结果",
        "| 表9-1 RQ1 检索结果 | MRR | nDCG@5 | P@5 | Pooled Recall@5 |\n| --- | ---: | ---: | ---: | ---: |\n| A 纯向量 | 0.1048 | 0.0849 | 0.0762 | 0.1548 |\n| B 纯 BM25 | 0.1214 | 0.1188 | 0.1143 | 0.2006 |\n| C RRF | 0.0944 | 0.0969 | 0.1143 | 0.1502 |\n| D RRF+重排 | 0.2833 | 0.2429 | 0.1905 | 0.2946 |\n| E 范围约束 | 0.6206 | 0.6759 | 0.4381 | 0.8669 |\n\n**表9-1 RQ1 检索结果。**",
    )
    md = insert_once(
        md,
        "该权衡作为方法局限与后续校准方向如实保留，不予隐匿。",
        "表9-2 RQ2 证据判断对照",
        "| 表9-2 RQ2 证据判断对照 | baseline | controlled |\n| --- | ---: | ---: |\n| 生成回答 | 40/60 | 21/60 |\n| 事实正确率 | 95.00% | 95.24% |\n| 证据支持率 | 75.00% | 95.24% |\n| 型号范围率 | 100.00% | 100.00% |\n| 平均延迟 | 5411 ms | 2569 ms |\n| P95 延迟 | 12206 ms | 8537 ms |\n| 过度拒答 | 0 | 4 |\n\n**表9-2 RQ2 证据判断对照。**",
    )
    md = insert_once(
        md,
        "其余 9 道边界题保留用于检验无合格候选、未知属性与证据不完整等边界情形。",
        "表9-3 RQ3 选型排序结果",
        "| 表9-3 RQ3 选型排序结果 | NDCG@5 | 硬条件违反率 | 解释覆盖率 |\n| --- | ---: | ---: | ---: |\n| 等权偏好 | 0.654467 | 0 | 1 |\n| 用户加权 | 0.658447 | 0 | 1 |\n| TOPSIS | 0.658447 | 0 | 1 |\n\n**表9-3 RQ3 选型排序结果。**",
    )
    if "图9-1 RQ1" not in md:
        old = "在共同可比题集上，范围约束策略 E 取得 0.6206 的 MRR、0.6759 的 nDCG@5、0.4381 的 Precision@5 与 0.8669 的 Pooled Recall@5。"
        new = old + "图9-1和图9-2给出了各策略的检索指标对比，图中数据来自本项目的 722 条人工评分汇总。\n\n![图9-1 RQ1 各策略 MRR 对比](figure-data/rq1-ranking-metrics.png)\n\n图9-1 RQ1 各策略 MRR 对比。\n\n![图9-2 RQ1 各策略 nDCG@5 对比](figure-data/rq1-quality-metrics.png)\n\n图9-2 RQ1 各策略 nDCG@5 对比。"
        md = md.replace(old, new, 1)
    if "图9-3 RQ2" not in md:
        old = "在响应延迟方面，controlled 的平均耗时为 2569 ms、P95 为 8537 ms，baseline 的平均耗时为 5411 ms、P95 为 12206 ms。"
        new = old + "图9-3和图9-4分别展示回答覆盖率与证据支持率。\n\n![图9-3 RQ2 有效回答覆盖率](figure-data/rq2-coverage.png)\n\n图9-3 RQ2 有效回答覆盖率。\n\n![图9-4 RQ2 证据支持率](figure-data/rq2-evidence.png)\n\n图9-4 RQ2 证据支持率。"
        md = md.replace(old, new, 1)
    if "图9-5 RQ3" not in md:
        old = "在 15 道常规题上，equal 的 NDCG@5 为 0.654467，weighted 与 TOPSIS 均为 0.658447；三种方法的硬条件违反率均为 0，解释覆盖率均为 1。"
        new = old + "图9-5展示三种算法的 NDCG@5 对比。\n\n![图9-5 RQ3 常规题 NDCG@5](figure-data/rq3-ndcg.png)\n\n图9-5 RQ3 常规题 NDCG@5。"
        md = md.replace(old, new, 1)
    return md


def main() -> None:
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    save_json(FIGURE_DIR / "metrics-v3.json", METRICS)
    rq1 = METRICS["rq1"]
    bar_chart(FIGURE_DIR / "rq1-ranking-metrics.png", rq1["strategies"], rq1["mrr"], "RQ1 各检索策略 MRR", "MRR")
    bar_chart(FIGURE_DIR / "rq1-quality-metrics.png", rq1["strategies"], rq1["ndcg"], "RQ1 各检索策略 nDCG@5", "nDCG@5")
    rq2 = METRICS["rq2"]
    bar_chart(FIGURE_DIR / "rq2-coverage.png", rq2["groups"], rq2["coverage"], "RQ2 有效回答覆盖率", "覆盖率", True)
    bar_chart(FIGURE_DIR / "rq2-evidence.png", rq2["groups"], rq2["evidence"], "RQ2 证据支持率", "支持率", True)
    rq3 = METRICS["rq3"]
    bar_chart(FIGURE_DIR / "rq3-ndcg.png", rq3["algorithms"], rq3["ndcg"], "RQ3 常规题 NDCG@5", "NDCG@5")
    md = SOURCE.read_text(encoding="utf-8")
    OUTPUT.write_text(add_v3_sections(md), encoding="utf-8")
    (DRAFT / "README.md").write_text("# 掌柜智元论文交付目录\n\n主稿为 thesis-draft-v3.md，Word 版本为 thesis-draft-v3.docx。\n\nfigure-data 保存由已核实实验汇总生成的图表与指标 JSON。v1、v2 原稿保留用于追溯，v3 只新增证据映射、图表和排版优化。\n", encoding="utf-8")


if __name__ == "__main__":
    main()
