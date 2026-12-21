"""Search, classify, deduplicate, and update a static dashboard."""
import argparse
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from radar.clock import zone

from radar.core import collect, extract, merge
from radar.review import audit, is_expired, review_policy, reviewed_items, passes_quota, REVIEW_VERSION
from radar.providers import ProviderError, classify, search, telegram_send

ROOT = Path(__file__).resolve().parent.parent


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def run(config, catalog, search_key, model_key="", notify=False,
        now=None, search_fn=search, classify_fn=classify, enrich_fn=None):
    now = now or datetime.now(zone(config["timezone"]))
    today = now.date().isoformat()
    options = config["search"]
    tasks = [(t["name"], q) for t in config["tasks"] if t.get("enabled", True)
             for q in t["queries"]][:options["max_queries"]]
    policy=review_policy(config)
    existing = {r["id"]: r for r in reviewed_items(catalog.get("items", []),today)}
    candidates = {}
    successes = 0
    last_error = None
    for task, query in tasks:
        try:
            results = search_fn(query, search_key, options["max_results"], options["time_range"])
        except ProviderError as exc:
            print(f"搜索失败：{exc}")
            last_error=exc
            if exc.terminal:
                break  # Authentication/permissions/billing: do not repeat.
            continue
        successes += 1
        for result in results:
            item = collect(result, task)
            if item and (item["id"] not in candidates or
                         len(item["content"]) > len(candidates[item["id"]]["content"])):
                candidates[item["id"]] = item
    if not successes:
        if last_error is not None:
            raise last_error
        raise ProviderError("无启用任务；已保留原目录")
    recheck = (now.date() - timedelta(days=options["recheck_days"])).isoformat()
    pending = []
    updates = []
    removed=0
    for item in candidates.values():
        old = existing.get(item["id"])
        fields=audit(item["title"]+" "+item["content"])
        if is_expired(fields,today):
            updates.append({"id":item["id"],"discard":True});removed+=1
            continue
        if old and old.get("review_version")==REVIEW_VERSION and old.get("status")=="可能开放" and old.get("last_checked", "") > recheck:
            # Recheck newly supplied evidence immediately, even inside cache.
            changed=any(fields.get(k) and fields[k]!=old.get(k) for k in ("deadline","quota_evidence","opportunity_evidence"))
            if changed:
                pending.append(item)
            else:
                updates.append(old | {"last_seen": today})
        else:
            pending.append(item)
    pending.sort(key=lambda i: (not any(k.casefold() in (i["title"]+i["content"]).casefold()
                                         for k in config["priority_keywords"]), i["id"]))
    cap = min(options["max_classifications"], 16)
    if enrich_fn:
        pending = [enrich_fn(item) if passes_quota(audit(item["title"]+" "+item["content"]),policy) else item for item in pending]
    reviewed=[]
    for item in pending:
        fields=audit(item["title"]+" "+item["content"])
        if is_expired(fields,today):
            updates.append({"id":item["id"],"discard":True});removed+=1
        else:
            reviewed.append(item)
    pending=reviewed
    # Reserve limited AI slots for activities meeting the chosen quota;
    # still retain low-slot candidates for manual inspection.
    pending.sort(key=lambda i:not passes_quota(audit(i["title"]+" "+i["content"]),policy))
    ai = {}
    ai_errors = 0
    ai_pending=[i for i in pending if passes_quota(audit(i["title"]+" "+i["content"]),policy)]
    if model_key:
        for offset in range(0, min(len(ai_pending), cap), 4):
            batch = [{"id": i["id"], "title": i["title"], "content": i["content"]}
                     for i in ai_pending[offset:min(offset+4, cap)]]
            try:
                ai.update(classify_fn(batch, model_key, today))
            except ProviderError as exc:
                print(f"AI 提取失败，保留关键词候选：{exc}")
                ai_errors += 1
                if exc.terminal: break
    for item in pending:
        old = existing.get(item["id"])
        result = extract(item, ai.get(item["id"]), today, config["priority_keywords"])
        # Do not overwrite an older AI-reviewed result simply because a
        # provider failed, or a candidate exceeded this run's budget.
        if item["id"] not in ai and old and old.get("analysis") == "AI摘要提取" and result:
            # Preserve previous AI review, but explicit newly observed facts
            # must not be ignored. Never erase older evidence due to absence.
            facts={k:result[k] for k in ("deadline","deadline_evidence","quota","quota_min","quota_max","quota_unlimited","quota_evidence","opportunity","opportunity_reason","opportunity_evidence") if k in result}
            if not facts.get("deadline"):
                facts.pop("deadline",None);facts.pop("deadline_evidence",None)
            if not facts.get("quota_evidence"):
                for k in ("quota","quota_min","quota_max","quota_unlimited","quota_evidence"):facts.pop(k,None)
            if not facts.get("opportunity_evidence"):
                for k in ("opportunity","opportunity_reason","opportunity_evidence"):facts.pop(k,None)
            updates.append(old | facts | {"last_seen": today})
            continue
        if result:
            updates.append(result)
        else:
            updates.append({"id": item["id"], "discard": True});removed+=1
    rows = merge(list(existing.values()), updates, today, options["retention_days"])
    eligible=[r for r in rows if passes_quota(r,policy)]
    new_open = [r for r in eligible if r["id"] not in existing and r["status"] == "可能开放"]
    print(f"搜索 {successes}/{len(tasks)}，候选 {len(candidates)}，新增可能开放 {len(new_open)}")
    if notify:
        token, chat_id = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
        unsent = [r for r in eligible if r["status"] == "可能开放" and not r.get("notified")]
        if token and chat_id and unsent:
            message = "OpenRadar｜新发现活动（请核实原文）\n\n" + "\n\n".join(
                f"{r['title']}\n申请截止：{r['deadline']}\n{r['url']}" for r in unsent[:8])
            try:
                telegram_send(token, chat_id, message[:4000])
                # Only mark records included in the delivered text.
                for row in unsent[:8]:
                    if row["url"] in message[:4000]:
                        row["notified"] = True
            except ProviderError as exc:
                print(f"推送失败，下次重试：{exc}")
    return {
        "updated_at": now.isoformat(timespec="minutes"), "items": rows, "review":policy,
        "run": {"queries": len(tasks), "successful_queries": successes,
                "candidates": len(candidates), "new_open": len(new_open), "removed":removed, "quota_filtered":len(rows)-len(eligible),
                "ai_enabled": bool(model_key), "ai_errors": ai_errors}
    }


def main():
    parser = argparse.ArgumentParser(description="OpenRadar 硬件活动监控")
    parser.add_argument("--config", type=Path, default=ROOT/"config/tasks.json")
    parser.add_argument("--catalog", type=Path, default=ROOT/"docs/catalog.json")
    parser.add_argument("--notify", action="store_true")
    args = parser.parse_args()
    key = os.environ.get("TAVILY_API_KEY", "")
    if not key:
        parser.error("缺少 TAVILY_API_KEY；请配置环境变量或 GitHub Actions Secret。")
    try:
        result = run(load_json(args.config), load_json(args.catalog) if args.catalog.exists() else {},
                     key, os.environ.get("OPENROUTER_API_KEY", ""), notify=args.notify)
        write_json(args.catalog, result)
    except ProviderError as exc:
        parser.exit(1, f"运行失败：{exc}\n")


if __name__ == "__main__":
    main()
