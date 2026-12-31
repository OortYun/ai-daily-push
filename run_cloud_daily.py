#!/usr/bin/env python3
"""Cloud/scheduled runner: fetch ONLY top AI leaders' quotes, craft direct oral scripts, and push to Bark."""
import json
import os
from datetime import datetime, timedelta, timezone

from build_site import DOCS_DATA_PATH, build_mobile_dataset
from pusher import format_digest_message, send_bark_notification

TZ_CN = timezone(timedelta(hours=8))


def _read_last_pushed_date() -> str:
    if not DOCS_DATA_PATH.exists():
        return ""
    try:
        data = json.loads(DOCS_DATA_PATH.read_text(encoding="utf-8"))
        return str(data.get("pushed_date", "")).strip()
    except Exception:
        return ""


def _record_pushed_date(today_date: str) -> None:
    if not DOCS_DATA_PATH.exists():
        return
    try:
        data = json.loads(DOCS_DATA_PATH.read_text(encoding="utf-8"))
        data["pushed_date"] = today_date
        tmp_path = DOCS_DATA_PATH.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, DOCS_DATA_PATH)
    except Exception:
        pass


def main() -> int:
    bark_key = os.environ.get("BARK_KEY", "").strip()
    bark_server = os.environ.get("BARK_SERVER", "https://api.day.app").strip().rstrip("/")
    bark_group = os.environ.get("BARK_GROUP", "AI顶流口播").strip() or "AI顶流口播"
    site_url = os.environ.get("SITE_URL", "").strip()
    push_count = max(1, min(5, int(os.environ.get("PUSH_COUNT", "3"))))
    event_name = os.environ.get("GITHUB_EVENT_NAME", "").strip()

    now_dt = datetime.now(TZ_CN)
    now = now_dt.strftime("%Y-%m-%d %H:%M:%S")
    today_date = now_dt.strftime("%Y-%m-%d")

    # Backup cron guard: if an earlier scheduled slot already pushed today, skip cleanly.
    if event_name == "schedule" and _read_last_pushed_date() == today_date:
        print(f"[{now}] Already pushed today ({today_date}); skipping backup schedule.")
        return 0

    dataset = build_mobile_dataset(refresh=True)
    items = dataset.get("items", [])
    llm_meta = dataset.get("llm", {})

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
    if res.get("ok"):
        _record_pushed_date(today_date)
    print(
        f"[{now}] Cloud Bark push result={res}, pushed={digest['count']}, "
        f"total_scripts={len(items)}, llm={llm_meta}"
    )
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
