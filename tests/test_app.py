import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import build_site  # noqa: E402
import config  # noqa: E402
import fetcher  # noqa: E402
import pusher  # noqa: E402
import run_cloud_daily  # noqa: E402
import server  # noqa: E402


class TestAIDailyBarkPusher(unittest.TestCase):
    def test_clean_text_and_ai_keyword_filter(self):
        cleaned = fetcher.clean_text("<p>OpenAI &amp; <b>DeepSeek</b> 发布新模型   测试</p>", max_len=50)
        self.assertEqual(cleaned, "OpenAI & DeepSeek 发布新模型 测试")
        self.assertTrue(fetcher.is_ai_related("DeepSeek 发布开源推理大模型", ""))
        self.assertFalse(fetcher.is_ai_related("周末美食攻略：火锅底料推荐", "好吃不贵"))

    def test_build_oral_script_contains_four_sections(self):
        item = {
            "title": "成本砍掉 98%！DeepSeek V4.1 Flash 逼近前沿闭源模型",
            "summary": "开源模型正在重塑 AI 智能体成本结构。",
            "source_name": "AIbase 中文快讯",
            "lang": "zh",
        }
        script = fetcher.build_oral_script(item)
        self.assertIn("杨鑫乾", script["full_script"])
        self.assertIn("【开场 3 秒抓人】", script["full_script"])
        self.assertIn("【结尾引导互动】", script["full_script"])

    def test_format_digest_message(self):
        items = [
            {"id": "1", "source_name": "AIbase 中文快讯", "title": "新闻一", "url": "https://example.com/1"},
            {"id": "2", "source_name": "量子位", "title": "新闻二", "url": "https://example.com/2"},
            {"id": "3", "source_name": "OpenAI 官方动态", "title": "News Three", "url": "https://example.com/3"},
        ]
        digest = pusher.format_digest_message(items, count=2)
        self.assertEqual(digest["count"], 2)
        self.assertEqual(digest["url"], "https://example.com/1")
        self.assertIn("1. [AIbase] 新闻一", digest["body"])
        self.assertIn("2. [量子位] 新闻二", digest["body"])
        self.assertNotIn("News Three", digest["body"])

    def test_http_server_health_and_state(self):
        srv = server.create_server("127.0.0.1", 0)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as r:
                body = json.loads(r.read().decode("utf-8"))
                self.assertTrue(body["ok"])
                self.assertEqual(body["service"], "ai-daily-bark-pusher")
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r:
                html = r.read().decode("utf-8")
                self.assertIn("杨鑫乾 · 每日 AI 推送助手", html)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/mobile", timeout=5) as r:
                mobile_html = r.read().decode("utf-8")
                self.assertIn("一键复制口播提纲", mobile_html)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/mobile/data.json", timeout=5) as r:
                mobile_data = json.loads(r.read().decode("utf-8"))
                self.assertIn("items", mobile_data)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_build_mobile_dataset_and_cloud_runner(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_cache = {
                "fetched_at": "2026-12-25 00:25:00",
                "items": [
                    {
                        "id": "m1",
                        "source_id": "aibase",
                        "source_name": "AIbase 中文快讯",
                        "lang": "zh",
                        "category": "中文快讯",
                        "tag": "OpenAI",
                        "title": "测试手机版一键复制口播",
                        "summary": "摘要内容测试",
                        "url": "https://example.com/m1",
                        "published_at": "今日 · 12-25 00:25",
                    }
                ],
                "source_stats": {},
            }
            with patch.object(build_site, "DOCS_DIR", td_path), \
                 patch.object(build_site, "DOCS_DATA_PATH", td_path / "data.json"), \
                 patch.object(build_site, "load_news_cache", return_value=fake_cache):
                ds = build_site.build_mobile_dataset(refresh=False)
                self.assertEqual(ds["count"], 1)
                self.assertIn("【开场 3 秒抓人】", ds["items"][0]["oral_script"])
                self.assertTrue((td_path / "data.json").exists())

            with patch.object(run_cloud_daily, "build_mobile_dataset", return_value=ds), \
                 patch.object(run_cloud_daily, "send_bark_notification", return_value={"ok": True, "code": 200, "message": "success"}) as mock_send, \
                 patch.dict("os.environ", {"BARK_KEY": "test_key", "SITE_URL": "https://demo.github.io/ai-daily-push/"}):
                rc = run_cloud_daily.main()
                self.assertEqual(rc, 0)
                _, kwargs = mock_send.call_args
                self.assertEqual(kwargs["url"], "https://demo.github.io/ai-daily-push/")
                self.assertIn("一键复制口播提纲", kwargs["body"])

    def test_push_daily_digest_mocked_bark(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            with patch.object(config, "CONFIG_PATH", td_path / "config.json"), \
                 patch.object(config, "NEWS_CACHE_PATH", td_path / "latest_news.json"), \
                 patch.object(config, "HISTORY_PATH", td_path / "history.json"), \
                 patch.object(pusher, "send_bark_notification", return_value={"ok": True, "code": 200, "message": "success"}):
                config.save_news_cache({
                    "fetched_at": "2026-12-24 23:45:00",
                    "items": [
                        {"id": "a1", "source_name": "AIbase 中文快讯", "title": "测试AI头条", "summary": "摘要", "url": "https://example.com"}
                    ],
                    "source_stats": {},
                })
                res = pusher.push_daily_digest(refresh=False, force=False, trigger="单元测试")
                self.assertTrue(res["ok"])
                # Duplicate guard on same day when force=False
                res2 = pusher.push_daily_digest(refresh=False, force=False, trigger="单元测试")
                self.assertTrue(res2.get("skipped"))


if __name__ == "__main__":
    unittest.main()
