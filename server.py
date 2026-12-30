#!/usr/bin/env python3
"""Local web dashboard server for managing daily AI news Bark pushes."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse

from build_site import DOCS_DATA_PATH, DOCS_DIR, build_mobile_dataset
from config import (
    BASE_DIR,
    SOURCE_CATALOG,
    load_config,
    load_history,
    load_news_cache,
    save_config,
)
from fetcher import build_oral_script, fetch_all_news
from pusher import push_daily_digest, push_single_item
from scheduler import get_schedule_status, sync_daily_schedule

STATIC_DIR = BASE_DIR / "static"


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _send_json(self, status: int, data: Dict[str, Any]) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, path: Path) -> None:
        content = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8", errors="ignore")
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            self._send_html(STATIC_DIR / "index.html")
            return
        if parsed.path in ("/mobile", "/mobile/", "/mobile/index.html"):
            if not DOCS_DATA_PATH.exists():
                build_mobile_dataset(refresh=False)
            self._send_html(DOCS_DIR / "index.html")
            return
        if parsed.path == "/mobile/data.json":
            if not DOCS_DATA_PATH.exists():
                build_mobile_dataset(refresh=False)
            raw = DOCS_DATA_PATH.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)
            return
        if parsed.path == "/api/health":
            self._send_json(200, {
                "ok": True,
                "service": "ai-daily-bark-pusher",
                "schedule": get_schedule_status(),
            })
            return
        if parsed.path == "/api/state":
            cfg = load_config()
            cache = load_news_cache()
            history = load_history()
            schedule = get_schedule_status()
            self._send_json(200, {
                "ok": True,
                "config": cfg,
                "sources": SOURCE_CATALOG,
                "news": cache,
                "history": history,
                "schedule": schedule,
            })
            return
        self._send_json(404, {"ok": False, "message": "页面不存在"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        body = self._read_json_body()

        if parsed.path == "/api/fetch":
            cfg = load_config()
            cache = fetch_all_news(cfg["enabled_sources"], prefer_chinese=cfg["prefer_chinese"])
            build_mobile_dataset(refresh=False)
            self._send_json(200, {"ok": True, "news": cache})
            return

        if parsed.path == "/api/push/digest":
            refresh = bool(body.get("refresh", False))
            res = push_daily_digest(refresh=refresh, force=True, trigger="网页一键推送")
            self._send_json(200 if res.get("ok") else 500, {
                **res,
                "history": load_history(),
                "news": load_news_cache(),
            })
            return

        if parsed.path == "/api/push/item":
            item_id = body.get("id")
            cache = load_news_cache()
            target = next((x for x in cache.get("items", []) if x.get("id") == item_id), None)
            if not target:
                self._send_json(404, {"ok": False, "message": "未找到该条消息，请先刷新列表"})
                return
            res = push_single_item(target, trigger="单条推送")
            self._send_json(200 if res.get("ok") else 500, {
                **res,
                "history": load_history(),
            })
            return

        if parsed.path == "/api/script":
            item_id = body.get("id")
            cache = load_news_cache()
            target = next((x for x in cache.get("items", []) if x.get("id") == item_id), None)
            if not target:
                self._send_json(404, {"ok": False, "message": "未找到该条消息"})
                return
            if target.get("oral_script"):
                script = {
                    "title": target.get("title", ""),
                    "core_quote": target.get("core_quote") or target.get("title", ""),
                    "full_script": target["oral_script"],
                }
            else:
                script = build_oral_script(target)
            self._send_json(200, {"ok": True, "script": script})
            return

        if parsed.path == "/api/settings":
            cur = load_config()
            if "bark_key" in body:
                cur["bark_key"] = str(body["bark_key"]).strip()
            if "bark_group" in body:
                cur["bark_group"] = str(body["bark_group"]).strip() or "每日AI速递"
            if "schedule_enabled" in body:
                cur["schedule_enabled"] = bool(body["schedule_enabled"])
            if "schedule_hour" in body:
                cur["schedule_hour"] = max(0, min(23, int(body["schedule_hour"])))
            if "schedule_minute" in body:
                cur["schedule_minute"] = max(0, min(59, int(body["schedule_minute"])))
            if "push_count" in body:
                cur["push_count"] = max(1, min(10, int(body["push_count"])))
            if "prefer_chinese" in body:
                cur["prefer_chinese"] = bool(body["prefer_chinese"])
            if "enabled_sources" in body and isinstance(body["enabled_sources"], list):
                cur["enabled_sources"] = body["enabled_sources"]

            saved = save_config(cur)
            schedule = sync_daily_schedule(saved)
            self._send_json(200, {
                "ok": True,
                "config": saved,
                "schedule": schedule,
                "message": "设置已保存并立即生效",
            })
            return

        self._send_json(404, {"ok": False, "message": "接口不存在"})


def create_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), DashboardHandler)


def main() -> None:
    parser = argparse.ArgumentParser(description="杨鑫乾 · 每日 AI 推送助手本地看板")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    srv = create_server(args.host, args.port)
    print(f"AI Daily Bark Dashboard running at http://{args.host}:{args.port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
