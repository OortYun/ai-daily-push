import copy
import json
import os
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

CONFIG_PATH = DATA_DIR / "config.json"
NEWS_CACHE_PATH = DATA_DIR / "latest_news.json"
HISTORY_PATH = DATA_DIR / "history.json"
DAILY_LOG_PATH = DATA_DIR / "daily.log"

# Curated roster of top-tier global and Chinese AI leaders whose remarks carry industry weight.
# `strict_ai`: for general tech/business figures (e.g. Elon Musk, Zuckerberg), require explicit AI context
# so politics/space/non-AI topics are never included.
AI_LEADERS: List[Dict[str, Any]] = [
    # 硅谷掌门
    {
        "id": "sam_altman",
        "name": "萨姆·奥特曼",
        "en_name": "Sam Altman",
        "title": "OpenAI CEO",
        "group": "硅谷掌门",
        "strict_ai": False,
        "aliases": ["萨姆·奥特曼", "萨姆奥特曼", "山姆·奥特曼", "山姆奥特曼", "奥特曼", "奥尔特曼", "sam altman", "altman"],
    },
    {
        "id": "jensen_huang",
        "name": "黄仁勋",
        "en_name": "Jensen Huang",
        "title": "英伟达 CEO",
        "group": "硅谷掌门",
        "strict_ai": False,
        "aliases": ["黄仁勋", "jensen huang", "nvidia ceo"],
    },
    {
        "id": "dario_amodei",
        "name": "达里奥·阿莫迪",
        "en_name": "Dario Amodei",
        "title": "Anthropic CEO",
        "group": "硅谷掌门",
        "strict_ai": False,
        "aliases": ["达里奥·阿莫迪", "达里奥·阿莫代伊", "阿莫迪", "阿莫代伊", "dario amodei", "amodei"],
    },
    {
        "id": "demis_hassabis",
        "name": "德米斯·哈萨比斯",
        "en_name": "Demis Hassabis",
        "title": "Google DeepMind CEO · 诺奖得主",
        "group": "硅谷掌门",
        "strict_ai": False,
        "aliases": ["哈萨比斯", "德米斯·哈萨比斯", "demis hassabis", "hassabis"],
    },
    {
        "id": "satya_nadella",
        "name": "萨提亚·纳德拉",
        "en_name": "Satya Nadella",
        "title": "微软 CEO",
        "group": "硅谷掌门",
        "strict_ai": True,
        "aliases": ["纳德拉", "萨提亚·纳德拉", "satya nadella", "nadella"],
    },
    {
        "id": "sundar_pichai",
        "name": "桑达尔·皮查伊",
        "en_name": "Sundar Pichai",
        "title": "Google CEO",
        "group": "硅谷掌门",
        "strict_ai": True,
        "aliases": ["皮查伊", "皮柴", "桑达尔·皮查伊", "sundar pichai", "pichai"],
    },
    {
        "id": "elon_musk",
        "name": "埃隆·马斯克",
        "en_name": "Elon Musk",
        "title": "xAI / 特斯拉创始人",
        "group": "硅谷掌门",
        "strict_ai": True,
        "aliases": ["马斯克", "埃隆·马斯克", "elon musk"],
    },
    {
        "id": "mark_zuckerberg",
        "name": "马克·扎克伯格",
        "en_name": "Mark Zuckerberg",
        "title": "Meta CEO",
        "group": "硅谷掌门",
        "strict_ai": True,
        "aliases": ["扎克伯格", "马克·扎克伯格", "mark zuckerberg", "zuckerberg"],
    },
    {
        "id": "mustafa_suleyman",
        "name": "穆斯塔法·苏莱曼",
        "en_name": "Mustafa Suleyman",
        "title": "微软 AI CEO",
        "group": "硅谷掌门",
        "strict_ai": False,
        "aliases": ["苏莱曼", "穆斯塔法·苏莱曼", "mustafa suleyman", "suleyman"],
    },
    {
        "id": "greg_brockman",
        "name": "格雷格·布罗克曼",
        "en_name": "Greg Brockman",
        "title": "OpenAI 联合创始人兼总裁",
        "group": "硅谷掌门",
        "strict_ai": False,
        "aliases": ["布罗克曼", "格雷格·布罗克曼", "greg brockman", "brockman"],
    },
    {
        "id": "mira_murati",
        "name": "米拉·穆拉蒂",
        "en_name": "Mira Murati",
        "title": "Thinking Machines Lab 创始人",
        "group": "硅谷掌门",
        "strict_ai": False,
        "aliases": ["穆拉蒂", "米拉·穆拉蒂", "mira murati", "murati"],
    },
    {
        "id": "aravind_srinivas",
        "name": "阿拉温德·斯里尼瓦斯",
        "en_name": "Aravind Srinivas",
        "title": "Perplexity CEO",
        "group": "硅谷掌门",
        "strict_ai": False,
        "aliases": ["斯里尼瓦斯", "aravind srinivas"],
    },
    # AI 教父与顶尖科学家
    {
        "id": "geoffrey_hinton",
        "name": "杰弗里·辛顿",
        "en_name": "Geoffrey Hinton",
        "title": "AI 教父 · 诺贝尔物理学奖得主",
        "group": "AI教父科学家",
        "strict_ai": False,
        "aliases": ["辛顿", "辛頓", "杰弗里·辛顿", "傑弗里·辛頓", "geoffrey hinton", "hinton", "ai教父", "ai之父"],
    },
    {
        "id": "yann_lecun",
        "name": "杨立昆",
        "en_name": "Yann LeCun",
        "title": "图灵奖得主 · 深度学习三巨头",
        "group": "AI教父科学家",
        "strict_ai": False,
        "aliases": ["杨立昆", "楊立昆", "勒昆", "yann lecun", "lecun"],
    },
    {
        "id": "ilya_sutskever",
        "name": "伊利亚·苏茨克维",
        "en_name": "Ilya Sutskever",
        "title": "SSI 创始人 · 前 OpenAI 首席科学家",
        "group": "AI教父科学家",
        "strict_ai": False,
        "aliases": ["苏茨克维", "苏茨克韦", "伊利亚·苏茨克维", "ilya sutskever", "sutskever"],
    },
    {
        "id": "andrej_karpathy",
        "name": "安德烈·卡帕西",
        "en_name": "Andrej Karpathy",
        "title": "前特斯拉 AI 总监 · OpenAI 联合创始人",
        "group": "AI教父科学家",
        "strict_ai": False,
        "aliases": ["卡帕西", "安德烈·卡帕西", "andrej karpathy", "karpathy"],
    },
    {
        "id": "fei_fei_li",
        "name": "李飞飞",
        "en_name": "Fei-Fei Li",
        "title": "AI 教母 · 斯坦福教授 / World Labs 创始人",
        "group": "AI教父科学家",
        "strict_ai": False,
        "aliases": ["李飞飞", "李飛飛", "fei-fei li", "feifei li"],
    },
    {
        "id": "andrew_ng",
        "name": "吴恩达",
        "en_name": "Andrew Ng",
        "title": "AI 先驱 · 斯坦福教授",
        "group": "AI教父科学家",
        "strict_ai": False,
        "aliases": ["吴恩达", "吳恩達", "andrew ng"],
    },
    {
        "id": "jeff_dean",
        "name": "杰夫·迪恩",
        "en_name": "Jeff Dean",
        "title": "Google 首席科学家",
        "group": "AI教父科学家",
        "strict_ai": False,
        "aliases": ["杰夫·迪恩", "杰夫迪恩", "jeff dean"],
    },
    {
        "id": "yoshua_bengio",
        "name": "约书亚·本吉奥",
        "en_name": "Yoshua Bengio",
        "title": "图灵奖得主 · 深度学习三巨头",
        "group": "AI教父科学家",
        "strict_ai": False,
        "aliases": ["本吉奥", "约书亚·本吉奥", "yoshua bengio", "bengio"],
    },
    {
        "id": "jim_fan",
        "name": "范麟熙 (Jim Fan)",
        "en_name": "Jim Fan",
        "title": "英伟达高级科学家 · 具身智能负责人",
        "group": "AI教父科学家",
        "strict_ai": False,
        "aliases": ["范麟熙", "jim fan"],
    },
    # 国内顶流
    {
        "id": "liang_wenfeng",
        "name": "梁文锋",
        "en_name": "Liang Wenfeng",
        "title": "DeepSeek 创始人",
        "group": "国内顶流",
        "strict_ai": False,
        "aliases": ["梁文锋", "梁文峰", "liang wenfeng"],
    },
    {
        "id": "yang_zhilin",
        "name": "杨植麟",
        "en_name": "Yang Zhilin",
        "title": "月之暗面 Kimi 创始人",
        "group": "国内顶流",
        "strict_ai": False,
        "aliases": ["杨植麟", "yang zhilin"],
    },
    {
        "id": "yan_junjie",
        "name": "闫俊杰",
        "en_name": "Yan Junjie",
        "title": "MiniMax 创始人",
        "group": "国内顶流",
        "strict_ai": False,
        "aliases": ["闫俊杰", "yan junjie"],
    },
    {
        "id": "wang_xingxing",
        "name": "王兴兴",
        "en_name": "Wang Xingxing",
        "title": "宇树科技创始人",
        "group": "国内顶流",
        "strict_ai": False,
        "aliases": ["王兴兴", "wang xingxing"],
    },
    {
        "id": "kai_fu_lee",
        "name": "李开复",
        "en_name": "Kai-Fu Lee",
        "title": "零一万物 CEO · 创新工场董事长",
        "group": "国内顶流",
        "strict_ai": False,
        "aliases": ["李开复", "李開復", "kai-fu lee", "kaifu lee"],
    },
    {
        "id": "robin_li",
        "name": "李彦宏",
        "en_name": "Robin Li",
        "title": "百度创始人",
        "group": "国内顶流",
        "strict_ai": True,
        "aliases": ["李彦宏", "robin li"],
    },
]


def _gnews_url(query: str, lang: str = "zh") -> str:
    encoded = urllib.parse.quote(query)
    if lang == "zh":
        return f"https://news.google.com/rss/search?q={encoded}&hl=zh-CN&gl=CN&ceid=CN:zh-Hans"
    return f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en"


SOURCE_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "gnews_zh_ceos",
        "name": "硅谷AI掌门发声（中文）",
        "lang": "zh",
        "category": "硅谷掌门",
        "url": _gnews_url(
            '("黄仁勋" OR "奥特曼" OR "奥尔特曼" OR "阿莫迪" OR "阿莫代伊" OR "哈萨比斯" OR "纳德拉" OR "皮查伊" OR "扎克伯格" OR "苏莱曼") (AI OR 大模型 OR 智能体 OR 超级智能 OR 算力) when:7d',
            "zh",
        ),
        "desc": "追踪奥特曼、黄仁勋、阿莫迪、哈萨比斯、纳德拉等全球AI掌门人最新发声",
        "default_enabled": True,
    },
    {
        "id": "gnews_zh_musk_ai",
        "name": "马斯克 AI 观点（中文）",
        "lang": "zh",
        "category": "硅谷掌门",
        "url": _gnews_url(
            '"马斯克" ("xAI" OR "Grok" OR "AGI" OR "AI安全" OR "人工智能" OR "通用人工智能" OR "大模型") ("称" OR "表示" OR "预言" OR "警告" OR "直言" OR "回应" OR "否认") when:7d',
            "zh",
        ),
        "desc": "严格聚焦马斯克关于 AI / AGI / xAI 的直接观点（过滤航天与政治杂讯）",
        "default_enabled": True,
    },
    {
        "id": "gnews_zh_godfathers",
        "name": "AI教父与科学家发声（中文）",
        "lang": "zh",
        "category": "AI教父科学家",
        "url": _gnews_url(
            '("辛顿" OR "杨立昆" OR "卡帕西" OR "李飞飞" OR "苏茨克维" OR "吴恩达" OR "本吉奥" OR "杰夫·迪恩") (AI OR 大模型 OR 开源 OR 超级智能 OR 人工智能) when:14d',
            "zh",
        ),
        "desc": "追踪辛顿、杨立昆、卡帕西、李飞飞、苏茨克维、吴恩达等顶尖科学家金句",
        "default_enabled": True,
    },
    {
        "id": "gnews_zh_china",
        "name": "国内AI顶流发声（中文）",
        "lang": "zh",
        "category": "国内顶流",
        "url": _gnews_url(
            '("梁文锋" OR "杨植麟" OR "闫俊杰" OR "王兴兴" OR "李开复" OR "李彦宏") (AI OR 大模型 OR 机器人 OR 开源 OR 算力) when:14d',
            "zh",
        ),
        "desc": "追踪梁文锋、杨植麟、王兴兴、李开复等国内一线AI创始人观点",
        "default_enabled": True,
    },
    {
        "id": "gnews_en_ceos",
        "name": "硅谷顶流海外原声（英文）",
        "lang": "en",
        "category": "硅谷掌门",
        "url": _gnews_url(
            '("Sam Altman" OR "Jensen Huang" OR "Dario Amodei" OR "Demis Hassabis" OR "Satya Nadella") (AI OR AGI) (says OR warns OR predicts OR believes OR interview) when:7d',
            "en",
        ),
        "desc": "海外一手英文报道的顶流掌门原话（云端 AI 自动翻译加工成中文口播）",
        "default_enabled": True,
    },
    {
        "id": "gnews_en_godfathers",
        "name": "AI教父海外原声（英文）",
        "lang": "en",
        "category": "AI教父科学家",
        "url": _gnews_url(
            '("Geoffrey Hinton" OR "Yann LeCun" OR "Andrej Karpathy" OR "Ilya Sutskever" OR "Fei-Fei Li" OR "Andrew Ng") AI (says OR warns OR predicts OR interview OR argues) when:14d',
            "en",
        ),
        "desc": "海外一手英文报道的 AI 教父与科学家最新访谈观点",
        "default_enabled": True,
    },
    {
        "id": "qbitai",
        "name": "量子位（仅筛顶流发言）",
        "lang": "zh",
        "category": "中文媒体精选",
        "url": "https://www.qbitai.com/feed",
        "desc": "仅提取量子位中出现 AI 顶流人物发声/专访的报道",
        "default_enabled": True,
    },
    {
        "id": "aibase",
        "name": "AIbase（仅筛顶流发言）",
        "lang": "zh",
        "category": "中文媒体精选",
        "url": "https://news.aibase.com/zh/news",
        "desc": "仅提取 AIbase 中出现 AI 顶流人物发声的快讯",
        "default_enabled": True,
    },
    {
        "id": "theverge",
        "name": "The Verge AI（仅筛顶流发言）",
        "lang": "en",
        "category": "海外媒体精选",
        "url": "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
        "desc": "仅提取 The Verge AI 板块中顶流人物的犀利言论",
        "default_enabled": True,
    },
    {
        "id": "techcrunch",
        "name": "TechCrunch AI（仅筛顶流发言）",
        "lang": "en",
        "category": "海外媒体精选",
        "url": "https://techcrunch.com/category/artificial-intelligence/feed/",
        "desc": "仅提取 TechCrunch AI 板块中顶流人物的发言与专访",
        "default_enabled": True,
    },
]

DEFAULT_CONFIG: Dict[str, Any] = {
    "bark_server": "https://api.day.app",
    "bark_key": "",
    "bark_group": "AI顶流口播",
    "schedule_enabled": True,
    "schedule_hour": 8,
    "schedule_minute": 30,
    "push_count": 3,
    "prefer_chinese": True,
    "enabled_sources": [s["id"] for s in SOURCE_CATALOG if s["default_enabled"]],
}


def _atomic_write_json(path: Path, data: Any) -> None:
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


def load_config() -> Dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                cfg.update(saved)
        except Exception:
            pass
    else:
        save_config(cfg)
    valid_ids = {s["id"] for s in SOURCE_CATALOG}
    filtered_sources = [
        sid for sid in cfg.get("enabled_sources", []) if sid in valid_ids
    ]
    # Migrate automatically if config only contained legacy non-leader sources
    if not any(sid.startswith("gnews_") for sid in filtered_sources):
        filtered_sources = list(DEFAULT_CONFIG["enabled_sources"])
    cfg["enabled_sources"] = filtered_sources
    cfg["schedule_hour"] = max(0, min(23, int(cfg.get("schedule_hour", 8))))
    cfg["schedule_minute"] = max(0, min(59, int(cfg.get("schedule_minute", 30))))
    cfg["push_count"] = max(1, min(6, int(cfg.get("push_count", 3))))
    cfg["schedule_enabled"] = bool(cfg.get("schedule_enabled", True))
    cfg["prefer_chinese"] = bool(cfg.get("prefer_chinese", True))
    cfg["bark_server"] = str(cfg.get("bark_server", "https://api.day.app")).rstrip("/")
    cfg["bark_key"] = str(cfg.get("bark_key", "")).strip()
    cfg["bark_group"] = str(cfg.get("bark_group", "AI顶流口播")).strip() or "AI顶流口播"
    return cfg


def save_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    merged = copy.deepcopy(DEFAULT_CONFIG)
    merged.update(cfg)
    _atomic_write_json(CONFIG_PATH, merged)
    return load_config()


def load_news_cache() -> Dict[str, Any]:
    if NEWS_CACHE_PATH.exists():
        try:
            with open(NEWS_CACHE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {"fetched_at": None, "items": [], "source_stats": {}}


def save_news_cache(payload: Dict[str, Any]) -> None:
    _atomic_write_json(NEWS_CACHE_PATH, payload)


def load_history() -> List[Dict[str, Any]]:
    if HISTORY_PATH.exists():
        try:
            with open(HISTORY_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return []


def append_history(entry: Dict[str, Any]) -> List[Dict[str, Any]]:
    history = load_history()
    history.insert(0, entry)
    history = history[:50]
    _atomic_write_json(HISTORY_PATH, history)
    return history
