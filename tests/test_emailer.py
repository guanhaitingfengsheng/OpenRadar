import unittest
from unittest.mock import Mock

from radar.emailer import notify, smtp_config, EmailError

DAY = "2026-12-20"
ACTIVITY = {"updated_at": DAY+"T09:17:00+08:00", "items":[
    {"id":"board","title":"开发板试用","status":"可能开放","last_seen":DAY,"deadline":"2026-12-25","url":"https://example.org/a"},
    {"id":"unknown","title":"待核实","status":"待核实","last_seen":DAY,"url":"https://example.org/b"},
    {"id":"expired","title":"过期","status":"可能开放","deadline":"2026-12-19","last_seen":DAY,"url":"https://example.org/c"}
]}
PRICE_ROW = {"id":"board-price","name":"指定型号","enabled":True,"alert_enabled":True,"alert_met":True,
    "currency":"CNY","anchor_price":"200","current_price":"140","change_percent":"-30","alert_drop_percent":"10",
    "current_source":"商家 A","latest":{"best_source_id":"a","observed_at":DAY+"T09:17:00+08:00",
    "offers":[{"id":"a","url":"https://example.org/price"}]}}
PRICES = {"updated_at":DAY+"T09:17:00+08:00","items":[PRICE_ROW]}

class EmailTests(unittest.TestCase):
    def test_digest_and_dedup(self):
        sender = Mock()
        state, a, p = notify(ACTIVITY, PRICES, {}, {}, DAY, True, True, sender=sender)
        self.assertEqual((a,p),(1,1))
        self.assertIn("开发板试用",sender.call_args.args[2])
        self.assertIn("140 CNY",sender.call_args.args[2])
        self.assertNotIn("待核实｜待核实",sender.call_args.args[2])
        new, a, p = notify(ACTIVITY, PRICES, state, {}, DAY, True, True, sender=sender)
        self.assertEqual((a,p),(0,0))
        self.assertEqual(sender.call_count,1)
        self.assertEqual(new,state)

    def test_rearm_failure_preserves_latch(self):
        sender = Mock()
        state, *_ = notify({}, PRICES, {}, {}, DAY, False, True, sender=sender)
        missing = PRICES | {"items":[PRICE_ROW | {"current_price":None,"alert_met":False}]}
        state, *_ = notify({}, missing, state, {}, DAY, False, True, sender=sender)
        self.assertTrue(state["price_latched"]["board-price"])
        above = PRICES | {"items":[PRICE_ROW | {"current_price":"201","alert_met":False}]}
        state, *_ = notify({}, above, state, {}, DAY, False, True, sender=sender)
        self.assertNotIn("board-price",state["price_latched"])
        notify({},PRICES,state,{},DAY,False,True,sender=sender)
        self.assertEqual(sender.call_count,2)

    def test_no_fresh_or_opted_out(self):
        sender = Mock()
        notify(ACTIVITY,PRICES,{}, {}, DAY, False, False, sender=sender)
        notify({},PRICES | {"items":[PRICE_ROW | {"alert_enabled":False}]},{},{},DAY,False,True,sender=sender)
        notify(ACTIVITY,PRICES,{}, {}, "2026-12-21", True, True, sender=sender)
        sender.assert_not_called()

    def test_failure_does_not_consume_notification(self):
        state = {}
        with self.assertRaises(EmailError):
            notify(ACTIVITY, PRICES, state, {}, DAY, True, True, sender=Mock(side_effect=EmailError("failed")))
        self.assertEqual(state,{})

    def test_optional_unverified(self):
        sender=Mock()
        _,a,p=notify(ACTIVITY,{}, {},{},DAY,True,False,True,sender)
        self.assertEqual(a,2)

    def test_config_and_tls(self):
        with self.assertRaises(EmailError): smtp_config({})
        env={"SMTP_HOST":"smtp.example.org","SMTP_USERNAME":"me@example.org","SMTP_PASSWORD":"example",
             "SMTP_TO":"me@example.org"}
        self.assertEqual(smtp_config(env)["mode"],"ssl")
        self.assertEqual(smtp_config(env | {"SMTP_SECURITY":"starttls"})["port"],587)
        with self.assertRaises(EmailError): smtp_config(env | {"SMTP_PORT":"25"})
        with self.assertRaises(EmailError): smtp_config(env | {"SMTP_TO":"bad\n@example.org"})

if __name__=="__main__": unittest.main()
