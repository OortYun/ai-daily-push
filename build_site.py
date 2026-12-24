#!/usr/bin/env python3
"""Build static mobile-ready AI daily page under docs/ for local preview or personal GitHub Pages."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

from config import BASE_DIR, DEFAULT_CONFIG, load_config, load_news_cache
from fetcher import build_oral_script, fetch_all_news

TZ_CN = timezone(timedelta(hours=8))
DOCS_DIR = BASE_DIR / "docs"
DOCS_DATA_PATH = DOCS_DIR / "data.json"


def build_mobile_dataset(refresh: bool = False) -> Dict[str, Any]:
    cfg = load_config()
    sources = cfg.get("enabled_sources") or DEFAULT_CONFIG["enabled_sources"]
    prefer_chinese = bool(cfg.get("prefer_chinese", True))

    if refresh:
        cache = fetch_all_news(sources, prefer_chinese=prefer_chinese)
    else:
        cache = load_news_cache()
        if not cache.get("items"):
            cache = fetch_all_news(sources, prefer_chinese=prefer_chinese)

    enriched_items: List[Dict[str, Any]] = []
    for it in cache.get("items", []):
        script = build_oral_script(it)
        enriched_items.append({
            "id": it.get("id", ""),
            "source_id": it.get("source_id", ""),
            "source_name": it.get("source_name", ""),
            "lang": it.get("lang", "zh"),
            "category": it.get("category", "中文快讯"),
            "tag": it.get("tag", ""),
            "title": it.get("title", ""),
            "summary": it.get("summary", ""),
            "url": it.get("url", ""),
            "published_at": it.get("published_at", ""),
            "oral_script": script["full_script"],
        })

    now_str = datetime.now(TZ_CN).strftime("%Y-%m-%d %H:%M")
    dataset: Dict[str, Any] = {
        "updated_at": cache.get("fetched_at") or now_str,
        "built_at": now_str,
        "count": len(enriched_items),
        "items": enriched_items,
    }

    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = DOCS_DATA_PATH.with_suffix(".json.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(dataset, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, DOCS_DATA_PATH)
    return dataset


if __name__ == "__main__":
    data = build_mobile_dataset(refresh=True)
    print(f"Built docs/data.json with {data['count']} items at {data['built_at']}")
