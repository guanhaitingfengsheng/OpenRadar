"""Conservative DeepSeek RMB monthly budget, in integer micro-yuan.

Official public tariff snapshot (2026-12-21), peak rates. This is an estimate,
not a provider-side account spending limit. An interrupted request retains its
reservation; an interrupted cloud run retains the persisted run reservation.
"""
import json
import re
from datetime import datetime
from decimal import Decimal, ROUND_CEILING
from radar.clock import zone

MICRO = 1_000_000
SEARCH_COST = 5_000  # 0.005 CNY
# Micro-yuan per token, peak cache-hit, cache-miss, output; documented RMB rates.
PRICES = {
    "deepseek-flash": (Decimal("0.04"), Decimal("2"), Decimal("8")),
    "deepseek-v4-pro": (Decimal("0.30"), Decimal("9"), Decimal("27")),
}
PRICE_DATE = "2026-12-21"
DEFAULT_CLOUD = "5.00"
DEFAULT_LOCAL = "1.00"
BUDGET_FIELDS = {"DEEPSEEK_CLOUD_BUDGET", "DEEPSEEK_LOCAL_BUDGET"}


class BudgetError(ValueError):
    pass


def parse_budget(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:0|[1-9]\d{0,3})(?:\.\d{1,2})?", value):
        raise BudgetError("DeepSeek 月预算请输入 0–1000 元（最多两位小数）")
    amount = Decimal(value)
    if not 0 <= amount <= 1000:
        raise BudgetError("DeepSeek 月预算请输入 0–1000 元")
    return int(amount * MICRO)


def month_key(now=None):
    return (now or datetime.now(zone("Asia/Shanghai"))).strftime("%Y-%m")


def yuan(micros):
    return f"{Decimal(micros)/MICRO:.4f}"


def model_cost(model, prompt_tokens, completion_tokens, cache_hit=0):
    hit, miss, out = PRICES[model]
    n = max(0, min(cache_hit, prompt_tokens))
    return int((n * hit + (prompt_tokens - n)*miss + completion_tokens*out).to_integral_value(rounding=ROUND_CEILING))


def estimate_payload(payload):
    # UTF-8 byte count with framing margin, all input treated as cache-miss,
    # max_tokens as output bound. It is deliberately conservative, but the
    # provider may use a different tokenizer/accounting overhead.
    tokens = len(json.dumps(payload["messages"], ensure_ascii=False).encode("utf-8")) + 512
    return model_cost(payload["model"], tokens, int(payload["max_tokens"]))


def response_cost(payload, response):
    counts = response.get("usage")
    if not isinstance(counts,dict):
        return None
    p, c, h = counts.get("prompt_tokens"), counts.get("completion_tokens"), counts.get("prompt_cache_hit_tokens",0)
    if any(type(n) is not int or not 0<=n<=10**8 for n in (p,c,h)) or h>p:
        return None
    return model_cost(payload["model"],p,c,h)


def uses_deepseek(settings):
    return bool(settings.get("DEEPSEEK_API_KEY") and
                (settings.get("SEARCH_PROVIDER")=="deepseek" or settings.get("AI_PROVIDER")=="deepseek"))


def run_ceiling(settings):
    # Covers six searches, six optional fetches, four bounded batches.
    if not uses_deepseek(settings):
        return 0
    cost=SEARCH_COST*(6 if settings.get("SEARCH_PROVIDER")=="deepseek" else 0)
    cost+=SEARCH_COST*int(settings.get("DEEPSEEK_FETCH_LIMIT","0") or "0")
    if settings.get("AI_PROVIDER")=="deepseek":
        cost+=4*model_cost(settings.get("DEEPSEEK_MODEL","deepseek-flash"), 100_000,3500)
    return cost


def prior_spend(record, month):
    if record is None: return 0
    if not isinstance(record,dict) or not re.fullmatch(r"20\d{2}-\d{2}",str(record.get("month",""))):
        raise BudgetError("预算记录格式损坏，已阻止调用")
    spent=record.get("spent_micros")
    if type(spent) is not int or not 0<=spent<=10**12:
        raise BudgetError("预算记录格式损坏，已阻止调用")
    # Refuse unexpected backward clock rather than resetting same funds.
    if record["month"]>month:
        raise BudgetError("系统月份早于预算记录，已阻止调用")
    return spent if record["month"]==month else 0


class MonthlyBudget:
    def __init__(self, settings, record, scope, now=None):
        self.month=month_key(now)
        self.scope=scope
        key="DEEPSEEK_CLOUD_BUDGET" if scope=="cloud" else "DEEPSEEK_LOCAL_BUDGET"
        self.limit=parse_budget(settings.get(key,DEFAULT_CLOUD if scope=="cloud" else DEFAULT_LOCAL))
        self.prior=prior_spend(record,self.month)
        self.allowance=min(max(0,self.limit-self.prior),run_ceiling(settings))
        self.used=0
        self.blocked=0

    def reserve(self,amount):
        if self.used+amount>self.allowance:
            self.blocked+=1
            raise BudgetError("DeepSeek 月度估算预算不足，已跳过请求")
        self.used+=amount

    def settle(self,reserved,actual):
        # No usage metadata/failed response: keep conservative reservation.
        if actual is not None:
            self.used+=actual-reserved

    def checkpoint(self):
        return {"month":self.month,"spent_micros":self.prior+self.allowance,
                "limit_micros":self.limit,"reserved":True,"blocked":0,
                "last_run_micros":self.allowance,"price_date":PRICE_DATE}

    def final(self):
        return {"month":self.month,"spent_micros":self.prior+self.used,
                "limit_micros":self.limit,"reserved":False,"blocked":self.blocked,
                "last_run_micros":self.used,"price_date":PRICE_DATE}


def budget_summary(settings, record, scope, now=None):
    try:
        month=month_key(now)
        key="DEEPSEEK_CLOUD_BUDGET" if scope=="cloud" else "DEEPSEEK_LOCAL_BUDGET"
        limit=parse_budget(settings.get(key,DEFAULT_CLOUD if scope=="cloud" else DEFAULT_LOCAL))
        spent=prior_spend(record,month)
        return {"month":month,"spent":yuan(spent),"limit":yuan(limit),"remaining":yuan(max(0,limit-spent)),
                "known":record is not None,"blocked":(record or {}).get("blocked",0) if (record or {}).get("month")==month else 0,
                "reserved":bool(record and record.get("month")==month and record.get("reserved")),
                "observed_limit":yuan(record["limit_micros"]) if record and type(record.get("limit_micros")) is int else None}
    except BudgetError:
        return {"error":"预算记录或配置无效，禁止调用 DeepSeek"}
