import json
import unittest
from datetime import datetime
from pathlib import Path
from radar.clock import zone
from unittest.mock import patch

from radar.core import canonical_url, collect, extract, merge, valid_deadline
from radar.main import run
from radar.providers import ProviderError, classify

TODAY = "2026-12-20"
TITLE = "STM32 开发板免费试用招募"
CONTENT = "开发板免费试用。报名截止：2027年1月15日。入选后完成测评。"
URL = "https://example.org/events/1"
RAW = {"title": TITLE, "content": CONTENT, "url": URL}
AI = {"relevant": True, "closed": False, "kind": "审核试用", "hardware": "STM32",
      "deadline": "2027-01-15", "deadline_evidence": "报名截止：2027年1月15日",
      "evidence": "开发板免费试用", "conditions": "入选后完成测评"}


class RadarTests(unittest.TestCase):
    def test_url_dedup(self):
        self.assertEqual(canonical_url(URL+"?utm_source=abc#top"), URL)
        self.assertNotEqual(canonical_url(URL+"?id=1"), canonical_url(URL+"?id=2"))
        self.assertEqual(canonical_url("javascript:alert(1)"), "")
        self.assertEqual(canonical_url("https://secret@example.org"), "")

    def test_off_topic(self):
        self.assertIsNone(collect({"title":"免费课程","content":"报名","url": URL}, "test"))

    def test_classification(self):
        item = collect(RAW, "test")
        result = extract(item, AI, TODAY, ["STM32"])
        self.assertEqual(result["status"], "可能开放")
        self.assertEqual(result["priority"], "高")
        self.assertEqual(result["deadline"], "2027-01-15")
        self.assertEqual(result["url"], URL)

    def test_unverified_date(self):
        item = collect(RAW, "test")
        result = extract(item, AI | {"deadline":"2027-02-15"}, TODAY, [])
        self.assertEqual(result["status"], "可能开放")
        # The actual source date overrides the model's fabricated date.
        self.assertEqual(result["deadline"], "2027-01-15")
        self.assertFalse(valid_deadline("2027-01-15", "活动截止：2027年1月15日", "活动截止：2027年1月15日"))

    def test_invalid_evidence(self):
        item = collect(RAW, "test")
        self.assertEqual(extract(item, AI | {"evidence":"虚构免费"}, TODAY, [])["analysis"], "关键词候选")

    def test_expired(self):
        item = collect(RAW, "test")
        self.assertIsNone(extract(item, AI, "2027-01-16", []))
        self.assertIsNotNone(extract(item, AI | {"closed": True}, TODAY, []))
        self.assertIsNone(extract(item | {"content":item["content"]+" 报名已结束"}, AI | {"closed": True}, TODAY, []))

    def test_preserve_first_seen(self):
        item = extract(collect(RAW, "test"), AI, TODAY, [])
        old = item | {"first_seen":"2026-12-18","notified":True}
        combined = merge([old], [item], TODAY)
        self.assertEqual(len(combined), 1)
        self.assertEqual(combined[0]["first_seen"], "2026-12-18")
        self.assertTrue(combined[0]["notified"])

    def test_provider_budget(self):
        with patch.dict("os.environ", {"OPENROUTER_MODEL":"paid/not-free"}, clear=True):
            with self.assertRaises(ProviderError):
                classify([], "test", TODAY)

    def test_pipeline_mocked(self):
        config = json.loads((Path(__file__).resolve().parents[1]/"config/tasks.json").read_text(encoding="utf-8"))
        now = datetime(2026, 12, 20, 9, 17, tzinfo=zone(config["timezone"]))
        searches = []
        calls = []
        def fake_search(*args):
            searches.append(args)
            return [RAW, RAW | {"url": URL+"?utm_medium=email"}]
        def fake_ai(items, key, today):
            calls.append(items)
            return {x["id"]:AI for x in items}
        result = run(config, {}, "search-key", "model-key", now=now,
                     search_fn=fake_search, classify_fn=fake_ai)
        self.assertEqual(len(searches), 6)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["run"]["new_open"], 1)
        result2 = run(config, result, "search-key", "model-key", now=now,
                      search_fn=fake_search, classify_fn=fake_ai)
        self.assertEqual(result2["run"]["new_open"], 0)
        self.assertEqual(len(calls), 1)

    def test_all_searches_fail(self):
        config = json.loads((Path(__file__).resolve().parents[1]/"config/tasks.json").read_text(encoding="utf-8"))
        def fail(*args):
            raise ProviderError("HTTP 429")
        with self.assertRaises(ProviderError):
            run(config, {}, "key", search_fn=fail)


if __name__ == "__main__":
    unittest.main()
