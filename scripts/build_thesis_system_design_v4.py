from __future__ import annotations

import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "deploy/thesis/draft/thesis-draft-v3.md"
OUT = ROOT / "deploy/thesis/draft/thesis-draft-v4-system-design.md"
FIG_DIR = ROOT / "deploy/thesis/draft/system-design-figures-v1"

PALETTE = {"navy": "#17324D", "blue": "#2C6E9B", "teal": "#3F8F8A", "gold": "#C48A3A", "rose": "#A65D69", "ink": "#1F2933", "muted": "#667085", "line": "#B8C4CE", "paper": "#F8FAFC"}

def esc(value: str) -> str:
    return html.escape(value, quote=True)

def svg_start(title: str, width: int = 1600, height: int = 900) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<defs><filter id="shadow" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="5" stdDeviation="8" flood-color="#17324D" flood-opacity=".14"/></filter></defs>',
        '<rect width="100%" height="100%" fill="#FFFFFF"/>',
        f'<text x="70" y="70" font-family="Microsoft YaHei,SimSun,sans-serif" font-size="32" font-weight="700" fill="{PALETTE["navy"]}">{esc(title)}</text>',
    ]

def box(lines: list[str], x: int, y: int, w: int, h: int, fill: str, stroke: str = PALETTE["line"], accent: str | None = None) -> list[str]:
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="18" fill="{fill}" stroke="{stroke}" stroke-width="2" filter="url(#shadow)"/>']
    if accent:
        out.append(f'<rect x="{x}" y="{y}" width="8" height="{h}" rx="4" fill="{accent}"/>')
    start = y + 34
    for index, line in enumerate(lines):
        weight = "700" if index == 0 else "400"
        size = 21 if index == 0 else 17
        out.append(f'<text x="{x + 26}" y="{start + index * 27}" font-family="Microsoft YaHei,SimSun,sans-serif" font-size="{size}" font-weight="{weight}" fill="{PALETTE["ink"]}">{esc(line)}</text>')
    return out

def arrow(x1: int, y1: int, x2: int, y2: int, label: str | None = None, color: str = PALETTE["blue"]) -> list[str]:
    out = [f'<path d="M{x1},{y1} L{x2},{y2}" stroke="{color}" stroke-width="4" fill="none" marker-end="url(#arrow)"/>']
    if label:
        out.append(f'<text x="{(x1 + x2) // 2}" y="{(y1 + y2) // 2 - 10}" text-anchor="middle" font-family="Microsoft YaHei,SimSun,sans-serif" font-size="16" fill="{PALETTE["muted"]}">{esc(label)}</text>')
    return out

def finish(lines: list[str]) -> str:
    lines.insert(1, '<defs><marker id="arrow" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto"><path d="M0,0 L0,6 L9,3 z" fill="#2C6E9B"/></marker></defs>')
    lines.append('</svg>')
    return '\n'.join(lines)

def architecture() -> str:
    s = svg_start("图4-1 系统总体架构")
    s += box(["管理员端", "商品、资料、发布与绑定"], 70, 150, 270, 100, "#EEF5FA", accent=PALETTE["blue"])
    s += box(["普通用户端", "目录、问答、对比与选型"], 70, 300, 270, 100, "#EEF8F6", accent=PALETTE["teal"])
    s += box(["Vue 3 前端", "页面状态、引用与受控预览"], 420, 220, 300, 120, "#F5F8FB", accent=PALETTE["navy"])
    s += box(["FastAPI API 层", "认证、目录、知识、任务、MCP"], 800, 220, 320, 120, "#F5F8FB", accent=PALETTE["blue"])
    s += box(["Worker", "解析、索引、推理、任务编排"], 800, 400, 320, 110, "#FFF8ED", accent=PALETTE["gold"])
    s += box(["MySQL", "商品、修订、规格、任务"], 1220, 150, 270, 100, "#F8F5FF", accent=PALETTE["rose"])
    s += box(["Redis / Milvus", "缓存、向量与检索状态"], 1220, 300, 270, 100, "#F8F5FF", accent=PALETTE["rose"])
    s += box(["Embedding / Reranker / LLM", "表示、重排与语言组织"], 1220, 450, 270, 110, "#FFF8ED", accent=PALETTE["gold"])
    s += box(["MCP 外部工具", "只读、审批、审计、撤销"], 420, 480, 300, 100, "#FFF4F4", accent=PALETTE["rose"])
    s += arrow(340, 200, 420, 260); s += arrow(340, 350, 420, 300); s += arrow(720, 280, 800, 280); s += arrow(1120, 260, 1220, 200); s += arrow(1120, 320, 1220, 350); s += arrow(960, 340, 960, 400); s += arrow(1120, 460, 1220, 500); s += arrow(720, 530, 800, 460, "受控调用", PALETTE["rose"])
    s.append(f'<text x="70" y="760" font-family="Microsoft YaHei,SimSun,sans-serif" font-size="18" fill="{PALETTE["muted"]}">商品范围、资料发布状态和账号权限在服务端校验，外部 MCP 结果不自动写入商品事实。</text>')
    return finish(s)

def flow(title: str, nodes: list[tuple[str, str]], accent: str = PALETTE["blue"]) -> str:
    s = svg_start(title, 1600, 620)
    x, y, w, h, gap = 70, 240, 230, 130, 35
    for i, (head, sub) in enumerate(nodes):
        px = x + i * (w + gap)
        s += box([head, sub], px, y, w, h, "#F8FAFC", accent=accent)
        if i < len(nodes) - 1:
            s += arrow(px + w, y + h // 2, px + w + gap - 8, y + h // 2, color=accent)
    return finish(s)

def er() -> str:
    s = svg_start("图4-6 ER 数据模型与字段匹配", 1800, 1100)
    groups = [("商品域", 60, 130, PALETTE["blue"]), ("知识域", 620, 130, PALETTE["teal"]), ("任务域", 1180, 130, PALETTE["gold"]), ("选型域", 1180, 650, PALETTE["rose"])]
    for name, x, y, color in groups:
        s.append(f'<text x="{x}" y="{y}" font-family="Microsoft YaHei,SimSun,sans-serif" font-size="22" font-weight="700" fill="{color}">{name}</text>')
    s += box(["SKU", "PK sku_id", "brand · model · category"], 60, 180, 260, 120, "#EEF5FA", accent=PALETTE["blue"])
    s += box(["Attribute", "PK attribute_id", "name · data_type · unit"], 60, 380, 260, 120, "#EEF5FA", accent=PALETTE["blue"])
    s += box(["Specification", "FK sku_id · attribute_id", "raw_value · normalized_value · status"], 350, 280, 280, 145, "#EEF5FA", accent=PALETTE["blue"])
    s += box(["KnowledgeDocument", "PK document_id", "title · source fingerprint"], 620, 180, 270, 120, "#EEF8F6", accent=PALETTE["teal"])
    s += box(["KnowledgeRevision", "PK revision_id · FK document_id", "published status"], 620, 380, 270, 120, "#EEF8F6", accent=PALETTE["teal"])
    s += box(["KnowledgeChunk", "chunk_id · document_id · revision_id", "page · excerpt · embedding"], 920, 280, 300, 145, "#EEF8F6", accent=PALETTE["teal"])
    s += box(["Run", "PK run_id · FK session_id", "owner_id · scope · status"], 1180, 180, 280, 120, "#FFF8ED", accent=PALETTE["gold"])
    s += box(["RunEvent", "FK run_id · event_sequence", "event_type · result_snapshot"], 1180, 380, 280, 120, "#FFF8ED", accent=PALETTE["gold"])
    s += box(["SelectionPlan", "owner_id · algorithm_version", "requirements · candidate snapshot"], 1180, 710, 300, 120, "#FFF4F4", accent=PALETTE["rose"])
    s += box(["Session", "PK session_id · owner_id", "catalog context"], 860, 710, 260, 120, "#FFF8ED", accent=PALETTE["gold"])
    for x1, y1, x2, y2, label in [(320,240,350,330,"1:N"),(320,440,350,370,"1:N"),(630,350,620,240,"绑定"),(890,240,920,330,"1:N"),(890,440,920,380,"1:N"),(1320,300,1320,380,"1:N"),(1120,770,1180,770,"1:N")]:
        s += arrow(x1, y1, x2, y2, label, PALETTE["muted"])
    s.append(f'<text x="60" y="1010" font-family="Microsoft YaHei,SimSun,sans-serif" font-size="18" fill="{PALETTE["muted"]}">正式回答证据链：sku_id → document_id → revision_id → chunk_id。模型输出不是商品事实主表。</text>')
    return finish(s)

def make_assets() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    assets = {
        "fig4-1-system-architecture.svg": architecture(),
        "fig4-2-ingestion-flow.svg": flow("图4-2 商品资料入库流程", [("上传", "文件回执"), ("预检", "重复与异常"), ("解析", "文本与页面"), ("分块", "chunk + page"), ("向量化", "Embedding"), ("发布绑定", "当前商品可检索")]),
        "fig4-3-qa-flow.svg": flow("图4-3 商品问答数据流", [("问题输入", "商品上下文"), ("身份解析", "SKU / 型号"), ("范围过滤", "绑定 + 发布修订"), ("混合召回", "BM25 + Vector + RRF"), ("证据判断", "覆盖矩阵"), ("回答决策", "回答 / 澄清 / 拒答")], PALETTE["teal"]),
        "fig4-4-selection-flow.svg": flow("图4-4 智能商品选型流程", [("需求输入", "类别与条件"), ("硬过滤", "必选条件"), ("未知标记", "不将未知视为满足"), ("多属性排序", "等权 / 加权 / TOPSIS"), ("解释生成", "满足 / 不满足 / 未知"), ("方案回读", "快照与版本")], PALETTE["rose"]),
        "fig4-5-task-state.svg": flow("图4-5 统一任务状态机", [("created", "创建"), ("queued", "排队"), ("running", "执行"), ("waiting_input", "等待补充"), ("resuming", "续接"), ("completed", "完成")], PALETTE["gold"]),
        "fig4-6-er-data-model.svg": er(),
        "fig4-7-evidence-boundary.svg": flow("图4-7 证据访问权限边界", [("管理员", "原件、发布、绑定"), ("服务端校验", "SKU / 修订 / owner"), ("受控证据", "摘录、页码、图示"), ("普通用户", "短时效访问"), ("审计撤销", "失效与回读")], PALETTE["navy"]),
    }
    for name, content in assets.items():
        (FIG_DIR / name).write_text(content, encoding="utf-8")

def build_markdown() -> None:
    text = SOURCE.read_text(encoding="utf-8")
    start = text.index("## 第4章 系统总体设计")
    end = text.index("## 第5章 商品证据治理与 RAG 方法")
    chapter4 = """## 第4章 系统总体设计

### 4.1 总体架构

系统采用前后端分离架构。前端承担目录、详情、AI 工作台、智能选型和证据预览，FastAPI 提供认证授权、商品目录、知识治理、任务和 MCP 接口，Worker 负责解析、索引、推理与异步任务调度。MySQL 保存业务实体和状态，Redis 支撑缓存与任务协作，Milvus 保存向量检索数据，模型服务完成表示、重排和语言组织。

![图4-1 系统总体架构](system-design-figures-v1/fig4-1-system-architecture.svg)

系统边界由三个原则确定。商品身份、文档绑定和发布修订由服务端确定，模型不直接修改这些事实。普通用户只能访问受控证据，外部 MCP 输出统一标识为第三方结果。异步任务通过 Worker 执行，并以事件序号和最终快照保证状态可回读。

### 4.2 核心数据关系与 ER 模型

商品 SKU 是问答和选型的中心实体。商品通过规格值关联属性定义，通过文档关联关系连接知识文档和发布修订。文档解析后形成知识分块，分块携带页码和摘录，正式回答的证据链由商品、文档、修订和分块共同限定。会话、运行任务和任务事件负责保存交互范围、执行状态和续读位置。

![图4-6 ER 数据模型与字段匹配](system-design-figures-v1/fig4-6-er-data-model.svg)

表4-1给出核心模块和职责，表4-2给出主要实体关系。ER 图中的字段来自当前目录、知识和任务模块。对于未在当前模型中形成独立持久化实体的模型回答，不将其绘制为商品事实表。

**表4-1 核心模块与职责**

| 模块 | 主要职责 | 关键状态或产物 |
| --- | --- | --- |
| 商品目录与规格 | 商品身份、属性字典、确定性规格读取 | 商品范围、规格状态、证据来源 |
| 知识资料管理 | 资料上传、解析、发布与商品绑定 | 文档、发布修订、绑定关系 |
| 检索与问答 | 范围过滤、混合召回、证据判断与回答 | 候选证据、引用、边界状态 |
| 任务编排 | Worker 执行、SSE 续读、取消与终态快照 | run_id、事件序号、结果快照 |
| 智能选型 | 硬条件过滤、偏好排序与解释 | 候选快照、算法版本、排序理由 |

**表4-2 主要实体及关系**

| 实体关系 | 关系说明 | 关键匹配字段 |
| --- | --- | --- |
| 商品—属性—规格 | 一个商品对应类目属性的规格值 | sku_id、attribute_id |
| 商品—文档—修订 | 商品只使用已绑定的当前发布修订 | sku_id、document_id、revision_id |
| 修订—分块—证据 | 分块提供页码、摘录和检索内容 | revision_id、chunk_id |
| 会话—任务—事件 | 任务按事件序号支持 SSE 续读 | session_id、run_id、event_sequence |
| 商品—选型方案 | 方案保存需求、候选和算法版本 | owner_id、algorithm_version |

**表4-3 核心接口与状态**

| 接口场景 | 输入 | 成功回读 | 失败状态 |
| --- | --- | --- | --- |
| 商品详情 | sku_id | 规格状态与证据来源 | 商品不存在或无权限 |
| 资料处理 | 文档与商品关联 | 解析、发布、绑定状态 | 重复文件、解析失败、未发布 |
| 商品问答 | session_id、商品上下文、问题 | 回答、引用和任务终态 | 型号不明、资料不足、超时、取消 |
| 商品选型 | 需求、算法和候选范围 | 排序、解释和方案快照 | 无候选、必选条件缺失 |

### 4.3 商品资料入库流程

资料处理按照上传、预检、确认、解析、分块、向量化、发布和商品绑定推进。每个阶段独立记录状态，上传成功不等同于知识可检索，绑定完成也不等同于规格已核验。

![图4-2 商品资料入库流程](system-design-figures-v1/fig4-2-ingestion-flow.svg)

### 4.4 商品问答与选型数据流

商品问答先完成身份解析和范围过滤，再执行 BM25、向量召回、RRF 融合和 Reranker 重排，最后进入事实覆盖判断。选型则先依据有效规格执行硬条件过滤，再进行多属性排序。

![图4-3 商品问答数据流](system-design-figures-v1/fig4-3-qa-flow.svg)

![图4-4 智能商品选型流程](system-design-figures-v1/fig4-4-selection-flow.svg)

### 4.5 统一任务状态与安全边界

任务状态统一采用 created、queued、running、waiting_input、resuming、completed、failed 和 cancelled。每个任务保存 run_id、owner_id、session_id、scope、事件序号和结果快照。SSE 断线后优先按事件序号续读，无法续读时回读最终快照，避免静默重复执行。

![图4-5 统一任务状态机](system-design-figures-v1/fig4-5-task-state.svg)

![图4-7 证据访问权限边界](system-design-figures-v1/fig4-7-evidence-boundary.svg)

普通用户仅获取受控摘录、页码、图示或短时效媒体地址。管理员负责资料管理、发布和绑定。外部 MCP 工具采用只读优先、审批和审计机制，第三方结果不自动成为商品事实。


"""
    updated = text[:start] + chapter4 + text[end:]
    updated = updated.replace("figure-data/", "figure-data-v4/")
    updated = updated.replace("![系统边界图](../thesis-delivery/system-boundary.svg)", "![图4-1 系统总体架构](system-design-figures-v1/fig4-1-system-architecture.svg)")
    OUT.write_text(updated, encoding="utf-8")

if __name__ == "__main__":
    make_assets()
    build_markdown()
    print(OUT)
