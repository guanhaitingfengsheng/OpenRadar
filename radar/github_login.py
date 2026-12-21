"""Official GitHub CLI login and private configuration publication."""
import json
import os
import re
import subprocess
import urllib.request
import urllib.error
from pathlib import Path

from cryptography.fernet import Fernet
from radar.main import load_json
from radar.providers import ProviderSession
from radar.settings import REPO, SettingsError, gh_path, _gh, read_settings, save_values
from radar.private_cloud import SECRET_NAME, STATE_PATH, MAX_STATE, make_bundle, decrypt_state
from radar.schedule import schedule_policy, routing_value, SCHEDULE_VARIABLE

TARGET="github.com/"+REPO
RAW="https://raw.githubusercontent.com/"+REPO+"/main/"+STATE_PATH


def query(args):
    """Only call metadata endpoints; never request or surface access tokens."""
    executable=gh_path()
    if not executable:
        raise SettingsError("未找到 GitHub 登录组件。请使用 Windows EXE 发行包或安装官方 GitHub CLI。")
    try:
        result=subprocess.run([executable,*args],text=True,encoding="utf-8",
                              stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                              timeout=25,check=False)
        if result.returncode:
            raise SettingsError("GitHub 操作未获授权或网络失败，请检查登录和仓库权限。")
        return json.loads(result.stdout)
    except (OSError,subprocess.TimeoutExpired,ValueError):
        raise SettingsError("GitHub 连接失败，请检查网络或重新登录。") from None


def identity():
    info=query(["api","--hostname","github.com","user"])
    login=info.get("login") if isinstance(info,dict) else None
    if not isinstance(login,str) or not re.fullmatch(r"[a-zA-Z0-9-]{1,39}",login):
        raise SettingsError("无法确认 GitHub 登录账号")
    repo=query(["api","--hostname","github.com","repos/"+REPO])
    if not repo.get("permissions",{}).get("admin"):
        raise SettingsError("此 GitHub 账号无目标仓库管理员权限；无法设置 Actions Secrets。")
    return login


def login():
    # Use the official CLI's browser/device approval. Never ask for or read
    # GitHub credentials/one-time codes in the application.
    try:
        return identity()
    except SettingsError:
        pass
    executable=gh_path()
    if not executable:
        raise SettingsError("缺少 GitHub 登录组件，请下载 Windows EXE 发行包。")
    kwargs={"creationflags":subprocess.CREATE_NEW_CONSOLE} if os.name=="nt" else {}
    try:
        process=subprocess.Popen([executable,"auth","login","--hostname","github.com","--web",
                                  "--clipboard","--git-protocol","https","--skip-ssh-key"],**kwargs)
        result=process.wait(timeout=600)
        if result!=0:
            raise SettingsError("GitHub 登录未完成。可重新点击登录。")
    except subprocess.TimeoutExpired:
        process.terminate()
        raise SettingsError("GitHub 登录超时。可重新点击登录。") from None
    except OSError:
        raise SettingsError("无法打开官方 GitHub 登录流程。") from None
    return identity()


def fetch_cipher_cli():
    """Use the already authenticated official CLI and GitHub Contents API.

    The output is only the ciphertext. Never print stderr or the login token.
    This route works independently of raw.githubusercontent.com.
    """
    executable=gh_path()
    if not executable:
        raise SettingsError("GitHub CLI 不可用")
    try:
        result=subprocess.run([executable,"api","--hostname","github.com","-H",
            "Accept: application/vnd.github.raw+json",
            "repos/"+REPO+"/contents/"+STATE_PATH+"?ref=main"],
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=25,check=False)
    except (OSError,subprocess.TimeoutExpired):
        raise SettingsError("GitHub API 连接失败") from None
    if result.returncode or not result.stdout:
        raise SettingsError("GitHub API 无法读取加密结果")
    if len(result.stdout)>MAX_STATE:
        raise SettingsError("云端密文超过大小上限")
    return result.stdout


def fetch_cipher_raw():
    req=urllib.request.Request(RAW,headers={"User-Agent":"OpenRadar/0.7.1","Cache-Control":"no-cache"})
    try:
        with urllib.request.urlopen(req,timeout=25) as response:
            payload=response.read(MAX_STATE+1)
        if len(payload)>MAX_STATE:
            raise SettingsError("云端密文超过大小上限")
        return payload
    except urllib.error.HTTPError as exc:
        if exc.code==404:
            raise SettingsError("云端尚无加密结果。请先同步配置并运行一次云端任务。") from None
        raise SettingsError("读取云端加密结果失败") from None
    except OSError:
        raise SettingsError("GitHub Raw 连接失败") from None


def fetch_cipher():
    # Official API first (same network/login path as configuration sync),
    # public Raw as a TLS-verified fallback. Never bypass decryption.
    try:
        return fetch_cipher_cli()
    except SettingsError:
        try:
            return fetch_cipher_raw()
        except SettingsError as exc:
            if "尚无加密结果" in str(exc):
                raise
            raise SettingsError("GitHub API 与 Raw 下载均失败。请在概览检查登录及 GitHub 网络；已保留本地历史。") from None


def read_private_cloud(directory,fetcher=fetch_cipher):
    values=read_settings(directory)
    if not values["RADAR_STATE_KEY"]:
        raise SettingsError("本机尚无云端解密密钥；请先同步配置或恢复原本机设置。")
    return decrypt_state(fetcher(),values["RADAR_STATE_KEY"])


def sync_all(directory,enabled=True,query_fn=query,invoke=_gh,fetcher=fetch_cipher):
    directory=Path(directory)
    settings=read_settings(directory)
    existing=query_fn(["secret","list","--repo",TARGET,"--app","actions","--json","name"])
    files=query_fn(["api","--hostname","github.com","repos/"+REPO+"/contents/state"])
    cloud_exists=any(row.get("name")=="cloud.enc" for row in files)
    secret_exists=any(row.get("name")==SECRET_NAME for row in existing)
    key=settings["RADAR_STATE_KEY"]
    if not key:
        if cloud_exists or secret_exists:
            raise SettingsError("检测到已有云端私密配置或历史，但当前电脑没有原解密密钥。为避免丢失历史，请恢复原本机设置。")
        key=Fernet.generate_key().decode("ascii")
        settings["RADAR_STATE_KEY"]=key
    elif cloud_exists:
        decrypt_state(fetcher(),key)  # do not overwrite key for existing history
    task_config=load_json(directory/"tasks.json")
    bundle=make_bundle(settings,task_config,load_json(directory/"prices_config.json"),key,enabled)
    provider=ProviderSession(settings)
    tasks=load_json(directory/"tasks.json")["tasks"]
    products=load_json(directory/"prices_config.json")["products"]
    has_tasks=any(t.get("enabled",True) and t.get("queries") for t in tasks)
    if enabled and has_tasks and not provider.search_key:
        raise SettingsError("启用了活动搜索，请填写所选搜索服务商的 API Key；仅比价时可关闭全部搜索任务。")
    if enabled and not has_tasks and not any(p.get("enabled") for p in products):
        raise SettingsError("请启用至少一项搜索任务或价格追踪商品。")
    # Persist key before upload. If network fails, reusing it is safe.
    save_values(directory,settings)
    if not invoke(["secret","set",SECRET_NAME,"--repo",TARGET,"--app","actions"],bundle):
        raise SettingsError("GitHub 私密配置同步失败；密钥已安全保存在本机，可重试。")
    # Only the non-sensitive cron selector is a GitHub Actions variable.
    # Secret is written first; Python checks the triggering cron against the
    # secret, so a failed routing update cannot run at an unintended time.
    if not invoke(["variable","set",SCHEDULE_VARIABLE,"--repo",TARGET],routing_value(schedule_policy(task_config),enabled)):
        raise SettingsError("私密配置已同步，但运行时间路由同步失败。请检查 GitHub 权限并重试；不匹配的定时触发将跳过。")
    return True


def dispatch(invoke=_gh):
    if not invoke(["workflow","run","radar.yml","--ref","main","--repo",TARGET]):
        raise SettingsError("无法启动云端任务，请检查 GitHub Actions 权限。")
