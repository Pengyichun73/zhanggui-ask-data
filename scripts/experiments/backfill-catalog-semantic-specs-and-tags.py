"""Phase 2: Idempotent 365-SKU Controlled LLM Semantic Spec & Tag Backfill.

1. Applies 0021_semantic_attribute_and_tag_normalization.sql (using LOCAL_MIGRATION_DATABASE_URL if set).
2. Syncs canonical dictionary (catalog_canonical_attributes & catalog_attribute_aliases).
3. Runs Stage 1 + Stage 2 (controlled LLM via 3425/group/project-ai) + L1/L2 semantic auto-merge
   across catalog SKUs with concurrency, resume support, and non-destructive spec backfill.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from zhanggui.catalog.canonical_dictionary import (
    consolidate_canonical_key,
    seed_canonical_dictionary,
)
from zhanggui.catalog.spec_extractor import extract_and_normalize_sku_specs


async def apply_migration_0021(sql_path: Path) -> None:
    mig_url = os.environ.get("LOCAL_MIGRATION_DATABASE_URL") or os.environ["PLATFORM_DATABASE_URL"]
    if "allow_public_key_retrieval" not in mig_url:
        sep = "&" if "?" in mig_url else "?"
        mig_url = f"{mig_url}{sep}allow_public_key_retrieval=true"
    sql_text = sql_path.read_text(encoding="utf-8")
    # Strip line comments and split by semicolon
    lines = [ln for ln in sql_text.splitlines() if not ln.strip().startswith("--")]
    statements = [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
    engine = create_async_engine(mig_url)
    async with engine.begin() as conn:
        for stmt in statements:
            await conn.execute(text(stmt))
    await engine.dispose()
    print(f"[MIGRATION] Applied {len(statements)} statements from {sql_path.name}")


async def _ensure_dynamic_attribute(
    session: AsyncSession,
    category_id: str,
    canonical_key: str,
    display_label: str,
) -> str:
    # Reuse existing attribute in this category if key matches
    existing = (
        await session.execute(
            text("""
                SELECT id FROM catalog_spec_attributes
                WHERE category_id = :cat AND `key` = :ckey
                LIMIT 1
            """),
            {"cat": category_id, "ckey": canonical_key},
        )
    ).scalar_one_or_none()
    if existing:
        return str(existing)

    # Create a clean text attribute (normalized_value already includes unit to avoid double-unit display)
    safe_cat = re.sub(r"[^a-z0-9\-]", "", category_id.lower())[:28]
    safe_key = re.sub(r"[^a-z0-9_]", "", canonical_key.lower())[:28]
    attr_id = f"dyn-{safe_cat}-{safe_key}"[:64]
    await session.execute(
        text("""
            INSERT IGNORE INTO catalog_spec_attributes
            (id, category_id, `key`, label, value_type, canonical_unit, filterable, comparable, display_order)
            VALUES (:id, :cat, :ckey, :label, 'text', NULL, 0, 1, 200)
        """),
        {"id": attr_id, "cat": category_id, "ckey": canonical_key[:64], "label": display_label[:128]},
    )
    return attr_id


async def _process_one_sku(
    session_factory: async_sessionmaker[AsyncSession],
    sku_id: str,
    *,
    dry_run: bool,
    use_llm: bool,
    use_embedding_api: bool,
) -> dict[str, Any]:
    t0 = time.monotonic()
    async with session_factory() as session:
        # 1. Extract specs & semantic tags
        proposal = await extract_and_normalize_sku_specs(
            session,
            sku_id,
            use_llm=use_llm,
            use_embedding_api=use_embedding_api,
        )
        if not proposal.get("found"):
            return {"sku_id": sku_id, "status": "not_found"}

        # 2. Fetch existing known specs & evidence source for this SKU
        existing_specs = (
            await session.execute(
                text("""
                    SELECT v.attribute_id, v.canonical_key, v.quality, a.`key` AS attr_key
                    FROM catalog_spec_values v
                    JOIN catalog_spec_attributes a ON a.id = v.attribute_id
                    WHERE v.sku_id = :sid
                """),
                {"sid": sku_id},
            )
        ).mappings().all()

        known_keys: set[str] = set()
        for es in existing_specs:
            if es["quality"] == "known":
                if es["canonical_key"]:
                    known_keys.add(consolidate_canonical_key(es["canonical_key"]))
                if es["attr_key"]:
                    known_keys.add(consolidate_canonical_key(es["attr_key"]))

        # Fetch published evidence source (must match CatalogService.specification evidence check)
        doc_link = (
            await session.execute(
                text("""
                    SELECT title, source_url, source_document_sha256
                    FROM catalog_document_links
                    WHERE sku_id = :sid
                    ORDER BY (source_document_sha256 IS NOT NULL) DESC, (source_url IS NOT NULL) DESC, id
                    LIMIT 1
                """),
                {"sid": sku_id},
            )
        ).mappings().first()

        sku_meta = (
            await session.execute(
                text("SELECT source_title, source_url FROM catalog_skus WHERE id = :sid"),
                {"sid": sku_id},
            )
        ).mappings().first()

        src_title = (doc_link["title"] if doc_link and doc_link["title"] else None) or (sku_meta["source_title"] if sku_meta else "商品目录简介")
        src_url = (doc_link["source_url"] if doc_link and doc_link["source_url"] else None) or (sku_meta["source_url"] if sku_meta else None)
        src_sha = doc_link["source_document_sha256"] if doc_link and doc_link["source_document_sha256"] else None

        specs_added: list[dict[str, Any]] = []
        specs_skipped_existing = 0
        tags_upserted: list[str] = []

        if not dry_run:
            # 3. Non-destructive spec insert (fill gaps only, never overwrite existing known specs)
            for item in proposal["items"]:
                ckey = consolidate_canonical_key(item["canonical_key"])
                if ckey in known_keys:
                    specs_skipped_existing += 1
                    continue
                norm_val = (item["normalized_value"] or "").strip()
                if not norm_val:
                    continue
                attr_id = await _ensure_dynamic_attribute(
                    session,
                    proposal["category_id"],
                    ckey,
                    item["display_label"],
                )
                # Check attribute value_type in case an existing category attribute is number/boolean
                attr_vtype = (
                    await session.execute(
                        text("SELECT value_type FROM catalog_spec_attributes WHERE id = :aid"),
                        {"aid": attr_id},
                    )
                ).scalar_one_or_none() or "text"

                num_val = None
                txt_val = norm_val[:255]
                bool_val = None
                if attr_vtype == "number":
                    m_num = re.search(r"-?\d+(?:\.\d+)?", norm_val.replace(",", ""))
                    if m_num:
                        num_val = m_num.group(0)
                    else:
                        # Fallback: create a text dynamic attr so ValueData validation never fails
                        attr_id = await _ensure_dynamic_attribute(
                            session,
                            proposal["category_id"],
                            f"{ckey}_text",
                            item["display_label"],
                        )
                        attr_vtype = "text"
                elif attr_vtype == "boolean":
                    low = norm_val.lower()
                    if any(w in low for w in ("支持", "是", "true", "yes", "有")):
                        bool_val = 1
                    elif any(w in low for w in ("不支持", "否", "false", "no", "无")):
                        bool_val = 0
                    else:
                        attr_id = await _ensure_dynamic_attribute(
                            session,
                            proposal["category_id"],
                            f"{ckey}_text",
                            item["display_label"],
                        )
                        attr_vtype = "text"

                await session.execute(
                    text("""
                        INSERT INTO catalog_spec_values
                        (sku_id, attribute_id, canonical_key, raw_key, match_method, confidence,
                         quality, numeric_value, text_value, boolean_value, raw_value, raw_unit,
                         source_title, source_url, source_document_sha256, source_excerpt, page_start, page_end)
                        VALUES
                        (:sid, :aid, :ckey, :rkey, :mm, :conf,
                         'known', :nval, :tval, :bval, :rval, :runit,
                         :stitle, :surl, :ssha, :sexcerpt, NULL, NULL)
                        ON DUPLICATE KEY UPDATE
                         canonical_key = IF(quality = 'known', canonical_key, VALUES(canonical_key)),
                         raw_key = IF(quality = 'known', raw_key, VALUES(raw_key)),
                         match_method = IF(quality = 'known', match_method, VALUES(match_method)),
                         confidence = IF(quality = 'known', confidence, VALUES(confidence)),
                         numeric_value = IF(quality = 'known', numeric_value, VALUES(numeric_value)),
                         text_value = IF(quality = 'known', text_value, VALUES(text_value)),
                         boolean_value = IF(quality = 'known', boolean_value, VALUES(boolean_value)),
                         raw_value = IF(quality = 'known', raw_value, VALUES(raw_value)),
                         raw_unit = IF(quality = 'known', raw_unit, VALUES(raw_unit)),
                         source_title = IF(quality = 'known', source_title, VALUES(source_title)),
                         source_url = IF(quality = 'known', source_url, VALUES(source_url)),
                         source_document_sha256 = IF(quality = 'known', source_document_sha256, VALUES(source_document_sha256)),
                         source_excerpt = IF(quality = 'known', source_excerpt, VALUES(source_excerpt)),
                         quality = IF(quality = 'known', quality, 'known')
                    """),
                    {
                        "sid": sku_id,
                        "aid": attr_id,
                        "ckey": ckey[:64],
                        "rkey": item["raw_key"][:128],
                        "mm": item["match_method"][:32],
                        "conf": round(float(item["confidence"]), 3),
                        "nval": num_val,
                        "tval": txt_val if attr_vtype == "text" else None,
                        "bval": bool_val if attr_vtype == "boolean" else None,
                        "rval": item["raw_value"][:512],
                        "runit": (item["unit"] or "")[:32] or None,
                        "stitle": (src_title or "商品目录简介")[:255],
                        "surl": src_url[:2048] if src_url else None,
                        "ssha": src_sha[:64] if src_sha else None,
                        "sexcerpt": (item["source_excerpt"] or item["raw_value"])[:2048],
                    },
                )
                known_keys.add(ckey)
                specs_added.append({
                    "canonical_key": ckey,
                    "display_label": item["display_label"],
                    "normalized_value": norm_val,
                    "match_method": item["match_method"],
                })

            # 4. Upsert controlled semantic tags
            for tag in proposal["semantic_tags"]:
                await session.execute(
                    text("""
                        INSERT INTO catalog_sku_tags
                        (sku_id, tag_key, source_excerpt, match_method, confidence)
                        VALUES (:sid, :tkey, :excerpt, :mm, :conf)
                        ON DUPLICATE KEY UPDATE
                         source_excerpt = VALUES(source_excerpt),
                         match_method = VALUES(match_method),
                         confidence = VALUES(confidence)
                    """),
                    {
                        "sid": sku_id,
                        "tkey": tag["tag_key"][:64],
                        "excerpt": (tag.get("source_excerpt") or "")[:255] or None,
                        "mm": (tag.get("match_method") or "taxonomy_synonym")[:32],
                        "conf": round(float(tag.get("confidence") or 0.9), 3),
                    },
                )
                tags_upserted.append(tag["tag_key"])

            await session.commit()
        else:
            for item in proposal["items"]:
                ckey = consolidate_canonical_key(item["canonical_key"])
                if ckey in known_keys:
                    specs_skipped_existing += 1
                else:
                    specs_added.append({
                        "canonical_key": ckey,
                        "display_label": item["display_label"],
                        "normalized_value": item["normalized_value"],
                        "match_method": item["match_method"],
                    })
            tags_upserted = [t["tag_key"] for t in proposal["semantic_tags"]]

        return {
            "sku_id": sku_id,
            "product_name": proposal["product_name"],
            "category_id": proposal["category_id"],
            "status": "ok",
            "specs_added_count": len(specs_added),
            "specs_skipped_existing": specs_skipped_existing,
            "specs_added": specs_added,
            "tags_count": len(tags_upserted),
            "tags": tags_upserted,
            "unmatched_count": proposal["unmatched_count"],
            "elapsed_ms": int((time.monotonic() - t0) * 1000),
        }


async def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill canonical specs & semantic tags via controlled LLM + L2.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-migration", action="store_true")
    parser.add_argument("--migration-sql", default="/tmp/0021_semantic_attribute_and_tag_normalization.sql")
    parser.add_argument("--sku-ids", default="", help="Comma-separated SKU IDs to process")
    parser.add_argument("--category", default="")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--no-llm", action="store_true")
    parser.add_argument("--no-embedding", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--progress-file", default="/tmp/backfill-progress.jsonl")
    parser.add_argument("--summary-file", default="/tmp/backfill-summary.json")
    args = parser.parse_args()

    if not args.skip_migration and Path(args.migration_sql).exists():
        await apply_migration_0021(Path(args.migration_sql))

    engine = create_async_engine(os.environ["PLATFORM_DATABASE_URL"], pool_size=max(5, args.concurrency + 2))
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    if not args.dry_run:
        async with session_factory() as session:
            sync_info = await seed_canonical_dictionary(session)
            await session.commit()
            print("[DICT_SYNC]", sync_info)

    # Load target SKU list
    async with session_factory() as session:
        if args.sku_ids.strip():
            target_ids = [s.strip() for s in args.sku_ids.split(",") if s.strip()]
        else:
            where = "WHERE p.category_id = :cat" if args.category else ""
            params: dict[str, Any] = {"cat": args.category} if args.category else {}
            sql = f"SELECT s.id FROM catalog_skus s JOIN catalog_products p ON p.id = s.product_id {where} ORDER BY p.category_id, s.id"
            if args.limit > 0:
                sql += f" LIMIT {args.limit} OFFSET {args.offset}"
            target_ids = [r[0] for r in (await session.execute(text(sql), params)).all()]

    progress_path = Path(args.progress_file)
    progress_path.parent.mkdir(parents=True, exist_ok=True)
    done_ids: set[str] = set()
    if args.resume and progress_path.exists():
        for line in progress_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    rec = json.loads(line)
                    if rec.get("status") == "ok":
                        done_ids.add(rec["sku_id"])
                except Exception:
                    pass
    pending_ids = [sid for sid in target_ids if sid not in done_ids]
    print(f"[PLAN] total_targets={len(target_ids)}, already_done={len(done_ids)}, pending={len(pending_ids)}, dry_run={args.dry_run}, llm={not args.no_llm}")

    sem = asyncio.Semaphore(max(1, args.concurrency))
    results: list[dict[str, Any]] = []
    t_start = time.monotonic()

    async def _worker(idx: int, sid: str) -> None:
        async with sem:
            try:
                res = await _process_one_sku(
                    session_factory,
                    sid,
                    dry_run=args.dry_run,
                    use_llm=not args.no_llm,
                    use_embedding_api=not args.no_embedding,
                )
            except Exception as exc:
                res = {"sku_id": sid, "status": "error", "error": str(exc)[:300]}
            results.append(res)
            if not args.dry_run:
                with progress_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(res, ensure_ascii=False) + "\n")
            if args.dry_run or idx % 20 == 0 or idx == len(pending_ids):
                print(
                    f"[{idx}/{len(pending_ids)}] {sid} -> status={res.get('status')} "
                    f"+specs={res.get('specs_added_count', 0)} tags={res.get('tags_count', 0)} "
                    f"({res.get('elapsed_ms', 0)}ms)"
                )

    await asyncio.gather(*(_worker(i, sid) for i, sid in enumerate(pending_ids, 1)))

    summary = {
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "dry_run": args.dry_run,
        "processed": len(results),
        "succeeded": sum(1 for r in results if r.get("status") == "ok"),
        "errors": [r for r in results if r.get("status") == "error"],
        "total_specs_added": sum(r.get("specs_added_count", 0) for r in results),
        "total_specs_skipped_existing": sum(r.get("specs_skipped_existing", 0) for r in results),
        "total_tags_upserted": sum(r.get("tags_count", 0) for r in results),
        "elapsed_seconds": round(time.monotonic() - t_start, 2),
        "sample_results": results[:10],
    }
    summary_path = Path(args.summary_file)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[SUMMARY]", json.dumps({k: v for k, v in summary.items() if k != "sample_results"}, ensure_ascii=False))
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
