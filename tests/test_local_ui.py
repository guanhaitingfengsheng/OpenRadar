import json
import tempfile
import threading
import time
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from unittest.mock import patch

from radar.local_ui import LocalState, create_server, local_keys

class LocalUiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        data = Path(self.tmp.name)
        self.state = LocalState(data, fetcher=lambda: {**{k:{"updated_at":"2026-12-20T09:17+08:00","items":[]} for k in ("catalog","prices")},"email":{}})
        self.server = create_server(self.state, 0)
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
    def tearDown(self):
        self.server.shutdown();self.server.server_close()
        self.thread.join();self.tmp.cleanup()
    def get(self,path):
        with urllib.request.urlopen(self.base+path,timeout=3) as r: return json.load(r)
    def post(self,path,data,headers=None):
        req=urllib.request.Request(self.base+path,data=json.dumps(data).encode(),method="POST",
          headers=headers or {"Origin":self.base,"Content-Type":"application/json","X-OpenRadar-Token":self.state.token})
        with urllib.request.urlopen(req,timeout=3) as r:return json.load(r)
    def wait_job(self):
        for _ in range(50):
            if not self.get("/api/status")["running"]:return
            time.sleep(.02)
        self.fail("local job timed out")
    def test_index_and_status(self):
        with urllib.request.urlopen(self.base+"/",timeout=3) as r:
            self.assertIn("本地监控中心",r.read().decode())
        data=self.get("/api/status")
        self.assertEqual(data["mode"],"cloud")
        self.assertNotIn("SMTP_PASSWORD",data)
        self.assertEqual(self.get("/prices.json")["items"],[])
    def test_sync_and_switch(self):
        self.post("/api/action",{"action":"sync"});self.wait_job()
        self.assertEqual(self.get("/catalog.json")["updated_at"],"2026-12-20T09:17+08:00")
        self.post("/api/view",{"mode":"local"})
        self.assertIsNone(self.get("/catalog.json")["updated_at"])
    def test_reject_origin_and_token(self):
        with self.assertRaises(urllib.error.HTTPError) as ex:
            self.post("/api/action",{"action":"sync"},{"Origin":"http://evil.test","Content-Type":"application/json","X-OpenRadar-Token":self.state.token})
        self.assertEqual(ex.exception.code,403)
        with self.assertRaises(urllib.error.HTTPError) as ex:
            self.post("/api/action",{"action":"sync"},{"Origin":self.base,"Content-Type":"application/json"})
        self.assertEqual(ex.exception.code,403)
    def test_config_only_local(self):
        config=self.get("/api/config")
        config["history_days"]=200
        self.post("/api/config",config)
        self.assertEqual(self.get("/api/config")["history_days"],200)
    def test_monitor_form_requires_token_and_saves(self):
        with self.assertRaises(urllib.error.HTTPError) as ex:
            self.get("/api/monitor")
        self.assertEqual(ex.exception.code,403)
        conf=self.state.get_monitor()
        conf["tasks"]["tasks"][0]["name"]="my local tasks"
        self.assertEqual(self.post("/api/monitor",conf)["tasks"]["tasks"][0]["name"],"my local tasks")
    def test_scan_without_keys(self):
        with patch("radar.local_ui.local_keys",return_value={"TAVILY_API_KEY":"","OPENROUTER_API_KEY":"","OPENROUTER_MODEL":""}):
            self.post("/api/action",{"action":"scan"});self.wait_job()
        self.assertIn("不发送邮件",self.get("/api/status")["message"])
        self.assertEqual(self.get("/api/status")["mode"],"local")
    def test_no_secrets_served(self):
        p=self.state.directory/"local.env";p.write_text("TAVILY_API_KEY=private-test-value")
        self.assertNotIn("private-test-value",json.dumps(self.get("/api/status")))
        with self.assertRaises(urllib.error.HTTPError):self.get("/local_data/local.env")

    def test_visual_settings_api_masks_and_requires_token(self):
        with urllib.request.urlopen(self.base+"/settings.html",timeout=3) as r:
            self.assertIn("参数设置",r.read().decode())
        with self.assertRaises(urllib.error.HTTPError) as ex:
            self.get("/api/settings")
        self.assertEqual(ex.exception.code,403)
        response=self.post("/api/settings",{"section":"search","changes":{"TAVILY_API_KEY":"mock-visual-secret"},"clear":[]})
        self.assertTrue(response["present"]["TAVILY_API_KEY"])
        self.assertNotIn("mock-visual-secret",json.dumps(response))
        req=urllib.request.Request(self.base+"/api/settings",headers={"X-OpenRadar-Token":self.state.token})
        with urllib.request.urlopen(req,timeout=3) as r:
            settings=json.load(r)
        self.assertTrue(settings["present"]["TAVILY_API_KEY"])
        self.assertNotIn("mock-visual-secret",json.dumps(settings))
        self.assertTrue(self.get("/api/status")["local_search_configured"])

if __name__=="__main__": unittest.main()
