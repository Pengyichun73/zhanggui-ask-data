#!/usr/bin/env python3
"""
掌柜智元 V2.0 — 双角色业务数据 + 旗舰规格手册 PDF + MinIO 页图 + PyMuPDF 归一化 BBox 幂等补全脚本

运行方式（在宿主机 PowerShell，需要已安装 PyMuPDF `fitz` 与 `minio` / `pymysql` 或自动通过 API 容器落库）:
  1. 本脚本第 1 阶段在宿主机用 PyMuPDF 生成 6 款旗舰型号的 2 页规范规格手册 PDF、
     150 DPI 页图 PNG 和真实归一化 [x1, y1, x2, y2] BBox 坐标清单 JSON（保存于 data/catalog-flagship-manuals/）。
  2. 第 2 阶段将 PNG 上传到 MinIO `kb-assets`，并通过 `docker exec zhanggui-offline-api-1` 幂等写入
     zg_platform / ecs / zg_dw（或直接由 --apply-db-only 在容器内执行）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "data" / "catalog-flagship-manuals"

FLAGSHIP_SKUS = [
    "asus-fa507nu",
    "sku-huawei-matebook-pro-s",
    "sku-xtep-160x-5-0",
    "sku-decathlon-mh500-jacket",
    "sku-decathlon-nbr-yoga-mat-10mm",
    "h3c-er2100",
]

FONT_CANDIDATES = [
    Path(r"C:\Windows\Fonts\msyh.ttc"),
    Path(r"C:\Windows\Fonts\msyh.ttf"),
    Path(r"C:\Windows\Fonts\simhei.ttf"),
    Path(r"C:\Windows\Fonts\simsun.ttc"),
]


def _run_api_python(code: str, stdin_payload: str | None = None) -> str:
    proc = subprocess.run(
        ["docker", "exec", "-i", "zhanggui-offline-api-1", "python", "-c", code],
        input=stdin_payload,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"api python failed ({proc.returncode}):\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}")
    return proc.stdout


def fetch_flagship_metadata() -> list[dict]:
    code = r"""
import asyncio, json, sys
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import text
from zhanggui.core.config import Settings

skus = json.loads(sys.stdin.read())
async def main():
    eng = create_async_engine(Settings().platform_database_url.get_secret_value())
    out = []
    async with eng.connect() as c:
        for sid in skus:
            r = await c.execute(text('''
                SELECT s.id AS sku_id, s.product_id, p.brand, p.name, s.model_code,
                       p.description, s.catalog_version, s.variant_label
                FROM catalog_skus s
                JOIN catalog_products p ON p.id = s.product_id
                WHERE s.id = :sid
            '''), {"sid": sid})
            row = r.fetchone()
            if not row:
                continue
            item = dict(row._mapping)
            rs = await c.execute(text('''
                SELECT v.attribute_id, a.label, a.canonical_unit, a.value_type,
                       v.quality, v.text_value, CAST(v.numeric_value AS CHAR) AS numeric_value,
                       v.boolean_value, v.raw_value, v.raw_unit, v.source_excerpt
                FROM catalog_spec_values v
                JOIN catalog_spec_attributes a ON a.id = v.attribute_id
                WHERE v.sku_id = :sid AND v.quality = 'known'
                ORDER BY a.display_order ASC, a.id ASC
            '''), {"sid": sid})
            specs = []
            for sr in rs:
                sd = dict(sr._mapping)
                if sd["text_value"] is not None:
                    val = str(sd["text_value"])
                elif sd["numeric_value"] is not None:
                    val = str(sd["numeric_value"]).rstrip("0").rstrip(".") if "." in str(sd["numeric_value"]) else str(sd["numeric_value"])
                    if sd["canonical_unit"]:
                        val = f"{val} {sd['canonical_unit']}"
                elif sd["boolean_value"] is not None:
                    val = "支持 / 是" if sd["boolean_value"] else "不支持 / 否"
                else:
                    val = str(sd["raw_value"] or "")
                    if sd["raw_unit"]:
                        val = f"{val} {sd['raw_unit']}"
                sd["display_value"] = val.strip()
                if sd["display_value"]:
                    specs.append(sd)
            item["specs"] = specs
            out.append(item)
    await eng.dispose()
    print(json.dumps(out, ensure_ascii=False))
asyncio.run(main())
"""
    raw = _run_api_python(code, json.dumps(FLAGSHIP_SKUS, ensure_ascii=False))
    return json.loads(raw.strip().splitlines()[-1])


def pick_font() -> Path:
    for p in FONT_CANDIDATES:
        if p.exists():
            return p
    raise FileNotFoundError("No Chinese TrueType font found under C:\\Windows\\Fonts")


def build_pdf_and_anchors(item: dict, font_path: Path) -> dict:
    import fitz

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    sid = item["sku_id"]
    pdf_path = OUT_DIR / f"{sid}-spec-manual.pdf"
    doc = fitz.open()
    page1 = doc.new_page(width=595, height=842)  # A4
    fontname = "zh"
    page1.insert_font(fontname=fontname, fontfile=str(font_path))

    # Header bar
    page1.draw_rect(fitz.Rect(0, 0, 595, 76), color=None, fill=(0.118, 0.227, 0.541))
    page1.insert_text((36, 36), f"{item['brand']} · 技术规格与使用参考手册", fontsize=17, fontname=fontname, color=(1, 1, 1))
    page1.insert_text((36, 58), f"型号代码：{item['model_code']}    |    SKU：{sid}    |    掌柜智元受控归档示例手册 v1.0", fontsize=10, fontname=fontname, color=(0.86, 0.91, 1.0))

    # Product overview
    page1.insert_text((36, 108), f"1. 产品概述：{item['name']}", fontsize=13, fontname=fontname, color=(0.06, 0.09, 0.16))
    desc = (item.get("description") or f"{item['brand']} {item['name']}（{item['model_code']}）结构化技术参数与维护说明。").strip()
    page1.insert_textbox(fitz.Rect(36, 118, 559, 178), desc[:240], fontsize=9.5, fontname=fontname, color=(0.28, 0.33, 0.41), lineheight=1.5)

    # Specification table
    page1.insert_text((36, 200), "2. 核心技术参数表（已核实条目 · 供溯源框选）", fontsize=13, fontname=fontname, color=(0.06, 0.09, 0.16))
    y = 216
    row_h = 34
    # Table header
    page1.draw_rect(fitz.Rect(36, y, 559, y + 26), color=(0.82, 0.85, 0.90), fill=(0.95, 0.96, 0.98))
    page1.insert_text((48, y + 17), "技术参数", fontsize=9.5, fontname=fontname, color=(0.20, 0.25, 0.33))
    page1.insert_text((190, y + 17), "资料核实值", fontsize=9.5, fontname=fontname, color=(0.20, 0.25, 0.33))
    page1.insert_text((385, y + 17), "参数编码 / 边界说明", fontsize=9.5, fontname=fontname, color=(0.20, 0.25, 0.33))
    y += 26

    specs = item["specs"][:12]
    anchors = []
    for idx, sp in enumerate(specs):
        bg = (1, 1, 1) if idx % 2 == 0 else (0.98, 0.985, 0.995)
        rect = fitz.Rect(36, y, 559, y + row_h)
        page1.draw_rect(rect, color=(0.88, 0.91, 0.94), fill=bg, width=0.6)
        label_txt = str(sp["label"])
        val_txt = str(sp["display_value"])
        if len(val_txt) > 28:
            val_txt = val_txt[:27] + "…"
        note_txt = f"{sp['attribute_id']}"
        page1.insert_text((48, y + 21), label_txt, fontsize=9.5, fontname=fontname, color=(0.06, 0.09, 0.16))
        page1.insert_text((190, y + 21), val_txt, fontsize=9.5, fontname=fontname, color=(0.118, 0.227, 0.541))
        page1.insert_text((385, y + 21), note_txt, fontsize=8.5, fontname=fontname, color=(0.39, 0.45, 0.55))

        # Exact normalized bbox for this spec row (focusing on label + value region)
        box_rect = fitz.Rect(40, y + 3, 380, y + row_h - 3)
        anchors.append({
            "attribute_id": sp["attribute_id"],
            "page_number": 1,
            "bbox_x1": round(max(0.0, box_rect.x0 / 595.0), 4),
            "bbox_y1": round(max(0.0, box_rect.y0 / 842.0), 4),
            "bbox_x2": round(min(1.0, box_rect.x1 / 595.0), 4),
            "bbox_y2": round(min(1.0, box_rect.y1 / 842.0), 4),
            "matched_text": f"{label_txt}：{val_txt}"[:240],
        })
        y += row_h

    # Footer notice page 1
    page1.insert_text((36, 808), "掌柜智元 V2.0 · 公开目录受控参考手册（第 1 页 / 共 2 页）· 仅供课程演示与参数溯源框选验证", fontsize=8.5, fontname=fontname, color=(0.45, 0.50, 0.58))

    # Page 2: Usage, Troubleshooting & After-sale Boundary
    page2 = doc.new_page(width=595, height=842)
    page2.insert_font(fontname=fontname, fontfile=str(font_path))
    page2.draw_rect(fitz.Rect(0, 0, 595, 52), color=None, fill=(0.95, 0.96, 0.98))
    page2.insert_text((36, 32), f"{item['brand']} {item['model_code']} · 维护保养、常见排查与售后边界", fontsize=13, fontname=fontname, color=(0.06, 0.09, 0.16))
    sections = [
        ("一、使用前检查与日常保养", f"使用 {item['name']} 前请核对型号标识（{item['model_code']}）及外包装完整性。日常存放于干燥通风环境，避免高温直晒、强酸碱接触或超负荷使用。"),
        ("二、常见异常排查步骤", "1）若出现连接或性能异常，请先核对供电/连接状态与环境条件；\n2）确认是否按说明书规定执行初始化或恢复出厂设置；\n3）如仍未恢复，请保留故障现象记录并联系官方售后或提交只读核验工单。"),
        ("三、退换货与售后边界提示", "签收 7 日内且商品完好可申请核验无理由退换；超过 30 日通常超出基础退换窗口，建议优先查询保修/维修政策或参考平台同品类替代升级型号。"),
    ]
    sy = 92
    for title, body in sections:
        page2.insert_text((36, sy), title, fontsize=11.5, fontname=fontname, color=(0.118, 0.227, 0.541))
        page2.draw_line((36, sy + 6), (559, sy + 6), color=(0.82, 0.85, 0.90), width=0.8)
        page2.insert_textbox(fitz.Rect(36, sy + 14, 559, sy + 104), body, fontsize=9.8, fontname=fontname, color=(0.20, 0.25, 0.33), lineheight=1.6)
        sy += 126
    page2.insert_text((36, 808), "掌柜智元 V2.0 · 公开目录受控参考手册（第 2 页 / 共 2 页）· 本手册为演示结构化技术规格汇编", fontsize=8.5, fontname=fontname, color=(0.45, 0.50, 0.58))

    if pdf_path.exists():
        pdf_path.unlink(missing_ok=True)
    doc.save(pdf_path, deflate=True)
    pdf_bytes = pdf_path.read_bytes()
    pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()

    pages_meta = []
    for pno in range(len(doc)):
        pix = doc[pno].get_pixmap(dpi=150, alpha=False)
        png_path = OUT_DIR / f"{sid}-page-{pno + 1}.png"
        pix.save(str(png_path))
        png_bytes = png_path.read_bytes()
        pages_meta.append({
            "page_number": pno + 1,
            "png_path": str(png_path),
            "width": pix.width,
            "height": pix.height,
            "sha256": hashlib.sha256(png_bytes).hexdigest(),
            "size": len(png_bytes),
        })
    doc.close()

    return {
        "sku_id": sid,
        "product_id": item["product_id"],
        "brand": item["brand"],
        "name": item["name"],
        "model_code": item["model_code"],
        "pdf_path": str(pdf_path),
        "pdf_sha256": pdf_sha,
        "pdf_size": len(pdf_bytes),
        "page_count": len(pages_meta),
        "pages": pages_meta,
        "anchors": anchors,
    }


def upload_and_seed_all(manifest: list[dict]) -> str:
    # Copy PNGs into container /tmp/flagship_assets
    _run_api_python("import os; os.makedirs('/tmp/flagship_assets', exist_ok=True)")
    for item in manifest:
        for pg in item["pages"]:
            p = Path(pg["png_path"])
            subprocess.run(
                ["docker", "cp", str(p), f"zhanggui-offline-api-1:/tmp/flagship_assets/{p.name}"],
                check=True,
            )

    seed_code = r"""
import asyncio, hashlib, json, os, sys
from datetime import datetime, timedelta
from pathlib import Path
from minio import Minio
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import text
from zhanggui.core.config import Settings

manifest = json.loads(sys.stdin.read())
now = datetime.utcnow().replace(microsecond=0)

def sha64(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()

async def main():
    s = Settings()
    # 1) Upload PNGs to MinIO kb-assets
    mc = Minio(
        s.catalog_minio_endpoint,
        access_key=s.knowledge_figures_access_key.get_secret_value(),
        secret_key=s.knowledge_figures_secret_key.get_secret_value(),
        secure=bool(s.catalog_minio_secure),
    )
    bucket = s.knowledge_figures_bucket or "kb-assets"
    # Skip bucket_exists (read-only IAM may deny HEAD bucket) - fput_object works directly on kb-assets

    plat_eng = create_async_engine(s.platform_database_url.get_secret_value())
    ecs_eng = create_async_engine(s.customer_database_url.get_secret_value())
    dw_eng = create_async_engine(s.analytics_dw_database_url.get_secret_value())

    stats = {"docs": 0, "figures": 0, "anchors": 0, "proposals": 0, "sku_models": 0, "orders": 0, "dw_facts": 0}

    async with plat_eng.begin() as pc:
        # A. Flagship PDFs, revisions, figures, document links, spec evidence anchors
        for item in manifest:
            sid = item["sku_id"]
            doc_id = item["pdf_sha256"]
            rev_id = sha64(f"rev-flagship-{sid}-v1")
            title = f"{item['brand']} {item['model_code']} 技术规格与维护参考手册"[:255]

            await pc.execute(text('''
                INSERT INTO knowledge_ingest_documents
                  (id, sha256, title, size_bytes, latest_revision_id, published_revision_id, created_at, updated_at)
                VALUES (:id, :sha, :title, :sz, :rev, :rev, :now, :now)
                ON DUPLICATE KEY UPDATE
                  title=VALUES(title), latest_revision_id=VALUES(latest_revision_id),
                  published_revision_id=VALUES(published_revision_id), updated_at=VALUES(updated_at)
            '''), {"id": doc_id, "sha": item["pdf_sha256"], "title": title, "sz": item["pdf_size"], "rev": rev_id, "now": now})

            await pc.execute(text('''
                INSERT INTO knowledge_ingest_revisions
                  (id, document_id, pipeline_version, collection_name, embedding_model, vector_mode,
                   status, attempts, page_count, chunk_count, embedded_chunks, indexed_chunks,
                   published_at, created_at, updated_at)
                VALUES (:rev, :doc, 'flagship-v1', :col, :emb, 'dense',
                        'published', 1, :pc, 2, 2, 2, :now, :now, :now)
                ON DUPLICATE KEY UPDATE
                  status='published', page_count=VALUES(page_count), updated_at=VALUES(updated_at)
            '''), {"rev": rev_id, "doc": doc_id, "col": s.knowledge_ingest_collection, "emb": s.knowledge_embedding_model, "pc": item["page_count"], "now": now})
            stats["docs"] += 1

            for pg in item["pages"]:
                fname = pg["png_path"].replace("\\", "/").split("/")[-1]
                local_path = f"/tmp/flagship_assets/{fname}"
                obj_key = f"flagship/{sid}/page-{pg['page_number']}.png"
                mc.fput_object(bucket, obj_key, local_path, content_type="image/png")
                fig_id = sha64(f"fig-flagship-{sid}-p{pg['page_number']}")[:32]
                await pc.execute(text('''
                    INSERT INTO knowledge_figure_assets
                      (id, document_id, revision_id, page_number, figure_index, caption,
                       minio_bucket, minio_object_key, mime_type, width, height, sha256, status, created_at)
                    VALUES (:id, :doc, :rev, :pno, 1, :cap, :bkt, :obj, 'image/png', :w, :h, :sha, 'active', :now)
                    ON DUPLICATE KEY UPDATE
                      minio_object_key=VALUES(minio_object_key), status='active', width=VALUES(width), height=VALUES(height)
                '''), {
                    "id": fig_id, "doc": doc_id, "rev": rev_id, "pno": pg["page_number"],
                    "cap": f"{item['brand']} {item['model_code']} 规格手册第 {pg['page_number']} 页原件",
                    "bkt": bucket, "obj": obj_key, "w": pg["width"], "h": pg["height"],
                    "sha": pg["sha256"], "now": now,
                })
                stats["figures"] += 1

            link_id = sha64(f"link-flagship-{sid}")[:32]
            await pc.execute(text('''
                INSERT INTO catalog_document_links
                  (id, sku_id, title, document_id, revision_id, source_url, source_document_sha256, basis, confirmed, access_scope)
                VALUES (:id, :sid, :title, :doc, :rev, NULL, :sha, :basis, 1, 'public_catalog')
                ON DUPLICATE KEY UPDATE
                  title=VALUES(title), document_id=VALUES(document_id), revision_id=VALUES(revision_id),
                  source_document_sha256=VALUES(source_document_sha256), confirmed=1, access_scope='public_catalog'
            '''), {
                "id": link_id, "sid": sid, "title": title, "doc": doc_id, "rev": rev_id,
                "sha": item["pdf_sha256"], "basis": "掌柜智元 V2.0 旗舰演示手册（PyMuPDF 页图与真实归一化 BBox 溯源）",
            })

            for anc in item["anchors"]:
                aid = anc["attribute_id"]
                await pc.execute(text('''
                    UPDATE catalog_spec_values
                    SET source_title = :title,
                        source_document_sha256 = :sha,
                        page_start = 1,
                        page_end = 1,
                        source_excerpt = :excerpt
                    WHERE sku_id = :sid AND attribute_id = :aid AND quality = 'known'
                '''), {
                    "title": title, "sha": item["pdf_sha256"],
                    "excerpt": anc["matched_text"], "sid": sid, "aid": aid,
                })
                anc_id = sha64(f"anc-flagship-{sid}-{aid}")[:32]
                await pc.execute(text('''
                    INSERT INTO catalog_spec_evidence_anchors
                      (id, sku_id, attribute_id, document_sha256, revision_id, page_number,
                       anchor_mode, bbox_x1, bbox_y1, bbox_x2, bbox_y2, matched_text,
                       confidence, extractor_version, created_at, updated_at)
                    VALUES (:id, :sid, :aid, :sha, :rev, :pno, 'bbox', :x1, :y1, :x2, :y2, :txt,
                            0.96, 'pymupdf-flagship-v1', :now, :now)
                    ON DUPLICATE KEY UPDATE
                      document_sha256=VALUES(document_sha256), revision_id=VALUES(revision_id),
                      page_number=VALUES(page_number), anchor_mode='bbox',
                      bbox_x1=VALUES(bbox_x1), bbox_y1=VALUES(bbox_y1), bbox_x2=VALUES(bbox_x2), bbox_y2=VALUES(bbox_y2),
                      matched_text=VALUES(matched_text), confidence=0.96, updated_at=VALUES(updated_at)
                '''), {
                    "id": anc_id, "sid": sid, "aid": aid, "sha": item["pdf_sha256"], "rev": rev_id,
                    "pno": anc["page_number"], "x1": anc["bbox_x1"], "y1": anc["bbox_y1"],
                    "x2": anc["bbox_x2"], "y2": anc["bbox_y2"], "txt": anc["matched_text"], "now": now,
                })
                stats["anchors"] += 1

        # B. Bind regular user customer02 -> ECS customer 1008
        await pc.execute(text('''
            INSERT INTO service_customer_grants (owner_id, source_system, customer_id, active, demo)
            VALUES ('account:1f2f3679886940728578a8da5e0c2b27', 'ecs', '1008', 1, 0)
            ON DUPLICATE KEY UPDATE active=1, demo=0
        '''))

        # C. Seed 8 ai_mutation_proposals for admin (5 pending + 3 settled)
        admin_owner = 'account:e0fe7027d1774df8a92dedff5df334b5'
        sku_ver_rows = (await pc.execute(text("SELECT id, model_code, variant_label, catalog_version FROM catalog_skus LIMIT 20"))).fetchall()
        sku_map = {r[0]: {"model_code": r[1], "variant_label": r[2], "catalog_version": int(r[3])} for r in sku_ver_rows}
        # Fetch manifest SKUs specifically
        m_ids = [m["sku_id"] for m in manifest]
        if m_ids:
            q_marks = ",".join(f":s{i}" for i in range(len(m_ids)))
            m_rows = (await pc.execute(text(f"SELECT id, model_code, variant_label, catalog_version FROM catalog_skus WHERE id IN ({q_marks})"), {f"s{i}": v for i, v in enumerate(m_ids)})).fetchall()
            for r in m_rows:
                sku_map[r[0]] = {"model_code": r[1], "variant_label": r[2], "catalog_version": int(r[3])}

        proposals = []
        # 3 pending document_link.bind
        for idx, m in enumerate(manifest[:3]):
            sid = m["sku_id"]
            sv = sku_map[sid]
            doc_id = m["pdf_sha256"]
            rev_id = sha64(f"rev-flagship-{sid}-v1")
            title = f"{m['brand']} {m['model_code']} 技术规格与维护参考手册"
            proposals.append({
                "id": sha64(f"prop-demo-bind-pending-{idx}")[:32],
                "key": f"demo-seed-bind-pending-{idx}",
                "cmd_type": "catalog.document_link.bind",
                "status": "pending",
                "cmd": {"command_type": "catalog.document_link.bind", "document_ids": [doc_id]},
                "changes": [{
                    "document_id": doc_id, "document_title": title, "revision_id": rev_id,
                    "sku_id": sid, "model_code": sv["model_code"], "brand": m["brand"],
                    "product_name": m["name"], "confidence": "high",
                    "evidence_excerpt": f"文档封面明确包含型号 {m['model_code']} 与 {m['name']} 完整规格表。",
                    "reason": "型号代码与产品名称完全一致，建议确认关联。",
                    "already_linked": False, "expected_version": sv["catalog_version"],
                }],
                "versions": {"skus": {sid: sv["catalog_version"]}, "revisions": {doc_id: rev_id}},
                "result": None,
                "resolved_at": None,
                "expires_at": now + timedelta(days=30),
            })
        # 2 pending variant_label.set
        for idx, (m, new_label) in enumerate(zip(manifest[3:5], ["V2.0 旗舰演示版", "官方核验版"])):
            sid = m["sku_id"]
            sv = sku_map[sid]
            proposals.append({
                "id": sha64(f"prop-demo-label-pending-{idx}")[:32],
                "key": f"demo-seed-label-pending-{idx}",
                "cmd_type": "catalog.variant_label.set",
                "status": "pending",
                "cmd": {"command_type": "catalog.variant_label.set", "variant_label": new_label},
                "changes": [{
                    "sku_id": sid, "model_code": sv["model_code"],
                    "before": sv["variant_label"], "after": new_label,
                    "expected_version": sv["catalog_version"],
                }],
                "versions": {sid: sv["catalog_version"]},
                "result": None,
                "resolved_at": None,
                "expires_at": now + timedelta(days=30),
            })
        # 3 settled historical proposals (2 confirmed, 1 rejected)
        hist_specs = [
            (0, "confirmed", "已核验归档版", 2),
            (1, "confirmed", "政采推荐版", 1),
            (2, "rejected", "临时草稿版", 0),
        ]
        for idx, st, lbl, days_ago in hist_specs:
            m = manifest[idx]
            sid = m["sku_id"]
            sv = sku_map[sid]
            resolved_ts = now - timedelta(days=days_ago)
            proposals.append({
                "id": sha64(f"prop-demo-hist-{idx}")[:32],
                "key": f"demo-seed-hist-{idx}",
                "cmd_type": "catalog.variant_label.set",
                "status": st,
                "cmd": {"command_type": "catalog.variant_label.set", "variant_label": lbl},
                "changes": [{
                    "sku_id": sid, "model_code": sv["model_code"],
                    "before": sv["variant_label"], "after": lbl,
                    "expected_version": sv["catalog_version"],
                }],
                "versions": {sid: sv["catalog_version"]},
                "result": {
                    "idempotency_key": f"demo-seed-hist-resolve-{idx}",
                    "request_hash": sha64(f"resolve-{idx}"),
                    "changed": [{"sku_id": sid, "catalog_version": sv["catalog_version"]}] if st == "confirmed" else [],
                    "projection_status": "not_required",
                },
                "resolved_at": resolved_ts,
                "expires_at": resolved_ts + timedelta(days=7),
            })

        for p in proposals:
            await pc.execute(text('''
                INSERT INTO ai_mutation_proposals
                  (id, owner_id, idempotency_key, request_hash, command_type, status,
                   target_count, command_json, preview_json, expected_versions_json, result_json,
                   version, created_at, expires_at, resolved_at)
                VALUES
                  (:id, :owner, :key, :rhash, :ctype, :status,
                   :tcnt, :cjson, :pjson, :evjson, :resjson,
                   1, :now, :exp, :res_at)
                ON DUPLICATE KEY UPDATE
                  status=VALUES(status), expires_at=VALUES(expires_at), preview_json=VALUES(preview_json),
                  expected_versions_json=VALUES(expected_versions_json), result_json=VALUES(result_json)
            '''), {
                "id": p["id"], "owner": admin_owner, "key": p["key"], "rhash": sha64(p["key"]),
                "ctype": p["cmd_type"], "status": p["status"], "tcnt": len(p["changes"]),
                "cjson": json.dumps(p["cmd"], ensure_ascii=False),
                "pjson": json.dumps({"changes": p["changes"]}, ensure_ascii=False),
                "evjson": json.dumps(p["versions"], ensure_ascii=False),
                "resjson": json.dumps(p["result"], ensure_ascii=False) if p["result"] else None,
                "now": now - timedelta(hours=2), "exp": p["expires_at"], "res_at": p["resolved_at"],
            })
            stats["proposals"] += 1

    # D. Expand service_sku_models (3 -> 25+) using real ecs.sku_info items
    async with ecs_eng.connect() as ec:
        ecs_skus = (await ec.execute(text("SELECT sku_id, sku_name, sku_category FROM sku_info ORDER BY sku_id LIMIT 60"))).fetchall()
    async with plat_eng.begin() as pc:
        existing_prods = (await pc.execute(text("SELECT DISTINCT product_id FROM service_sku_models LIMIT 10"))).fetchall()
        # Only bridge using valid FK parent table rows (skip if table FK targets a separate product registry)
        try:
            fk_info = (await pc.execute(text('''
                SELECT REFERENCED_TABLE_NAME FROM information_schema.KEY_COLUMN_USAGE
                WHERE TABLE_SCHEMA='zg_platform' AND TABLE_NAME='service_sku_models' AND COLUMN_NAME='product_id' AND REFERENCED_TABLE_NAME IS NOT NULL
                LIMIT 1
            '''))).fetchone()
            ref_tbl = fk_info[0] if fk_info else "catalog_products"
        except Exception:
            ref_tbl = "catalog_products"
        if ref_tbl == "catalog_products":
            cat_prods = (await pc.execute(text("SELECT id, name, brand FROM catalog_products ORDER BY id LIMIT 60"))).fetchall()
        else:
            cat_prods = (await pc.execute(text(f"SELECT id, id, id FROM {ref_tbl} ORDER BY id LIMIT 60"))).fetchall()
        for idx in range(min(24, len(ecs_skus), len(cat_prods))):
            es = ecs_skus[idx]
            cp = cat_prods[idx]
            await pc.execute(text('''
                INSERT INTO service_sku_models (source_system, sku_id, product_id, basis, confirmed)
                VALUES ('ecs', :esku, :pid, :basis, 1)
                ON DUPLICATE KEY UPDATE product_id=VALUES(product_id), confirmed=1
            '''), {
                "esku": es[0], "pid": cp[0],
                "basis": f"掌柜智元 V2.0 演示映射：{es[1]} -> {cp[1]}"[:500],
            })
            stats["sku_models"] += 1

    # E. Seed 4 coherent fulfillment/after-sale orders for BOTH admin(1002) and customer02(1008)
    async with ecs_eng.begin() as ec:
        # Ensure receive_id exists for 1002 and 1008
        for uid in ("1002", "1008"):
            rec = (await ec.execute(text("SELECT receive_id FROM receive_info WHERE user_id = :uid LIMIT 1"), {"uid": uid})).fetchone()
            recv_id = rec[0] if rec else f"REC-DEMO-{uid}"
            if not rec:
                try:
                    await ec.execute(text('''
                        INSERT INTO receive_info (receive_id, user_id, receiver_name, receiver_phone,
                                                  receive_province, receive_city, receive_district, receive_street_address)
                        VALUES (:rid, :uid, :name, '13800138000', '上海市', '上海市', '浦东新区', '张江高科技园区 88 号')
                    '''), {"rid": recv_id, "uid": uid, "name": "演示客户" if uid == "1008" else "管理员演示收货人"})
                except Exception:
                    pass

            stages = [
                ("S1", "已签收", 3, "sku123515", "Tenda AC10 V4.0 双频千兆无线路由器", 199.00, "顺丰速运 · 已由本人签收（7日内符合退换窗口）", None),
                ("S2", "已发货", 1, "sku123529", "Lenovo ThinkVision T27i-30 27英寸显示器", 1299.00, "京东物流 · 华东分拨中心发往浦东营业部，预计明日送达", None),
                ("S3", "已完成", 45, "sku123466", "ASUS FA507NU 锐龙游戏本", 6299.00, "顺丰速运 · 45天前已签收完成（超出7日无理由退换窗口）", None),
                ("S4", "售后中", 10, "sku123515", "Tenda AC10 V4.0 双频千兆无线路由器", 199.00, "顺丰速运 · 售后检测中", ("退货", "审核中", "设备偶发断网，申请售后核验")),
            ]
            for tag, st, days_ago, esku, ename, price, tracking, ps in stages:
                oid = f"ORD-V2-DEMO-{uid}-{tag}"
                odid = f"OD-V2-DEMO-{uid}-{tag}"
                lid = f"LOG-V2-DEMO-{uid}-{tag}"
                ctime = now - timedelta(days=days_ago + 2)
                ptime = now - timedelta(days=days_ago + 2, minutes=-15)
                dtime = None if st == "已发货" else now - timedelta(days=days_ago)
                comp_time = now - timedelta(days=max(0, days_ago - 1)) if st == "已完成" else None

                await ec.execute(text('''
                    INSERT INTO order_info (order_id, create_time, payment_time, delivered_time, complete_time, user_id, receive_id, order_status)
                    VALUES (:oid, :ct, :pt, :dt, :cpt, :uid, :rid, :st)
                    ON DUPLICATE KEY UPDATE order_status=VALUES(order_status), delivered_time=VALUES(delivered_time)
                '''), {"oid": oid, "ct": ctime, "pt": ptime, "dt": dtime, "cpt": comp_time, "uid": uid, "rid": recv_id, "st": st})

                await ec.execute(text('''
                    INSERT INTO order_detail (order_detail_id, order_id, sku_id, sku_name, sku_count, total_amount, discount_amount, final_amount)
                    VALUES (:odid, :oid, :skuid, :skuname, 1, :amt, 0, :amt)
                    ON DUPLICATE KEY UPDATE sku_name=VALUES(sku_name), final_amount=VALUES(final_amount)
                '''), {"odid": odid, "oid": oid, "skuid": esku, "skuname": ename, "amt": price})

                await ec.execute(text('''
                    INSERT INTO logistics (logistics_id, create_time, delivered_time, logistics_tracking, logistics_category)
                    VALUES (:lid, :ct, :dt, :trk, :cat)
                    ON DUPLICATE KEY UPDATE logistics_tracking=VALUES(logistics_tracking), delivered_time=VALUES(delivered_time)
                '''), {"lid": lid, "ct": ptime, "dt": dtime, "trk": tracking, "cat": ps[0] if ps else None})

                await ec.execute(text('''
                    INSERT IGNORE INTO order_logistics (order_id, logistics_id) VALUES (:oid, :lid)
                '''), {"oid": oid, "lid": lid})

                if ps:
                    psid = f"PS-V2-DEMO-{uid}-{tag}"
                    await ec.execute(text('''
                        INSERT INTO postsale (postsale_id, create_time, complete_time, order_detail_id, refund_amount,
                                              postsale_type, postsale_reason, postsale_status, receive_id)
                        VALUES (:psid, :ct, NULL, :odid, :amt, :ptype, :preason, :pstatus, :rid)
                        ON DUPLICATE KEY UPDATE postsale_status=VALUES(postsale_status), postsale_reason=VALUES(postsale_reason)
                    '''), {"psid": psid, "ct": now - timedelta(days=2), "odid": odid, "amt": price,
                           "ptype": ps[0], "preason": ps[2], "pstatus": ps[1], "rid": recv_id})
                stats["orders"] += 1

    # F. Enrich zg_dw.dim_date & zg_dw.fact_order across 12 continuous months (2026-01..2026-12)
    async with dw_eng.begin() as dc:
        regions = [r[0] for r in (await dc.execute(text("SELECT region_id FROM dim_region ORDER BY region_id LIMIT 4"))).fetchall()]
        products = [r[0] for r in (await dc.execute(text("SELECT product_id FROM dim_product ORDER BY product_id LIMIT 10"))).fetchall()]
        customers = [r[0] for r in (await dc.execute(text("SELECT customer_id FROM dim_customer ORDER BY customer_id LIMIT 8"))).fetchall()]
        season_weights = {1: 0.78, 2: 0.72, 3: 0.90, 4: 0.95, 5: 1.05, 6: 1.38, 7: 0.96, 8: 0.94, 9: 1.08, 10: 1.15, 11: 1.48, 12: 1.30}
        for month in range(1, 13):
            q = f"Q{(month - 1) // 3 + 1}"
            date_id = 20260000 + month * 100 + 15
            await dc.execute(text('''
                INSERT IGNORE INTO dim_date (date_id, year, quarter, month, day)
                VALUES (:did, 2026, :q, :m, 15)
            '''), {"did": date_id, "q": q, "m": month})
            for r_idx, rid in enumerate(regions):
                for p_idx, pid in enumerate(products[:5]):
                    oid = f"DW-DEMO-2026-{month:02d}-R{r_idx}-P{p_idx}"
                    cid = customers[(month + r_idx + p_idx) % len(customers)]
                    qty = max(1, int((4 + (r_idx * 2) + (p_idx % 3)) * season_weights[month]))
                    amt = round(qty * (420 + p_idx * 280 + r_idx * 95) * season_weights[month], 2)
                    await dc.execute(text('''
                        INSERT INTO fact_order (order_id, customer_id, product_id, date_id, region_id, order_quantity, order_amount)
                        VALUES (:oid, :cid, :pid, :did, :rid, :qty, :amt)
                        ON DUPLICATE KEY UPDATE order_quantity=VALUES(order_quantity), order_amount=VALUES(order_amount)
                    '''), {"oid": oid, "cid": cid, "pid": pid, "did": date_id, "rid": rid, "qty": qty, "amt": amt})
                    stats["dw_facts"] += 1

    await plat_eng.dispose()
    await ecs_eng.dispose()
    await dw_eng.dispose()
    print("SEED_DONE:", json.dumps(stats, ensure_ascii=False))

asyncio.run(main())
"""
    return _run_api_python(seed_code, json.dumps(manifest, ensure_ascii=False))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    print("[1/3] Reading flagship SKU metadata from zg_platform...")
    items = fetch_flagship_metadata()
    print(f"      Found {len(items)} flagship SKUs.")
    if not items:
        print("No flagship SKUs found!", file=sys.stderr)
        return 1

    print("[2/3] Generating 2-page PDFs, 150 DPI PNGs, and normalized PyMuPDF BBoxes...")
    manifest_path = OUT_DIR / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        print(f"      Reusing existing manifest ({len(manifest)} PDFs) -> {manifest_path}")
    else:
        font_path = pick_font()
        manifest = [build_pdf_and_anchors(item, font_path) for item in items]
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    total_anchors = sum(len(m["anchors"]) for m in manifest)
    print(f"      Ready: {len(manifest)} PDFs, {total_anchors} BBox anchors")

    if args.dry_run:
        return 0

    print("[3/3] Uploading PNGs to MinIO kb-assets & seeding zg_platform / ecs / zg_dw...")
    out = upload_and_seed_all(manifest)
    print(out.strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
