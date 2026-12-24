#!/usr/bin/env python3
"""Entry point triggered by macOS LaunchAgent every day."""
import argparse
from datetime import datetime, timedelta, timezone

from pusher import push_daily_digest

TZ_CN = timezone(timedelta(hours=8))


def main() -> int:
    parser = argparse.ArgumentParser(description="抓取最新 AI 资讯并推送到苹果手机 Bark")
    parser.add_argument("--force", action="store_true", help="忽略今日重复保护，强制推送一次")
    args = parser.parse_args()

    now = datetime.now(TZ_CN).strftime("%Y-%m-%d %H:%M:%S")
    trigger = "手动运行" if args.force else "每日定时"
    result = push_daily_digest(refresh=True, force=args.force, trigger=trigger)
    print(f"[{now}] ({trigger}) result={result}")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
