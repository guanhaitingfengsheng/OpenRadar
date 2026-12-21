import json
import smtplib
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import Fernet

from radar.budget import MonthlyBudget, BudgetError, parse_budget, model_cost, estimate_payload, response_cost
from radar.clock import zone
from radar.emailer import smtp_readiness, smtp_config, send_email, EmailError
from radar.main import ROOT, load_json
from radar.private_cloud import EMPTY_STATE, make_bundle, run_private, validate_bundle, encrypt_state, decrypt_state
from radar.providers import ProviderSession, ProviderError
from radar.settings import DEFAULTS, SettingsError, update_settings, visible_settings

NOW=datetime(2026,12,21,9,17,tzinfo=zone("Asia/Shanghai"))
SETTINGS=DEFAULTS|{"SEARCH_PROVIDER":"deepseek","AI_PROVIDER":"off","DEEPSEEK_API_KEY":"fake-only",
                   "DEEPSEEK_CLOUD_BUDGET":"0.01","DEEPSEEK_LOCAL_BUDGET":"0.01"}

class BudgetMailTests(unittest.TestCase):
    def bundle(self,settings=SETTINGS):
        return json.loads(make_bundle(settings,load_json(ROOT/"config/tasks.json"),
                                     load_json(ROOT/"config/prices.json"),Fernet.generate_key().decode()))
    def test_budget_validation(self):
        for invalid in ("nan","-1","1000.01","0.001","1e2",""):
            with self.assertRaises(BudgetError):parse_budget(invalid)
        self.assertEqual(parse_budget("5"),5_000_000)
        self.assertEqual(parse_budget("0"),0)
    def test_budget_migration(self):
        bundle=self.bundle()
        for k in ("DEEPSEEK_CLOUD_BUDGET","DEEPSEEK_LOCAL_BUDGET"):bundle["settings"].pop(k)
        self.assertEqual(validate_bundle(bundle)["settings"]["DEEPSEEK_CLOUD_BUDGET"],"5.00")
    def test_cloud_checkpoint_before_calls_and_persist_after_failure(self):
        reserved=[]
        def fail(*args):
            self.assertTrue(reserved)
            self.assertEqual(reserved[0]["catalog"]["budget"]["spent_micros"],10000)
            raise ProviderError("HTTP 429")
        with patch("radar.providers.deepseek_search",side_effect=fail) as request:
            state,changed=run_private(self.bundle(),EMPTY_STATE,now=NOW,reserve_hook=reserved.append)
            self.assertTrue(changed)
            self.assertEqual(request.call_count,2)
            b=state["catalog"]["budget"]
            self.assertEqual(b["spent_micros"],10000)
            self.assertEqual(b["blocked"],4)
            self.assertFalse(b["reserved"])
            request.reset_mock()
            state2,_=run_private(self.bundle(),state,now=NOW,reserve_hook=reserved.append)
            request.assert_not_called()
            self.assertEqual(state2["catalog"]["budget"]["spent_micros"],10000)
    def test_checkpoint_failure_stops_all_paid_requests(self):
        with patch("radar.providers.deepseek_search") as search:
            with self.assertRaises(SettingsError):
                run_private(self.bundle(),EMPTY_STATE,now=NOW,reserve_hook=lambda _: (_ for _ in ()).throw(SettingsError("disk")))
            search.assert_not_called()
    def test_zero_budget_and_month_rollover(self):
        b=MonthlyBudget(SETTINGS|{"DEEPSEEK_CLOUD_BUDGET":"0"},None,"cloud",NOW)
        with self.assertRaises(BudgetError):b.reserve(5000)
        prior={"month":"2026-11","spent_micros":123456}
        b=MonthlyBudget(SETTINGS,prior,"cloud",NOW)
        self.assertEqual(b.prior,0)
        b.reserve(5000);self.assertEqual(b.final()["spent_micros"],5000)
        with self.assertRaises(BudgetError):MonthlyBudget(SETTINGS,{"month":"2027-01","spent_micros":1},"cloud",NOW)
    def test_model_estimation_and_settlement(self):
        settings=SETTINGS|{"AI_PROVIDER":"deepseek","DEEPSEEK_CLOUD_BUDGET":"5"}
        b=MonthlyBudget(settings,None,"cloud",NOW)
        sess=ProviderSession(settings,b)
        response={"choices":[{"message":{"content":'{"items":[]}'}}],"usage":{"prompt_tokens":1000,"completion_tokens":100,"prompt_cache_hit_tokens":500}}
        with patch("radar.providers.post_json",return_value=response) as call:
            sess.classify([{"id":"x","content":"测试"}],"fake","2026-12-21")
            self.assertEqual(b.used,model_cost("deepseek-flash",1000,100,500))
            self.assertGreater(estimate_payload(call.call_args.args[1]),b.used)
    def test_budget_keeps_state_compatible_and_secret_hidden(self):
        state=EMPTY_STATE|{"catalog":{"items":[],"budget":{"month":"2026-12","spent_micros":100}}}
        key=Fernet.generate_key().decode()
        self.assertEqual(decrypt_state(encrypt_state(state,key),key),state)
    def test_mail_missing_fields_save_and_validate(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            update_settings(path,"mail",{"SMTP_PASSWORD":"dummy-fixture"},[])
            visible=visible_settings(path)
            self.assertTrue(visible["present"]["SMTP_PASSWORD"])
            self.assertFalse(visible["mail"]["ready"])
            self.assertIn("接收提醒邮箱",visible["mail"]["missing"])
            update_settings(path,"mail",{"SMTP_HOST":"smtp.example.org","SMTP_USERNAME":"from@example.org","SMTP_TO":"to@example.org"},[])
            visible=visible_settings(path)
            self.assertTrue(visible["mail"]["ready"])
            self.assertNotIn("dummy-fixture",json.dumps(visible))
    def test_mail_error_stage_safe(self):
        config=smtp_config({"SMTP_HOST":"smtp.example.org","SMTP_USERNAME":"from@example.org","SMTP_PASSWORD":"dummy-test","SMTP_TO":"to@example.org"})
        with patch("radar.emailer.smtplib.SMTP_SSL") as smtp:
            smtp.return_value.login.side_effect=smtplib.SMTPAuthenticationError(535,b"private token dummy-test")
            with self.assertRaises(EmailError) as result:send_email(config,"test","test")
            self.assertIn("身份认证失败",str(result.exception))
            self.assertIn("535",str(result.exception))
            self.assertNotIn("dummy-test",str(result.exception))
