"""Loopback-only dashboard for Windows/macOS/Linux.

Cloud sync reads authenticated encrypted public state. Manual scan runs against private local
configs and never sends notifications or writes into the public repository.
"""
import argparse
import json
import os
import secrets
import shutil
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from datetime import datetime
from radar.clock import zone
from radar.review import review_policy, reviewed_items, passes_quota
from radar.schedule import schedule_policy, LEGACY_SCHEDULE, last_cloud_attempt, plan_slot
from urllib.parse import urlsplit

from radar.main import load_json, write_json, run
from radar.prices import validate_config, track, PriceError
from radar.providers import ProviderError, ProviderSession, search_error_hint
from radar.budget import BUDGET_FIELDS, MonthlyBudget, uses_deepseek, budget_summary, BudgetError
from radar.settings import read_settings, visible_settings, update_settings, SettingsError, gh_path
from radar.private_cloud import validate_tasks
from radar.github_login import login, identity, sync_all, dispatch, read_private_cloud
from radar.emailer import smtp_config, send_email, EmailError

ROOT = Path(__file__).resolve().parent.parent
MAX_JSON = 12 * 1024 * 1024
ASSETS = {
    "control.html": "text/html; charset=utf-8", "index.html": "text/html; charset=utf-8",
    "price.html": "text/html; charset=utf-8", "style.css": "text/css; charset=utf-8",
    "app.js": "text/javascript; charset=utf-8", "price.js": "text/javascript; charset=utf-8",
    "control.js": "text/javascript; charset=utf-8", "local-nav.js": "text/javascript; charset=utf-8",
    "settings.html": "text/html; charset=utf-8", "settings.js": "text/javascript; charset=utf-8",
    "monitor.html": "text/html; charset=utf-8", "monitor.js": "text/javascript; charset=utf-8",
}
EMPTY = {"updated_at": None, "items": []}
LOCAL_KEYS = ("TAVILY_API_KEY", "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "DEEPSEEK_API_KEY", "SEARCH_PROVIDER", "AI_PROVIDER", "DEEPSEEK_MODEL", "DEEPSEEK_FETCH_LIMIT", "DEEPSEEK_CLOUD_BUDGET", "DEEPSEEK_LOCAL_BUDGET")


def initialize(directory):
    directory.mkdir(parents=True, exist_ok=True)
    for name in ("tasks.json", "prices.json"):
        dest = directory / ("prices_config.json" if name == "prices.json" else name)
        if not dest.exists():
            shutil.copyfile(ROOT / "config" / name, dest)
    for mode in ("cloud", "local"):
        for name in ("catalog.json", "prices.json"):
            dest = directory / mode / name
            if not dest.exists():
                value = load_json(ROOT / "docs" / name) if mode == "cloud" else EMPTY
                write_json(dest, value)
    env_path = directory / "local.env"
    if not env_path.exists():
        env_path.write_text(
            "# 仅本机使用，严禁提交或分享。可选，不配置仍可同步云端数据。\n"
            "TAVILY_API_KEY=\nOPENROUTER_API_KEY=\nOPENROUTER_MODEL=openrouter/free\n",
            encoding="utf-8")


def local_keys(path):
    values = read_settings(path.parent)
    return {key: values.get(key, "") for key in LOCAL_KEYS}


class LocalState:
    def __init__(self, directory, fetcher=None):
        self.directory = directory
        initialize(directory)
        self.fetcher = fetcher or (lambda: read_private_cloud(self.directory))
        self.github_account = None
        self.cloud_control=load_json(directory/"cloud_control.json") if (directory/"cloud_control.json").exists() else {}
        self.cloud_enabled=self.cloud_control.get("enabled")
        self.lock = threading.RLock()
        self.token = secrets.token_urlsafe(32)
        self.view = "cloud"
        self.running = False
        self.message = "就绪。可以同步云端结果，或在配置本地密钥后手动运行。"
        self.action = None

    def catalog(self, name):
        with self.lock:
            value=load_json(self.directory / self.view / name)
            if name=="catalog.json":
                policy=review_policy(load_json(self.directory/"tasks.json"))
                today=datetime.now(zone("Asia/Shanghai")).date().isoformat()
                value=value | {"items":reviewed_items(value.get("items",[]),today),"review":policy}
            return value

    def status(self):
        with self.lock:
            try:
                keys = local_keys(self.directory / "local.env")
            except (OSError, UnicodeError, SettingsError):
                keys = {}
            activity, prices = self.catalog("catalog.json"), self.catalog("prices.json")
            visible=[r for r in activity.get("items",[]) if passes_quota(r,activity["review"])]
            provider=ProviderSession(keys)
            budget_keys={k:v for k,v in keys.items() if v}
            budgets={}
            for scope in ("cloud","local"):
                record=load_json(self.directory/scope/"catalog.json").get("budget")
                budgets[scope]=budget_summary(budget_keys,record,scope)
            desired=schedule_policy(load_json(self.directory/"tasks.json"))
            synced=self.cloud_control.get("schedule") or (LEGACY_SCHEDULE if self.cloud_enabled is not None else None)
            cloud_history={name:load_json(self.directory/"cloud"/(name+".json")) for name in ("catalog","prices")}
            last=last_cloud_attempt(cloud_history)
            now=datetime.now(zone("Asia/Shanghai"))
            slot=plan_slot(synced,cloud_history,now) if self.cloud_enabled and synced else None
            schedule={"local":desired,"synced":synced,"pending":synced!=desired,
                      "last":last.isoformat(timespec="minutes") if last else None,
                      "next":slot.isoformat(timespec="minutes") if slot else None,
                      "due":bool(slot and slot<=now)}
            return {"mode": self.view, "running": self.running, "message": self.message, "schedule":schedule,
                    "action": self.action, "token": self.token,
                    "activity_updated": activity.get("updated_at"),
                    "prices_updated": prices.get("updated_at"),
                    "activity_count": len(visible),
                    "price_count": sum(bool(item.get("enabled")) for item in prices.get("items", [])),
                    "local_search_configured": bool(provider.search_key),
                    "local_ai_configured": bool(provider.model_key), "search_provider":provider.search_provider,
                    "ai_provider":provider.ai_provider, "budgets":budgets, "usage":(activity.get("last_attempt") or activity.get("run") or {}).get("usage",{}),
                    "activity_attempt":activity.get("last_attempt"),
                    "activity_open_count":sum(r.get("status")=="可能开放" for r in visible),
                    "price_alert_count":sum(bool(r.get("enabled") and r.get("alert_met")) for r in prices.get("items",[])),
                    "configured_products":sum(bool(r.get("enabled")) for r in self.get_monitor()["prices"].get("products",[])),
                    "configured_queries":sum(len(t.get("queries",[])) for t in self.get_monitor()["tasks"].get("tasks",[]) if t.get("enabled",True)),
                    "config_directory": str(self.directory), "github_account": self.github_account,
                    "github_component": bool(gh_path()), "cloud_enabled": self.cloud_enabled}

    def set_config(self, config):
        with self.lock:
            if self.running:
                raise ValueError("任务运行中，暂时不能修改配置")
            validate_config(config)
            write_json(self.directory / "prices_config.json", config)
            self.message = "本地价格配置已保存；不会修改 GitHub 云端配置。"

    def get_monitor(self):
        with self.lock:
            tasks=load_json(self.directory/"tasks.json")
            return {"tasks":tasks | {"review":review_policy(tasks),"schedule":schedule_policy(tasks)},
                    "prices":load_json(self.directory/"prices_config.json")}

    def save_monitor(self,data):
        with self.lock:
            if self.running:
                raise SettingsError("任务运行中，暂时不能修改监控配置")
            validate_tasks(data["tasks"])
            validate_config(data["prices"])
            write_json(self.directory/"tasks.json",data["tasks"] | {"schedule":schedule_policy(data["tasks"])})
            write_json(self.directory/"prices_config.json",data["prices"])
            self.message="监控配置已保存本机，点击同步全部配置后才会更新云端。"
            return self.get_monitor()

    def get_settings(self):
        with self.lock:
            return visible_settings(self.directory)

    def save_settings(self, data):
        with self.lock:
            if self.running:
                raise SettingsError("任务运行中，暂时不能修改设置")
            try:
                update_settings(self.directory, data.get("section"), data.get("changes"), data.get("clear", []))
            except OSError:
                raise SettingsError("本地配置写入失败，请确认用户数据目录可写、未被其他实例占用") from None
            self.message = "参数已保存在本机；尚未同步 GitHub。"
            return visible_settings(self.directory)

    def set_view(self, mode):
        if mode not in ("local", "cloud"):
            raise ValueError("未知数据来源")
        with self.lock:
            self.view = mode

    def start(self, action):
        if action not in ("sync","scan","github_login","github_check","publish","publish_run","pause_cloud","cloud_run","test_mail"):
            raise ValueError("未知操作")
        with self.lock:
            if self.running:
                raise ValueError("已有任务运行中")
            self.running, self.action = True, action
            self.message = {
                "sync":"正在同步 GitHub 目录…", "scan":"正在运行本地监控…",
                "github_login":"正在连接 GitHub 官方登录，请在浏览器中完成授权。",
                "github_check":"正在验证 GitHub 账号与仓库权限…",
                "publish":"正在同步全部私密配置和自动运行周期…",
                "publish_run":"正在同步全部私密配置并启动首次云端监控…",
                "pause_cloud":"正在暂停云端自动监控…",
                "cloud_run":"正在请求 GitHub 立即运行监控…",
                "test_mail":"正在发送用户主动请求的测试邮件…",
            }[action]
        threading.Thread(target=self._execute, args=(action,), daemon=True).start()

    def _execute(self, action):
        notes = []
        try:
            if action == "sync":
                # Read both before replacing the local cloud snapshot.
                private = self.fetcher()
                catalog = private["catalog"]
                prices = private["prices"]
                with self.lock:
                    write_json(self.directory / "cloud/catalog.json", catalog)
                    write_json(self.directory / "cloud/prices.json", prices)
                    self.view = "cloud"
                notes.append("云端密文已下载并在本机解密，目录已更新。")
                if (catalog.get("last_attempt") or {}).get("status")=="failed":
                    notes.append("最近一次云端搜索失败："+catalog["last_attempt"]["message"])
                elif not catalog.get("updated_at"):
                    notes.append("尚无成功的云端活动搜索结果；请检查 GitHub 运行记录。")
            elif action in ("github_login","github_check"):
                try:
                    account = login() if action=="github_login" else identity()
                    with self.lock:
                        self.github_account=account
                    notes.append("GitHub 已登录："+account+"，目标仓库权限验证通过。")
                except SettingsError as exc:
                    with self.lock:
                        self.github_account=None
                    notes.append(str(exc))
            elif action in ("publish","publish_run","pause_cloud"):
                try:
                    account=identity()
                    enabled=action!="pause_cloud"
                    sync_all(self.directory,enabled)
                    with self.lock:
                        self.github_account=account
                        self.cloud_enabled=enabled
                        policy=schedule_policy(load_json(self.directory/"tasks.json"))
                        self.cloud_control={"enabled":enabled,"schedule":policy}
                        write_json(self.directory/"cloud_control.json",self.cloud_control)
                    notes.append("私密配置和运行周期已同步；"+("云端自动监控已开启。" if policy["interval_days"] else "仅允许手动运行。") if enabled else "私密配置已同步；云端监控已暂停。")
                    if action=="publish_run":
                        dispatch()
                        notes.append("已请求 GitHub 执行首次任务，稍后可同步加密结果。")
                except SettingsError as exc:
                    if "运行时间路由同步失败" in str(exc):
                        with self.lock:
                            self.cloud_enabled=None
                            self.cloud_control={}
                            write_json(self.directory/"cloud_control.json",{})
                    notes.append(str(exc))
            elif action == "cloud_run":
                try:
                    identity()
                    dispatch()
                    notes.append("已请求 GitHub 执行云端监控，稍后可同步结果。")
                except SettingsError as exc:
                    notes.append(str(exc))
            elif action == "test_mail":
                try:
                    conf = smtp_config(read_settings(self.directory))
                    send_email(conf, "OpenRadar｜测试邮件", "已从 OpenRadar 本地设置页面主动发送测试邮件。\n此邮件不代表发现新活动或真实商品降价。")
                    notes.append("测试邮件已被 SMTP 接受，请查收（不保证最终投递）。")
                except (SettingsError, EmailError) as exc:
                    notes.append(str(exc))
            else:
                keys = local_keys(self.directory / "local.env")
                folder = self.directory / "local"
                provider=ProviderSession(keys)
                tasks=load_json(self.directory/"tasks.json")
                if provider.search_key and any(t.get("enabled",True) and t.get("queries") for t in tasks["tasks"]):
                    old=load_json(folder/"catalog.json")
                    old_budget=old.get("budget")
                    data=old
                    budget=None
                    try:
                        budget=MonthlyBudget(keys,old_budget,"local") if uses_deepseek(keys) else None
                        provider.budget=budget
                        if budget and budget.allowance>0:
                            with self.lock: write_json(folder/"catalog.json",old | {"budget":budget.checkpoint()})
                        data=provider.execute(run,tasks,old,notify=False)
                        notes.append("活动搜索完成。")
                    except BudgetError as exc:
                        notes.append(str(exc))
                    except (ProviderError,ValueError,KeyError,OSError) as exc:
                        hint=search_error_hint(exc,provider.search_provider)
                        notes.append("活动搜索失败，保留原记录。"+hint)
                        data=old | {"last_attempt":{"at":datetime.now(zone("Asia/Shanghai")).isoformat(timespec="minutes"),
                            "status":"failed","message":hint,"usage":dict(provider.usage)}}
                    finally:
                        if budget:
                            data=data | {"budget":budget.final()}
                            if budget.blocked: notes.append("DeepSeek 月度估算预算不足，部分请求已跳过。")
                        elif old_budget is not None:
                            data=data | {"budget":old_budget}
                        with self.lock: write_json(folder/"catalog.json",data)
                else:
                    notes.append("未配置所选搜索服务商或无启用搜索任务，跳过活动搜索。")
                try:
                    data = track(load_json(self.directory/"prices_config.json"),
                                 load_json(folder/"prices.json"), notify=False)
                    write_json(folder/"prices.json", data)
                    active = [r for r in data["items"] if r.get("enabled")]
                    valid = sum(r.get("current_price") is not None for r in active)
                    notes.append(f"价格采集完成：{valid}/{len(active)} 个商品有有效报价。")
                except (PriceError, ValueError, KeyError, OSError):
                    notes.append("价格采集失败，请检查配置；保留原记录。")
                with self.lock:
                    self.view = "local"
                notes.append("本地运行不发送邮件或 Telegram。")
        except SettingsError as exc:
            notes.append(str(exc))
        except (OSError, ValueError, KeyError, TypeError):
            notes.append("任务失败，原目录未被本次失败的网络请求覆盖。")
        finally:
            with self.lock:
                self.running = False
                self.message = " ".join(notes) or "任务结束。请检查数据。"


def create_server(state, port=8765):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            # No request body/config/credential printing.
            return

        def trusted_host(self):
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def answer(self, status, payload, mime="application/json; charset=utf-8"):
            if not isinstance(payload, bytes):
                payload = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            if not self.trusted_host():
                return self.answer(403, {"error": "仅允许本机回环地址"})
            path = urlsplit(self.path).path.lstrip("/")
            try:
                if path == "api/status":
                    return self.answer(200, state.status())
                if path == "api/config":
                    return self.answer(200, load_json(state.directory/"prices_config.json"))
                if path == "api/monitor":
                    if self.headers.get("X-OpenRadar-Token") != state.token:
                        return self.answer(403, {"error":"无效本地监控配置请求"})
                    return self.answer(200, state.get_monitor())
                if path == "api/settings":
                    if self.headers.get("X-OpenRadar-Token") != state.token:
                        return self.answer(403, {"error":"无效本地设置请求"})
                    return self.answer(200, state.get_settings())
                if path in ("catalog.json", "prices.json"):
                    return self.answer(200, state.catalog(path))
                name = path or "control.html"
                if name in ASSETS:
                    return self.answer(200, (ROOT/"docs"/name).read_bytes(), ASSETS[name])
                self.answer(404, {"error": "未找到"})
            except (ValueError, OSError, KeyError, TypeError):
                self.answer(500, {"error": "读取失败"})

        def do_POST(self):
            origin = f"http://127.0.0.1:{self.server.server_port}"
            if (not self.trusted_host() or self.headers.get("Origin") != origin
                    or self.headers.get("X-OpenRadar-Token") != state.token
                    or not self.headers.get("Content-Type", "").startswith("application/json")):
                return self.answer(403, {"error": "无效本地请求"})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 1 <= size <= 512_000:
                    raise ValueError("请求大小无效")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("请求格式无效")
                path = urlsplit(self.path).path
                if path == "/api/action":
                    state.start(data.get("action"))
                elif path == "/api/view":
                    state.set_view(data.get("mode"))
                elif path == "/api/config":
                    state.set_config(data)
                elif path == "/api/settings":
                    return self.answer(200, state.save_settings(data))
                elif path == "/api/monitor":
                    return self.answer(200, state.save_monitor(data))
                else:
                    return self.answer(404, {"error": "未知操作"})
                self.answer(200, state.status())
            except SettingsError as exc:
                self.answer(400, {"error": str(exc)})
            except (ValueError, KeyError, TypeError, OSError):
                self.answer(400, {"error": "操作失败：配置不合法或已有任务运行"})
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description="OpenRadar 本地控制面板")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    default_dir=(Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "OpenRadar") if getattr(sys,"frozen",False) else ROOT/"local_data"
    parser.add_argument("--directory", type=Path, default=default_dir)
    args = parser.parse_args()
    state = LocalState(args.directory.resolve())
    try:
        server = create_server(state, args.port)
    except OSError:
        parser.exit(1, "无法监听端口。请关闭已运行的实例，或使用 --port 8766。\n")
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"OpenRadar 已启动：{url}\n关闭此窗口或 Ctrl+C 即停止本地服务。", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("OpenRadar 已停止。")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
