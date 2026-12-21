"""Cloud recurrence policy. Calendar dates are evaluated in Beijing time."""
from datetime import datetime, timedelta, time
from radar.clock import zone

TZ=zone("Asia/Shanghai")
DEFAULT_SCHEDULE={"interval_days":3,"hour":9}
LEGACY_SCHEDULE={"interval_days":1,"hour":9}
SCHEDULE_VARIABLE="OPENRADAR_SCHEDULE_CRON"
MINUTE=17


def schedule_policy(tasks,legacy=False):
    raw=tasks.get("schedule")
    if raw is None and "schedule" not in tasks:
        return dict(LEGACY_SCHEDULE if legacy else DEFAULT_SCHEDULE)
    if not isinstance(raw,dict):
        raise ValueError("自动运行周期配置无效")
    interval=raw.get("interval_days")
    hour=raw.get("hour")
    if type(interval) is not int or not 0<=interval<=30 or type(hour) is not int or not 0<=hour<=23:
        raise ValueError("自动运行周期须为 0–30 天，运行小时须为 0–23；0 天为仅手动")
    return {"interval_days":interval,"hour":hour}


def cron_for(policy):
    # UTC is stable because China Standard Time does not use DST.
    return f"{MINUTE} {(policy['hour']-8)%24} * * *"


def routing_value(policy,enabled=True):
    return cron_for(policy) if enabled and policy["interval_days"] else "off"


def to_beijing(stamp):
    if not isinstance(stamp,str) or not stamp:
        return None
    try:
        value=datetime.fromisoformat(stamp.replace("Z","+00:00"))
        return value.replace(tzinfo=TZ) if value.tzinfo is None else value.astimezone(TZ)
    except (ValueError,TypeError,OverflowError):
        return None


def last_cloud_attempt(state):
    catalog=state.get("catalog") or {}
    prices=state.get("prices") or {}
    # Legacy state had no execution marker. Use last available results/failure.
    candidates=[to_beijing((catalog.get("schedule_state") or {}).get("last_attempt_at")),
                to_beijing(catalog.get("updated_at")),to_beijing((catalog.get("last_attempt") or {}).get("at")),
                to_beijing(prices.get("updated_at"))]
    dates=[t for t in candidates if t]
    return max(dates) if dates else None


def plan_slot(policy,state,now=None):
    """Estimated next eligible date/hour, not a real GitHub job reservation."""
    if not policy["interval_days"]:
        return None
    now=(now or datetime.now(TZ)).astimezone(TZ)
    previous=last_cloud_attempt(state)
    day=(previous.date()+timedelta(days=policy["interval_days"])) if previous else now.date()
    day=max(day,now.date())
    slot=datetime.combine(day,time(policy["hour"],MINUTE),TZ)
    # If today's planned time passed, a delayed run could still arrive; show
    # today's target and label it as waiting for a trigger in the UI.
    return slot


def decide(policy,state,event,scheduled_cron,now=None,enabled=True):
    """Fail closed for unknown or out-of-date scheduled events."""
    now=(now or datetime.now(TZ)).astimezone(TZ)
    if not enabled:
        return False,"云端监控已暂停。"
    if event=="workflow_dispatch":
        return True,"手动触发，不受自动周期限制。"
    if event!="schedule":
        return False,"不支持的触发方式，未开始采集。"
    if policy["interval_days"]==0:
        return False,"仅手动模式，跳过自动采集。"
    if scheduled_cron!=cron_for(policy):
        return False,"触发时间与已同步配置不一致，跳过自动采集。"
    previous=last_cloud_attempt(state)
    if previous and now.date() < previous.date()+timedelta(days=policy["interval_days"]):
        return False,"尚未到自定义周期，跳过采集、API 和邮件。"
    return True,"已到自动运行周期。"


def mark_attempt(state,now,event):
    marker={"last_attempt_at":now.astimezone(TZ).isoformat(timespec="seconds"),
            "trigger":"manual" if event=="workflow_dispatch" else "automatic"}
    return state | {"catalog":state["catalog"] | {"schedule_state":marker}}
