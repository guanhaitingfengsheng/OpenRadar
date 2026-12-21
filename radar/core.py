"""Deterministic checks and catalog maintenance."""
import hashlib
import re
from datetime import date, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from radar.review import audit, audit_record, is_expired, cutoff, OPPORTUNITIES

TYPES = {"直接免费", "审核试用", "完成任务赠送/返现", "免单抽奖", "免费样品", "不明确"}
CUES = re.compile(r"免费|免单|返现|返还|赠送|试用|申领|测评招募|评测招募|样品|free sample", re.I)
HARDWARE = re.compile(r"开发板|板卡|芯片|元器件|评估板|评估套件|MCU|STM32|单片机|评测板|模块|电路板|DigiKey|得捷|贸泽", re.I)


def canonical_url(raw):
    try:
        p = urlsplit(raw)
        if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
            return ""
        if p.hostname in {"localhost", "127.0.0.1"}:
            return ""
        params = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                  if not k.lower().startswith("utm_") and k.lower() not in {"fbclid", "gclid", "spm"}]
        return urlunsplit((p.scheme, p.netloc.lower(), p.path.rstrip("/") or "/", urlencode(sorted(params)), ""))
    except (ValueError, TypeError):
        return ""


def short(value, max_len=240):
    return " ".join(str(value or "").split())[:max_len]


def collect(raw, task):
    url = canonical_url(raw.get("url", ""))
    title = short(raw.get("title"))
    content = short(raw.get("content"), 3200)
    combined = f"{title} {content}"
    if not url or not title or not CUES.search(combined) or not HARDWARE.search(combined):
        return None
    return {"id": hashlib.sha256(url.encode()).hexdigest()[:20], "title": title,
            "url": url, "source": urlsplit(url).hostname,
            "task": task, "content": content}


def valid_deadline(value, evidence, source):
    """Accept only complete, valid dates literally appearing in cutoff evidence."""
    value = short(value, 20)
    evidence = short(evidence, 220)
    if not evidence or evidence not in source:
        return ""
    candidate,_=cutoff(evidence)
    return value if candidate and value==candidate else ""


def extract(item, ai, today, priority_keywords):
    source = f"{item['title']} {item['content']}"
    match = re.search(CUES, source)
    fallback = source[max(0, match.start()-40):match.end()+100] if match else ""
    evidence = short(ai.get("evidence"), 160) if isinstance(ai, dict) else ""
    verified = bool(evidence and evidence in source and CUES.search(evidence))
    fields=audit(source)
    # AI cutoff may supplement rules only when its verbatim evidence proves
    # the date. Explicit closure/expiry is evaluated independently of AI.
    if verified:
        proposed=valid_deadline(ai.get("deadline"),ai.get("deadline_evidence"),source)
        if proposed and proposed>fields["deadline"]:
            fields["deadline"]=proposed
            fields["deadline_evidence"]=short(ai.get("deadline_evidence"),220)
    if is_expired(fields,today):
        return None
    if isinstance(ai, dict) and ai.get("relevant") is False:
        return None
    deadline=fields["deadline"]
    kind = ai.get("kind") if verified else "不明确"
    kind = kind if isinstance(kind, str) and kind in TYPES else "不明确"
    conditions = short(ai.get("conditions")) if verified else "仅关键词命中，需查看活动原文"
    conditions_evidence=short(ai.get("conditions_evidence"),220) if verified else ""
    if conditions_evidence not in source: conditions_evidence=""
    hardware = short(ai.get("hardware"), 80) if verified else ""
    if hardware and hardware.casefold() not in source.casefold():
        hardware = ""
    tags = [word for word in priority_keywords if word.casefold() in source.casefold()]
    return {k: item[k] for k in ("id", "title", "url", "source", "task")} | {
        **fields, "kind": kind, "evidence": evidence if verified else short(fallback, 160),
        "conditions": conditions or "待核实", "conditions_evidence":conditions_evidence, "hardware": hardware, "tags": tags,
        "status": "可能开放" if deadline and verified else "待核实",
        "analysis": "AI摘要提取" if verified else "关键词候选",
        "priority": "高" if tags else "普通",
        "first_seen": today, "last_seen": today, "last_checked": today
    }


def merge(old, new, today, retention=120):
    items = {x["id"]: x.copy() for x in old}
    for record in new:
        key = record["id"]
        if record.get("discard"):
            items.pop(key, None)
            continue
        previous = items.get(key, {})
        record = record.copy()
        record["first_seen"] = previous.get("first_seen", today)
        if previous.get("notified"):
            record["notified"] = True
        items[key] = record
    cutoff = (date.fromisoformat(today) - timedelta(days=retention)).isoformat()
    rows = []
    for record in items.values():
        record=audit_record(record,today)
        if record is None:
            continue
        if record.get("last_seen", "") < cutoff:
            continue
        rows.append(record)
    return sorted(rows, key=lambda r: (r["status"] != "可能开放", OPPORTUNITIES.get(r.get("opportunity"),2), r["priority"] != "高",
                                       r.get("deadline") or "9999-99-99", r["title"]))
