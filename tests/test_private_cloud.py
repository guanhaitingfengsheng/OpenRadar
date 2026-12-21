import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from cryptography.fernet import Fernet
from radar.private_cloud import *
from radar.github_login import sync_all
from radar.local_ui import initialize
from radar.settings import save_values, read_settings, visible_settings

class PrivateCloudTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.directory=Path(self.temp.name)
        initialize(self.directory)
        self.settings=DEFAULTS | {"TAVILY_API_KEY":"fake-fixture-only"}
        save_values(self.directory,self.settings)
        self.tasks=json.loads((self.directory/"tasks.json").read_text(encoding="utf-8"))
        self.prices=json.loads((self.directory/"prices_config.json").read_text(encoding="utf-8"))
        self.key=Fernet.generate_key().decode()
    def tearDown(self):
        self.temp.cleanup()
    def test_state_authenticated(self):
        state=EMPTY_STATE | {"catalog":{"items":[{"id":"secret-fixture"}]}}
        enc=encrypt_state(state,self.key)
        self.assertNotIn(b"secret-fixture",enc)
        self.assertEqual(decrypt_state(enc,self.key),state)
        with self.assertRaises(SettingsError):
            decrypt_state(enc,Fernet.generate_key().decode())
        with self.assertRaises(SettingsError):
            decrypt_state(enc[:15]+b"!" +enc[16:],self.key)
    def test_bundle_pause(self):
        bundle=json.loads(make_bundle(self.settings,self.tasks,self.prices,self.key,False))
        search=Mock(); tracker=Mock(); notify=Mock()
        self.assertEqual(run_private(bundle,EMPTY_STATE,search,tracker,notify),(EMPTY_STATE,False))
        search.assert_not_called();tracker.assert_not_called();notify.assert_not_called()
    def test_private_search(self):
        bundle=json.loads(make_bundle(self.settings,self.tasks,self.prices,self.key))
        catalog={"items":[{"id":"unique-id"}],"updated_at":"2026-12-21"}
        search=Mock(return_value=catalog)
        tracker=Mock(return_value=EMPTY_STATE["prices"])
        state,changed=run_private(bundle,EMPTY_STATE,search,tracker)
        self.assertTrue(changed)
        self.assertEqual(state["catalog"],catalog)
        self.assertFalse(search.call_args.kwargs["notify"])
    def test_one_secret_and_saved_key(self):
        invoked=Mock(return_value=True)
        sync_all(self.directory,query_fn=lambda args: [],invoke=invoked)
        self.assertEqual(invoked.call_count,2)
        args,payload=invoked.call_args_list[0].args
        route_args,route=invoked.call_args_list[1].args
        self.assertEqual(route_args[:3],["variable","set","OPENRADAR_SCHEDULE_CRON"])
        self.assertEqual(route,"17 1 * * *")
        self.assertEqual(args[:3],["secret","set",SECRET_NAME])
        bundle=json.loads(payload)
        self.assertEqual(bundle["settings"]["TAVILY_API_KEY"],"fake-fixture-only")
        self.assertEqual(bundle["state_key"],read_settings(self.directory)["RADAR_STATE_KEY"])
        self.assertNotIn("RADAR_STATE_KEY",json.dumps(visible_settings(self.directory)))
        self.assertNotIn("fake-fixture-only",str(args))
    def test_refuses_existing_config_without_key(self):
        invoked=Mock()
        with self.assertRaises(SettingsError):
            sync_all(self.directory,query_fn=lambda args:[{"name":SECRET_NAME}],invoke=invoked)
        invoked.assert_not_called()
    def test_workflow_only_commits_cipher(self):
        workflow=(ROOT/".github/workflows/radar.yml").read_text(encoding="utf-8")
        self.assertIn("git add -- state/cloud.enc",workflow)
        self.assertNotIn("git add docs",workflow)
        self.assertIn("secrets.OPENRADAR_PRIVATE_CONFIG",workflow)
