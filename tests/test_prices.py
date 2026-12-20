import copy
import json
import unittest
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo
from unittest.mock import patch

from radar.prices import PriceError, extract_price, track

DAY = date(2026, 12, 20)
TZ = ZoneInfo("Asia/Shanghai")
def html(price="100", sku="A-123", currency="CNY", availability="InStock",
         offer_type="Offer", **extra):
    data = {"@context":"https://schema.org", "@type":"Product","sku":sku,
            "offers":{"@type":offer_type,"price":price,"priceCurrency":currency,
                      "availability":"https://schema.org/"+availability, **extra}}
    return '<script type="application/ld+json">'+json.dumps(data)+'</script>'

def config(anchor="120"):
    return {"timezone":"Asia/Shanghai","max_sources_per_run":12,"history_days":365,
            "products":[{"id":"test","enabled":True,"name":"Exact board","currency":"CNY",
            "anchor_price":anchor,"alert_drop_percent":"10","alert_enabled":True,
            "sources":[{"id":"a","name":"A","url":"https://example.com/a","match_field":"sku","match_value":"A-123"},
                       {"id":"b","name":"B","url":"https://example.org/b","match_field":"sku","match_value":"A-123"}]}]}

def at(day, hour=9):
    return datetime(2026,12,day,hour,0,tzinfo=TZ)

class PriceTests(unittest.TestCase):
    def test_extraction(self):
        self.assertEqual(extract_price(html("99.90"), "sku", "A-123", "CNY", DAY), Decimal("99.90"))

    def test_reject_invalid_offers(self):
        cases = [html(sku="other"),html(currency="USD"),html(availability="OutOfStock"),
                 html(offer_type="AggregateOffer"),html(price="0"),html(price="NaN"),
                 html(priceValidUntil="2026-12-19"),html(itemCondition="UsedCondition"),
                 html(eligibleQuantity={"minValue":10})]
        for page in cases:
            with self.subTest(page=page), self.assertRaises(PriceError):
                extract_price(page,"sku","A-123","CNY",DAY)

    def test_ambiguous(self):
        with self.assertRaises(PriceError):
            extract_price(html("120")+html("90"),"sku","A-123","CNY",DAY)

    def test_compare_and_anchor(self):
        def fetch(url, _): return html("100" if url.endswith("/a") else "80")
        result = track(config(),{},now=at(20),fetcher=fetch)
        item = result["items"][0]
        self.assertEqual(item["current_price"],"80")
        self.assertEqual(item["anchor_price"],"120")
        self.assertEqual(item["change_percent"],"-33.33")
        self.assertEqual(item["current_source"],"B")
        self.assertTrue(item["alert_met"])
        self.assertEqual(len(item["latest"]["offers"]),2)

    def test_auto_anchor_stays_locked(self):
        first = track(config(None),{},now=at(20),fetcher=lambda *_:html("100"))
        second = track(config(None),first,now=at(21),fetcher=lambda *_:html("90"))
        item = second["items"][0]
        self.assertEqual(item["anchor_price"],"100")
        self.assertEqual(item["current_price"],"90")
        self.assertEqual(item["change_percent"],"-10.00")
        self.assertEqual(len(item["history"]),2)

    def test_failure_is_not_zero(self):
        first = track(config(None),{},now=at(20),fetcher=lambda *_:html("100"))
        def fail(*_): raise PriceError("HTTP 403")
        second = track(config(None),first,now=at(21),fetcher=fail)
        item = second["items"][0]
        self.assertIsNone(item["current_price"])
        self.assertEqual(item["period_low"],"100")
        self.assertIsNone(item["history"][-1]["best_price"])
        same_day = track(config(None),first,now=at(20,10),fetcher=fail)
        self.assertEqual(same_day["items"][0]["history"][0]["best_price"],"100")
        self.assertIsNone(same_day["items"][0]["latest"]["best_price"])

    def test_anchor_cannot_silently_change(self):
        first = track(config(),{},now=at(20),fetcher=lambda *_:html())
        with self.assertRaises(PriceError):
            track(config("130"),first,now=at(21),fetcher=lambda *_:html())

    def test_repeat_day(self):
        first = track(config(),{},now=at(20),fetcher=lambda *_:html("100"))
        second = track(config(),first,now=at(20,10),fetcher=lambda *_:html("90"))
        self.assertEqual(len(second["items"][0]["history"]),1)
        self.assertEqual(second["items"][0]["current_price"],"90")

    def test_alert_once_until_rearmed(self):
        with patch.dict("os.environ", {"TELEGRAM_BOT_TOKEN":"test","TELEGRAM_CHAT_ID":"test"}), patch("radar.prices.telegram_send") as send:
            one=track(config(),{},now=at(20),fetcher=lambda *_:html("90"),notify=True)
            self.assertEqual(send.call_count,1)
            two=track(config(),one,now=at(21),fetcher=lambda *_:html("91"),notify=True)
            self.assertEqual(send.call_count,1)
            three=track(config(),two,now=at(22),fetcher=lambda *_:html("120"),notify=True)
            track(config(),three,now=at(23),fetcher=lambda *_:html("90"),notify=True)
            self.assertEqual(send.call_count,2)

    def test_budget(self):
        c=config()
        c["max_sources_per_run"]=1
        with self.assertRaises(PriceError):
            track(c,{},now=at(20),fetcher=lambda *_:html())

    def test_disabled_example_no_network(self):
        c=config()
        c["products"][0]["enabled"]=False
        result=track(c,{},now=at(20),fetcher=lambda *_:self.fail("Unexpected network call"))
        self.assertEqual(result["items"],[])

if __name__ == "__main__":
    unittest.main()
