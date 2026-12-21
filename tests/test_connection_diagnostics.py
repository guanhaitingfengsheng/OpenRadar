import json
import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import Fernet
from radar.clock import zone
from radar.github_login import fetch_cipher, fetch_cipher_cli, read_private_cloud, sync_all
from radar.local_ui import LocalState
from radar.main import ROOT, load_json, write_json
from radar.private_cloud import EMPTY_STATE, encrypt_state, make_bundle, run_private
from radar.providers import ProviderError
from radar.settings import DEFAULTS, SettingsError, save_values

NOW=datetime(2026,12,21,14,5,tzinfo=zone("Asia/Shanghai"))
SETTINGS=DEFAULTS | {"SEARCH_PROVIDER":"deepseek","AI_PROVIDER":"off","DEEPSEEK_API_KEY":"fixture"}

class ConnectionTests(unittest.TestCase):
    def test_cli_raw_media_type_and_no_token_exposure(self):
        with patch("radar.github_login.gh_path",return_value="gh"), patch("radar.github_login.subprocess.run",return_value=subprocess.CompletedProcess([],0,b"encrypted-fixture")) as call:
            self.assertEqual(fetch_cipher_cli(),b"encrypted-fixture")
            args=call.call_args.args[0]
            self.assertIn("Accept: application/vnd.github.raw+json",args)
            self.assertTrue(args[-1].endswith("state/cloud.enc?ref=main"))
            self.assertEqual(call.call_args.kwargs["stderr"],subprocess.DEVNULL)
    def test_api_primary_and_raw_fallback(self):
        with patch("radar.github_login.fetch_cipher_cli",return_value=b"encrypted") as cli,patch("radar.github_login.fetch_cipher_raw") as raw:
            self.assertEqual(fetch_cipher(),b"encrypted")
            cli.assert_called_once();raw.assert_not_called()
        with patch("radar.github_login.fetch_cipher_cli",side_effect=SettingsError("network")),patch("radar.github_login.fetch_cipher_raw",return_value=b"fallback") as raw:
            self.assertEqual(fetch_cipher(),b"fallback")
            raw.assert_called_once()
        with patch("radar.github_login.fetch_cipher_cli",side_effect=SettingsError("private-fixture")),patch("radar.github_login.fetch_cipher_raw",side_effect=SettingsError("private-fixture")):
            with self.assertRaisesRegex(SettingsError,"API 与 Raw") as e:fetch_cipher()
            self.assertNotIn("private-fixture",str(e.exception))
    def test_successful_api_transfer_keeps_original_key_and_state(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);state=LocalState(p)
            key=Fernet.generate_key().decode()
            save_values(p,SETTINGS | {"RADAR_STATE_KEY":key})
            cipher=encrypt_state(EMPTY_STATE,key)
            with patch("radar.github_login.fetch_cipher_cli",return_value=cipher):
                self.assertEqual(read_private_cloud(p),EMPTY_STATE)
                sync_all(p,query_fn=lambda _: [{"name":"cloud.enc"}],invoke=lambda *a:True)
            with patch("radar.github_login.fetch_cipher_cli",return_value=encrypt_state(EMPTY_STATE,Fernet.generate_key().decode())):
                with self.assertRaisesRegex(SettingsError,"解密"):read_private_cloud(p)
    def test_cloud_auth_failure_preserves_old_catalog_and_stops(self):
        bundle=json.loads(make_bundle(SETTINGS,load_json(ROOT/"config/tasks.json"),load_json(ROOT/"config/prices.json"),Fernet.generate_key().decode()))
        prior=EMPTY_STATE|{"catalog":{"items":[{"id":"prior"}],"updated_at":"2026-12-20"}}
        with patch("radar.providers.deepseek_search",side_effect=ProviderError("HTTP 401",401)) as search:
            state,changed=run_private(bundle,prior,now=NOW)
        self.assertTrue(changed);search.assert_called_once()
        self.assertEqual(state["catalog"]["items"],prior["catalog"]["items"])
        self.assertEqual(state["catalog"]["updated_at"],prior["catalog"]["updated_at"])
        self.assertIn("HTTP 401",state["catalog"]["last_attempt"]["message"])
        self.assertEqual(state["catalog"]["budget"]["spent_micros"],0)
    def test_local_auth_failure_is_visible_and_next_success_clears_it(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);state=LocalState(p)
            save_values(p,SETTINGS)
            with patch("radar.providers.deepseek_search",side_effect=ProviderError("HTTP 401",401)) as search:
                state._execute("scan")
                search.assert_called_once()
            result=state.status()
            self.assertEqual(result["mode"],"local")
            self.assertEqual(result["usage"]["search_requests"],1)
            self.assertIn("HTTP 401",result["activity_attempt"]["message"])
            self.assertIn("HTTP 401",result["message"])
            self.assertIsNone(result["activity_updated"])
            with patch("radar.providers.deepseek_search",return_value=[]):
                state._execute("scan")
            self.assertIsNone(state.status()["activity_attempt"])
            self.assertIsNotNone(state.status()["activity_updated"])
    def test_cloud_fetch_failure_keeps_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);state=LocalState(p,fetcher=lambda: (_ for _ in ()).throw(SettingsError("GitHub API 与 Raw 下载均失败")))
            snapshot={"items":[],"updated_at":"2026-12-20"}
            write_json(p/"cloud/catalog.json",snapshot)
            state._execute("sync")
            self.assertIn("下载均失败",state.status()["message"])
            self.assertEqual(load_json(p/"cloud/catalog.json"),snapshot)
