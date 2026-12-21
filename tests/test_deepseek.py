"""Offline DeepSeek tests: provider selection, budgets, schema, migration and masking."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import Fernet
from radar.providers import ProviderSession, deepseek_search, deepseek_fetch, classify, ProviderError
from radar.settings import DEFAULTS, V06_FIELDS, update_settings, visible_settings, SettingsError
from radar.private_cloud import make_bundle, validate_bundle, run_private, EMPTY_STATE
from radar.main import ROOT, load_json
from radar.github_login import sync_all
from radar.local_ui import initialize

class DeepSeekTests(unittest.TestCase):
    def test_search_payload_and_normalize(self):
        with patch("radar.providers.post_json",return_value={"results":[{"title":"免费MCU开发板","url":"https://example.com","snippet":"试用","summary":"免费申请开发板"}]}) as post:
            rows=deepseek_search("STM32","fake-fixture",5,"week")
            endpoint,payload,key=post.call_args.args
            self.assertEqual(endpoint,"https://api.deepseek.com/v1/tools/search")
            self.assertIn("after:",payload["query"])
            self.assertEqual(payload["count"],5)
            self.assertEqual(rows[0]["content"],"免费申请开发板")
            self.assertEqual(key,"fake-fixture")
    def test_fetch_uses_official_endpoint_and_validates(self):
        with patch("radar.providers.post_json",return_value={"title":"a","content":"正文"*2000}) as post:
            self.assertEqual(len(deepseek_fetch("https://example.com","fixture")),2600)
            self.assertEqual(post.call_args.args[0],"https://api.deepseek.com/v1/tools/fetch")
            with self.assertRaises(ProviderError):deepseek_fetch("https://user:password@example.com","fixture")
    def test_classification_and_usage(self):
        fake={"choices":[{"message":{"content":json.dumps({"items":[{"id":"i","relevant":True}]})}}],"usage":{"prompt_tokens":44,"completion_tokens":12,"prompt_cache_hit_tokens":2}}
        settings=DEFAULTS|{"SEARCH_PROVIDER":"deepseek","AI_PROVIDER":"deepseek","DEEPSEEK_API_KEY":"fixture"}
        sess=ProviderSession(settings)
        with patch("radar.providers.post_json",return_value=fake) as post:
            self.assertTrue(sess.classify([{"id":"i"}],sess.model_key,"2026-12-21")["i"]["relevant"])
            endpoint,payload,_=post.call_args.args
            self.assertEqual(endpoint,"https://api.deepseek.com/chat/completions")
            self.assertEqual(payload["model"],"deepseek-flash")
            self.assertEqual(payload["thinking"],{"type":"disabled"})
            self.assertEqual(payload["response_format"],{"type":"json_object"})
            self.assertEqual(sess.usage["prompt_tokens"],44)
    def test_no_fallback_and_fetch_budget(self):
        s=ProviderSession(DEFAULTS|{"SEARCH_PROVIDER":"deepseek","AI_PROVIDER":"off","DEEPSEEK_API_KEY":"fixture","TAVILY_API_KEY":"fallback-fixture","DEEPSEEK_FETCH_LIMIT":"2"})
        with patch("radar.providers.deepseek_search",side_effect=ProviderError("HTTP 429")),patch("radar.providers.search") as tavily:
            with self.assertRaises(ProviderError):s.search("q",s.search_key,4,"month")
            tavily.assert_not_called()
        self.assertFalse(s.model_key)
        with patch("radar.providers.deepseek_fetch",side_effect=ProviderError("HTTP 429")) as fetch:
            for _ in range(5):s.enrich({"url":"https://example.com","content":"summary"})
            self.assertEqual(fetch.call_count,2)
            self.assertEqual(s.usage["fetch_requests"],2)
            self.assertEqual(s.usage["fetch_success"],0)
    def test_old_secret_migration_and_new_secret(self):
        tasks=load_json(ROOT/"config/tasks.json");prices=load_json(ROOT/"config/prices.json")
        k=Fernet.generate_key().decode()
        bundle=json.loads(make_bundle(DEFAULTS,tasks,prices,k))
        for field in V06_FIELDS:bundle["settings"].pop(field)
        migrated=validate_bundle(bundle)
        self.assertEqual(migrated["settings"]["SEARCH_PROVIDER"],"tavily")
        self.assertEqual(migrated["settings"]["DEEPSEEK_API_KEY"],"")
        self.assertEqual(migrated["state_key"],k)
    def test_cloud_deepseek_only(self):
        tasks=load_json(ROOT/"config/tasks.json");prices=load_json(ROOT/"config/prices.json")
        bundle=json.loads(make_bundle(DEFAULTS|{"SEARCH_PROVIDER":"deepseek","AI_PROVIDER":"off","DEEPSEEK_API_KEY":"fixture"},tasks,prices,Fernet.generate_key().decode()))
        with patch("radar.providers.deepseek_search",return_value=[{"title":"免费 STM32 开发板","content":"免费申领开发板","url":"https://example.com"}]):
            state,changed=run_private(bundle,EMPTY_STATE)
            self.assertTrue(changed)
            self.assertEqual(state["catalog"]["run"]["usage"]["search_provider"],"deepseek")
            self.assertEqual(state["catalog"]["run"]["usage"]["search_requests"],6)
            self.assertNotIn("fixture",json.dumps(state))
    def test_settings_secret_sync_without_tavily(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp);initialize(p)
            update_settings(p,"search",{"SEARCH_PROVIDER":"deepseek","AI_PROVIDER":"deepseek","DEEPSEEK_API_KEY":"fixture-only"},[])
            view=visible_settings(p)
            self.assertTrue(view["present"]["DEEPSEEK_API_KEY"])
            self.assertNotIn("fixture-only",json.dumps(view))
            with patch("radar.github_login.Fernet.generate_key",return_value=Fernet.generate_key()):
                calls=[]
                sync_all(p,query_fn=lambda args:[],invoke=lambda args,value:calls.append((args,value)) or True)
            self.assertEqual(len(calls),2)
            self.assertEqual(calls[1][1],"17 1 * * *")
            self.assertEqual(calls[0][0][2],"OPENRADAR_PRIVATE_CONFIG")
            self.assertEqual(json.loads(calls[0][1])["settings"]["DEEPSEEK_API_KEY"],"fixture-only")
            self.assertNotIn("fixture-only",str(calls[0][0]))
            with self.assertRaises(SettingsError):update_settings(p,"search",{"DEEPSEEK_FETCH_LIMIT":"7"},[])
