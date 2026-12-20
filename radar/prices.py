"""Track comparable, explicitly identified public product offers over time.

No AI, checkout, login, or anti-bot bypass. Uncertain/failed observations
remain missing; they must never be mistaken for zero or a fresh price.
"""
import argparse
import ipaddress
import json
import os
import re
import socket
import urllib.error
import urllib.request
import urllib.robotparser
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from radar.clock import zone

from radar.main import load_json, write_json
from radar.providers import telegram_send, ProviderError

ROOT = Path(__file__).resolve().parent.parent
USER_AGENT = "OpenRadarPrice/0.2"
IDENTIFIERS = {"sku", "mpn", "gtin", "gtin8", "gtin12", "gtin13", "gtin14", "name"}
IN_STOCK = {"InStock", "LimitedAvailability", "OnlineOnly"}


class PriceError(ValueError):
    """Expected acquisition/validation failure, safe to report."""


def money(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise PriceError("价格格式无效")
    try:
        result = Decimal(str(value))
        if not result.is_finite() or not Decimal("0") < result <= Decimal("100000000"):
            raise InvalidOperation
        return result
    except (InvalidOperation, ValueError):
        raise PriceError("价格无效") from None


def amt(value):
    return format(value, "f")


def percent(value):
    return format(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")


def delta(price, anchor):
    return percent((price - anchor) / anchor * 100)


def norm_type(value):
    return str(value).rstrip("/").rsplit("/", 1)[-1].rsplit("#", 1)[-1].split(":")[-1]


def types(value):
    return {norm_type(v) for v in value} if isinstance(value, list) else {norm_type(value)}


class JSONLDParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.inside = False
        self.parts = []
        self.documents = []

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("type", "").lower().split(";")[0].strip() == "application/ld+json":
            self.inside = True
            self.parts = []

    def handle_data(self, data):
        if self.inside:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.inside:
            self.inside = False
            try:
                self.documents.append(json.loads("".join(self.parts), parse_float=Decimal))
            except (ValueError, InvalidOperation):
                pass


def nodes(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield from nodes(child)


def extract_price(html, match_field, match_value, currency, today):
    """Require exact product identity, currency, an explicit in-stock Offer,
    valid current price, and a unique price; reject AggregateOffer/ranges.
    """
    parser = JSONLDParser()
    parser.feed(html)
    matches = []
    for document in parser.documents:
        for node in nodes(document):
            if "Product" not in types(node.get("@type")):
                continue
            if str(node.get(match_field, "")).strip().casefold() != match_value.strip().casefold():
                continue
            matches.append(node)
    if not matches:
        raise PriceError("未找到匹配商品标识的 Product JSON-LD")
    found = set()
    for product in matches:
        offers = product.get("offers", [])
        if isinstance(offers, dict):
            offers = [offers]
        if not isinstance(offers, list):
            continue
        for offer in offers:
            if not isinstance(offer, dict) or "Offer" not in types(offer.get("@type")):
                continue
            if offer.get("priceCurrency") != currency:
                continue
            if norm_type(offer.get("availability")) not in IN_STOCK:
                continue
            condition = offer.get("itemCondition")
            if condition and norm_type(condition) != "NewCondition":
                continue
            valid_until = offer.get("priceValidUntil")
            if valid_until:
                try:
                    if date.fromisoformat(str(valid_until)) < today:
                        continue
                except ValueError:
                    continue
            # Skip member-only/quantity-tier offers when explicitly marked.
            if offer.get("eligibleQuantity") or offer.get("validForMemberTier"):
                continue
            try:
                found.add(money(offer.get("price")))
            except PriceError:
                continue
    if not found:
        raise PriceError("缺少明确在售、币种一致且未过期的单一报价")
    if len(found) != 1:
        raise PriceError("同页存在多种不同报价，无法确定具体规格价格")
    return next(iter(found))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Require canonical product URLs instead of following untrusted redirects.
        return None


def public_url(url):
    try:
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.port not in (None, 443) or parts.fragment:
            raise ValueError
        candidates = socket.getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)
        if not candidates or any(not ipaddress.ip_address(x[4][0]).is_global for x in candidates):
            raise ValueError
        return parts
    except (OSError, ValueError, TypeError):
        raise PriceError("仅允许可解析的公共 HTTPS 商品页 URL") from None


def read_public(url, limit=2_000_000):
    public_url(url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain"})
    opener = urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(request, timeout=12) as response:
            payload = response.read(limit + 1)
            if len(payload) > limit:
                raise PriceError("网页超过读取上限")
            return payload.decode(response.headers.get_content_charset() or "utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise PriceError("HTTP 404") from None
        if 300 <= error.code < 400:
            raise PriceError("站点重定向；请使用商品最终公开地址") from None
        raise PriceError(f"HTTP {error.code}") from None
    except (OSError, LookupError):
        raise PriceError("访问失败或超时") from None


def fetch_page(url, robot_cache):
    parts = public_url(url)
    origin = f"https://{parts.netloc}"
    if origin not in robot_cache:
        parser = urllib.robotparser.RobotFileParser()
        try:
            raw = read_public(origin + "/robots.txt", 250_000)
            parser.parse(raw.splitlines())
            robot_cache[origin] = parser
        except PriceError as exc:
            # Missing robots.txt is not a disallow; other failure means skip.
            if str(exc) == "HTTP 404":
                parser.parse([])
                robot_cache[origin] = parser
            else:
                robot_cache[origin] = None
    robot = robot_cache[origin]
    if robot is None or not robot.can_fetch(USER_AGENT, url):
        raise PriceError("robots.txt 不允许访问或无法核验")
    if robot.crawl_delay(USER_AGENT) or robot.request_rate(USER_AGENT):
        raise PriceError("站点声明抓取速率限制；首版跳过")
    return read_public(url)


def validate_config(config):
    if not isinstance(config.get("products"), list):
        raise PriceError("products 必须为列表")
    ids = set()
    count = 0
    for product in config["products"]:
        if not product.get("enabled"):
            continue
        ident = product.get("id", "")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", ident) or ident in ids:
            raise PriceError("商品 ID 缺失、非法或重复")
        ids.add(ident)
        if not product.get("name") or not re.fullmatch(r"[A-Z]{3}", product.get("currency", "")):
            raise PriceError("缺少商品名或三位币种")
        if product.get("anchor_price") is not None:
            money(product["anchor_price"])
        threshold = money(product.get("alert_drop_percent", "10"))
        if threshold >= 100:
            raise PriceError("提醒降幅必须大于 0 且小于 100")
        sources = product.get("sources")
        if not sources or not isinstance(sources, list):
            raise PriceError("启用商品必须填写至少一个来源")
        source_ids = set()
        for source in sources:
            sid = source.get("id", "")
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", sid) or sid in source_ids:
                raise PriceError("商家 ID 缺失、非法或重复")
            source_ids.add(sid)
            if not source.get("name") or not source.get("url") or source.get("match_field") not in IDENTIFIERS or not isinstance(source.get("match_value"), str) or not source["match_value"].strip():
                raise PriceError("商家必须填写名称、URL、准确商品标识及匹配值")
            count += 1
    budget = config.get("max_sources_per_run", 12)
    if not isinstance(budget, int) or not 1 <= budget <= 12 or count > budget:
        raise PriceError("超出每次价格来源上限（最多 12 个）；请减少跟踪来源")
    retention = config.get("history_days", 365)
    if not isinstance(retention, int) or not 30 <= retention <= 730:
        raise PriceError("history_days 必须在 30–730 天内")


def identity_signature(product):
    # Changing exact product matching, currency or anchor means a new tracker.
    return json.dumps({"currency": product["currency"],
                       "anchor_price": amt(money(product["anchor_price"])) if product.get("anchor_price") is not None else None,
                       "sources": sorted([{k: x[k] for k in ("id","url","match_field","match_value")}
                                          for x in product["sources"]], key=lambda x: x["id"])},
                      ensure_ascii=False, sort_keys=True)


def track(config, previous, now=None, fetcher=fetch_page, notify=False):
    validate_config(config)
    now = now or datetime.now(zone(config["timezone"]))
    today = now.date()
    stamp = now.isoformat(timespec="minutes")
    cutoff = (today - timedelta(days=config.get("history_days", 365)-1)).isoformat()
    old = {item["id"]: item for item in previous.get("items", [])}
    output = {ident: item | {"enabled": False} for ident, item in old.items()}
    robots = {}
    alerts = []
    # Validate locked tracker identities before fetching any URL.
    for product in config["products"]:
        if not product.get("enabled"):
            continue
        former = old.get(product["id"], {})
        if former and former.get("identity") != identity_signature(product):
            raise PriceError(f"追踪器 {product['id']} 的商品条件或锚点已改变，请使用新的 ID 开启独立追踪")
    for product in config["products"]:
        if not product.get("enabled"):
            continue
        ident = product["id"]
        former = old.get(ident, {})
        anchor = money(former["anchor_price"]) if former.get("anchor_price") is not None else None
        mode = "manual" if product.get("anchor_price") is not None else "first_observation"
        if anchor is None and mode == "manual":
            anchor = money(product["anchor_price"])
        observations = []
        for source in product["sources"]:
            obs = {k: source[k] for k in ("id", "name", "url")}
            try:
                html = fetcher(source["url"], robots)
                price = extract_price(html, source["match_field"], source["match_value"], product["currency"], today)
                obs.update(price=amt(price), status="ok")
            except PriceError as exc:
                obs.update(price=None, status="unavailable", reason=str(exc))
            observations.append(obs)
        valid = [s for s in observations if s["status"] == "ok"]
        best = min(valid, key=lambda s: money(s["price"])) if valid else None
        current = money(best["price"]) if best else None
        if anchor is None and current is not None:
            anchor = current
        history = [h for h in former.get("history", []) if h["date"] >= cutoff and h["date"] != today.isoformat()]
        day = {"date": today.isoformat(), "observed_at": stamp, "offers": observations,
               "best_price": amt(current) if current is not None else None,
               "best_source_id": best["id"] if best else None}
        # A failed intraday rerun does not erase an earlier valid observation.
        prior_day = next((h for h in former.get("history", []) if h["date"] == today.isoformat()), None)
        history.append(prior_day if current is None and prior_day and prior_day.get("best_price") is not None else day)
        history.sort(key=lambda h: h["date"])
        all_prices = [money(h["best_price"]) for h in history if h.get("best_price") is not None]
        threshold = money(product.get("alert_drop_percent", "10"))
        met = current is not None and anchor is not None and current <= anchor * (1 - threshold / 100)
        was_met = former.get("alert_latched", False)
        # Missing observation is neither a crossing nor a reset.
        latched = was_met if current is None else met
        state = {
            "id": ident, "name": product["name"], "enabled": True,
            "currency": product["currency"], "identity": identity_signature(product),
            "anchor_price": amt(anchor) if anchor is not None else None,
            "anchor_mode": mode, "anchor_locked_at": former.get("anchor_locked_at") or (stamp if anchor is not None else None),
            "current_price": amt(current) if current is not None else None,
            "current_source": best["name"] if best else None,
            "change_percent": delta(current, anchor) if current is not None and anchor is not None else None,
            "period_low": amt(min(all_prices)) if all_prices else None,
            "period_high": amt(max(all_prices)) if all_prices else None,
            "history": history, "latest": day,
            "alert_drop_percent": amt(threshold), "alert_enabled": bool(product.get("alert_enabled", True)),
            "alert_met": met, "alert_latched": latched,
            "alert_pending": (former.get("alert_pending", False) if current is None else
                              (former.get("alert_pending", False) or not was_met) if met else False)
                             if product.get("alert_enabled", True) else False
        }
        output[ident] = state
        if state["alert_pending"] and met:
            alerts.append((state, best))
    if notify and alerts:
        token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
        if token and chat:
            for state, best in alerts:
                try:
                    telegram_send(token, chat,
                        f"OpenRadar｜价格达到降幅阈值\n{state['name']}\n"
                        f"锚点 {state['anchor_price']} {state['currency']}\n"
                        f"当前 {state['current_price']} {state['currency']} ({state['change_percent']}%)\n"
                        f"{best['name']}：{best['url']}\n以商品页及结算价为准。")
                    state["alert_pending"] = False
                except ProviderError as exc:
                    print(f"价格推送失败：{exc}")
    active = [item for item in output.values() if item.get("enabled")]
    print(f"价格跟踪：{len(active)} 个商品，{sum(item['current_price'] is not None for item in active)} 个有有效报价")
    return {"updated_at": stamp if active else previous.get("updated_at"),
            "items": list(output.values())}


def main():
    parser = argparse.ArgumentParser(description="OpenRadar 商品比价和价格锚点追踪")
    parser.add_argument("--config", type=Path, default=ROOT/"config/prices.json")
    parser.add_argument("--output", type=Path, default=ROOT/"docs/prices.json")
    parser.add_argument("--notify", action="store_true")
    args = parser.parse_args()
    try:
        config = load_json(args.config)
        previous = load_json(args.output) if args.output.exists() else {}
        write_json(args.output, track(config, previous, notify=args.notify))
    except (PriceError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"价格任务失败：{exc}\n")


if __name__ == "__main__":
    main()
