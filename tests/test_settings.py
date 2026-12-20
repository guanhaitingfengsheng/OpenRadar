import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from radar.settings import DEFAULTS, SettingsError, read_settings, update_settings, visible_settings, sync_settings, REPO, _gh

class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_mask_keep_clear(self):
        with patch.dict("os.environ", {}, clear=True):
            update_settings(self.path,"search",{"TAVILY_API_KEY":"example-private","OPENROUTER_MODEL":"openrouter/free"},[])
            visible = visible_settings(self.path)
            self.assertTrue(visible["present"]["TAVILY_API_KEY"])
            self.assertNotIn("example-private",json.dumps(visible))
            update_settings(self.path,"search",{"TAVILY_API_KEY":""},[])
            self.assertEqual(read_settings(self.path)["TAVILY_API_KEY"],"example-private")
            update_settings(self.path,"search",{},["TAVILY_API_KEY"])
            self.assertEqual(read_settings(self.path)["TAVILY_API_KEY"],"")
            if os.name != "nt":
                self.assertEqual((self.path/"settings.local.json").stat().st_mode & 0o777,0o600)
            else:
                serialized=(self.path/"settings.local.json").read_text(encoding="utf-8")
                self.assertEqual(json.loads(serialized)["format"],"windows-dpapi")
                self.assertNotIn("example-private",serialized)

    def test_legacy_migration_and_override(self):
        (self.path/"local.env").write_text("TAVILY_API_KEY=old-key\n",encoding="utf-8")
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(read_settings(self.path)["TAVILY_API_KEY"],"old-key")
            update_settings(self.path,"search",{"TAVILY_API_KEY":"new-key"},[])
            self.assertEqual(read_settings(self.path)["TAVILY_API_KEY"],"new-key")
            update_settings(self.path,"search",{},["TAVILY_API_KEY"])
            self.assertEqual(read_settings(self.path)["TAVILY_API_KEY"],"")

    def test_reject_paid_model_or_wrong_category(self):
        with self.assertRaises(SettingsError): update_settings(self.path,"search",{"OPENROUTER_MODEL":"paid/model"},[])
        with self.assertRaises(SettingsError): update_settings(self.path,"search",{"SMTP_TO":"other@example.org"},[])
        with self.assertRaises(SettingsError): update_settings(self.path,"mail",{"SMTP_SECURITY":"ssl","SMTP_PORT":"25"},[])

    def test_sync_search_does_not_touch_email(self):
        calls=[]
        def invoke(args,value=None): calls.append((args,value));return True
        values=DEFAULTS|{"TAVILY_API_KEY":"fake-value"}
        names=sync_settings("search",values,invoke)
        self.assertEqual(names,["TAVILY_API_KEY","OPENROUTER_MODEL"])
        self.assertEqual(calls[1][1],"fake-value")
        self.assertIn("github.com/"+REPO,calls[1][0])
        self.assertNotIn("fake-value",calls[1][0])
        self.assertNotIn("SMTP_PASSWORD",str(calls))
        self.assertNotIn("ENABLE_EMAIL",str(calls))

    def test_mail_sync_disables_then_enables(self):
        values=DEFAULTS|{"SMTP_HOST":"smtp.example.com","SMTP_USERNAME":"user@example.com","SMTP_PASSWORD":"test-token","SMTP_TO":"to@example.com","ENABLE_EMAIL":"true"}
        calls=[]
        def invoke(args,value=None): calls.append((args,value));return True
        names=sync_settings("mail",values,invoke)
        self.assertEqual(calls[1][0][2],"ENABLE_EMAIL")
        self.assertEqual(calls[1][1],"false")
        self.assertEqual(calls[-1][0][2],"ENABLE_EMAIL")
        self.assertEqual(calls[-1][1],"true")
        self.assertEqual(names[-1],"ENABLE_EMAIL")
        self.assertTrue(any(a[2]=="SMTP_FROM" and v=="user@example.com" for a,v in calls if len(a)>3))

    def test_partial_failure_never_enable(self):
        values=DEFAULTS|{"SMTP_HOST":"smtp.example.com","SMTP_USERNAME":"user@example.com","SMTP_PASSWORD":"test-token","SMTP_TO":"to@example.com","ENABLE_EMAIL":"true"}
        calls=[]
        def invoke(args,value=None):
            calls.append((args,value))
            return not(len(args)>2 and args[2]=="SMTP_PASSWORD")
        with self.assertRaises(SettingsError) as err: sync_settings("mail",values,invoke)
        self.assertNotIn("test-token",str(err.exception))
        self.assertFalse(any(len(a)>2 and a[2]=="ENABLE_EMAIL" and val=="true" for a,val in calls))

    def test_incomplete_email_prevents_sync(self):
        invoke=Mock(return_value=True)
        with self.assertRaises(SettingsError):sync_settings("mail",DEFAULTS|{"ENABLE_EMAIL":"true"},invoke)
        invoke.assert_not_called()

    def test_cli_stdin_and_no_stdout_details(self):
        with patch("radar.settings.shutil.which",return_value="gh"),patch("radar.settings.subprocess.run") as cmd:
            cmd.return_value.returncode=0
            self.assertTrue(_gh(["secret","set","TAVILY_API_KEY","--repo",REPO],"private-test-value"))
            self.assertEqual(cmd.call_args.kwargs["input"],"private-test-value")
            self.assertNotIn("private-test-value",cmd.call_args.args[0])

if __name__=="__main__": unittest.main()
