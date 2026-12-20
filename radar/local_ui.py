"""Loopback-only dashboard for Windows/macOS/Linux.

Cloud sync reads public catalog files. Manual scan runs against private local
configs and never sends notifications or writes into the public repository.
"""
import argparse
import json
import os
import secrets
import shutil
import threading
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from radar.main import load_json, write_json, run
from radar.prices import validate_config, track, PriceError
from radar.providers import ProviderError
from radar.settings import read_settings, visible_settings, update_settings, sync_settings, SettingsError
from radar.emailer import smtp_config, send_email, EmailError

ROOT = Path(__file__).resolve().parent.parent
CLOUD_BASE = "https://raw.githubusercontent.com/guanhaitingfengsheng/OpenRadar/main/docs/"
MAX_JSON = 12 * 1024 * 1024
ASSETS = {
    "control.html": "text/html; charset=utf-8", "index.html": "text/html; charset=utf-8",
    "price.html": "text/html; charset=utf-8", "style.css": "text/css; charset=utf-8",
    "app.js": "text/javascript; charset=utf-8", "price.js": "text/javascript; charset=utf-8",
    "control.js": "text/javascript; charset=utf-8", "local-nav.js": "text/javascript; charset=utf-8",
    "settings.html": "text/html; charset=utf-8", "settings.js": "text/javascript; charset=utf-8",
}
EMPTY = {"updated_at": None, "items": []}
LOCAL_KEYS = ("TAVILY_API_KEY", "OPENROUTER_API_KEY", "OPENROUTER_MODEL")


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


def fetch_public_catalog(name):
    if name not in ("catalog.json", "prices.json"):
        raise ValueError("非法目录")
    request = urllib.request.Request(CLOUD_BASE + name,
                                    headers={"User-Agent": "OpenRadarLocal/0.3", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            raw = response.read(MAX_JSON + 1)
        if len(raw) > MAX_JSON:
            raise ValueError("云端目录超出大小限制")
        value = json.loads(raw)
        if not isinstance(value, dict) or not isinstance(value.get("items"), list):
            raise ValueError("云端目录格式无效")
        if any(not isinstance(row, dict) or not isinstance(row.get("id"), str) for row in value["items"]):
            raise ValueError("云端记录格式无效")
        return value
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ValueError(f"云端同步失败：{type(exc).__name__}") from None


class LocalState:
    def __init__(self, directory, fetcher=fetch_public_catalog):
        self.directory = directory
        initialize(directory)
        self.fetcher = fetcher
        self.lock = threading.RLock()
        self.token = secrets.token_urlsafe(32)
        self.view = "cloud"
        self.running = False
        self.message = "就绪。可以同步云端结果，或在配置本地密钥后手动运行。"
        self.action = None

    def catalog(self, name):
        with self.lock:
            return load_json(self.directory / self.view / name)

    def status(self):
        with self.lock:
            try:
                keys = local_keys(self.directory / "local.env")
            except (OSError, UnicodeError, SettingsError):
                keys = {}
            activity, prices = self.catalog("catalog.json"), self.catalog("prices.json")
            return {"mode": self.view, "running": self.running, "message": self.message,
                    "action": self.action, "token": self.token,
                    "activity_updated": activity.get("updated_at"),
                    "prices_updated": prices.get("updated_at"),
                    "activity_count": len(activity.get("items", [])),
                    "price_count": sum(bool(item.get("enabled")) for item in prices.get("items", [])),
                    "local_search_configured": bool(keys.get("TAVILY_API_KEY")),
                    "local_ai_configured": bool(keys.get("OPENROUTER_API_KEY")),
                    "config_directory": str(self.directory)}

    def set_config(self, config):
        with self.lock:
            if self.running:
                raise ValueError("任务运行中，暂时不能修改配置")
            validate_config(config)
            write_json(self.directory / "prices_config.json", config)
            self.message = "本地价格配置已保存；不会修改 GitHub 云端配置。"

    def get_settings(self):
        with self.lock:
            return visible_settings(self.directory)

    def save_settings(self, data):
        with self.lock:
            if self.running:
                raise SettingsError("任务运行中，暂时不能修改设置")
            update_settings(self.directory, data.get("section"), data.get("changes"), data.get("clear", []))
            self.message = "参数已保存在本机；尚未同步 GitHub。"
            return visible_settings(self.directory)

    def set_view(self, mode):
        if mode not in ("local", "cloud"):
            raise ValueError("未知数据来源")
        with self.lock:
            self.view = mode

    def start(self, action):
        if action not in ("sync", "scan", "sync_search_settings", "sync_mail_settings", "test_mail"):
            raise ValueError("未知操作")
        with self.lock:
            if self.running:
                raise ValueError("已有任务运行中")
            self.running, self.action = True, action
            self.message = {
                "sync":"正在同步 GitHub 目录…", "scan":"正在运行本地监控…",
                "sync_search_settings":"正在同步搜索设置到 GitHub Secrets…",
                "sync_mail_settings":"正在同步邮件设置到 GitHub Secrets…",
                "test_mail":"正在发送用户主动请求的测试邮件…",
            }[action]
        threading.Thread(target=self._execute, args=(action,), daemon=True).start()

    def _execute(self, action):
        notes = []
        try:
            if action == "sync":
                # Read both before replacing the local cloud snapshot.
                catalog = self.fetcher("catalog.json")
                prices = self.fetcher("prices.json")
                with self.lock:
                    write_json(self.directory / "cloud/catalog.json", catalog)
                    write_json(self.directory / "cloud/prices.json", prices)
                    self.view = "cloud"
                notes.append("云端数据已同步。")
            elif action in ("sync_search_settings", "sync_mail_settings"):
                section = "search" if action == "sync_search_settings" else "mail"
                try:
                    names = sync_settings(section, read_settings(self.directory))
                    notes.append("GitHub 设置同步成功：" + "、".join(names) + "。空白密钥未删除云端值。")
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
                if keys["OPENROUTER_MODEL"]:
                    # Existing API client reads this variable; local server
                    # runs exactly one task at a time and no cloud job.
                    os.environ["OPENROUTER_MODEL"] = keys["OPENROUTER_MODEL"]
                if keys["TAVILY_API_KEY"]:
                    try:
                        data = run(load_json(self.directory/"tasks.json"),
                                   load_json(folder/"catalog.json"), keys["TAVILY_API_KEY"],
                                   keys["OPENROUTER_API_KEY"], notify=False)
                        write_json(folder/"catalog.json", data)
                        notes.append("活动搜索完成。")
                    except (ProviderError, ValueError, KeyError, OSError):
                        notes.append("活动搜索失败，保留原记录。")
                else:
                    notes.append("未配置本地 Tavily Key，跳过活动搜索。")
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
    parser.add_argument("--directory", type=Path, default=ROOT/"local_data")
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
