import copy
import json
import os
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

CONFIG_PATH = DATA_DIR / "config.json"
NEWS_CACHE_PATH = DATA_DIR / "latest_news.json"
HISTORY_PATH = DATA_DIR / "history.json"
DAILY_LOG_PATH = DATA_DIR / "daily.log"

SOURCE_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "aibase",
        "name": "AIbase 中文快讯",
        "lang": "zh",
        "category": "中文快讯",
        "url": "https://news.aibase.com/zh/news",
        "desc": "中文 AI 每日热点快讯，更新快、自带摘要",
        "default_enabled": True,
    },
    {
        "id": "qbitai",
        "name": "量子位",
        "lang": "zh",
        "category": "中文快讯",
        "url": "https://www.qbitai.com/feed",
        "desc": "国内头部 AI 媒体，擅长热点与大厂动态",
        "default_enabled": True,
    },
    {
        "id": "readhub",
        "name": "Readhub AI 热点",
        "lang": "zh",
        "category": "中文快讯",
        "url": "https://api.readhub.cn/topic/list?page=1&size=25",
        "desc": "聚合国内科技媒体讨论度最高的 AI 议题",
        "default_enabled": True,
    },
    {
        "id": "ithome",
        "name": "IT之家 AI 精选",
        "lang": "zh",
        "category": "中文快讯",
        "url": "https://www.ithome.com/rss/",
        "desc": "实时中文科技快讯，自动筛选 AI 相关消息",
        "default_enabled": True,
    },
    {
        "id": "techcrunch",
        "name": "TechCrunch AI",
        "lang": "en",
        "category": "海外一手",
        "url": "https://techcrunch.com/category/artificial-intelligence/feed/",
        "desc": "硅谷一手 AI 产品与融资消息",
        "default_enabled": True,
    },
    {
        "id": "openai",
        "name": "OpenAI 官方动态",
        "lang": "en",
        "category": "海外一手",
        "url": "https://openai.com/news/rss.xml",
        "desc": "OpenAI 官方发布的一手消息",
        "default_enabled": True,
    },
    {
        "id": "google_ai",
        "name": "Google AI 官方",
        "lang": "en",
        "category": "海外一手",
        "url": "https://blog.google/technology/ai/rss/",
        "desc": "Google 官方 AI 新功能与研究进展",
        "default_enabled": False,
    },
    {
        "id": "theverge",
        "name": "The Verge AI",
        "lang": "en",
        "category": "海外一手",
        "url": "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
        "desc": "偏普通人视角与消费级产品的海外 AI 报道",
        "default_enabled": False,
    },
    {
        "id": "hf_papers",
        "name": "Hugging Face 每日热门",
        "lang": "en",
        "category": "海外一手",
        "url": "https://huggingface.co/api/daily_papers",
        "desc": "全球最火的开源 AI 新项目与论文",
        "default_enabled": False,
    },
]

DEFAULT_CONFIG: Dict[str, Any] = {
    "bark_server": "https://api.day.app",
    "bark_key": "",
    "bark_group": "每日AI速递",
    "schedule_enabled": True,
    "schedule_hour": 8,
    "schedule_minute": 30,
    "push_count": 5,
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
    cfg["enabled_sources"] = [
        sid for sid in cfg.get("enabled_sources", []) if sid in valid_ids
    ]
    if not cfg["enabled_sources"]:
        cfg["enabled_sources"] = ["aibase", "qbitai"]
    cfg["schedule_hour"] = max(0, min(23, int(cfg.get("schedule_hour", 8))))
    cfg["schedule_minute"] = max(0, min(59, int(cfg.get("schedule_minute", 30))))
    cfg["push_count"] = max(1, min(10, int(cfg.get("push_count", 5))))
    cfg["schedule_enabled"] = bool(cfg.get("schedule_enabled", True))
    cfg["prefer_chinese"] = bool(cfg.get("prefer_chinese", True))
    cfg["bark_server"] = str(cfg.get("bark_server", "https://api.day.app")).rstrip("/")
    cfg["bark_key"] = str(cfg.get("bark_key", "")).strip()
    cfg["bark_group"] = str(cfg.get("bark_group", "每日AI速递")).strip() or "每日AI速递"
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
