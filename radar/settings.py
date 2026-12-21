"""Private local settings; explicit GitHub Secrets/Variables synchronization."""
import base64
import ctypes
import json
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

from radar.emailer import smtp_config, EmailError, smtp_readiness
from radar.budget import BUDGET_FIELDS, DEFAULT_CLOUD, DEFAULT_LOCAL, parse_budget, BudgetError

REPO = "guanhaitingfengsheng/OpenRadar"
SECRET_FIELDS = ("TAVILY_API_KEY", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "SMTP_HOST", "SMTP_USERNAME",
                 "SMTP_PASSWORD", "SMTP_TO", "SMTP_FROM")
MASKED_FIELDS = ("TAVILY_API_KEY", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "SMTP_PASSWORD")
VARIABLE_FIELDS = ("DEEPSEEK_CLOUD_BUDGET", "DEEPSEEK_LOCAL_BUDGET", "SEARCH_PROVIDER", "AI_PROVIDER", "DEEPSEEK_MODEL", "DEEPSEEK_FETCH_LIMIT", "OPENROUTER_MODEL", "SMTP_SECURITY", "SMTP_PORT", "ENABLE_EMAIL",
                   "EMAIL_INCLUDE_UNVERIFIED")
INTERNAL_FIELDS = {"RADAR_STATE_KEY"}
FIELDS = set(SECRET_FIELDS + VARIABLE_FIELDS) | INTERNAL_FIELDS
DEFAULTS = {key: "" for key in SECRET_FIELDS} | {
    "DEEPSEEK_CLOUD_BUDGET": DEFAULT_CLOUD, "DEEPSEEK_LOCAL_BUDGET": DEFAULT_LOCAL,
    "SEARCH_PROVIDER": "tavily", "AI_PROVIDER": "openrouter", "DEEPSEEK_MODEL": "deepseek-flash", "DEEPSEEK_FETCH_LIMIT": "0",
    "OPENROUTER_MODEL": "openrouter/free", "SMTP_SECURITY": "ssl", "SMTP_PORT": "465",
    "ENABLE_EMAIL": "false", "EMAIL_INCLUDE_UNVERIFIED": "false", "RADAR_STATE_KEY": ""
}
SEARCH_FIELDS = {"TAVILY_API_KEY", "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "DEEPSEEK_API_KEY", "SEARCH_PROVIDER", "AI_PROVIDER", "DEEPSEEK_MODEL", "DEEPSEEK_FETCH_LIMIT"} | BUDGET_FIELDS
V06_FIELDS = {"DEEPSEEK_API_KEY", "SEARCH_PROVIDER", "AI_PROVIDER", "DEEPSEEK_MODEL", "DEEPSEEK_FETCH_LIMIT"}
MAIL_FIELDS = FIELDS - SEARCH_FIELDS - INTERNAL_FIELDS


class SettingsError(ValueError):
    pass


def _dpapi(data, decrypt=False):
    """Windows current-user Data Protection API; no plaintext fallback."""
    if os.name != "nt":
        raise SettingsError("Windows DPAPI 数据必须在原本的 Windows 用户下读取")
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]

    if not data:
        raise SettingsError("本地凭据数据为空")
    source = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    incoming = DATA_BLOB(len(data), ctypes.cast(source, ctypes.POINTER(ctypes.c_ubyte)))
    outgoing = DATA_BLOB()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if decrypt:
        func = crypt.CryptUnprotectData
        func.argtypes = [ctypes.POINTER(DATA_BLOB), ctypes.POINTER(wintypes.LPWSTR),
                         ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
                         wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
    else:
        func = crypt.CryptProtectData
        func.argtypes = [ctypes.POINTER(DATA_BLOB), wintypes.LPCWSTR,
                         ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
                         wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
    func.restype = wintypes.BOOL
    # CRYPTPROTECT_UI_FORBIDDEN: never show an unexpected credential prompt.
    if not func(ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(outgoing)):
        raise SettingsError("Windows DPAPI 无法处理本地凭据（不会回退为明文）")
    try:
        return ctypes.string_at(outgoing.pbData, outgoing.cbData)
    finally:
        kernel.LocalFree(ctypes.cast(outgoing.pbData, ctypes.c_void_p))


def legacy_values(path):
    values = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip() in FIELDS:
                values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def read_settings(directory):
    directory = Path(directory)
    values = DEFAULTS | legacy_values(directory/"local.env")
    values.update({key: os.environ[key] for key in FIELDS if key in os.environ})
    path = directory/"settings.local.json"
    if path.exists():
        try:
            outer = json.loads(path.read_text(encoding="utf-8"))
            if outer.get("format") == "windows-dpapi":
                raw = _dpapi(base64.b64decode(outer["ciphertext"], validate=True), decrypt=True)
                local = json.loads(raw)
            elif outer.get("format") == "private-file":
                if os.name == "nt":
                    # Existing data moved from Unix may be read and re-saved
                    # using DPAPI; UI displays the plaintext migration notice.
                    pass
                local = outer["values"]
            else:
                raise ValueError
            if not isinstance(local, dict) or any(key not in FIELDS or not isinstance(value, str)
                                                for key, value in local.items()):
                raise ValueError
            values.update(local)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            raise SettingsError("本地设置无法读取，请检查原用户权限及凭据文件") from None
    return values


def _write_private(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
    try:
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temp, path)
        if os.name != "nt":
            os.chmod(path, 0o600)
    finally:
        if temp.exists():
            temp.unlink()


def save_values(directory, values):
    path = Path(directory)/"settings.local.json"
    if os.name == "nt":
        raw = json.dumps(values, ensure_ascii=False).encode()
        data = {"format":"windows-dpapi", "ciphertext":base64.b64encode(_dpapi(raw)).decode("ascii")}
    else:
        data = {"format":"private-file", "values":values}
    _write_private(path, data)


def validate(values):
    if any(not isinstance(v, str) or len(v) > 4096 or "\r" in v or "\n" in v
           or "\0" in v for v in values.values()):
        raise SettingsError("设置包含无效字符或超长内容")
    for field in BUDGET_FIELDS:
        try: parse_budget(values.get(field,DEFAULTS[field]))
        except BudgetError as exc: raise SettingsError(str(exc)) from None
    if values.get("SEARCH_PROVIDER", "tavily") not in ("tavily","deepseek"):
        raise SettingsError("请选择有效搜索服务商")
    if values.get("AI_PROVIDER", "openrouter") not in ("off","openrouter","deepseek"):
        raise SettingsError("请选择有效 AI 服务商")
    if values.get("DEEPSEEK_MODEL", "deepseek-flash") not in ("deepseek-flash","deepseek-v4-pro"):
        raise SettingsError("请选择支持的 DeepSeek 模型")
    if values.get("DEEPSEEK_FETCH_LIMIT","0") not in tuple(str(n) for n in range(7)):
        raise SettingsError("DeepSeek 网页抓取上限须为 0–6")
    if values["OPENROUTER_MODEL"] != "openrouter/free" and not values["OPENROUTER_MODEL"].endswith(":free"):
        raise SettingsError("仅允许免费 OpenRouter 模型或 openrouter/free")
    if (values["SMTP_SECURITY"], values["SMTP_PORT"]) not in (("ssl","465"),("starttls","587")):
        raise SettingsError("SSL 使用端口 465；STARTTLS 使用端口 587")
    for key in ("ENABLE_EMAIL","EMAIL_INCLUDE_UNVERIFIED"):
        if values[key] not in ("true", "false"):
            raise SettingsError("开关值不合法")
    host = values["SMTP_HOST"]
    if host and any(c in host for c in "/:@ "):
        raise SettingsError("SMTP_HOST 仅填写服务商主机名")
    for key in ("SMTP_FROM","SMTP_TO"):
        val = values[key]
        if val and ("@" not in val or any(c in val for c in " ,;<>")):
            raise SettingsError(("接收提醒邮箱" if key=="SMTP_TO" else "发件地址")+"格式无效，请填写单个完整邮箱地址")
    return values


def update_settings(directory, section, changes, clear):
    allowed = SEARCH_FIELDS if section == "search" else MAIL_FIELDS if section == "mail" else None
    if allowed is None or not isinstance(changes, dict) or not isinstance(clear,list):
        raise SettingsError("无法识别设置类别")
    if any(key not in allowed or not isinstance(value,str) for key,value in changes.items()):
        raise SettingsError("设置字段无效")
    if any(not isinstance(key,str) or key not in allowed or key not in MASKED_FIELDS for key in clear):
        raise SettingsError("清空字段无效")
    current = read_settings(directory)
    for key,value in changes.items():
        if key in MASKED_FIELDS and not value.strip():
            continue  # blank means unchanged, never overwrite masked credential.
        current[key] = value.strip()
    for key in clear:
        current[key] = ""
    validate(current)
    save_values(directory,current)
    return current


def visible_settings(directory):
    values = read_settings(directory)
    return {
        "values": {key: value for key,value in values.items() if key not in MASKED_FIELDS and key not in INTERNAL_FIELDS},
        "present": {key: bool(values.get(key)) for key in MASKED_FIELDS},
        "storage": "Windows DPAPI（当前用户加密）" if os.name == "nt" else "本地权限文件（0600，非加密）",
        "mail": smtp_readiness(values),
        "legacy_file": any(legacy_values(Path(directory)/"local.env").get(k) for k in SECRET_FIELDS),
        "gh_installed": bool(gh_path()),
        "repository": REPO,
    }


def gh_path():
    # Windows desktop bundle includes the official GitHub CLI distribution.
    bundle = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    binary = bundle / "bin" / ("gh.exe" if os.name == "nt" else "gh")
    if binary.is_file():
        return str(binary)
    return shutil.which("gh")


def _gh(arguments, value=None, timeout=35):
    executable = gh_path()
    if not executable:
        raise SettingsError("未安装 GitHub CLI（gh），请先安装并在终端登录")
    command = [executable, *arguments]
    try:
        response = subprocess.run(command, input=value, text=True, encoding="utf-8",
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise SettingsError("GitHub CLI 执行失败或超时") from None
    return response.returncode == 0


def sync_settings(section, values, invoke=_gh):
    """Push exclusively to the fixed repo, using stdin for secrets.

    A deliberately separate action per section prevents a search-only change
    from disabling mail. Blank local secrets do not delete cloud secrets.
    Mail is disabled before updating credentials and enabled only at the end.
    """
    validate(values)
    if section not in ("search","mail"):
        raise SettingsError("未知同步类别")
    if section == "mail" and values["ENABLE_EMAIL"] == "true":
        try:
            smtp_config(values)
        except EmailError as exc:
            raise SettingsError(str(exc)) from None
    if not invoke(["auth","status","--hostname","github.com"]):
        raise SettingsError("GitHub CLI 未登录或令牌不可用；请在终端执行 gh auth login --hostname github.com --web")
    names = []
    def set_field(kind, key, value):
        args = [kind, "set", key, "--repo", "github.com/"+REPO]
        if kind == "secret":
            args.extend(["--app","actions"])
        if not invoke(args, value):
            completed = "、".join(names) or "无"
            raise SettingsError(f"同步 {key} 失败；此前已成功：{completed}。请检查 GitHub CLI 权限后重试。")
        names.append(key)
    if section == "search":
        for key in ("TAVILY_API_KEY","OPENROUTER_API_KEY"):
            if values[key]:
                set_field("secret",key,values[key])
        set_field("variable","OPENROUTER_MODEL",values["OPENROUTER_MODEL"])
    else:
        # Avoid enabling a partially configured SMTP account. If interrupted,
        # mail remains disabled until the user successfully retries.
        set_field("variable","ENABLE_EMAIL","false")
        for key in ("SMTP_HOST","SMTP_USERNAME","SMTP_PASSWORD","SMTP_TO","SMTP_FROM"):
            value = values[key] or (values["SMTP_USERNAME"] if key=="SMTP_FROM" else "")
            if value:
                set_field("secret",key,value)
        for key in ("SMTP_SECURITY","SMTP_PORT","EMAIL_INCLUDE_UNVERIFIED"):
            set_field("variable",key,values[key])
        if values["ENABLE_EMAIL"] == "true":
            set_field("variable","ENABLE_EMAIL","true")
    return names
