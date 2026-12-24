"""Chinese / English localization maps for US GICS sectors and sub-industries.

Covers all 11 GICS sectors and all 110 sub-industries present in
`backend/data/sector_universe.csv`, plus curated high-interest thematic tracks
mapped directly onto real universe industries so users can screen either
broad sectors or focused themes (e.g. Semiconductors, Cloud Software, Nuclear/Power).
"""

from __future__ import annotations

SECTOR_LABELS_ZH: dict[str, str] = {
    "Technology": "科技",
    "Healthcare": "医疗健康",
    "Financial Services": "金融服务",
    "Industrials": "工业制造",
    "Consumer Cyclical": "可选消费",
    "Consumer Defensive": "必选消费",
    "Communication Services": "通讯服务",
    "Energy": "能源",
    "Utilities": "公用事业",
    "Real Estate": "房地产",
    "Basic Materials": "基础材料",
}

INDUSTRY_LABELS_ZH: dict[str, str] = {
    # Technology
    "Semiconductors": "半导体芯片",
    "Semiconductor Equipment & Materials": "半导体设备与材料",
    "Software - Application": "应用软件 / SaaS",
    "Software - Infrastructure": "基础设施软件 / 云与安全",
    "Computer Hardware": "计算机硬件",
    "Information Technology Services": "IT 服务与咨询",
    "Communication Equipment": "通信设备",
    "Electronic Components": "电子元器件",
    "Scientific & Technical Instruments": "科学仪器与测试",
    "Consumer Electronics": "消费电子",
    "Solar": "光伏太阳能",
    # Communication Services
    "Internet Content & Information": "互联网平台与内容",
    "Entertainment": "影视娱乐与流媒体",
    "Telecom Services": "电信运营",
    "Electronic Gaming & Multimedia": "游戏与互动媒体",
    "Advertising Agencies": "广告营销",
    # Healthcare
    "Biotechnology": "生物科技",
    "Drug Manufacturers - General": "大型制药",
    "Drug Manufacturers - Specialty & Generic": "专科与仿制药",
    "Medical Devices": "医疗器械",
    "Medical Instruments & Supplies": "医疗耗材与仪器",
    "Diagnostics & Research": "诊断与生命科学",
    "Healthcare Plans": "医疗保险",
    "Medical Distribution": "医药流通",
    "Medical Care Facilities": "医疗服务机构",
    "Health Information Services": "医疗信息化",
    # Financial Services
    "Asset Management": "资产管理",
    "Banks - Diversified": "大型综合银行",
    "Banks - Regional": "区域银行",
    "Capital Markets": "投资银行与资本市场",
    "Credit Services": "支付与信用服务",
    "Financial Data & Stock Exchanges": "金融数据与交易所",
    "Insurance - Diversified": "综合保险",
    "Insurance - Life": "人寿保险",
    "Insurance - Property & Casualty": "财产与意外险",
    "Insurance - Reinsurance": "再保险",
    "Insurance Brokers": "保险经纪",
    # Industrials
    "Aerospace & Defense": "航空航天与国防",
    "Specialty Industrial Machinery": "特种工业机械",
    "Electrical Equipment & Parts": "电力电气设备",
    "Building Products & Equipment": "建筑设备与建材",
    "Engineering & Construction": "工程建设",
    "Integrated Freight & Logistics": "综合物流与货运",
    "Railroads": "铁路运输",
    "Airlines": "航空运输",
    "Farm & Heavy Construction Machinery": "农机与工程机械",
    "Industrial Distribution": "工业分销",
    "Specialty Business Services": "专业商业服务",
    "Waste Management": "环保与固废处理",
    "Conglomerates": "工业综合集团",
    "Consulting Services": "管理咨询",
    "Rental & Leasing Services": "设备租赁",
    "Tools & Accessories": "工业工具",
    "Trucking": "公路货运",
    "Staffing & Employment Services": "人力资源服务",
    "Pollution & Treatment Controls": "污染治理",
    "Security & Protection Services": "安防与安全服务",
    # Consumer Cyclical
    "Internet Retail": "跨境与电商零售",
    "Auto Manufacturers": "整车制造与电动车",
    "Auto Parts": "汽车零部件",
    "Auto & Truck Dealerships": "汽车经销",
    "Restaurants": "餐饮连锁",
    "Travel Services": "在线旅游与邮轮",
    "Lodging": "酒店住宿",
    "Resorts & Casinos": "度假与博彩",
    "Home Improvement Retail": "家居建材零售",
    "Specialty Retail": "专业零售",
    "Apparel Retail": "服装零售",
    "Apparel Manufacturing": "服装制造",
    "Footwear & Accessories": "鞋履配饰",
    "Residential Construction": "住宅建筑",
    "Packaging & Containers": "包装容器",
    "Leisure": "休闲娱乐",
    "Furnishings, Fixtures & Appliances": "家居家电",
    "Luxury Goods": "奢侈品",
    "Personal Services": "个人服务",
    # Consumer Defensive
    "Discount Stores": "折扣商超",
    "Household & Personal Products": "日化与个护",
    "Beverages - Non-Alcoholic": "非酒精饮料",
    "Beverages - Brewers": "啤酒酿造",
    "Beverages - Wineries & Distilleries": "烈酒与葡萄酒",
    "Packaged Foods": "包装食品",
    "Confectioners": "糖果零食",
    "Farm Products": "农产品",
    "Grocery Stores": "连锁超市",
    "Food Distribution": "食品分销",
    "Tobacco": "烟草",
    # Energy
    "Oil & Gas Integrated": "综合油气巨头",
    "Oil & Gas E&P": "油气勘探与开采",
    "Oil & Gas Midstream": "油气管道与中游",
    "Oil & Gas Refining & Marketing": "炼油与销售",
    "Oil & Gas Equipment & Services": "油服与设备",
    # Utilities
    "Utilities - Regulated Electric": "受监管电力公用事业",
    "Utilities - Independent Power Producers": "独立发电商 / AI 电力与核电",
    "Utilities - Diversified": "综合公用事业",
    "Utilities - Regulated Gas": "天然气公用事业",
    "Utilities - Regulated Water": "水务公用事业",
    # Real Estate
    "REIT - Specialty": "特种 REITs（数据中心/通信塔）",
    "REIT - Industrial": "工业物流 REITs",
    "REIT - Residential": "住宅 REITs",
    "REIT - Retail": "商业零售 REITs",
    "REIT - Healthcare Facilities": "医疗地产 REITs",
    "REIT - Diversified": "综合 REITs",
    "REIT - Office": "写字楼 REITs",
    "REIT - Hotel & Motel": "酒店 REITs",
    "Real Estate Services": "房地产服务",
    # Basic Materials
    "Specialty Chemicals": "特种化工",
    "Chemicals": "基础化工",
    "Agricultural Inputs": "农资化肥",
    "Copper": "铜矿与有色",
    "Gold": "黄金矿业",
    "Steel": "钢铁",
    "Building Materials": "建筑材料",
}

# Curated high-interest US equity sub-tracks for one-click thematic screening.
# Each entry maps directly onto real `industry` values in sector_universe.csv.
CURATED_THEMES: list[dict[str, object]] = [
    {
        "id": "ai_chips",
        "label_zh": "AI 算力与半导体",
        "label_en": "AI Chips & Semis",
        "industries": ["Semiconductors", "Semiconductor Equipment & Materials"],
    },
    {
        "id": "cloud_cyber",
        "label_zh": "云软件与网络安全",
        "label_en": "Cloud & Cybersecurity",
        "industries": ["Software - Infrastructure", "Software - Application"],
    },
    {
        "id": "ai_power",
        "label_zh": "AI 电力与核电",
        "label_en": "AI Power & Nuclear",
        "industries": [
            "Utilities - Independent Power Producers",
            "Electrical Equipment & Parts",
        ],
    },
    {
        "id": "biopharma",
        "label_zh": "创新药与生物科技",
        "label_en": "Biotech & Pharma",
        "industries": ["Biotechnology", "Drug Manufacturers - General"],
    },
    {
        "id": "aerospace_defense",
        "label_zh": "航空航天与国防",
        "label_en": "Aerospace & Defense",
        "industries": ["Aerospace & Defense"],
    },
    {
        "id": "fintech_payments",
        "label_zh": "支付金融与交易所",
        "label_en": "Payments & Exchanges",
        "industries": ["Credit Services", "Financial Data & Stock Exchanges"],
    },
    {
        "id": "internet_platforms",
        "label_zh": "互联网与电商龙头",
        "label_en": "Internet & E-Commerce",
        "industries": ["Internet Content & Information", "Internet Retail"],
    },
    {
        "id": "oil_gas",
        "label_zh": "油气与能源中游",
        "label_en": "Oil, Gas & Midstream",
        "industries": [
            "Oil & Gas Integrated",
            "Oil & Gas E&P",
            "Oil & Gas Midstream",
        ],
    },
]


def translate_sector(sector: str, *, is_zh: bool) -> str:
    if not is_zh:
        return sector
    return SECTOR_LABELS_ZH.get(sector, sector)


def translate_industry(industry: str, *, is_zh: bool) -> str:
    if not is_zh or not industry:
        return industry
    return INDUSTRY_LABELS_ZH.get(industry, industry)
