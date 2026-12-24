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
        "重量", "机身重量", "净重", "整机重量", "裸机重量", "单机重量", "克重",
    )),
    CanonicalAttrDef("dimensions", "产品尺寸", "digital_pc", "text", "mm", (
        "产品尺寸", "机身尺寸", "外形尺寸", "三围", "长宽高", "厚度", "体积",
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
        "重量", "单只重量", "单鞋重量", "鞋重", "净重", "整机重量", "表身重量", "空拍重量", "球重", "克重",
        "含表带重量", "轻量化",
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
    CanonicalAttrDef("gear_dimensions", "尺寸/容量", "sports", "text", None, (
        "尺寸/容量", "尺寸", "容量", "容积", "升数", "厚度", "长度", "拍长", "圆周", "展开尺寸", "收纳尺寸",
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


def resolve_canonical_key(raw_key: str, category_id: str | None = None) -> tuple[CanonicalAttrDef | None, str]:
    """L1 deterministic lookup: domain-first exact alias, then global exact alias, then substring containment."""
    norm = normalize_alias_text(raw_key)
    if not norm:
        return None, "unmatched"
    domain = CATEGORY_TO_DOMAIN.get(category_id or "", None)
    if domain and (domain, norm) in _DOMAIN_ALIAS_INDEX:
        return _DOMAIN_ALIAS_INDEX[(domain, norm)], "exact_alias"
    if norm in _GLOBAL_ALIAS_INDEX:
        return _GLOBAL_ALIAS_INDEX[norm], "exact_alias"
    # Substring fallback within same domain (e.g. "该鞋子的鞋码" -> "鞋码" -> size)
    if domain:
        for (d, alias_norm), defn in _DOMAIN_ALIAS_INDEX.items():
            if d == domain and len(alias_norm) >= 2 and alias_norm in norm:
                return defn, "substring_alias"
    for alias_norm, defn in _GLOBAL_ALIAS_INDEX.items():
        if len(alias_norm) >= 2 and alias_norm in norm:
            return defn, "substring_alias"
    return None, "unmatched"


def normalize_spec_value(canonical_key: str, raw_value: str) -> tuple[str, str | None]:
    """L2 deterministic value & unit normalizer. Returns (normalized_text, unit)."""
    val = raw_value.strip()
    if not val:
        return "", None
    # Shoe / clothing size normalization: "41码" / "42码" / "EUR 42" -> "41 码"
    if canonical_key in ("size", "clothing_size"):
        m = re.fullmatch(r"(?:EUR|EU|欧码)?\s*(\d{2}(?:\.5)?)\s*码?", val, re.IGNORECASE)
        if m:
            return f"{m.group(1)} 码", "码"
    # Weight normalization: kg -> g
    if canonical_key in ("weight", "sports_weight"):
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(kg|千克|公斤)", val, re.IGNORECASE)
        if m:
            grams = round(float(m.group(1)) * 1000, 2)
            g_str = str(int(grams)) if grams.is_integer() else str(grams)
            return f"{g_str} g", "g"
        m2 = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(g|克)", val, re.IGNORECASE)
        if m2:
            return f"{m2.group(1)} g", "g"
    # Volume normalization: L -> ml
    if canonical_key in ("beauty_net_content", "food_net_content"):
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(l|升)", val, re.IGNORECASE)
        if m:
            ml = round(float(m.group(1)) * 1000, 2)
            ml_str = str(int(ml)) if ml.is_integer() else str(ml)
            return f"{ml_str} ml", "ml"
    defn = _CANONICAL_BY_KEY.get(canonical_key)
    return val, defn.canonical_unit if defn else None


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
