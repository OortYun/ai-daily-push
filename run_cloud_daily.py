#!/usr/bin/env python3
"""Cloud/scheduled runner: fetch ONLY top AI leaders' quotes, craft direct oral scripts, and push to Bark."""
import os
from datetime import datetime, timedelta, timezone

from build_site import build_mobile_dataset
from pusher import format_digest_message, send_bark_notification

TZ_CN = timezone(timedelta(hours=8))


def main() -> int:
    bark_key = os.environ.get("BARK_KEY", "").strip()
    bark_server = os.environ.get("BARK_SERVER", "https://api.day.app").strip().rstrip("/")
    bark_group = os.environ.get("BARK_GROUP", "AI顶流口播").strip() or "AI顶流口播"
    site_url = os.environ.get("SITE_URL", "").strip()
    push_count = max(1, min(5, int(os.environ.get("PUSH_COUNT", "3"))))

    dataset = build_mobile_dataset(refresh=True)
    items = dataset.get("items", [])
    llm_meta = dataset.get("llm", {})
    now = datetime.now(TZ_CN).strftime("%Y-%m-%d %H:%M:%S")

    if not items:
        print(f"[{now}] No top AI leader quotes found; skipping push.")
        return 0

    if not bark_key:
        print(f"[{now}] Built {len(items)} leader oral scripts (llm={llm_meta}); BARK_KEY not set, skipping Bark push.")
        return 0

    digest = format_digest_message(items, count=push_count)
    target_url = site_url or digest["url"]
    body = digest["body"]
    if site_url:
        body += "\n\n👉 点通知打开手机页，一键复制单条口播词"

    res = send_bark_notification(
        title=digest["title"],
        body=body,
        url=target_url,
        group=bark_group,
        bark_server=bark_server,
        bark_key=bark_key,
    )
    print(
        f"[{now}] Cloud Bark push result={res}, pushed={digest['count']}, "
        f"total_scripts={len(items)}, llm={llm_meta}"
    )
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
