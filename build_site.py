#!/usr/bin/env python3
"""Build static mobile-ready AI titans oral-script page under docs/ for local preview or GitHub Pages."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

from config import BASE_DIR, DEFAULT_CONFIG, load_config, load_news_cache, save_news_cache
from fetcher import fetch_all_news
from script_writer import polish_leader_items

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

    raw_items = cache.get("items", [])
    polished, llm_meta = polish_leader_items(raw_items, max_items=12)

    enriched_items: List[Dict[str, Any]] = []
    for it in polished:
        enriched_items.append({
            "id": it.get("id", ""),
            "source_id": it.get("source_id", ""),
            "source_name": it.get("source_name", ""),
            "media_name": it.get("media_name") or it.get("source_name", ""),
            "lang": it.get("lang", "zh"),
            "category": it.get("leader_group") or it.get("category", "AI顶流"),
            "leader_id": it.get("leader_id", ""),
            "leader_name": it.get("leader_name", "AI 行业顶流"),
            "leader_title": it.get("leader_title") or it.get("tag", ""),
            "leader_group": it.get("leader_group") or it.get("category", "硅谷掌门"),
            "tag": it.get("leader_title") or it.get("tag", ""),
            "title": it.get("title", ""),
            "core_quote": it.get("core_quote") or it.get("title", ""),
            "summary": it.get("summary", ""),
            "url": it.get("url", ""),
            "published_at": it.get("published_at", ""),
            "oral_script": it.get("oral_script", ""),
            "polished_by_ai": bool(it.get("polished_by_ai", False)),
        })

    # Keep local cache synced with polished oral scripts when refreshed
    if refresh and enriched_items:
        save_news_cache({
            "fetched_at": cache.get("fetched_at"),
            "items": enriched_items,
            "source_stats": cache.get("source_stats", {}),
        })

    now_str = datetime.now(TZ_CN).strftime("%Y-%m-%d %H:%M")
    dataset: Dict[str, Any] = {
        "updated_at": cache.get("fetched_at") or now_str,
        "built_at": now_str,
        "count": len(enriched_items),
        "llm": llm_meta,
        "items": enriched_items,
    }

    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = DOCS_DATA_PATH.with_suffix(".json.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(dataset, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, DOCS_DATA_PATH)
    return dataset


if __name__ == "__main__":
    ds = build_mobile_dataset(refresh=True)
    print(f"Built docs/data.json with {ds['count']} leader scripts (llm={ds.get('llm')}).")
