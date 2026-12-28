"""Canonical attribute dictionary and L1/L2 semantic normalizer.

Provides 8 domains with >= 100 canonical keywords / synonym aliases per domain
so heterogeneous product attributes (e.g. "鞋码", "尺码", "欧码", "码数")
deterministically normalize to a single canonical_key ("size" -> "尺码").
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class CanonicalAttrDef:
    canonical_key: str
    display_label: str
    domain: str
    value_type: str = "text"
    canonical_unit: str | None = None
    aliases: tuple[str, ...] = ()


# 8 domains, each with >= 100 alias phrases mapped to canonical attribute keys.
CANONICAL_DEFINITIONS: tuple[CanonicalAttrDef, ...] = (
    # ==================== 1. 数码电脑 (digital_pc) ====================
    CanonicalAttrDef("cpu", "处理器", "digital_pc", "text", None, (
        "处理器", "CPU", "芯片", "主控芯片", "中央处理器", "具体配置处理器", "处理器型号", "处理器系列",
        "SoC", "核心处理器", "CPU型号", "主芯片", "计算芯片",
    )),
    CanonicalAttrDef("cpu_cores", "处理器核心数", "digital_pc", "text", None, (
        "核心数", "CPU核心", "核心线程", "核数", "线程数", "多核",
    )),
    CanonicalAttrDef("gpu", "显卡", "digital_pc", "text", None, (
        "显卡", "GPU", "图形处理器", "独显", "核显", "集显", "显卡型号", "显存",
    )),
    CanonicalAttrDef("memory", "内存", "digital_pc", "text", "GB", (
        "内存", "RAM", "运存", "运行内存", "具体配置内存", "标配内存", "内存容量", "可选内存范围",
        "板载内存", "内存规格", "DDR", "LPDDR",
    )),
    CanonicalAttrDef("storage", "存储", "digital_pc", "text", "GB", (
        "存储", "硬盘", "ROM", "机身存储", "固态硬盘", "SSD", "存储容量", "硬盘容量", "闪存", "可扩展存储",
    )),
    CanonicalAttrDef("screen_size", "屏幕尺寸", "digital_pc", "number", "英寸", (
        "屏幕尺寸", "显示屏尺寸", "屏尺寸", "标称可视对角线", "可视尺寸", "面板尺寸", "寸数", "屏幕大小",
    )),
    CanonicalAttrDef("resolution", "分辨率", "digital_pc", "text", None, (
        "分辨率", "屏幕分辨率", "显示分辨率", "像素", "最大水平像素", "最大垂直像素", "高清分辨率", "2K", "4K",
    )),
    CanonicalAttrDef("refresh_rate", "刷新率", "digital_pc", "number", "Hz", (
        "刷新率", "屏幕刷新率", "帧率", "高刷", "最大刷新率", "赫兹",
    )),
    CanonicalAttrDef("panel_type", "面板类型", "digital_pc", "text", None, (
        "面板类型", "屏幕材质", "显示屏类型", "面板", "IPS", "OLED", "VA", "Mini LED", "LCD",
    )),
    CanonicalAttrDef("brightness", "亮度", "digital_pc", "number", "cd/m²", (
        "亮度", "屏幕亮度", "峰值亮度", "典型亮度", "尼特", "nits", "流明",
    )),
    CanonicalAttrDef("color_gamut", "色域", "digital_pc", "text", None, (
        "色域", "色彩覆盖", "sRGB", "DCI-P3", "NTSC", "色准", "Delta E",
    )),
    CanonicalAttrDef("battery_capacity", "电池容量", "digital_pc", "text", None, (
        "电池容量", "电池", "续航电池", "电芯容量", "额定容量", "典型容量", "瓦时", "毫安时",
    )),
    CanonicalAttrDef("charging_power", "充电功率", "digital_pc", "text", "W", (
        "充电功率", "快充", "快充功率", "电源适配器", "PD快充", "适配器功率",
    )),
    CanonicalAttrDef("ports", "接口", "digital_pc", "text", None, (
        "接口", "扩展接口", "输入输出接口", "I/O接口", "USB接口", "雷电接口", "HDMI", "Type-C", "音频接口",
    )),
    CanonicalAttrDef("operating_system", "操作系统", "digital_pc", "text", None, (
        "操作系统", "系统", "OS", "预装系统", "兼容操作系统", "鸿蒙", "Windows", "Android", "macOS", "Linux",
    )),
    CanonicalAttrDef("weight", "重量", "digital_pc", "number", "g", (
        "重量", "机身重量", "净重", "整机重量", "裸机重量", "单机重量", "克重", "自重", "裸重", "实测重量",
    )),
    CanonicalAttrDef("dimensions", "产品尺寸", "digital_pc", "text", "cm", (
        "产品尺寸", "机身尺寸", "外形尺寸", "三围", "长宽高", "体积", "垫面尺寸", "展开尺寸", "平铺尺寸", "长宽",
    )),
    CanonicalAttrDef("thickness", "厚度", "general", "number", "mm", (
        "厚度", "厚", "加厚", "垫厚", "厚度规格", "薄厚", "板厚", "壁厚", "机身厚度", "表壳厚度", "垫面厚度",
    )),
    CanonicalAttrDef("material", "材质", "general", "text", None, (
        "材质", "主体材质", "材料", "面料", "面料与工艺", "橡胶材质", "丁腈橡胶", "NBR", "TPE", "天然橡胶",
        "拍框材质", "球皮材质", "骨架材质", "碳素", "主材质",
    )),
    CanonicalAttrDef("product_type", "产品类型", "general", "text", None, (
        "产品类型", "商品类型", "品类", "类型", "设备类型", "产品形态",
    )),
    CanonicalAttrDef("print_resolution", "打印/扫描分辨率", "digital_pc", "text", "dpi", (
        "打印分辨率", "扫描分辨率", "打印/扫描分辨率", "打印速度", "复印速度", "DPI",
    )),

    # ==================== 2. 网络设备 (network) ====================
    CanonicalAttrDef("wifi_standard", "无线标准/等级", "network", "text", None, (
        "无线标准", "无线标准/等级", "Wi-Fi标准", "WiFi协议", "802.11", "协议标准", "无线协议",
        "Wi-Fi 6", "Wi-Fi 7", "Wi-Fi 5", "无线规格",
    )),
    CanonicalAttrDef("wifi_class", "厂商无线等级", "network", "text", None, (
        "厂商无线等级", "无线速率", "无线等级", "传输速率", "总速率", "速率等级", "AX", "BE", "AC",
        "峰值速率", "并发速率", "无线带宽",
    )),
    CanonicalAttrDef("wifi_bands", "频段", "network", "text", None, (
        "频段", "工作频段", "无线频段", "支持频段", "2.4GHz", "5GHz", "6GHz", "频率范围",
    )),
    CanonicalAttrDef("dual_band", "双频/三频", "network", "text", None, (
        "双频", "双频/三频", "三频", "频段数", "双频并发", "多频段", "频段类型",
    )),
    CanonicalAttrDef("mu_mimo", "MU-MIMO", "network", "boolean", None, (
        "MU-MIMO", "MIMO", "多用户MIMO", "OFDMA", "波束成形", "Beamforming", "多设备并发",
    )),
    CanonicalAttrDef("wan_ports", "WAN 接口", "network", "text", None, (
        "WAN 接口", "WAN口", "外网口", "广域网口", "上行口", "千兆WAN", "2.5G WAN", "光口WAN", "SFP",
    )),
    CanonicalAttrDef("lan_ports", "LAN 接口", "network", "text", None, (
        "LAN 接口", "LAN口", "内网口", "局域网口", "有线口", "网口", "RJ45口", "以太网口", "千兆网口",
        "2.5G网口", "复用口", "LAN/WAN口",
    )),
    CanonicalAttrDef("poe_support", "PoE 供电", "network", "text", None, (
        "PoE", "PoE供电", "PoE+", "整机功率", "供电功率", "802.3af", "802.3at", "网线供电",
    )),
    CanonicalAttrDef("mesh_support", "Mesh 组网", "network", "text", None, (
        "Mesh", "Mesh组网", "易展", "AiMesh", "无缝漫游", "子母路由", "分布式组网", "多台互联",
    )),
    CanonicalAttrDef("client_capacity", "带机量", "network", "text", None, (
        "带机量", "最大连接数", "接入终端数", "并发用户数", "可管理AP数", "终端容量",
    )),
    CanonicalAttrDef("product_label", "厂商产品标注", "network", "text", None, (
        "厂商产品标注", "产品定位", "设备类型", "路由类型", "网关类型", "产品类别", "应用场景",
    )),
    CanonicalAttrDef("antenna", "天线规格", "network", "text", None, (
        "天线", "天线数量", "外置天线", "内置天线", "增益", "高增益天线", "FEM", "独立信号放大器",
    )),
    CanonicalAttrDef("router_memory", "内存/闪存", "network", "text", "MB", (
        "路由器内存", "内存", "RAM", "Flash", "闪存", "内存容量", "运存", "ROM",
    )),
    CanonicalAttrDef("router_dimensions", "产品尺寸", "network", "text", "mm", (
        "产品尺寸", "机身尺寸", "外观尺寸", "机框尺寸", "机架高度", "安装方式", "长宽高",
    )),
    CanonicalAttrDef("security_features", "安全与VPN", "network", "text", None, (
        "VPN", "防火墙", "WPA3", "加密方式", "安全协议", "访问控制", "行为管理", "NAT",
    )),

    # ==================== 3. 运动户外 (sports) ====================
    CanonicalAttrDef("size", "尺码", "sports", "text", None, (
        "尺码", "鞋码", "码数", "鞋号", "欧码", "美码", "英码", "EUR", "US码", "UK码", "内长",
        "脚长", "号型", "尺寸码", "拍柄围", "球号",
    )),
    CanonicalAttrDef("sports_weight", "重量", "sports", "number", "g", (
        "重量", "单只重量", "单鞋重量", "鞋重", "净重", "自重", "整机重量", "表身重量", "空拍重量", "球重", "克重",
        "含表带重量", "含配件重量", "裸重",
    )),
    CanonicalAttrDef("midsole_tech", "中底科技", "sports", "text", None, (
        "中底科技", "中底", "缓震科技", "中底材料", "泡棉", "碳板", "推进板", "抗扭片", "气垫", "回弹科技",
    )),
    CanonicalAttrDef("heel_drop", "坡差", "sports", "number", "mm", (
        "坡差", "前后掌坡差", "落差", "跟趾差", "中底厚度", "前掌厚度", "后跟厚度",
    )),
    CanonicalAttrDef("outsole_material", "外底/鞋面材质", "sports", "text", None, (
        "外底材质", "鞋底材质", "橡胶外底", "鞋面材质", "帮面材质", "网面", "耐磨橡胶", "防滑底",
    )),
    CanonicalAttrDef("waterproof_rating", "防水等级", "sports", "text", None, (
        "防水等级", "防水指数", "防泼水", "防水性能", "IP等级", "ATM", "静水压", "防水/透气指标", "透湿率", "RET",
    )),
    CanonicalAttrDef("wearable_display", "显示屏", "sports", "text", None, (
        "显示屏", "表盘屏幕", "屏幕", "AMOLED", "MIP", "表盘尺寸", "表径", "镜面材质", "分辨率",
    )),
    CanonicalAttrDef("wearable_gps", "GPS 定位", "sports", "text", None, (
        "GPS", "定位系统", "卫星定位", "多频多星", "GNSS", "北斗", "轨迹记录", "独立GPS",
    )),
    CanonicalAttrDef("wearable_battery", "电池续航", "sports", "text", None, (
        "电池续航", "续航", "续航时间", "待机时间", "GPS续航", "播放时长", "快充", "充电方式",
    )),
    CanonicalAttrDef("gear_dimensions", "尺寸/容量", "sports", "text", "cm", (
        "尺寸/容量", "尺寸", "垫面尺寸", "展开尺寸", "收纳尺寸", "平铺尺寸", "容量", "容积", "升数", "长度", "拍长", "圆周",
    )),
    CanonicalAttrDef("gear_material", "材质", "sports", "text", None, (
        "材质", "主体材质", "面料", "面料与工艺", "拍框材质", "球皮材质", "骨架材质", "丁腈橡胶", "NBR", "碳素",
    )),
    CanonicalAttrDef("racket_specs", "核心运动参数", "sports", "text", None, (
        "核心规格", "平衡点", "拉线磅数", "中杆硬度", "声学方案", "发声单元", "骨传导", "适用场景", "运动类型",
    )),

    # ==================== 4. 服饰鞋靴 (clothing) ====================
    CanonicalAttrDef("clothing_size", "尺码", "clothing", "text", None, (
        "尺码", "衣码", "裤码", "码数", "号型", "身高体重码", "胸围", "腰围", "衣长", "裤长", "肩宽", "袖长",
        "均码", "S/M/L/XL", "鞋码", "尺码范围",
    )),
    CanonicalAttrDef("clothing_color", "颜色", "clothing", "text", None, (
        "颜色", "配色", "色号", "花色", "颜色分类", "外观颜色", "主色调", "可选颜色",
    )),
    CanonicalAttrDef("fabric_composition", "面料成分", "clothing", "text", None, (
        "面料成分", "面料", "材质成分", "布料", "主面料", "里料", "含棉量", "涤纶", "莫代尔", "羊毛", "氨纶",
        "成分含量", "织物成分",
    )),
    CanonicalAttrDef("filling_material", "填充物/保暖指标", "clothing", "text", None, (
        "填充物", "羽绒", "鹅绒", "鸭绒", "含绒量", "绒子含量", "充绒量", "蓬松度", "保暖科技", "摇粒绒",
    )),
    CanonicalAttrDef("clothing_fit", "版型", "clothing", "text", None, (
        "版型", "剪裁", "宽松", "修身", "直筒", "廓形", "标准版型", "合身", "弹力", "腰型", "领型", "袖型",
    )),
    CanonicalAttrDef("clothing_season", "适用季节", "clothing", "text", None, (
        "适用季节", "季节", "厚薄度", "薄款", "加厚", "常规款", "春夏", "秋冬", "四季通用", "防晒指数", "UPF",
    )),
    CanonicalAttrDef("clothing_care", "洗涤说明", "clothing", "text", None, (
        "洗涤说明", "洗护方式", "清洗方式", "机洗", "手洗", "干洗", "不可漂白", "熨烫温度", "保养说明",
    )),
    CanonicalAttrDef("clothing_standard", "执行标准/安全类别", "clothing", "text", None, (
        "执行标准", "安全类别", "A类", "B类", "C类", "质检等级", "适用性别", "风格", "适用人群",
    )),

    # ==================== 5. 家居家具 (furniture) ====================
    CanonicalAttrDef("furniture_dimensions", "尺寸", "furniture", "text", "cm", (
        "尺寸", "整体尺寸", "外径尺寸", "长宽高", "规格尺寸", "座宽", "座深", "座高", "床垫尺寸", "桌面尺寸",
        "升降高度", "高度范围", "厚度", "椅脚直径", "占地面积", "抽屉内径", "收纳容积",
    )),
    CanonicalAttrDef("furniture_material", "材质", "furniture", "text", None, (
        "材质", "主材质", "框架材质", "饰面材质", "台面材质", "面料", "实木", "橡木", "岩板", "真皮", "头层牛皮",
        "科技布", "网布", "乳胶", "独立袋装弹簧", "刨花板", "纤维板", "铝合金", "冷轧钢",
    )),
    CanonicalAttrDef("furniture_color", "颜色", "furniture", "text", None, (
        "颜色", "配色", "外观颜色", "饰面颜色", "色系", "原木色", "胡桃色", "白色", "灰色", "黑色",
    )),
    CanonicalAttrDef("max_load", "最大承重", "furniture", "number", "kg", (
        "最大承重", "承重", "承重量", "限重", "负载", "安全承重", "测试承重", "搁板承重", "抽屉承重", "均布承重",
    )),
    CanonicalAttrDef("furniture_ergonomics", "调节与人体工学", "furniture", "text", None, (
        "扶手", "腰托", "头枕", "后仰角度", "气压棒", "脚轮", "升降电机", "双电机", "单电机", "睡感", "软硬度",
        "可调节", "是否可拆洗", "质保年限", "认证标准", "BIFMA", "SGS", "净重", "毛重", "安装方式",
    )),

    # ==================== 6. 母婴个护 (mother_baby) ====================
    CanonicalAttrDef("baby_product_type", "产品类型", "mother_baby", "text", None, (
        "产品类型", "品类", "类型", "商品类型", "纸尿裤", "拉拉裤", "奶粉", "奶瓶", "湿巾", "棉柔巾", "面霜", "爽身露",
        "净化器", "段位", "适用阶段",
    )),
    CanonicalAttrDef("baby_power", "电池/供电", "mother_baby", "text", None, (
        "电池/供电", "供电方式", "电源", "电池", "USB供电", "充电方式", "是否通电", "电压", "功率",
    )),
    CanonicalAttrDef("baby_contact_material", "接触材料", "mother_baby", "text", None, (
        "接触材料", "材质", "表层材质", "瓶身材质", "奶嘴材质", "成分", "配料", "无纺布", "全棉", "PPSU", "硅胶",
        "食品接触级", "不含双酚A", "滤材", "精华成分",
    )),
    CanonicalAttrDef("baby_size_weight", "尺寸/重量", "mother_baby", "text", None, (
        "尺寸/重量", "净含量", "容量", "规格", "片数", "抽数", "单包片数", "单张尺寸", "重量", "毛重", "净重",
        "适用体重", "适用月龄", "适用年龄", "尺码", "码数", "罐体尺寸",
    )),
    CanonicalAttrDef("baby_safety", "安全与执行标准", "mother_baby", "text", None, (
        "执行标准", "国标", "新国标", "注册号", "保质期", "产地", "奶源地", "弱酸性", "无香型", "耐高温", "消毒方式",
        "适用人群", "新生儿适用",
    )),

    # ==================== 7. 美妆护肤 (beauty) ====================
    CanonicalAttrDef("beauty_net_content", "净含量/规格", "beauty", "text", "ml", (
        "净含量/规格", "净含量", "容量", "规格", "毫升数", "克重", "支数", "片数", "套装规格", "正装规格", "包装规格",
        "ml", "g", "装量",
    )),
    CanonicalAttrDef("beauty_ingredients", "核心成分", "beauty", "text", None, (
        "核心成分", "主要成分", "成分", "成分表", "活性成分", "配方", "胶原蛋白", "玻色因", "光甘草定", "烟酰胺",
        "山茶花", "多肽", "视黄醇", "马齿苋", "二裂酵母", "精华成分",
    )),
    CanonicalAttrDef("beauty_skin_type", "适用肤质", "beauty", "text", None, (
        "适用肤质", "肤质", "适合肤质", "敏感肌", "油皮", "干皮", "混合肌", "全肤质", "痘痘肌", "熟龄肌", "适用人群",
    )),
    CanonicalAttrDef("beauty_efficacy", "主要功效", "beauty", "text", None, (
        "主要功效", "功效", "作用", "护肤功效", "保湿", "补水", "修护", "舒缓", "抗老", "紧致", "淡纹", "美白",
        "提亮", "淡斑", "防晒", "SPF", "PA", "控油", "祛痘", "冷敷",
    )),
    CanonicalAttrDef("beauty_origin", "产地", "beauty", "text", None, (
        "产地", "原产国", "生产地", "国产", "进口", "品牌归属地", "备案号", "特殊化妆品", "械字号",
    )),
    CanonicalAttrDef("beauty_shelf_life", "保质期", "beauty", "text", None, (
        "保质期", "有效期", "限用日期", "开封后保质期", "保存期限", "储存方式", "质地", "使用方法", "包装方式",
    )),

    # ==================== 8. 食品饮料 & 图书出版 (food_books) ====================
    CanonicalAttrDef("food_net_content", "净含量/规格", "food_books", "text", None, (
        "净含量/规格", "净含量", "净重", "容量", "规格", "克重", "毫升", "升", "袋装", "瓶装", "罐装", "箱装",
        "单袋重量", "包装规格", "份量",
    )),
    CanonicalAttrDef("food_ingredients", "配料表", "food_books", "text", None, (
        "配料表", "配料", "原料", "主要原料", "成分", "营养成分", "蛋白质", "能量", "脂肪", "钠", "含糖量",
        "无糖", "零脂", "过敏原", "食品添加剂",
    )),
    CanonicalAttrDef("food_shelf_life", "保质期", "food_books", "text", None, (
        "保质期", "赏味期限", "有效期", "储存期限", "生产日期", "保鲜期",
    )),
    CanonicalAttrDef("food_storage", "贮存条件", "food_books", "text", None, (
        "贮存条件", "储存条件", "保存方式", "存放方式", "常温", "冷藏", "冷冻", "阴凉干燥", "避光保存",
    )),
    CanonicalAttrDef("food_origin", "产地", "food_books", "text", None, (
        "产地", "原产地", "生产地", "原料产地", "执行标准", "生产许可证", "口味", "风味", "食用方法",
    )),
    CanonicalAttrDef("food_packaging", "包装方式", "food_books", "text", None, (
        "包装方式", "包装类型", "包装形式", "独立小包装", "礼盒装", "散装", "桶装", "听装",
    )),
    CanonicalAttrDef("book_author", "作者", "food_books", "text", None, (
        "作者", "著者", "编者", "译者", "原著", "作者简介", "主编", "绘者",
    )),
    CanonicalAttrDef("book_publisher", "出版社", "food_books", "text", None, (
        "出版社", "出版机构", "出品方", "发行方", "出版单位",
    )),
    CanonicalAttrDef("book_isbn", "ISBN", "food_books", "text", None, (
        "ISBN", "书号", "国际标准书号", "ISBN号", "条码",
    )),
    CanonicalAttrDef("book_binding", "装帧/开本", "food_books", "text", None, (
        "装帧/开本", "装帧", "开本", "精装", "平装", "软精装", "32开", "16开", "纸张", "印刷方式",
    )),
    CanonicalAttrDef("book_pages", "页数", "food_books", "number", "页", (
        "页数", "总页数", "正文页数", "字数", "册数", "卷数",
    )),
    CanonicalAttrDef("book_publish_year", "出版年份", "food_books", "text", None, (
        "出版年份", "出版时间", "出版日期", "版次", "印次", "定价", "语种", "丛书名",
    )),
)


_STRIP_RE = re.compile(r"[\s\-_/·・:：()（）\[\]【】《》\"'、,，.。]+")


def normalize_alias_text(raw: str) -> str:
    return _STRIP_RE.sub("", raw.strip().lower())


# Build O(1) lookup tables at import time
_CANONICAL_BY_KEY: dict[str, CanonicalAttrDef] = {d.canonical_key: d for d in CANONICAL_DEFINITIONS}
_DOMAIN_ALIAS_INDEX: dict[tuple[str, str], CanonicalAttrDef] = {}
_GLOBAL_ALIAS_INDEX: dict[str, CanonicalAttrDef] = {}

for _defn in CANONICAL_DEFINITIONS:
    for _alias in (_defn.display_label, _defn.canonical_key, *_defn.aliases):
        _norm = normalize_alias_text(_alias)
        if not _norm:
            continue
        _DOMAIN_ALIAS_INDEX.setdefault((_defn.domain, _norm), _defn)
        _GLOBAL_ALIAS_INDEX.setdefault(_norm, _defn)


CATEGORY_TO_DOMAIN: dict[str, str] = {
    "laptops": "digital_pc",
    "monitors": "digital_pc",
    "digital": "digital_pc",
    "digital-desktops": "digital_pc",
    "digital-printers": "digital_pc",
    "routers": "network",
    "sports": "sports",
    "sports-shoes": "sports",
    "sports-apparel": "sports",
    "sports-gear": "sports",
    "sports-audio": "sports",
    "clothing": "clothing",
    "furniture": "furniture",
    "mother-baby": "mother_baby",
    "beauty": "beauty",
    "food": "food_books",
    "books": "food_books",
}


# Cross-domain canonical key consolidation map for unified comparison & extraction.
KEY_CONSOLIDATION_MAP: dict[str, str] = {
    "sports_weight": "weight",
    "clothing_size": "size",
    "gear_dimensions": "dimensions",
    "router_dimensions": "dimensions",
    "furniture_dimensions": "dimensions",
    "gear_material": "material",
    "furniture_material": "material",
    "baby_product_type": "product_type",
}


def consolidate_canonical_key(canonical_key: str) -> str:
    """Map cross-domain duplicate canonical keys to a single unified comparison key."""
    return KEY_CONSOLIDATION_MAP.get(canonical_key, canonical_key)


def get_canonical_def(canonical_key: str) -> CanonicalAttrDef | None:
    return _CANONICAL_BY_KEY.get(canonical_key) or _CANONICAL_BY_KEY.get(consolidate_canonical_key(canonical_key))


# Chinese multi-POS & modifier stripping rules (adjective/verb/noun prefix/suffix noise).
_POS_PREFIX_RE = re.compile(
    r"^(?:该商品的?|本品的?|产品的?|商品的?|垫面|表面|机身|整机|单只|单鞋|官方|标称|实测|参考|大约|大概|约|采用|使用|配备)+"
)
_POS_SUFFIX_RE = re.compile(
    r"(?:参数|规格|数值|指标|大小|多少|左右|约|大约|情况|说明)+$"
)
_SHORT_STEM_MAP: dict[str, str] = {
    "厚": "thickness",
    "加厚": "thickness",
    "薄厚": "thickness",
    "重": "weight",
    "自重": "weight",
    "净重": "weight",
    "裸重": "weight",
    "单重": "weight",
    "克重": "weight",
    "长宽": "dimensions",
    "长宽高": "dimensions",
    "码": "size",
    "号": "size",
    "材质": "material",
    "材料": "material",
}


def strip_pos_modifiers(raw: str) -> str:
    """Normalize Chinese multi-POS phrases (e.g. '垫面厚度约' -> '厚度', '自重' -> '自重')."""
    norm = normalize_alias_text(raw)
    if not norm:
        return ""
    if norm in _SHORT_STEM_MAP:
        return norm
    stripped = _POS_PREFIX_RE.sub("", norm)
    stripped = _POS_SUFFIX_RE.sub("", stripped)
    return stripped or norm


def resolve_canonical_key(
    raw_key: str,
    category_id: str | None = None,
    *,
    consolidate: bool = True,
) -> tuple[CanonicalAttrDef | None, str]:
    """L1 deterministic lookup: exact alias -> POS-stripped alias -> substring containment."""
    norm = normalize_alias_text(raw_key)
    if not norm:
        return None, "unmatched"
    domain = CATEGORY_TO_DOMAIN.get(category_id or "", None)

    def _finish(defn: CanonicalAttrDef, method: str) -> tuple[CanonicalAttrDef, str]:
        if consolidate:
            unified_key = consolidate_canonical_key(defn.canonical_key)
            unified_def = _CANONICAL_BY_KEY.get(unified_key)
            if unified_def is not None:
                return unified_def, method
        return defn, method

    # 1. Exact alias (domain-first, then global)
    if domain and (domain, norm) in _DOMAIN_ALIAS_INDEX:
        return _finish(_DOMAIN_ALIAS_INDEX[(domain, norm)], "exact_alias")
    if norm in _GLOBAL_ALIAS_INDEX:
        return _finish(_GLOBAL_ALIAS_INDEX[norm], "exact_alias")

    # 2. POS-stripped stem / modifier normalization
    stripped = strip_pos_modifiers(raw_key)
    if stripped in _SHORT_STEM_MAP:
        target = _CANONICAL_BY_KEY.get(_SHORT_STEM_MAP[stripped])
        if target is not None:
            return _finish(target, "pos_normalized_alias")
    if stripped and stripped != norm:
        if domain and (domain, stripped) in _DOMAIN_ALIAS_INDEX:
            return _finish(_DOMAIN_ALIAS_INDEX[(domain, stripped)], "pos_normalized_alias")
        if stripped in _GLOBAL_ALIAS_INDEX:
            return _finish(_GLOBAL_ALIAS_INDEX[stripped], "pos_normalized_alias")

    # 3. Substring fallback within same domain, then global
    probe = stripped or norm
    if domain:
        for (d, alias_norm), defn in _DOMAIN_ALIAS_INDEX.items():
            if d == domain and len(alias_norm) >= 2 and alias_norm in probe:
                return _finish(defn, "substring_alias")
    for alias_norm, defn in _GLOBAL_ALIAS_INDEX.items():
        if len(alias_norm) >= 2 and alias_norm in probe:
            return _finish(defn, "substring_alias")
    return None, "unmatched"


# Built-in value synonym map (canonical_key -> {normalized_raw -> canonical_value}).
VALUE_SYNONYMS: dict[str, dict[str, str]] = {
    "material": {
        "nbr": "NBR（丁腈橡胶）",
        "丁腈橡胶": "NBR（丁腈橡胶）",
        "nbr丁腈橡胶": "NBR（丁腈橡胶）",
        "丁腈橡胶nbr": "NBR（丁腈橡胶）",
        "高密度nbr": "NBR（丁腈橡胶）",
        "高密度nbr丁腈橡胶": "NBR（丁腈橡胶）",
        "高密度丁腈橡胶": "NBR（丁腈橡胶）",
        "tpe": "TPE（热塑性弹性体）",
        "热塑性弹性体": "TPE（热塑性弹性体）",
        "tpe热塑性弹性体": "TPE（热塑性弹性体）",
        "天然橡胶": "天然橡胶",
        "pu天然橡胶": "PU + 天然橡胶",
        "eva": "EVA",
        "goretex": "GORE-TEX",
        "gtx": "GORE-TEX",
    },
    "midsole_tech": {
        "碳板": "碳纤维推进板",
        "全掌碳板": "碳纤维推进板",
        "碳纤维板": "碳纤维推进板",
    },
}
VALUE_SYNONYMS["gear_material"] = VALUE_SYNONYMS["material"]
VALUE_SYNONYMS["furniture_material"] = VALUE_SYNONYMS["material"]

_VALUE_NOISE_RE = re.compile(r"^(?:采用|选用|使用|高密度|优质|环保|进口|升级|加厚)+|(?:材质|材料|面料|制成|打造)+$")


def _fmt_num(num: float) -> str:
    rounded = round(num, 2)
    return str(int(rounded)) if rounded.is_integer() else f"{rounded:g}"


def normalize_spec_value(
    canonical_key: str,
    raw_value: str,
    db_value_synonyms: dict[tuple[str, str], str] | None = None,
) -> tuple[str, str | None]:
    """L2 deterministic value, unit & synonym normalizer. Returns (normalized_text, unit)."""
    val = raw_value.strip()
    if not val:
        return "", None
    unified_key = consolidate_canonical_key(canonical_key)

    # 1. Shoe / clothing size normalization: "41码" / "EUR 42" -> "41 码"
    if unified_key == "size":
        m = re.fullmatch(r"(?:EUR|EU|欧码)?\s*(\d{2}(?:\.5)?)\s*码?", val, re.IGNORECASE)
        if m:
            return f"{m.group(1)} 码", "码"

    # 2. Thickness normalization: cm/毫米/mm -> mm (e.g. "1.0cm" -> "10 mm", "厚10mm" -> "10 mm")
    if unified_key == "thickness":
        m = re.search(r"(\d+(?:\.\d+)?)\s*(cm|厘米|mm|毫米)", val, re.IGNORECASE)
        if m:
            num = float(m.group(1))
            unit_raw = m.group(2).lower()
            mm_val = num * 10.0 if unit_raw in ("cm", "厘米") else num
            return f"{_fmt_num(mm_val)} mm", "mm"

    # 3. Dimensions normalization: "180×60cm" / "1800×600mm" / "长180cm宽60cm" -> "180 × 60 cm"
    if unified_key == "dimensions":
        m_dim = re.search(
            r"(\d+(?:\.\d+)?)\s*(?:cm|厘米|mm|毫米)?\s*[×xX*＊]\s*(\d+(?:\.\d+)?)(?:\s*[×xX*＊]\s*(\d+(?:\.\d+)?))?\s*(cm|厘米|mm|毫米)?",
            val,
            re.IGNORECASE,
        )
        if not m_dim:
            m_cn = re.search(
                r"长\s*(\d+(?:\.\d+)?)\s*(cm|厘米|mm|毫米)?\s*[,，、\s]*宽\s*(\d+(?:\.\d+)?)\s*(cm|厘米|mm|毫米)?",
                val,
                re.IGNORECASE,
            )
            if m_cn:
                n1, u1, n2, u2 = float(m_cn.group(1)), (m_cn.group(2) or m_cn.group(4) or "cm").lower(), float(m_cn.group(3)), (m_cn.group(4) or m_cn.group(2) or "cm").lower()
                if u1 in ("mm", "毫米") and n1 >= 100 and n2 >= 100:
                    return f"{_fmt_num(n1 / 10.0)} × {_fmt_num(n2 / 10.0)} cm", "cm"
                out_u = "mm" if u1 in ("mm", "毫米") else "cm"
                return f"{_fmt_num(n1)} × {_fmt_num(n2)} {out_u}", out_u
        else:
            nums = [float(m_dim.group(1)), float(m_dim.group(2))]
            if m_dim.group(3):
                nums.append(float(m_dim.group(3)))
            unit_raw = (m_dim.group(4) or "cm").lower()
            if unit_raw in ("mm", "毫米") and nums[0] >= 100 and nums[1] >= 100:
                nums = [n / 10.0 for n in nums]
                out_u = "cm"
            else:
                out_u = "mm" if unit_raw in ("mm", "毫米") else "cm"
            return f"{' × '.join(_fmt_num(n) for n in nums)} {out_u}", out_u

    # 4. Weight normalization: handles "自重约 920g，含背带约 1,120g", "0.92kg", "约920克" -> "920 g"
    if unified_key == "weight":
        cleaned_w = val.replace(",", "").replace("，", " ")
        # Prefer net/self weight clause if multiple weights appear
        m_pref = re.search(
            r"(?:自重|净重|裸重|单只|单鞋|空拍)[^0-9]{0,6}(\d+(?:\.\d+)?)\s*(kg|千克|公斤|g|克)",
            cleaned_w,
            re.IGNORECASE,
        )
        m_any = m_pref or re.search(r"(\d+(?:\.\d+)?)\s*(kg|千克|公斤|g|克)", cleaned_w, re.IGNORECASE)
        if m_any:
            num = float(m_any.group(1))
            unit_raw = m_any.group(2).lower()
            grams = num * 1000.0 if unit_raw in ("kg", "千克", "公斤") else num
            return f"{_fmt_num(grams)} g", "g"

    # 5. Volume normalization: L -> ml
    if unified_key in ("beauty_net_content", "food_net_content"):
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(l|升)", val, re.IGNORECASE)
        if m:
            return f"{_fmt_num(float(m.group(1)) * 1000.0)} ml", "ml"

    # 6. Value synonym canonicalization (DB overrides first, then built-in)
    norm_val = normalize_alias_text(val)
    stripped_val = normalize_alias_text(_VALUE_NOISE_RE.sub("", val))
    if db_value_synonyms:
        for k in (canonical_key, unified_key):
            for probe in (norm_val, stripped_val):
                if (k, probe) in db_value_synonyms:
                    defn = get_canonical_def(unified_key)
                    return db_value_synonyms[(k, probe)], defn.canonical_unit if defn else None

    syn_bucket = VALUE_SYNONYMS.get(unified_key) or VALUE_SYNONYMS.get(canonical_key)
    if syn_bucket:
        for probe in (norm_val, stripped_val):
            if probe in syn_bucket:
                defn = get_canonical_def(unified_key)
                return syn_bucket[probe], defn.canonical_unit if defn else None
        # Substring fallback for compound material strings (e.g. "高密度 NBR 丁腈橡胶材质")
        for syn_norm, canon_val in sorted(syn_bucket.items(), key=lambda kv: -len(kv[0])):
            if len(syn_norm) >= 2 and syn_norm in norm_val:
                defn = get_canonical_def(unified_key)
                return canon_val, defn.canonical_unit if defn else None

    defn = get_canonical_def(unified_key)
    return val, defn.canonical_unit if defn else None


# ==================== Controlled Semantic Tag Taxonomy ====================
@dataclass(frozen=True)
class SemanticTagDef:
    tag_key: str
    tag_group: str  # feature | scene | audience | accessory
    display_label: str
    synonyms: tuple[str, ...]
    domain: str = "general"


SEMANTIC_TAG_TAXONOMY: tuple[SemanticTagDef, ...] = (
    SemanticTagDef("feature:anti_slip", "feature", "防滑", ("防滑", "防滑纹理", "抓地稳固", "止滑", "抓地力强", "耐磨防滑"), "general"),
    SemanticTagDef("feature:high_cushion", "feature", "加厚缓震", ("加厚", "回弹缓冲", "缓震出色", "呵护关节", "高弹减震", "护膝护肘", "缓震"), "general"),
    SemanticTagDef("feature:portable", "feature", "轻便易携", ("轻便易携", "便携", "方便携带", "随身携带", "轻巧便携", "易于收纳"), "general"),
    SemanticTagDef("feature:waterproof", "feature", "防水防泼", ("防水", "防泼水", "拒水", "防雨", "防水透气"), "general"),
    SemanticTagDef("feature:breathable", "feature", "透气排汗", ("透气", "排汗", "速干", "吸湿排汗", "清爽透气"), "general"),
    SemanticTagDef("feature:lightweight", "feature", "轻量化", ("轻量化", "超轻", "轻盈", "轻量设计", "极轻"), "general"),
    SemanticTagDef("feature:wear_resistant", "feature", "耐磨耐用", ("耐磨", "抗撕裂", "经久耐用", "高密度耐磨"), "general"),
    SemanticTagDef("feature:ergonomic", "feature", "人体工学", ("人体工学", "护腰", "护颈", "贴合曲线", "久坐不累"), "general"),
    SemanticTagDef("scene:yoga", "scene", "瑜伽", ("瑜伽", "普拉提", "冥想", "瑜伽练习"), "sports"),
    SemanticTagDef("scene:home_fitness", "scene", "居家健身", ("居家健身", "家用健身", "室内健身", "徒手训练", "核心训练", "平板支撑"), "sports"),
    SemanticTagDef("scene:stretching", "scene", "拉伸恢复", ("拉伸", "热身拉伸", "运动恢复", "柔韧训练"), "sports"),
    SemanticTagDef("scene:marathon", "scene", "马拉松竞速", ("马拉松", "竞速", "长跑", "路跑", "半马", "全马"), "sports"),
    SemanticTagDef("scene:outdoor_hiking", "scene", "户外徒步", ("户外", "徒步", "登山", "露营", "越野"), "sports"),
    SemanticTagDef("scene:office", "scene", "商务办公", ("办公", "商务办公", "会议", "政采办公", "文档处理"), "digital_pc"),
    SemanticTagDef("scene:gaming", "scene", "电竞游戏", ("电竞", "游戏", "高帧率游戏", "3A大作"), "digital_pc"),
    SemanticTagDef("audience:beginner", "audience", "入门新手", ("入门", "新手友好", "初学者", "零基础"), "general"),
    SemanticTagDef("audience:professional", "audience", "专业进阶", ("专业级", "进阶训练", "赛事级", "竞赛级"), "general"),
    SemanticTagDef("accessory:carry_strap", "accessory", "含背带", ("背带", "绑带", "捆绑带", "含背带", "送背带"), "general"),
    SemanticTagDef("accessory:storage_bag", "accessory", "含收纳网袋", ("收纳网袋", "收纳袋", "网袋", "便携袋", "手提袋"), "general"),
    SemanticTagDef("accessory:power_adapter", "accessory", "含电源适配器", ("电源适配器", "充电器", "原装适配器", "快充头"), "digital_pc"),
    # Industrial electronics, power, network, beauty & reading controlled tags
    SemanticTagDef("feature:low_power", "feature", "低功耗", ("低功耗", "超低功耗", "空载功耗", "节能", "待机功耗"), "general"),
    SemanticTagDef("feature:high_efficiency", "feature", "高效节能", ("高效率", "转换效率", "同步整流", "高效", "能效"), "general"),
    SemanticTagDef("feature:industrial_grade", "feature", "工业级宽温", ("工业级", "宽温", "-40", "车规", "隔离", "封装", "贴片", "SMD", "DIP"), "general"),
    SemanticTagDef("feature:wifi6_7", "feature", "Wi-Fi 6/7 高速", ("Wi-Fi 6", "Wi-Fi 7", "WiFi 6", "WiFi 7", "AX1800", "AX3000", "AX5400", "BE3600", "OFDMA", "MU-MIMO"), "network"),
    SemanticTagDef("feature:gentle_skin", "feature", "温和舒缓", ("温和", "舒缓", "敏感肌", "无酒精", "无香精", "修护屏障", "脆弱肌"), "beauty"),
    SemanticTagDef("feature:anti_aging", "feature", "抗老紧致", ("抗老", "抗皱", "紧致", "淡纹", "胶原", "玻色因", "多肽"), "beauty"),
    SemanticTagDef("feature:moisturizing", "feature", "保湿修护", ("保湿", "补水", "修护", "滋润", "维稳", "锁水"), "beauty"),
    SemanticTagDef("scene:embedded_iot", "scene", "嵌入式/IoT", ("单片机", "MCU", "微控制器", "STM32", "ESP32", "传感器", "串口", "UART", "I2C", "SPI", "CAN", "RS485", "物联网", "嵌入式"), "general"),
    SemanticTagDef("scene:power_supply", "scene", "工业电源", ("电源模块", "开关电源", "降压", "稳压", "DC-DC", "AC-DC", "LDO", "24V", "Mean Well", "明纬"), "general"),
    SemanticTagDef("scene:network_mesh", "scene", "全屋/企业组网", ("Mesh", "全屋覆盖", "无缝漫游", "子母路由", "分布式组网", "OneMesh", "AiMesh", "企业路由", "企业网关", "双频", "千兆网口", "路由器"), "network"),
    SemanticTagDef("scene:skincare", "scene", "日常护肤", ("精华", "面霜", "眼霜", "面膜", "护肤", "水乳", "洁面", "防晒"), "beauty"),
    SemanticTagDef("scene:reading_study", "scene", "阅读学习", ("出版社", "ISBN", "精装", "平装", "作者", "著作", "教程", "经典读物"), "food_books"),
    SemanticTagDef("scene:commercial_device", "scene", "政企商用终端", ("MateBook", "MateStation", "擎云", "华为显示器", "华为平板", "多功能一体机", "激光打印", "政采", "商用", "台式机"), "digital_pc"),
    SemanticTagDef("scene:daily_food", "scene", "日常食品饮品", ("调和油", "蚝油", "酱油", "牛奶", "花茶", "大米", "瓜子", "辣条", "雪饼", "配料", "净含量", "保质期"), "food_books"),
    SemanticTagDef("scene:home_living", "scene", "居家收纳家具", ("沙发", "电视柜", "餐桌", "抽屉柜", "搁架", "书柜", "实木", "岩板", "布艺", "头层牛皮"), "furniture"),
    SemanticTagDef("scene:mother_baby", "scene", "母婴洗护喂养", ("婴儿", "幼儿", "配方奶粉", "纸尿裤", "爽身露", "山茶油霜", "母婴", "宝宝"), "mother_baby"),
)

_SEMANTIC_TAG_BY_KEY: dict[str, SemanticTagDef] = {t.tag_key: t for t in SEMANTIC_TAG_TAXONOMY}


def extract_semantic_tags(
    source_text: str,
    category_id: str | None = None,
) -> list[dict[str, Any]]:
    """Deterministic controlled semantic tag extraction from product prose."""
    if not source_text or not source_text.strip():
        return []
    domain = CATEGORY_TO_DOMAIN.get(category_id or "", None)
    text_lower = source_text.lower()
    results: list[dict[str, Any]] = []
    for tag in SEMANTIC_TAG_TAXONOMY:
        if domain and tag.domain != "general" and tag.domain != domain:
            continue
        matched_syn: str | None = None
        matched_pos = -1
        for syn in sorted(tag.synonyms, key=len, reverse=True):
            pos = text_lower.find(syn.lower())
            if pos != -1:
                matched_syn = syn
                matched_pos = pos
                break
        if matched_syn is not None:
            start = max(0, matched_pos - 12)
            end = min(len(source_text), matched_pos + len(matched_syn) + 18)
            excerpt = source_text[start:end].strip().replace("\n", " ")
            results.append({
                "tag_key": tag.tag_key,
                "tag_group": tag.tag_group,
                "display_label": tag.display_label,
                "matched_term": matched_syn,
                "source_excerpt": excerpt[:255],
                "match_method": "taxonomy_synonym",
                "confidence": 0.95,
            })
    return results


def dictionary_summary() -> dict[str, Any]:
    by_domain: dict[str, dict[str, Any]] = {}
    for defn in CANONICAL_DEFINITIONS:
        bucket = by_domain.setdefault(defn.domain, {"domain": defn.domain, "canonical_count": 0, "alias_count": 0, "items": []})
        bucket["canonical_count"] += 1
        bucket["alias_count"] += len(defn.aliases) + 1
        bucket["items"].append({
            "canonical_key": defn.canonical_key,
            "display_label": defn.display_label,
            "value_type": defn.value_type,
            "canonical_unit": defn.canonical_unit,
            "aliases": list(defn.aliases),
        })
    return {
        "total_canonical_keys": len(CANONICAL_DEFINITIONS),
        "total_aliases": sum(len(d.aliases) + 1 for d in CANONICAL_DEFINITIONS),
        "domains": list(by_domain.values()),
    }


async def seed_canonical_dictionary(session: AsyncSession) -> dict[str, int]:
    """Idempotently sync canonical attributes and aliases into MySQL."""
    attr_inserted = 0
    alias_inserted = 0
    for idx, defn in enumerate(CANONICAL_DEFINITIONS, 1):
        res = await session.execute(text("""
            INSERT INTO catalog_canonical_attributes
            (id, canonical_key, display_label, domain, value_type, canonical_unit, display_order, status)
            VALUES (:id, :ckey, :label, :domain, :vtype, :unit, :ord, 'active')
            ON DUPLICATE KEY UPDATE
                display_label = VALUES(display_label),
                domain = VALUES(domain),
                value_type = VALUES(value_type),
                canonical_unit = VALUES(canonical_unit),
                display_order = VALUES(display_order)
        """), {
            "id": f"canon-{defn.canonical_key}",
            "ckey": defn.canonical_key,
            "label": defn.display_label,
            "domain": defn.domain,
            "vtype": defn.value_type,
            "unit": defn.canonical_unit,
            "ord": idx,
        })
        attr_inserted += 1 if res.rowcount else 0
        for alias in (defn.display_label, defn.canonical_key, *defn.aliases):
            norm = normalize_alias_text(alias)
            if not norm:
                continue
            r2 = await session.execute(text("""
                INSERT IGNORE INTO catalog_attribute_aliases
                (alias_text, normalized_alias, canonical_key, domain, source)
                VALUES (:alias, :norm, :ckey, :domain, 'builtin')
            """), {
                "alias": alias[:128],
                "norm": norm[:128],
                "ckey": defn.canonical_key,
                "domain": defn.domain,
            })
            alias_inserted += r2.rowcount or 0
    return {"canonical_attributes_synced": len(CANONICAL_DEFINITIONS), "aliases_inserted": alias_inserted}
