"""Materialize official web research as auditable per-product Markdown files."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"
OUTPUT = ROOT / "知识库" / "official-web-import-draft.json"
DATE = "2026-12-21"


RECORDS = [
    {
        "category_id": "clothing",
        "product_id": "arcteryx-beta-lt-jacket",
        "status": "partial",
        "title": "Arc'teryx Beta LT 硬壳冲锋衣",
        "url": "https://arcteryx.com/us/en/shop/womens/beta-jacket-0516",
        "facts": [
            "官方页面实际对应 Beta Jacket Women's，而不是明确的 Beta LT SKU。",
            "该页面描述 80D 面料与 GORE-TEX ePE 膜，并使用 C-KNIT 背衬。",
            "官方男士尺码指南提供 XXS 至 XXXL 的夹克/衬衫身体尺寸参考。",
        ],
        "boundary": "Beta Jacket Women's 的材料和产品信息不归入 Beta LT；Beta LT 的精确 SKU、材料、洗护和季节信息仍缺失。",
    },
    {
        "category_id": "clothing",
        "product_id": "bananain-301s-modal-boxer",
        "status": "partial",
        "title": "蕉内 301S 无感标签莫代尔男士平角内裤",
        "url": "https://www.bananain.com/technology/sliver",
        "facts": [
            "官方 SilverSkin 页面列出 301Pro 和男士莫代尔平角内裤。",
            "页面将该区块标为柔感莫代尔，并说明银离子主动抗菌技术。",
        ],
        "boundary": "官方页面没有列出 301S，也没有证明 301Pro 等同于 301S；精确成分比例、洗护、尺码和 SKU 缺失。",
    },
    {
        "category_id": "clothing",
        "product_id": "bananain-301s-sun-hoodie",
        "status": "partial",
        "title": "蕉内凉皮 301S 防晒衣",
        "url": "https://www.bananain.com/technology/aircoolskin",
        "facts": [
            "官方页面列出 301UV 女士吸湿速干罗纹连帽修身均衡防晒衣。",
            "官方页面另列出 302UV Pro 和 502UV，它们是不同型号。",
            "页面使用 AircoolUV 和凉感防晒技术名称。",
        ],
        "boundary": "301UV、302UV Pro、502UV 均不能替代请求中的 301S；301S 的精确 SKU、成分和洗护缺失。",
    },
    {
        "category_id": "clothing",
        "product_id": "beneunder-al117-sun-jacket",
        "status": "partial",
        "title": "蕉下 AL117 女士冰丝防晒衣",
        "url": "https://official.beneunder.com/technology/4",
        "facts": [
            "蕉下官方页面列出女士凉感修身运动防晒衣 AL900 24。",
            "官方页面描述经纬交织高弹运动纤维带来的四向弹力。",
        ],
        "boundary": "页面对应 AL900 24，不是 AL117；AL117 的精确产品页、成分、洗护和尺码缺失。",
    },
    {
        "category_id": "clothing",
        "product_id": "jnby-wool-blend-sweater",
        "status": "partial",
        "title": "江南布衣宽松廓形羊毛混纺针织毛衣",
        "url": "https://jnby.com/products/sweater-jnby-relaxed-fit-wool-blend-pullover",
        "facts": [
            "官方产品名为 JNBY Relaxed Fit Wool Blend Pullover，SKU 为 5R131571007701。",
            "页面描述柔软羊毛混纺面料、宽松 H 型轮廓和圆领；尺码列出 XS、S、M、L、XL。",
        ],
        "boundary": "该款为无袖套头/背心式设计，不应描述为传统长袖毛衣；页面未提供纤维比例、洗护或季节标签。",
    },
    {
        "category_id": "clothing",
        "product_id": "levis-501-original-jeans",
        "status": "partial",
        "title": "Levi's 501 原创直筒牛仔裤",
        "url": "https://www.levi.com/US/en_US/clothing/men/jeans/straight/501-original-mens-jeans/p/005013899",
        "facts": [
            "官方页面对应 501 Original Men's Jeans，Style 005013899，颜色 Gray Ship - Gray。",
            "该 SKU 页面列出 100% 棉、丹宁、无弹和直筒版型。",
            "官方洗护页建议冷水机洗、勿漂白、低温烘干，并反面与同色衣物洗涤。",
            "官方尺码指南列出腰围 28 至 38、裤内长 30、32、34。",
        ],
        "boundary": "501 是产品家族；这里的事实只对应 005013899，不能泛化到所有 501 颜色、性别和代际。",
    },
    {
        "category_id": "clothing",
        "product_id": "lululemon-align-pant-25",
        "status": "found",
        "title": "lululemon Align 高腰瑜伽裤 25 英寸",
        "url": "https://shop.lululemon.com/p/align-pant-2/i4goprzy85",
        "facts": [
            "官方产品名为 lululemon Align High-Rise Pant 25。",
            "页面显示所选产品成分为 81% Nylon、19% Lycra Elastane。",
            "官方洗护为冷水机洗、勿漂白、低温烘干、勿熨烫、勿干洗、与同色衣物洗涤。",
            "官方页面将其用途标为 Yoga，并明确 25 英寸长度。",
        ],
        "boundary": "该页面没有独立暴露 SKU；不同颜色或面料版本的成分可能不同，不能跨版本泛化。",
    },
    {
        "category_id": "clothing",
        "product_id": "tnf-1996-retro-nuptse",
        "status": "found",
        "title": "The North Face 1996 Retro Nuptse",
        "url": "https://www.thenorthface.com/en-us/p/mens/mens-jackets-and-vests/mens-insulated-and-down-300771/mens-1996-retro-nuptse-jacket-NF0A3C8D",
        "facts": [
            "官方页面对应 Men's 1996 Retro Nuptse Jacket，Style NF0A3C8D。",
            "页面列出 100% 再生尼龙防撕裂面料、无氟 DWR 和 700 fill 再生水禽绒。",
            "官方页面列出 XXS 至 3XL，Center Back 为 26 英寸。",
            "官方 Product Care 页面建议羽绒产品交由专业羽绒清洁服务处理。",
        ],
        "boundary": "洗护信息来自品牌官方通用羽绒护理页，不替代该 SKU 的服装洗标；女款、青少年款和背心款没有合并。",
    },
    {
        "category_id": "clothing",
        "product_id": "uniqlo-airism-cotton-tee",
        "status": "found",
        "title": "优衣库 AIRism 棉质宽松圆领 T 恤",
        "url": "https://www.uniqlo.com/us/en/products/E465185-000/00",
        "facts": [
            "官方产品名为 AIRism Cotton Oversized T-Shirt | Half-Sleeve，产品代码 E465185-000。",
            "官方页面列出 53% Cotton、47% Polyester，其中 30% 使用再生聚酯纤维。",
            "页面属性为 Unisex、Oversized、Crew Neck、短袖。",
            "官方洗护信息为冷水机洗、干洗。",
        ],
        "boundary": "页面没有季节信息；仅记录当前官方产品代码，不扩展到其他颜色或代际。",
    },
    {
        "category_id": "clothing",
        "product_id": "uniqlo-fleece-zip-jacket",
        "status": "partial",
        "title": "优衣库摇粒绒拉链茄克",
        "url": "https://www.uniqlo.com/us/en/products/E450195-000/00",
        "facts": [
            "官方产品名为 Fleece Full-Zip Jacket，产品代码 E450195-000。",
            "官方加拿大页面显示 MEN XS–XXL、长袖和 Regular fit。",
            "官方页面标记为 Unisex。",
        ],
        "boundary": "网页抓取没有暴露明确成分和洗护区块；不能借用相似 E469956-000 Color Block 款的数据。",
    },
    {
        "category_id": "clothing",
        "product_id": "uniqlo-heattech-crew-long",
        "status": "partial",
        "title": "优衣库 HEATTECH 保暖圆领 T 恤",
        "url": "https://www.uniqlo.com/us/en/products/E428494-000/00",
        "facts": [
            "官方产品名为 HEATTECH Crew Neck Long-Sleeve T-Shirt，产品代码 E428494-000。",
            "官方页面显示 WOMEN，并展示所选尺码 S。",
        ],
        "boundary": "网页没有暴露该代码的成分和洗护区块；不能借用 E469742-000 或 Extra Warm 款的数据。",
    },
    {
        "category_id": "clothing",
        "product_id": "uniqlo-ultra-light-down-jacket",
        "status": "partial",
        "title": "优衣库高级轻型羽绒茄克便携款",
        "url": "https://www.uniqlo.com/us/en/products/E470067-000/00",
        "facts": [
            "官方产品名为 Ultra Light Down Jacket，产品代码 E470067-000。",
            "官方西班牙页面显示 Unisex、男士 XS–3XL、Relaxed fit。",
            "官方护理指南建议手洗、不要挤压、不要使用烘干机，并在晾干时轻拍和整理羽绒。",
        ],
        "boundary": "官方页面未暴露明确纤维成分；便携款中文名称不能据此推导为另一个中国市场 SKU。",
    },
    {
        "category_id": "sports",
        "product_id": "adidas-adizero-boston-12",
        "status": "confirmed",
        "title": "adidas Adizero Boston 12",
        "url": "https://www.adidas.com/us/adizero-boston-12-shoes/ID5985.html",
        "facts": [
            "官方页面对应 Adizero Boston 12 Shoes，产品代码 ID5985，颜色 Core Black / Core Black / Carbon。",
            "官方定位为中长距离跑步；使用玻璃纤维 ENERGYRODS 2.0、LIGHTSTRIKE PRO 与 LIGHTSTRIKE 2.0 EVA，中底落差 7 mm。",
            "外底为 Continental Rubber，上部至少含 50% 再生材料。",
        ],
        "boundary": "仅记录官方当前页面确认的颜色和产品代码。",
    },
    {
        "category_id": "sports",
        "product_id": "adidas-ultraboost-light",
        "status": "partial",
        "title": "adidas Ultraboost Light",
        "url": "https://www.adidas.com/us/ultraboost-light-shoes/GY9351.html?dfw_tracker=24819-GY9351-0013",
        "facts": [
            "adidas 官方资料将 Ultraboost Light 描述为使用 Light BOOST 的跑步鞋。",
            "官方发布资料称 Light BOOST 比前代 BOOST 轻 30%，并描述重新设计的 LEP 和 PRIMEKNIT+ 鞋面。",
            "官方资料称相较前代 Ultraboost 碳足迹降低 10%。",
        ],
        "boundary": "当前商品 URL 返回分类/无单品信息响应；产品代码来自官方 URL，但当前颜色、尺寸和图片未确认。",
    },
    {
        "category_id": "sports",
        "product_id": "anta-mach-4",
        "status": "partial",
        "title": "安踏氮科技马赫 4 代",
        "url": "https://th.anta.com/pages/mach-4-pro",
        "facts": ["安踏官方页面标题为 MACH 4 PRO。"],
        "boundary": "页面没有 SKU、颜色、尺码或技术规格，且对应 MACH 4 PRO；不能作为未限定的马赫 4 代精确证据。",
    },
    {
        "category_id": "sports",
        "product_id": "asics-gel-kayano-31",
        "status": "confirmed",
        "title": "ASICS GEL-KAYANO 31",
        "url": "https://me.asics.com/en-ae/gel-kayano-31-1012b670-001.html",
        "facts": [
            "官方页面对应 GEL-KAYANO 31 女款黑色，款号 1012B670-001。",
            "官方描述 4D GUIDANCE SYSTEM、FF BLAST PLUS ECO、PureGEL、工程网布鞋面和 HYBRID ASICSGRIP 外底。",
            "官方称溶液染色鞋垫约减少 33% 用水和 45% 碳排放。",
        ],
        "boundary": "未选择或推断具体鞋码。",
    },
    {
        "category_id": "sports",
        "product_id": "decathlon-mh500-jacket",
        "status": "confirmed",
        "title": "迪卡侬 Quechua MH500 防水登山夹克",
        "url": "https://www.decathlon.com/products/quechua-mh500-waterproof-hiking-jacket-mens-301681",
        "facts": [
            "官方页面对应 Quechua Men's MH500 Hiking Lightweight Waterproof Jacket，货号 8785247。",
            "官方规格为三层膜、20,000 mm H2O 防水；列出 RET=6、侧面 29 cm 开口，L 码重量 574 g。",
            "页面列出可调帽、可调袖口、下摆抽绳及多个拉链口袋。",
        ],
        "boundary": "抓取时页面显示缺货，选择的变体为 Dark Green Gray / S。",
    },
    {
        "category_id": "sports",
        "product_id": "decathlon-nbr-yoga-mat-10mm",
        "status": "partial",
        "title": "迪卡侬 10 mm 防滑加厚瑜伽垫",
        "url": "https://www.decathlon.co.uk/p/10-mm-durable-fitness-mat-dark-grey/345057/c71c71m8788600",
        "facts": [
            "官方页面对应 10 mm Durable Fitness Mat / Fitness 900，货号 345057。",
            "官方尺寸为 170 cm × 58 cm × 10 mm，双面有防滑膜，可用于瑜伽、普拉提、拉伸和负重训练。",
            "官方护理建议使用略带肥皂的水和软布清洁，清洁后充分晾干，不要湿折。",
        ],
        "boundary": "官方页面没有确认 NBR 材料，也没有明确称为请求中的瑜伽垫 SKU。",
    },
    {
        "category_id": "sports",
        "product_id": "decathlon-nh100-20l-pack",
        "status": "partial",
        "title": "迪卡侬 Quechua NH Arpenaz 100 20L 背包",
        "url": "https://www.decathlon.com/products/quechua-100-arpenaz-20l-hiking-backpack-368816",
        "facts": [
            "当前官方页面对应 Quechua 100 Arpenaz 20L Hiking Backpack，棕色变体 SKU 8955895。",
            "官方规格为 20 L、46 × 20 × 2.5 cm、0.44 kg，带软垫背部和肩带、胸带及 15 英寸电脑夹层。",
            "官方说明为防泼水但不防水，没有雨罩。",
        ],
        "boundary": "请求名称中的 NH100 可能指早期命名；当前页面没有证明它与目标代际完全相同。",
    },
    {
        "category_id": "sports",
        "product_id": "nike-drifit-training-tee",
        "status": "confirmed",
        "title": "Nike Dri-FIT 男子训练短袖",
        "url": "https://www.nike.com/id/t/mens-dri-fit-training-t-shirt-rW3onBER/IM6135-459",
        "facts": [
            "官方页面对应 Nike Men's Dri-FIT Training T-Shirt，款号 IM6135-459，颜色 Indigo Storm/Black。",
            "官方描述轻量、透气和排汗技术，帮助保持干爽舒适。",
        ],
        "boundary": "抓取页面没有展示洗护说明。",
    },
    {
        "category_id": "sports",
        "product_id": "nike-pegasus-41",
        "status": "confirmed",
        "title": "Nike Air Zoom Pegasus 41",
        "url": "https://www.nike.com/id/t/pegasus-41-mens-road-running-shoes-RZm89S",
        "facts": [
            "官方页面对应 Pegasus 41 Men's Road-Running Shoes，款号 FD2722-102，白色/纯铂金/金属银。",
            "官方描述前掌和后跟双 Air Zoom、ReactX 泡棉中底、工程网布鞋面和公路跑步用途。",
            "官方页面列出男款 9 码约 297 g、10 mm 规格；官方称 ReactX 比前代 Nike React 响应性高 13%。",
        ],
        "boundary": "抓取时官方页面显示缺货；没有使用 Pegasus 40 或 Pegasus 42 替代。",
    },
    {
        "category_id": "sports",
        "product_id": "spalding-tf-1000-ball7",
        "status": "partial",
        "title": "Spalding TF-1000 7 号篮球",
        "url": "https://www.spalding.com/p/precision-tf1000-indoor-game-basketball/SPA0283",
        "facts": [
            "官方页面对应 Precision TF1000 Indoor Game Basketball，SKU SPA0283。",
            "官方称其为 NFHS approved，建议仅室内使用，采用干握感超细纤维复合表皮。",
            "官方列出 7 号 29.5 英寸和 6 号 28.5 英寸。",
        ],
        "boundary": "官方另有 Legacy TF-1000（SPA0104）；请求未指定 Precision 或 Legacy，因此只记录 Precision 证据。",
    },
    {
        "category_id": "sports",
        "product_id": "xtep-160x-5-0",
        "status": "confirmed",
        "title": "特步 160X 5.0",
        "url": "https://www.globalxtep.com/xtep-professional-sports-fashion-brand-160x-5-0-pro-1-product/",
        "facts": [
            "特步官方页面对应 160X 5.0 Pro，产品号 977319110039。",
            "官方列出减震、包裹、回弹、平衡和耐磨等产品特征，并提供特步尺码表。",
        ],
        "boundary": "官方页面未提供颜色或具体鞋码，未作推断。",
    },
    {
        "category_id": "sports",
        "product_id": "yonex-astrox-100zz",
        "status": "confirmed",
        "title": "YONEX Astrox 100ZZ",
        "url": "https://www.yonex.com/products/astrox-100zz",
        "facts": [
            "官方页面对应 ASTROX 100ZZ，颜色 KURENAI，显示 3UG5 和 4UG5，拍杆硬度 Extra Stiff。",
            "官方描述 Rotational Generator System 和 Namd 石墨，定位为中高级球员，强调速度和准确性。",
        ],
        "boundary": "官方页面没有暴露制造商 SKU，不以图片内部编号代替 SKU。",
    },
    {
        "category_id": "food",
        "product_id": "chacha-sunflower-seeds-308g",
        "status": "partial",
        "title": "洽洽原香瓜子 308g",
        "url": "https://www.qiaqiafood.com/p_display.php?id=12",
        "facts": ["洽洽官方页面名称为原香瓜子，并列出 142g、178g、258g 规格。"],
        "boundary": "官方页面没有确认请求中的 308g 包装，也未提供完整配料、营养、储存和产品识别号。",
    },
    {
        "category_id": "food",
        "product_id": "haitian-weijixian-soy-sauce-750ml",
        "status": "partial",
        "title": "海天味极鲜酱油 750ml",
        "url": "https://www.haday.com/products/weijixianjiangyou.html",
        "facts": ["海天官方页名称为味极鲜酱油，标注特级品质；过敏原提示含大豆和小麦；官方给出凉拌、炒、蒸和白灼等适用场景。"],
        "boundary": "页面没有确认 750ml 精确包装、完整配料表、营养表和储存条件。",
    },
    {
        "category_id": "food",
        "product_id": "lkk-premium-oyster-sauce-510g",
        "status": "partial",
        "title": "李锦记旧庄特级蚝油 510g",
        "url": "https://hk.lkk.com/zh-hk/products/premium-oyster-flavored-sauce",
        "facts": ["香港官方页名称为舊庄特級蠔油，包装为 510 克瓶装；页面列出蚝汁、糖、增味剂等成分，过敏原为小麦，并标注不加防腐剂；适合腌肉、炒煮和蘸点。"],
        "boundary": "网页未提供产品 SKU、营养表、储存条件和定量食谱；资料市场为香港。",
    },
    {
        "category_id": "food",
        "product_id": "mengniu-telunsu-milk-250ml",
        "status": "partial",
        "title": "蒙牛特仑苏纯牛奶 250ml",
        "url": "https://www.mengniu.com.cn/product/brand.html",
        "facts": ["蒙牛官方产品全家福页面列出特仑苏。"],
        "boundary": "页面未将特仑苏纯牛奶 250ml 单盒的配料、营养、识别号和包装规格绑定到本商品。",
    },
    {
        "category_id": "food",
        "product_id": "nescafe-gold-instant-coffee-100g",
        "status": "partial",
        "title": "雀巢金牌醇品速溶黑咖啡 100g",
        "url": "https://www.nestle.com.cn/brands/20220616-coffee",
        "facts": ["雀巢中国官方页列出醇品系列，描述使用阿拉比卡豆和罗布斯塔豆约 35:65 拼配，并采用分离烘焙技术。"],
        "boundary": "页面未确认醇品速溶黑咖啡 100g 罐装的精确 SKU、净重、完整配料、营养和冲调说明。",
    },
    {
        "category_id": "food",
        "product_id": "nongfu-natural-water-550ml",
        "status": "partial",
        "title": "农夫山泉饮用天然水 550ml",
        "url": "https://www.nongfuspring.com/goods/detail-all.html",
        "facts": ["农夫山泉官方水类页列出饮用天然水，介绍天然水源、钾钠钙镁偏硅酸等矿物元素，并给出 pH 7.3±0.5。"],
        "boundary": "页面未确认 550ml 精确 SKU、来源/灌装变体、标签营养、储存和产品图片绑定。",
    },
    {
        "category_id": "food",
        "product_id": "nongfu-oriental-leaf-jasmine-500ml",
        "status": "partial",
        "title": "农夫山泉东方树叶原味茉莉花茶 500ml",
        "url": "https://www.nongfuspring.com/mobile/goods/detail-all.html?id=1&pid=2",
        "facts": ["官方页面名称为东方树叶原味茶饮料，风味为茉莉花茶；官网称使用茶叶、不使用茶粉、不添加香精，并宣称无糖、0 卡。"],
        "boundary": "页面未确认 500ml 精确包装、完整法定配料表、营养表、储存和产品识别号。",
    },
    {
        "category_id": "food",
        "product_id": "threesquirrels-daily-nuts-750g",
        "status": "partial",
        "title": "三只松鼠通用款每日坚果 750g",
        "url": "https://oow.3songshu.com/product/display",
        "facts": ["三只松鼠官方产品中心列出通用款每日坚果，规格 750g，条目显示产品码 6937506805478。"],
        "boundary": "官方条目未确认请求中的 30 袋包装，也未提供完整配料、营养、过敏原和保质储存信息。",
    },
    {
        "category_id": "food",
        "product_id": "uni-president-soup-daren-83g",
        "status": "partial",
        "title": "统一汤达人日式豚骨拉面 83g",
        "url": "https://www.uni-president.com.cn/products-tangdaren.asp",
        "facts": ["统一官网列出汤达人日式豚骨拉面，描述猪骨、鸡骨、昆布等汤底，并列出杯、大大杯、碗、袋、桶等包装类别。"],
        "boundary": "页面未确认 83g 杯装精确净含量、产品识别号、完整配料/营养、储存和冲调说明。",
    },
    {
        "category_id": "food",
        "product_id": "wantwant-milk-can-245ml",
        "status": "partial",
        "title": "旺仔牛奶 245ml",
        "url": "https://shop.want-want.com.tw/products/taiwan-want-want-hot-kid-milk-drink-245ml",
        "facts": ["旺旺台湾官方商店页面列出 245ml/瓶保久乳牛奶，保存期限 15 个月/450 天，提示避免阳光直射和潮湿，开封后尽快使用。"],
        "boundary": "页面未提供完整成分、营养和产品识别号，且市场为台湾；未把“复原乳”作为已确认字段。",
    },
    {
        "category_id": "food",
        "product_id": "weilong-big-gluten-65g",
        "status": "partial",
        "title": "卫龙大面筋 65g",
        "url": "https://www.weilongshipin.com/chanpinzhongxin/26.html?id=736892_671541.shtmll",
        "facts": ["卫龙官方结果页列出调味面制品中的卫龙大面筋，摘要称香辣适口、辣而不燥、挤压熟制非油炸。"],
        "boundary": "官方正文被安全策略阻断，未核验 65g 标签、产品码、完整配料、营养和储存信息。",
    },
    {
        "category_id": "food",
        "product_id": "yili-ambrosial-yogurt-205g",
        "status": "partial",
        "title": "伊利安慕希原味希腊风味酸奶 205g",
        "url": "https://www.yili.com/product/1122",
        "facts": ["伊利官方产品页列出安慕希，并介绍安慕希 5G 蛋白酸奶。"],
        "boundary": "页面未确认原味希腊风味 205g 的精确 SKU、包装、配料、营养、储存和图片。",
    },
    {
        "category_id": "food",
        "product_id": "yili-satine-milk-250ml",
        "status": "partial",
        "title": "伊利金典纯牛奶 250ml",
        "url": "https://www.yili.com/product/1155",
        "facts": ["伊利官方产品页列出金典，并介绍金典有机纯牛奶（梦幻盖）。"],
        "boundary": "该页面未确认普通金典纯牛奶 250ml SKU；有机梦幻盖产品没有替代请求商品。",
    },
    {
        "category_id": "furniture",
        "product_id": "kuka-leather-power-recliner",
        "status": "partial",
        "title": "顾家家居真皮电动躺椅",
        "url": "https://en.kukahome.com/products/info2/90.ZX.0022.html",
        "facts": ["顾家官方页面对应型号 90.ZX.0022，描述棕色皮革躺椅；规格列出全皮或半皮、泡沫/纤维/羽毛填充和塑料脚。"],
        "boundary": "页面没有证明单人或电动属性，也没有找到安装/护理手册。",
    },
    {
        "category_id": "furniture",
        "product_id": "linshi-slate-dining-table-set",
        "status": "partial",
        "title": "林氏家居岩板餐桌椅套装",
        "url": "https://www.linsyhomefurniture.com/linsy-modern-light-luxury-rock-plate-dining-table-and-chairs-ji1r_p22.html",
        "facts": ["林氏官方页面对应 JI1R/ JI1R-A，列出桌面 140/160 × 80 × 76 cm、椅子 46 × 55 × 90 cm，并描述高质量岩板和五金脚。"],
        "boundary": "网页没有明确证明可伸缩属性，也没有安装文档。",
    },
    {
        "category_id": "furniture",
        "product_id": "linshi-tech-fabric-sofa-3seat",
        "status": "partial",
        "title": "林氏家居科技布三人沙发",
        "url": "https://www.linsyhomefurniture.com/3-seater-fabric-space-saving-sofa-bed-sfc013-a_p1134.html",
        "facts": ["林氏官方 URL 对应三人布艺节省空间沙发床，型号 SFC013-A。"],
        "boundary": "现有证据没有确认请求中的现代科技布属性、尺寸、材料细节或安装说明。",
    },
    {
        "category_id": "furniture",
        "product_id": "sleemon-white-knight-mattress-180",
        "status": "partial",
        "title": "喜临门白骑士床垫 1.8×2.0m",
        "url": "https://www.sleemon.cn/web/newsinfo.html?oid=578",
        "facts": ["喜临门官方新闻页面提到白骑士属于品牌床垫产品，官方产品列表页也可访问。"],
        "boundary": "没有核实 1.8×2.0m 精确 SKU、材料或官方安装/护理文档。",
    },
]


def render(record: dict[str, object]) -> str:
    facts = "\n".join(f"- {fact}" for fact in record["facts"])
    return (
        f"# {record['title']}\n\n"
        f"- 研究状态: `{record['status']}`\n"
        f"- 来源类型: `official_web`\n"
        f"- 官方来源: {record['url']}\n"
        f"- 访问日期: {DATE}\n"
        "- 资料边界: 本文件整理官网网页事实，不是厂商原版 PDF。\n\n"
        "## 已核实事实\n\n"
        f"{facts}\n\n"
        "## 型号边界与缺失项\n\n"
        f"{record['boundary']}\n"
    )


def main() -> None:
    manifest: list[dict[str, object]] = []
    for record in RECORDS:
        path = KB / str(record["category_id"]) / str(record["product_id"]) / "official-web.md"
        path.write_text(render(record), encoding="utf-8")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest.append(
            {
                "product_id": record["product_id"],
                "category_id": record["category_id"],
                "status": record["status"],
                "source_type": "official_web",
                "source_path": str(path.relative_to(ROOT)).replace("\\", "/"),
                "source_url": record["url"],
                "accessed_date": DATE,
                "sha256": digest,
                "ingest_eligible": record["status"] in {"found", "partial", "confirmed"},
            }
        )
    OUTPUT.write_text(
        json.dumps(
            {
                "schema_version": "official-web-import.v1",
                "research_date": DATE,
                "source_policy": "官方制造商网页；不把网页伪装成厂商 PDF；精确型号边界保留在每个文件中。",
                "records": manifest,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"records": len(manifest), "output": str(OUTPUT)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
