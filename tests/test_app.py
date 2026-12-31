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
import script_writer  # noqa: E402
import server  # noqa: E402


class TestAITitansBarkPusher(unittest.TestCase):
    def test_clean_text_and_leader_quote_gate(self):
        cleaned = fetcher.clean_text(
            "<p>奥尔特曼：AI监管机构应肩负双重使命 #微博视频号#   测试</p>", max_len=80
        )
        self.assertEqual(cleaned, "奥尔特曼：AI监管机构应肩负双重使命 测试")

        # Valid top AI titan AI remarks
        l1 = fetcher.evaluate_leader_quote("“AI教父”辛顿警告：2027年或出现AI版切尔诺贝利", lang="zh")
        self.assertIsNotNone(l1)
        self.assertEqual(l1["id"], "geoffrey_hinton")

        l2 = fetcher.evaluate_leader_quote("微软CEO纳德拉：AI的黄金时代，未必是人的黄金时代", lang="zh")
        self.assertIsNotNone(l2)
        self.assertEqual(l2["id"], "satya_nadella")

        l3 = fetcher.evaluate_leader_quote("Geoffrey Hinton warns AI has little incentive to keep humans around", lang="en")
        self.assertIsNotNone(l3)
        self.assertEqual(l3["id"], "geoffrey_hinton")

        # Must reject non-AI Musk news, meeting-attendance filler, non-leader general news
        self.assertIsNone(fetcher.evaluate_leader_quote("马斯克：日本正在走向衰亡", lang="zh"))
        self.assertIsNone(fetcher.evaluate_leader_quote("马斯克、奥尔特曼等五大AI巨头将出席美国国会听证会", lang="zh"))
        self.assertIsNone(fetcher.evaluate_leader_quote("梁文锋、杨植麟的家乡如何搞AI？", lang="zh"))
        self.assertIsNone(fetcher.evaluate_leader_quote("某创业公司发布新版 AI 抠图工具", lang="zh"))

    def test_same_leader_dedup(self):
        a = {
            "leader_id": "geoffrey_hinton",
            "title": "AI教父辛顿警告：2027年或出现AI版切尔诺贝利事件",
        }
        b = {
            "leader_id": "geoffrey_hinton",
            "title": "AI教父辛顿警示：2027年或发生AI版切尔诺贝利灾难",
        }
        c = {
            "leader_id": "yann_lecun",
            "title": "杨立昆：AI末日论运动就是一个彻头彻尾的邪教",
        }
        self.assertTrue(fetcher._is_same_topic(a, b))
        self.assertFalse(fetcher._is_same_topic(a, c))

    def test_build_oral_script_direct_to_camera_no_brackets(self):
        item = {
            "leader_name": "杰弗里·辛顿",
            "leader_title": "AI 教父 · 诺贝尔物理学奖得主",
            "title": "辛顿警告：只有当AI引发切尔诺贝利式灾难时人们才可能警醒",
            "summary": "辛顿在最新采访中呼吁正视失控风险。",
            "lang": "zh",
        }
        script = fetcher.build_oral_script(item)
        self.assertIn("杰弗里·辛顿", script["full_script"])
        self.assertNotIn("【开场", script["full_script"])
        self.assertNotIn("建议开拍前", script["full_script"])

    def test_script_writer_llm_and_fallback(self):
        raw_items = [
            {
                "id": "h1",
                "leader_id": "geoffrey_hinton",
                "leader_name": "杰弗里·辛顿",
                "leader_title": "AI 教父 · 诺贝尔物理学奖得主",
                "leader_group": "AI教父科学家",
                "lang": "zh",
                "title": "辛顿警告：2027年或出现AI版切尔诺贝利",
                "summary": "辛顿谈AI安全风险",
                "url": "https://example.com/h1",
                "published_at": "12-30 08:00",
            },
            {
                "id": "e1",
                "leader_id": "sam_altman",
                "leader_name": "萨姆·奥特曼",
                "leader_title": "OpenAI CEO",
                "leader_group": "硅谷掌门",
                "lang": "en",
                "title": "Sam Altman says AI regulation needs a dual mission",
                "summary": "Altman spoke on AI safety.",
                "url": "https://example.com/e1",
                "published_at": "12-30 07:00",
            },
        ]

        # Fallback without API key prefers Chinese items
        with patch.dict("os.environ", {"GITHUB_TOKEN": "", "LLM_API_KEY": "", "OPENAI_API_KEY": ""}):
            out, meta = script_writer.polish_leader_items(raw_items, max_items=5)
            self.assertFalse(meta["used_llm"])
            self.assertEqual(len(out), 1)
            self.assertEqual(out[0]["id"], "h1")
            self.assertFalse(out[0]["polished_by_ai"])

        # Mocked LLM path translates English and strips accidental bracket labels
        fake_llm_selected = [
            {
                "id": "e1",
                "leader_name": "萨姆·奥特曼",
                "leader_title": "OpenAI CEO",
                "core_quote": "AI监管机构必须兼顾安全和创新双重使命",
                "oral_script": "【开场】OpenAI掌门人萨姆·奥特曼刚刚放话，说AI监管不能光踩刹车，必须既管住风险又放开创新。说白了，未来几年AI只会越跑越快，谁先学会把AI当成自己的效率杠杆，谁就能吃下这波红利。你觉得AI现在该严管还是放开跑？评论区聊聊。",
            }
        ]
        with patch.dict("os.environ", {"LLM_API_KEY": "fake_tok"}), \
             patch.object(script_writer, "_call_chat_completion", return_value=(fake_llm_selected, None)):
            out2, meta2 = script_writer.polish_leader_items(raw_items, max_items=5)
            self.assertTrue(meta2["used_llm"])
            self.assertEqual(len(out2), 1)
            self.assertEqual(out2[0]["id"], "e1")
            self.assertTrue(out2[0]["polished_by_ai"])
            self.assertNotIn("【开场】", out2[0]["oral_script"])

    def test_format_digest_message_and_byte_budget(self):
        items = [
            {
                "id": "1",
                "leader_name": "黄仁勋",
                "leader_title": "英伟达 CEO",
                "oral_script": "黄仁勋刚说了一句大实话。" + ("这是可直接对着镜头念出来的口播内容。" * 12),
                "url": "https://example.com/1",
            },
            {
                "id": "2",
                "leader_name": "杰弗里·辛顿",
                "leader_title": "AI 教父",
                "oral_script": "AI教父辛顿发出最新警告。" + ("这是第二段可以直接开拍的口播内容。" * 12),
                "url": "https://example.com/2",
            },
            {
                "id": "3",
                "leader_name": "杨立昆",
                "leader_title": "图灵奖得主",
                "oral_script": "杨立昆公开反驳AI末日论。" + ("这是第三段非常长的口播内容用于测试字节限制。" * 45),
                "url": "https://example.com/3",
            },
        ]
        digest = pusher.format_digest_message(items, count=3)
        self.assertIn("AI顶流口播", digest["title"])
        self.assertIn("【1】黄仁勋（英伟达 CEO）", digest["body"])
        self.assertIn("【2】杰弗里·辛顿（AI 教父）", digest["body"])
        self.assertLessEqual(len(digest["body"].encode("utf-8")), pusher.MAX_BARK_BODY_BYTES)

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
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/mobile", timeout=5) as r:
                mobile_html = r.read().decode("utf-8")
                self.assertIn("杨鑫乾 · AI顶流口播", mobile_html)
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
                "fetched_at": "2026-12-30 18:30:00",
                "items": [
                    {
                        "id": "m1",
                        "source_id": "gnews_zh_ceos",
                        "source_name": "财富中文网",
                        "media_name": "财富中文网",
                        "lang": "zh",
                        "category": "硅谷掌门",
                        "leader_id": "sam_altman",
                        "leader_name": "萨姆·奥特曼",
                        "leader_title": "OpenAI CEO",
                        "leader_group": "硅谷掌门",
                        "tag": "OpenAI CEO",
                        "title": "奥尔特曼：政府AI监管机构应肩负双重使命",
                        "summary": "奥尔特曼表示监管需兼顾创新与安全。",
                        "url": "https://example.com/m1",
                        "published_at": "12-30 06:36",
                    }
                ],
                "source_stats": {},
            }
            with patch.object(build_site, "DOCS_DIR", td_path), \
                 patch.object(build_site, "DOCS_DATA_PATH", td_path / "data.json"), \
                 patch.object(build_site, "load_news_cache", return_value=fake_cache), \
                 patch.dict("os.environ", {"GITHUB_TOKEN": "", "LLM_API_KEY": "", "OPENAI_API_KEY": ""}):
                ds = build_site.build_mobile_dataset(refresh=False)
                self.assertEqual(ds["count"], 1)
                self.assertEqual(ds["items"][0]["leader_name"], "萨姆·奥特曼")
                self.assertTrue((td_path / "data.json").exists())

            with patch.object(run_cloud_daily, "DOCS_DATA_PATH", td_path / "data.json"), \
                 patch.object(run_cloud_daily, "build_mobile_dataset", return_value=ds), \
                 patch.object(run_cloud_daily, "send_bark_notification", return_value={"ok": True, "code": 200, "message": "success"}) as mock_send, \
                 patch.dict("os.environ", {"BARK_KEY": "test_key", "SITE_URL": "https://demo.github.io/ai-daily-push/", "GITHUB_EVENT_NAME": "schedule"}):
                rc = run_cloud_daily.main()
                self.assertEqual(rc, 0)
                _, kwargs = mock_send.call_args
                self.assertEqual(kwargs["url"], "https://demo.github.io/ai-daily-push/")
                self.assertIn("萨姆·奥特曼", kwargs["body"])
                self.assertIn("一键复制单条口播词", kwargs["body"])

                # Backup cron on same day must skip without calling Bark a second time
                mock_send.reset_mock()
                rc2 = run_cloud_daily.main()
                self.assertEqual(rc2, 0)
                mock_send.assert_not_called()

            # Manual workflow_dispatch always runs even after schedule pushed today
            with patch.object(run_cloud_daily, "DOCS_DATA_PATH", td_path / "data.json"), \
                 patch.object(run_cloud_daily, "build_mobile_dataset", return_value=ds), \
                 patch.object(run_cloud_daily, "send_bark_notification", return_value={"ok": True, "code": 200, "message": "success"}) as mock_send_manual, \
                 patch.dict("os.environ", {"BARK_KEY": "test_key", "SITE_URL": "https://demo.github.io/ai-daily-push/", "GITHUB_EVENT_NAME": "workflow_dispatch"}):
                rc3 = run_cloud_daily.main()
                self.assertEqual(rc3, 0)
                mock_send_manual.assert_called_once()

    def test_push_daily_digest_mocked_bark(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            with patch.object(config, "CONFIG_PATH", td_path / "config.json"), \
                 patch.object(config, "NEWS_CACHE_PATH", td_path / "latest_news.json"), \
                 patch.object(config, "HISTORY_PATH", td_path / "history.json"), \
                 patch.object(pusher, "send_bark_notification", return_value={"ok": True, "code": 200, "message": "success"}):
                config.save_news_cache({
                    "fetched_at": "2026-12-30 08:30:00",
                    "items": [
                        {
                            "id": "a1",
                            "leader_name": "黄仁勋",
                            "leader_title": "英伟达 CEO",
                            "title": "黄仁勋放话：英伟达将成为一家前沿AI模型公司",
                            "summary": "黄仁勋谈英伟达下一步战略。",
                            "oral_script": "英伟达CEO黄仁勋刚刚放话，英伟达不只卖芯片，还要自己成为前沿AI模型公司。",
                            "url": "https://example.com",
                        }
                    ],
                    "source_stats": {},
                })
                res = pusher.push_daily_digest(refresh=False, force=False, trigger="单元测试")
                self.assertTrue(res["ok"])
                res2 = pusher.push_daily_digest(refresh=False, force=False, trigger="单元测试")
                self.assertTrue(res2.get("skipped"))


if __name__ == "__main__":
    unittest.main()
