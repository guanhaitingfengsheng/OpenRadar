"""Offline audit rules, cleanup, filters, notification and migration."""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock
from radar.clock import zone
from radar.core import collect, extract, merge
from radar.review import audit, audit_record, review_policy, passes_quota, quota_label, DEFAULT_REVIEW
from radar.main import ROOT, load_json, run, write_json
from radar.local_ui import LocalState
from radar.emailer import notify

TODAY="2026-12-21"
NOW=datetime(2026,12,21,12,tzinfo=zone("Asia/Shanghai"))
def row(content, suffix="a"):
    return {"title":"STM32开发板免费试用","content":content,"url":"https://example.org/"+suffix}

class ActivityReviewTests(unittest.TestCase):
    def test_expiry_without_ai(self):
        for source in ("报名截止：2026年12月20日","申请时间：2026年12月1日至12月20日","2026年12月20日 23:59截止报名","Application deadline: December 20, 2026","报名已关闭","本次活动已结束"):
            with self.subTest(source=source):
                self.assertIsNone(extract(collect(row(source),"test"),None,TODAY,[]))
    def test_uncertain_dates_not_fabricated(self):
        for source in ("报名截止：12月20日","活动时间：2026年12月20日","测评报告截止：2026年12月20日","取消报名截止于12月20日"):
            with self.subTest(source=source):
                record=extract(collect(row(source),"test"),None,TODAY,[])
                self.assertEqual(record["deadline"],"")
                self.assertEqual(record["status"],"待核实")
        self.assertIsNotNone(extract(collect(row("报名截止：2026年12月21日"),"test"),None,TODAY,[]))
        self.assertIsNotNone(extract(collect(row("报名截止：2026年12月20日，报名截止延长，申请截止：2026年12月25日"),"test"),None,TODAY,[]))
    def test_quota_exact_bounds_and_unknown(self):
        for source,expected in (("招募2名试用者",2),("试用名额：10个",10),("共五个试用名额",5),("10 trial slots",10)):
            r=audit(source);self.assertEqual(r["quota"],expected,source)
            self.assertTrue(r["quota_evidence"])
        for source in ("每人1个名额","已经报名100人","库存20件","名额1.5","招募2名试用者，另有10个活动名额"):
            r=audit(source);self.assertIsNone(r["quota"],source)
        for source in ("名额1-2个","最多2个试用名额","名额最多2个"):
            r=audit(source);self.assertEqual(r["quota_max"],2,source)
            self.assertFalse(passes_quota(r,DEFAULT_REVIEW))
            self.assertNotEqual(quota_label(r),"未公布/未确认")
        self.assertTrue(passes_quota(audit("名额不限"),DEFAULT_REVIEW))
        self.assertTrue(passes_quota(audit("名额未公布"),DEFAULT_REVIEW))
        self.assertFalse(passes_quota(audit("名额未公布"),DEFAULT_REVIEW|{"include_unknown_quota":False}))
        self.assertFalse(passes_quota(audit("名额4个"),DEFAULT_REVIEW))
        self.assertTrue(passes_quota(audit("名额5个"),DEFAULT_REVIEW))
    def test_opportunity_is_public_and_evidence_based(self):
        for source,level in (("名额10个，先到先得","较高"),("名额不限，无需审核","较高"),("名额2个，先到先得","较低"),("名额30个，仅限企业用户","较低"),("随机抽取","一般"),("名额10个，审核通过","一般"),("名额30个","待评估"),("需完成测评报告，审核通过","较低")):
            r=audit(source);self.assertEqual(r["opportunity"],level,source)
            self.assertTrue(r["opportunity_reason"])
            if level!="待评估":
                self.assertIn(r["opportunity_evidence"],source)
    def test_filter_pipeline_before_paid_classification_and_cache(self):
        cfg=load_json(ROOT/"config/tasks.json")
        old=extract(collect(row("报名截止：2026年12月25日，名额10个"),"test"),None,TODAY,[])
        old["status"]="可能开放"
        seen=[]
        def ai(items,*_):
            seen.extend(items);return {}
        rows=[row("报名已结束","a"),row("报名截止：2026年12月20日","b"),row("试用名额2个","c"),row("试用名额10个，先到先得","d")]
        result=run(cfg,{"items":[old]},"fixture","fixture",now=NOW,search_fn=lambda *_:rows,classify_fn=ai)
        self.assertEqual(len(result["items"]),2)
        self.assertEqual(len(seen),1)
        self.assertEqual(result["run"]["quota_filtered"],1)
        self.assertEqual(result["review"],DEFAULT_REVIEW)
        self.assertEqual(seen[0]["content"],rows[-1]["content"])
    def test_legacy_and_config_migration(self):
        legacy={"id":"past","title":"免费开发板","status":"待核实","evidence":"报名截止：2026年12月20日","last_seen":TODAY}
        self.assertIsNone(audit_record(legacy,TODAY))
        self.assertEqual(merge([legacy],[],TODAY),[])
        self.assertEqual(review_policy({}),DEFAULT_REVIEW)
        with self.assertRaises(ValueError):review_policy({"review":{"min_quota":0}})
    def test_local_view_filters_legacy_and_preserves_raw_history(self):
        with tempfile.TemporaryDirectory() as d:
            state=LocalState(Path(d))
            items=[{"id":"past","title":"免费开发板","evidence":"报名截止：2000年12月20日","status":"待核实"},
                   {"id":"expired","title":"免费开发板","evidence":"报名已结束","status":"待核实"},
                   {"id":"small","title":"免费开发板","evidence":"试用名额2个","status":"待核实"},
                   {"id":"large","title":"免费开发板","evidence":"试用名额10个","status":"待核实"}]
            write_json(state.directory/"cloud/catalog.json",{"items":items})
            self.assertEqual(state.status()["activity_count"],1)
            self.assertEqual(len(state.catalog("catalog.json")["items"]),2)
            self.assertEqual(len(load_json(state.directory/"cloud/catalog.json")["items"]),4)
    def test_email_obeys_quota_and_expiry(self):
        rows=[]
        for i,source in enumerate(("名额2个","名额10个，先到先得","名额未公布","报名已结束")):
            rows.append({"id":str(i),"title":"活动"+str(i),"url":"https://example.org/"+str(i),
                         "last_seen":TODAY,"status":"可能开放","evidence":source})
        sender=Mock()
        _,count,_=notify({"updated_at":TODAY,"items":rows,"review":DEFAULT_REVIEW},{},{},{},TODAY,activity_fresh=True,sender=sender)
        self.assertEqual(count,2)
        self.assertNotIn("活动0",sender.call_args.args[2]);self.assertNotIn("活动3",sender.call_args.args[2])
        self.assertIn("名额：10 个",sender.call_args.args[2])
