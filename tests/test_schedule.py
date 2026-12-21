"""Cloud recurrence, migration, routing, and no-cost skip tests."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch, Mock
from cryptography.fernet import Fernet
from radar.clock import zone
from radar.schedule import (schedule_policy, cron_for, routing_value, decide,
    plan_slot, last_cloud_attempt, mark_attempt, DEFAULT_SCHEDULE, LEGACY_SCHEDULE)
from radar.private_cloud import EMPTY_STATE, make_bundle, encrypt_state, decrypt_state, main
from radar.main import ROOT, load_json, write_json
from radar.local_ui import LocalState
from radar.settings import DEFAULTS, SettingsError, save_values
from radar.github_login import sync_all

TZ=zone("Asia/Shanghai")
NOW=datetime(2026,12,21,9,17,tzinfo=TZ)
KEY=Fernet.generate_key().decode()
SETTINGS=DEFAULTS | {"TAVILY_API_KEY":"fixture"}
POLICY={"interval_days":3,"hour":9}
CRON=cron_for(POLICY)

class ScheduleTests(unittest.TestCase):
    def test_policy_and_cron(self):
        self.assertEqual(schedule_policy({}),DEFAULT_SCHEDULE)
        self.assertEqual(schedule_policy({},legacy=True),LEGACY_SCHEDULE)
        for value in (-1,31,True,1.5,None):
            with self.assertRaises(ValueError):schedule_policy({"schedule":{"interval_days":value,"hour":9}})
        with self.assertRaises(ValueError):schedule_policy({"schedule":{"interval_days":2,"hour":24}})
        self.assertEqual(cron_for({"hour":0}),"17 16 * * *")
        self.assertEqual(cron_for({"hour":23}),"17 15 * * *")
        self.assertEqual(routing_value(POLICY,False),"off")
        self.assertEqual(routing_value(POLICY|{"interval_days":0}),"off")
    def test_interval_and_manual(self):
        state=mark_attempt(EMPTY_STATE,NOW,"workflow_dispatch")
        self.assertFalse(decide(POLICY,state,"schedule",CRON,NOW+timedelta(days=2))[0])
        self.assertTrue(decide(POLICY,state,"schedule",CRON,NOW+timedelta(days=3))[0])
        self.assertTrue(decide(POLICY,state,"workflow_dispatch","",NOW)[0])
        self.assertFalse(decide(POLICY,state,"schedule","17 2 * * *",NOW+timedelta(days=4))[0])
        self.assertFalse(decide(POLICY,state,"schedule",CRON,NOW,enabled=False)[0])
        manual=POLICY|{"interval_days":0}
        self.assertFalse(decide(manual,EMPTY_STATE,"schedule",CRON,NOW)[0])
        self.assertTrue(decide(manual,EMPTY_STATE,"workflow_dispatch","",NOW)[0])
        self.assertFalse(decide(POLICY,EMPTY_STATE,"push","",NOW)[0])
    def test_legacy_state_and_next_plan(self):
        state=EMPTY_STATE | {"catalog":{"items":[],"updated_at":"2026-12-20T10:00:00+08:00",
                    "last_attempt":{"at":"2026-12-21T01:05:00+08:00"}}}
        self.assertEqual(last_cloud_attempt(state).date(),NOW.date())
        self.assertEqual(plan_slot(POLICY,state,NOW),NOW+timedelta(days=3))
        self.assertFalse(decide(POLICY,state,"schedule",CRON,NOW)[0])
        self.assertIsNone(plan_slot(POLICY|{"interval_days":0},state,NOW))
        # Calendar rollover and UTC offset are evaluated in China timezone.
        rollover=mark_attempt(EMPTY_STATE,datetime(2026,12,31,23,55,tzinfo=TZ),"schedule")
        self.assertEqual(plan_slot(POLICY,rollover,datetime(2027,1,1,8,tzinfo=TZ)).day,3)
    def bundle(self,policy):
        tasks=load_json(ROOT/"config/tasks.json") | {"schedule":policy}
        return make_bundle(SETTINGS,tasks,load_json(ROOT/"config/prices.json"),KEY)
    def test_main_not_due_never_calls_providers_or_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/"state").mkdir()
            now=datetime.now(TZ)
            original=mark_attempt(EMPTY_STATE,now,"schedule")
            path=p/"state/cloud.enc";path.write_bytes(encrypt_state(original,KEY));initial=path.read_bytes()
            with patch("radar.private_cloud.ROOT",p),patch.dict(os.environ,{"OPENRADAR_PRIVATE_CONFIG":self.bundle(POLICY),"GITHUB_EVENT_NAME":"schedule","OPENRADAR_TRIGGER_CRON":CRON}),patch("radar.private_cloud.run_private") as run,patch("radar.private_cloud.reserve_cloud") as persist:
                main()
                run.assert_not_called();persist.assert_not_called();self.assertEqual(path.read_bytes(),initial)
    def test_main_persists_attempt_before_network_and_keeps_marker(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/"state").mkdir()
            path=p/"state/cloud.enc"
            calls=[]
            def persist(path,state,key,message="fixture"):
                calls.append("persist")
                self.assertIn("schedule_state",state["catalog"])
                path.write_bytes(encrypt_state(state,key))
            def execute(bundle,previous,now,reserve_hook):
                calls.append("execute")
                self.assertIn("schedule_state",decrypt_state(path.read_bytes(),KEY)["catalog"])
                return EMPTY_STATE | {"catalog":{"items":[],"updated_at":now.isoformat()}},True
            with patch("radar.private_cloud.ROOT",p),patch.dict(os.environ,{"OPENRADAR_PRIVATE_CONFIG":self.bundle(POLICY),"GITHUB_EVENT_NAME":"workflow_dispatch","OPENRADAR_TRIGGER_CRON":""}),patch("radar.private_cloud.run_private",side_effect=execute),patch("radar.private_cloud.reserve_cloud",side_effect=persist):
                main()
            self.assertEqual(calls,["persist","execute"])
            self.assertEqual(decrypt_state(path.read_bytes(),KEY)["catalog"]["schedule_state"]["trigger"],"manual")
    def test_failed_persistence_blocks_network(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/"state").mkdir()
            with patch("radar.private_cloud.ROOT",p),patch.dict(os.environ,{"OPENRADAR_PRIVATE_CONFIG":self.bundle(POLICY),"GITHUB_EVENT_NAME":"workflow_dispatch"}),patch("radar.private_cloud.run_private") as run,patch("radar.private_cloud.reserve_cloud",side_effect=SettingsError("fixture")):
                with self.assertRaises(SystemExit):main()
                run.assert_not_called()
    def test_sync_manual_only_no_secrets_in_route(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);state=LocalState(p)
            save_values(p,SETTINGS)
            tasks=state.get_monitor()["tasks"]|{"schedule":{"interval_days":0,"hour":20}}
            write_json(p/"tasks.json",tasks)
            calls=[]
            sync_all(p,query_fn=lambda args:[],invoke=lambda args,value:calls.append((args,value)) or True)
            self.assertIn("fixture",calls[0][1])
            self.assertEqual(json.loads(calls[0][1])["tasks"]["schedule"],{"interval_days":0,"hour":20})
            self.assertEqual(calls[1][1],"off")
            self.assertNotIn("fixture",str(calls[1]))
    def test_local_policy_persistence_and_unsynced(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);state=LocalState(p)
            conf=state.get_monitor()
            self.assertEqual(conf["tasks"]["schedule"],DEFAULT_SCHEDULE)
            conf["tasks"]["schedule"]={"interval_days":7,"hour":18}
            state.save_monitor(conf)
            self.assertEqual(LocalState(p).get_monitor()["tasks"]["schedule"],{"interval_days":7,"hour":18})
            self.assertTrue(state.status()["schedule"]["pending"])
    def test_workflow_all_hours_and_runner_gate(self):
        content=(ROOT/".github/workflows/radar.yml").read_text()
        for h in range(24):
            self.assertIn("cron: '"+cron_for({"hour":h})+"'",content)
        self.assertIn("vars.OPENRADAR_SCHEDULE_CRON",content)
        self.assertIn("github.event.schedule",content)
        self.assertIn("github.event_name == 'workflow_dispatch'",content)
