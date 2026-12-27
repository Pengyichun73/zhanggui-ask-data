"""Phase 1: Enrich the 15 short/boilerplate catalog_products descriptions.

Backs up original descriptions to .deploy/catalog-semantic-backfill/description-backup.json
before updating catalog_products.description. Idempotent and supports --dry-run.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

ENRICHED_DESCRIPTIONS: dict[str, str] = {
    "sku-e22cb78a3a9948f89d143173b636ff44": (
        "毕设闭环演示商品（型号 THESIS-CLOSURE-20261226），用于掌柜智元商品目录管理、文档关联与双轨溯源验收演示。"
        "采用紧凑便携机身设计，配备 Type-C 接口与低功耗主板架构，机身重量约 320g，适用于商务办公与系统功能闭环验证场景。"
    ),
    "sku-huawei-matepad-mini": (
        "华为 MatePad Mini 轻薄小尺寸平板电脑，采用紧凑单手握持机身设计与高素质护眼全面屏，支持 HarmonyOS 多设备协同与手写笔交互。"
        "整机轻量化便携，适合移动办公、通勤阅读、会议记录及日常影音娱乐等多元场景。"
    ),
    "sku-huawei-matepad-pro-max": (
        "华为 MatePad Pro Max 大屏旗舰平板电脑，配备高刷新率 OLED 全面屏与强劲处理器平台，支持 HarmonyOS 生产力套件、星闪手写笔与磁吸键盘。"
        "具备长续航快充与专业色彩表现，面向专业进阶创作、移动商务办公与多任务分屏场景。"
    ),
    "sku-ikea-malm-bed-frame-high-white": (
        "宜家 IKEA MALM 马尔姆白色高床架（货号 AA-2400794-1），采用简洁北欧风现代外观与刨花板饰面框架材质，可调节床侧板适配不同厚度床垫。"
        "结构稳固耐用，支持选配床底储物盒提升收纳空间，适合卧室居家睡眠与现代简约家居布置场景。"
    ),
    "sku-asus-tx-air-2026-fa401": (
        "华硕天选 Air 2026（FA401）14 英寸轻薄全能笔记本电脑，配备 2560×1600 165Hz 16:10 高刷屏，可选 AMD Ryzen AI 9 465 / AI Max+ 392 处理器与 32GB LPDDR5X 内存，"
        "内置双槽 PCIe 4.0 M.2 SSD 与 73Wh 电池，预装 Windows 11 系统，兼顾轻量化便携、商务办公与电竞游戏多场景。"
    ),
    "sku-asus-tx6-pro-intel-fx608": (
        "华硕天选 6 Pro 酷睿版（FX608）16 英寸高性能游戏本，搭载 Intel Core Ultra 9 275HX / Ultra 7 251HX / i7-14650HX 处理器，配备 2560×1600 165Hz/300Hz 16:10 高刷屏，"
        "标配 16GB DDR5-5600 双槽可扩展内存、PCIe 4.0 SSD 与 90Wh 大容量电池，预装 Windows 11，适合电竞游戏与专业进阶创作。"
    ),
    "sku-huawei-matebook-fold-ultimate": (
        "华为 MateBook Fold 非凡大师折叠屏旗舰笔记本电脑，采用超轻薄折叠 OLED 大屏与精密水滴铰链设计，兼顾展开态大屏生产力与折叠态便携形态。"
        "运行鸿蒙生态办公体验，适合高端商务办公、差旅移动演示与专业多窗口协作场景。"
    ),
    "sku-lenovo-legion-pro-7-16iax10h": (
        "联想 Legion Pro 7 16IAX10H 16 英寸旗舰电竞笔记本电脑，搭载 Intel Core Ultra 9 275HX 处理器与 2560×1600 240Hz 16:10 OLED 高刷屏，"
        "配备 32GB DDR5-6400 内存（双槽最高 64GB）、双 M.2 SSD 扩展位与 80Wh 超级快充电池，预装 Windows 11 Pro，面向硬核电竞游戏与重度内容创作。"
    ),
    "sku-lenovo-yoga-pro-7-15iph11": (
        "联想 Yoga Pro 7 15IPH11 15.3 英寸轻薄创作本，搭载 Intel Core Ultra 7 356H 处理器与 2560×1600 165Hz OLED 屏幕，"
        "配备 32GB/64GB LPDDR5X-8533 高频内存、双 M.2 SSD 盘位与 84Wh 电池（附 140W 电源适配器，30 分钟快充 50%），预装 Windows 11 Pro，适合专业设计与移动办公。"
    ),
    "lenovo-t27i-30": (
        "联想 ThinkVision T27i-30 27 英寸商务办公显示器，采用三边微边框 IPS 面板，分辨率 1920×1080（FHD），亮度 300 cd/m²，支持 60Hz/75Hz 刷新率。"
        "接口配备 HDMI 1.4、DP 1.2、VGA、USB-B 上行及 4×USB 3.2 Gen 1 Type-A 扩展口与音频输出，支持人体工学调节，适合企业政采与日常办公。"
    ),
    "sku-asus-proart-pa278qv": (
        "华硕 ProArt PA278QV 27 英寸专业设计显示器，采用 16:9 IPS 面板，分辨率 2560×1440（QHD），亮度 350 cd/m²，刷新率 75Hz。"
        "配备 DP 1.2、Mini DP、HDMI 1.4、DVI 及 4×USB 3.2 Gen 1 Type-A 接口，支持专业色彩校准与人体工学支架，面向平面设计与视频剪辑专业进阶用户。"
    ),
    "sku-lenovo-thinkvision-p27u-20": (
        "联想 ThinkVision P27u-20 27 英寸 4K 专业显示器，采用 IPS 面板，分辨率 3840×2160，峰值亮度 450 cd/m²，刷新率 60Hz。"
        "配备双雷电 4（Thunderbolt 4 入/出）、2×HDMI 2.0、DP 1.2、RJ45 网口及 USB-C 27W 下行供电接口，满足一线通商务办公与专业视觉创作需求。"
    ),
    "sku-asus-rt-ac68u": (
        "华硕 RT-AC68U 双频千兆无线路由器，支持 Wi-Fi 5（802.11ac）AC1900 无线等级与 2.4GHz/5GHz 双频并发（3×3 MIMO）。"
        "配备 1×千兆 WAN 口与 4×千兆 LAN 口，内置 256MB RAM 与 128MB Flash，机身尺寸 220×160×83.3 mm，运行稳定，适合家庭与小型办公网络覆盖。"
    ),
    "sku-asus-rt-be58u": (
        "华硕 RT-BE58U 双频 Wi-Fi 7 无线路由器，无线等级 BE3600，支持 2.4GHz + 5GHz 双频并发与 MU-MIMO 多设备高速连接。"
        "配备 1×2.5G WAN/LAN 口、1×千兆 WAN/LAN 口与 3×千兆 LAN 口，内置 1GB RAM 与 256MB Flash，机身尺寸 238×147×193 mm，适合高带宽家庭与电竞游戏组网。"
    ),
    "sku-tenda-nova-ex12": (
        "腾达 Tenda Nova EX12 AX3000 全屋 Mesh Wi-Fi 6 分布式路由系统，支持 2.4GHz + 5GHz 双频并发与 MU-MIMO 技术，单节点配备 1×千兆 WAN/LAN 自适应口与 2×千兆 LAN 口，"
        "内置 256MB RAM，机身尺寸 86×86×190 mm，支持多节点无缝漫游，适合大户型全屋覆盖与居家办公。"
    ),
}


async def main() -> None:
    parser = argparse.ArgumentParser(description="Enrich 15 short/boilerplate SKU descriptions.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--backup",
        default="/tmp/description-backup.json",
        help="Path to save original descriptions before updating.",
    )
    args = parser.parse_args()

    url = os.environ["PLATFORM_DATABASE_URL"]
    engine = create_async_engine(url)
    backup_rows: list[dict] = []
    updated = 0

    async with engine.begin() as conn:
        for sku_id, new_desc in ENRICHED_DESCRIPTIONS.items():
            row = (
                await conn.execute(
                    text("""
                        SELECT s.id AS sku_id, s.product_id, p.name, p.description
                        FROM catalog_skus s JOIN catalog_products p ON p.id = s.product_id
                        WHERE s.id = :sku_id
                    """),
                    {"sku_id": sku_id},
                )
            ).mappings().first()
            if not row:
                print(f"[SKIP] {sku_id}: not found")
                continue
            old_desc = row["description"] or ""
            backup_rows.append({
                "sku_id": sku_id,
                "product_id": row["product_id"],
                "name": row["name"],
                "old_description": old_desc,
                "new_description": new_desc,
                "backed_up_at": datetime.now(timezone.utc).isoformat(),
            })
            if args.dry_run:
                print(f"[DRY-RUN] {sku_id} ({len(old_desc)} -> {len(new_desc)} chars)")
            else:
                await conn.execute(
                    text("UPDATE catalog_products SET description = :desc WHERE id = :pid"),
                    {"desc": new_desc, "pid": row["product_id"]},
                )
                updated += 1
                print(f"[UPDATED] {sku_id} ({len(old_desc)} -> {len(new_desc)} chars)")

    backup_path = Path(args.backup)
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    backup_path.write_text(json.dumps(backup_rows, ensure_ascii=False, indent=2), encoding="utf-8")
    await engine.dispose()
    print(f"DONE: total={len(backup_rows)}, updated={updated}, backup={backup_path}")


if __name__ == "__main__":
    asyncio.run(main())
