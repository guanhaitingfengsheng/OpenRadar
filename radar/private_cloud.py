"""Encrypted cloud monitoring. Only encrypted state is committed to GitHub."""
import json
import os
import re
import sys
import tempfile
import subprocess
from datetime import datetime
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from radar.clock import zone
from radar.main import ROOT, run
from radar.prices import track, validate_config, PriceError
from radar.emailer import smtp_config, notify, EmailError
from radar.settings import DEFAULTS, FIELDS, INTERNAL_FIELDS, V06_FIELDS, validate, SettingsError
from radar.providers import ProviderError, ProviderSession, search_error_hint
from radar.budget import BUDGET_FIELDS, MonthlyBudget, uses_deepseek
from radar.review import review_policy
from radar.schedule import schedule_policy, decide, mark_attempt

SECRET_NAME = "OPENRADAR_PRIVATE_CONFIG"
STATE_PATH = "state/cloud.enc"
EMPTY_STATE = {"catalog": {"updated_at": None, "items": []},
               "prices": {"updated_at": None, "items": []},
               "email": {}}
MAX_SECRET = 44_000
MAX_STATE = 12 * 1024 * 1024


def encode_json(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def validate_tasks(config):
    try:
        if config["timezone"] != "Asia/Shanghai":
            raise ValueError
        review_policy(config)
        schedule_policy(config)
        opts = config["search"]
        for key, lo, hi in (("max_queries",1,6),("max_results",1,8),
                            ("max_classifications",0,16),("recheck_days",1,30),
                            ("retention_days",1,120)):
            v=opts[key]
            if type(v) is not int or not lo<=v<=hi:
                raise ValueError
        if opts["time_range"] not in ("month","week","day","year"):
            raise ValueError
        tasks=config["tasks"]
        if not isinstance(tasks,list) or len(tasks)>12:
            raise ValueError
        total=0
        for task in tasks:
            if not isinstance(task["name"],str) or not task["name"].strip() or len(task["name"])>120:
                raise ValueError
            if not isinstance(task.get("enabled",True),bool) or not isinstance(task["queries"],list):
                raise ValueError
            for q in task["queries"]:
                if not isinstance(q,str) or not q.strip() or len(q)>600:
                    raise ValueError
            if task.get("enabled",True):
                total+=len(task["queries"])
        if total>opts["max_queries"]:
            raise ValueError
        keywords=config["priority_keywords"]
        if not isinstance(keywords,list) or len(keywords)>50 or any(not isinstance(k,str) or len(k)>80 for k in keywords):
            raise ValueError
    except (ValueError,KeyError,TypeError):
        raise SettingsError("搜索配置不合法：检查自动运行周期、名额筛选和搜索词（最多6条）、结果数（最多8个）、AI候选（最多16条）。") from None
    return config


def validate_bundle(bundle):
    if bundle.get("version") != 1 or not isinstance(bundle.get("enabled"),bool):
        raise SettingsError("云端配置格式不支持")
    settings=bundle["settings"]
    allowed=FIELDS-INTERNAL_FIELDS
    if not isinstance(settings,dict) or not (allowed-V06_FIELDS-BUDGET_FIELDS)<=set(settings)<=allowed:
        raise SettingsError("云端参数不完整")
    # Existing v0.5 secrets stay usable; new fields default to prior providers.
    settings={k:settings.get(k,DEFAULTS[k]) for k in allowed}
    bundle=bundle | {"settings":settings}
    validate(settings)
    validate_tasks(bundle["tasks"])
    validate_config(bundle["prices"])
    if bundle["prices"].get("timezone")!="Asia/Shanghai":
        raise SettingsError("云端价格配置需使用北京时间")
    try:
        Fernet(bundle["state_key"].encode("ascii"))
    except (ValueError,TypeError,AttributeError):
        raise SettingsError("云端状态加密密钥不合法") from None
    if settings["ENABLE_EMAIL"]=="true":
        try: smtp_config(settings)
        except EmailError as error: raise SettingsError(str(error)) from None
    return bundle


def make_bundle(settings,tasks,prices,key,enabled=True):
    bundle={"version":1,"enabled":bool(enabled),
            "settings":{k:settings.get(k,DEFAULTS[k]) for k in FIELDS-INTERNAL_FIELDS},
            "tasks":tasks | {"schedule":schedule_policy(tasks)},"prices":prices,"state_key":key}
    validate_bundle(bundle)
    raw=encode_json(bundle)
    if len(raw)>MAX_SECRET:
        raise SettingsError("监控配置超过 GitHub Secret 安全大小上限，请缩减搜索或商品设置")
    return raw.decode("utf-8")


def encrypt_state(state,key):
    raw=encode_json(state)
    if len(raw)>MAX_STATE//2:
        raise SettingsError("加密目录过大，已保留旧数据；请缩减历史留存")
    return Fernet(key.encode("ascii")).encrypt(raw)


def decrypt_state(cipher,key):
    try:
        if not isinstance(cipher,bytes) or len(cipher)>MAX_STATE:
            raise ValueError
        state=json.loads(Fernet(key.encode("ascii")).decrypt(cipher))
        if set(state)!={"catalog","prices","email"}:
            raise ValueError
        for name in ("catalog","prices"):
            if not isinstance(state[name].get("items"),list):
                raise ValueError
        if not isinstance(state["email"],dict):
            raise ValueError
        return state
    except (InvalidToken,ValueError,TypeError,AttributeError,KeyError):
        raise SettingsError("云端密文无法解密或完整性校验失败；不会覆盖旧历史。请使用原本机设置。") from None


def run_private(bundle,previous,searcher=run,tracker=track,notifier=notify,now=None,reserve_hook=None):
    """Memory-only configs and data. No unencrypted state is written to repo."""
    bundle=validate_bundle(bundle)
    settings=bundle["settings"]
    if not bundle["enabled"]:
        print("云端监控已暂停；跳过采集和邮件。")
        return previous,False
    now=now or datetime.now(zone("Asia/Shanghai"))
    today=now.date().isoformat()
    state=dict(previous)
    activity_fresh=price_fresh=False
    provider=ProviderSession(settings)
    old_budget=previous["catalog"].get("budget")
    if provider.search_key and any(t.get("enabled",True) and t["queries"] for t in bundle["tasks"]["tasks"]):
        budget=MonthlyBudget(settings,old_budget,"cloud",now) if uses_deepseek(settings) else None
        provider.budget=budget
        # Persist an encrypted reservation before any paid network request.
        # An interrupted runner leaves the reservation charged, never starts
        # a second run with an apparently unspent budget.
        if budget and budget.allowance>0 and reserve_hook:
            reserve_hook(previous | {"catalog":previous["catalog"] | {"budget":budget.checkpoint()}})
        try:
            state["catalog"]=provider.execute(searcher,bundle["tasks"],previous["catalog"],notify=False,now=now)
            activity_fresh=True
        except (ProviderError,ValueError,KeyError,OSError) as exc:
            hint=search_error_hint(exc,provider.search_provider)
            state["catalog"]=previous["catalog"] | {"last_attempt":{
                "at":now.isoformat(timespec="minutes"),"status":"failed","message":hint,
                "usage":dict(provider.usage)}}
            print("活动搜索失败，保留旧目录。"+hint)
        finally:
            if budget:
                state["catalog"]=state["catalog"] | {"budget":budget.final()}
                if budget.blocked: print("DeepSeek 月预算不足，已跳过部分请求。")
            elif old_budget is not None:
                state["catalog"]=state["catalog"] | {"budget":old_budget}
    if any(p.get("enabled") for p in bundle["prices"]["products"]):
        try:
            state["prices"]=tracker(bundle["prices"],previous["prices"],now=now,notify=False)
            price_fresh=True
        except (PriceError,ValueError,KeyError,OSError):
            print("价格采集失败，保留旧目录。")
    else:
        # Deactivate removed/disabled trackers without scraping; retain history.
        state["prices"]=tracker(bundle["prices"],previous["prices"],now=now,notify=False)
    if (activity_fresh or price_fresh) and settings["ENABLE_EMAIL"]=="true":
        try:
            state["email"],a,p=notifier(state["catalog"],state["prices"],previous["email"],smtp_config(settings),
                today,activity_fresh,price_fresh,settings["EMAIL_INCLUDE_UNVERIFIED"]=="true")
            print(f"邮件提醒：{a} 条活动、{p} 件降价。")
        except EmailError:
            print("邮件发送失败；保留未发送状态。")
    return state,state!=previous


def write_encrypted(path,state,key):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,temp=tempfile.mkstemp(dir=path.parent,prefix=".encrypted-")
    try:
        with os.fdopen(fd,"wb") as handle: handle.write(encrypt_state(state,key))
        os.replace(temp,path)
    finally:
        if os.path.exists(temp): os.unlink(temp)


def reserve_cloud(path,state,key,message="chore: reserve encrypted monitoring budget"):
    # Workflow concurrency serializes cloud runs. A push must complete before
    # any DeepSeek request; if the branch changed, fail closed.
    if os.environ.get("GITHUB_ACTIONS")!="true":
        raise SettingsError("预算预留仅在 GitHub Actions 云端任务中执行")
    write_encrypted(path,state,key)
    commands=[
        ["git","add","--",STATE_PATH],
        ["git","-c","user.name=github-actions[bot]","-c","user.email=41898282+github-actions[bot]@users.noreply.github.com",
         "commit","-m",message],
        ["git","push"],
    ]
    try:
        for command in commands:
            subprocess.run(command,cwd=ROOT,check=True,timeout=60,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    except (OSError,subprocess.SubprocessError):
        raise SettingsError("云端运行记录保存失败，已阻止 API 请求") from None


def main():
    secret=os.environ.get(SECRET_NAME,"")
    if not secret:
        print("尚未从本地软件同步私密配置，未运行。")
        return
    try:
        bundle=validate_bundle(json.loads(secret))
        path=ROOT/STATE_PATH
        old=decrypt_state(path.read_bytes(),bundle["state_key"]) if path.exists() else EMPTY_STATE
        now=datetime.now(zone("Asia/Shanghai"))
        event=os.environ.get("GITHUB_EVENT_NAME","")
        scheduled_cron=os.environ.get("OPENRADAR_TRIGGER_CRON","")
        policy=schedule_policy(bundle["tasks"],legacy=True)
        allowed,reason=decide(policy,old,event,scheduled_cron,now,bundle["enabled"])
        print(reason)
        if not allowed:
            return
        prepared=mark_attempt(old,now,event)
        # An interrupted/failed run still counts as an attempt; do not repeat
        # paid requests just because there was no successful catalog update.
        reserve_cloud(path,prepared,bundle["state_key"],"chore: record encrypted monitoring attempt")
        reserved=False
        def checkpoint(state):
            nonlocal reserved
            reserve_cloud(path,state,bundle["state_key"])
            reserved=True
        updated,changed=run_private(bundle,prepared,now=now,reserve_hook=checkpoint)
        updated=updated | {"catalog":updated["catalog"] | {"schedule_state":prepared["catalog"]["schedule_state"]}}
        if changed or reserved:
            write_encrypted(path,updated,bundle["state_key"])
            print("加密状态已更新。")
        else: print("没有需要写入的状态。")
    except (SettingsError,PriceError,ValueError,KeyError,TypeError,OSError):
        # Structured secrets are not reliably masked individually. Never print
        # exception contents or raw provider/SMTP responses in the cloud job.
        print("私密监控配置或加密状态无效，已停止并保留原状态。",file=sys.stderr)
        sys.exit(1)


if __name__=="__main__":main()
