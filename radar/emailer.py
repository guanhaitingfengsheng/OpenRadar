"""Independent SMTP digest channel; no credentials or recipient in public state."""
import argparse
import os
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from radar.clock import zone
from radar.review import review_policy, reviewed_items, quota_label

from radar.main import load_json, write_json

ROOT = Path(__file__).resolve().parent.parent


class EmailError(RuntimeError):
    pass


SMTP_LABELS = {"SMTP_HOST":"SMTP 服务器", "SMTP_USERNAME":"发件邮箱账号",
               "SMTP_PASSWORD":"SMTP 授权码", "SMTP_TO":"接收提醒邮箱"}

def smtp_readiness(env):
    missing=[label for key,label in SMTP_LABELS.items() if not str(env.get(key,"")).strip()]
    try:
        smtp_config(env)
        error=""
    except EmailError as exc:
        error=str(exc)
    return {"ready":not error,"missing":missing,"error":error,
            "present":{key:bool(str(env.get(key,"")).strip()) for key in SMTP_LABELS}}

def smtp_config(env=None):
    env = os.environ if env is None else env
    missing=[label for key,label in SMTP_LABELS.items() if not str(env.get(key,"")).strip()]
    if missing:
        raise EmailError("缺少："+ "、".join(missing)+"；未发送邮件")
    mode = env.get("SMTP_SECURITY", "ssl").lower()
    try:
        port = int(env.get("SMTP_PORT", "465" if mode == "ssl" else "587"))
    except ValueError:
        raise EmailError("SMTP 端口不合法") from None
    if (mode, port) not in (("ssl", 465), ("starttls", 587)):
        raise EmailError("仅支持 SSL 465 或 STARTTLS 587")
    sender, recipient = env.get("SMTP_FROM") or env["SMTP_USERNAME"], env["SMTP_TO"]
    for label,value in (("发件地址",sender),("接收提醒邮箱",recipient)):
        if any(c in value for c in "\r\n,;<> ") or "@" not in value:
            raise EmailError(label+"格式无效；请填写完整邮箱地址")
    if any(c in env["SMTP_HOST"] for c in "/:@\r\n "):
        raise EmailError("SMTP_HOST 必须为主机名")
    return {"host": env["SMTP_HOST"], "port": port, "mode": mode,
            "username": env["SMTP_USERNAME"], "password": env["SMTP_PASSWORD"],
            "sender": sender, "recipient": recipient}


def send_email(config, subject, body):
    message = EmailMessage()
    message["From"] = config["sender"]
    message["To"] = config["recipient"]
    message["Subject"] = subject
    message.set_content(body)
    ctx = ssl.create_default_context()
    phase="连接 SMTP 服务器 / TLS"
    try:
        client = (smtplib.SMTP_SSL(config["host"], config["port"], timeout=25, context=ctx)
                  if config["mode"] == "ssl" else smtplib.SMTP(config["host"], config["port"], timeout=25))
        with client:
            if config["mode"] == "starttls":
                phase="STARTTLS 加密握手"
                client.ehlo()
                client.starttls(context=ctx)
                client.ehlo()
            phase="SMTP 身份认证"
            client.login(config["username"], config["password"])
            phase="邮件投递"
            if client.send_message(message):
                raise EmailError("邮件投递失败：服务器拒绝收件人")
            phase="结束 SMTP 会话"
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        if isinstance(exc,smtplib.SMTPAuthenticationError):
            hint="授权码、发件账号不匹配，或邮箱服务未授权 SMTP"
        elif isinstance(exc,ssl.SSLError):
            hint="TLS 握手不通过，请检查 SSL 465 / STARTTLS 587 与证书"
        elif isinstance(exc,(TimeoutError,smtplib.SMTPServerDisconnected)):
            hint="连接超时或断开，请检查网络、服务器及端口"
        elif isinstance(exc,smtplib.SMTPRecipientsRefused):
            hint="服务器拒绝收件邮箱，请核对地址"
        elif isinstance(exc,smtplib.SMTPSenderRefused):
            hint="服务器拒绝发件地址，请留空或使用发件账号"
        elif isinstance(exc,OSError):
            hint="网络连接或域名解析失败，请检查服务器和本机网络"
        else:
            hint="SMTP 服务拒绝本次操作，请检查邮箱服务设置"
        code=getattr(exc,"smtp_code",None)
        safe_code=f" {code}" if type(code) is int and 100<=code<=599 else ""
        # Never expose server response (could include user data), account or key.
        raise EmailError(f"{phase}失败：{hint}（{type(exc).__name__}{safe_code}）") from None


def fresh_day(stamp, today):
    return isinstance(stamp, str) and stamp[:10] == today


def notify(catalog, prices, state, config, today, activity_fresh=False,
           price_fresh=False, include_unverified=False, sender=send_email):
    """One digest per run. Only latch alerts after SMTP accepts the message."""
    seen = dict(state.get("sent_activity_ids", {}))
    latched = dict(state.get("price_latched", {}))
    activities = []
    lowered = []
    if activity_fresh and fresh_day(catalog.get("updated_at"), today):
        for activity in reviewed_items(catalog.get("items", []),today,review_policy(catalog),filtered=True):
            if (activity.get("last_seen") != today or activity["id"] in seen
                    or activity.get("deadline") and activity["deadline"] < today):
                continue
            if activity.get("status") == "可能开放" or (
                    include_unverified and activity.get("status") == "待核实"):
                activities.append(activity)
    if price_fresh and fresh_day(prices.get("updated_at"), today):
        for item in prices.get("items", []):
            if not item.get("enabled") or not item.get("alert_enabled", True):
                continue
            if item.get("current_price") is None or not fresh_day(item.get("latest", {}).get("observed_at"), today):
                # Acquisition failure neither triggers nor rearms.
                continue
            if not item.get("alert_met"):
                latched.pop(item["id"], None)
            elif not latched.get(item["id"]):
                lowered.append(item)
    # Bound digest length. Unsent findings are not marked and can be selected
    # again on the next successful search if still present.
    activities = activities[:25]
    lowered = lowered[:12]
    if activities or lowered:
        sections = ["OpenRadar 自动监控报告", f"日期：{today}（北京时间）"]
        if activities:
            sections.append(f"新发现活动（{len(activities)} 条）")
            for item in activities:
                sections.append(
                    f"{item['title']}｜{item.get('status','待核实')}\n"
                    f"申请截止：{item.get('deadline') or '待核实'}\n"
                    f"名额：{quota_label(item)}｜申请机会：{item.get('opportunity','待评估')}（条件评估，非真实概率）\n"
                    f"{item.get('conditions','待核实')}\n{item['url']}")
        if lowered:
            sections.append(f"达到降价阈值（{len(lowered)} 件）")
            for item in lowered:
                best = next((s for s in item.get("latest", {}).get("offers", [])
                             if s.get("id") == item["latest"].get("best_source_id")), {})
                currency = item["currency"]
                sections.append(
                    f"{item['name']}\n锚点：{item['anchor_price']} {currency}\n"
                    f"本次最低：{item['current_price']} {currency} ({item['change_percent']}%)\n"
                    f"阈值：下降 {item['alert_drop_percent']}%\n"
                    f"{item.get('current_source') or ''} {best.get('url','')}")
        sections.append("活动条件、库存及最终结算价格请核实原文。此服务不会自动申请或购买。")
        sender(config, f"OpenRadar｜{len(activities)} 条新活动 · {len(lowered)} 件降价", "\n\n".join(sections))
        for item in activities:
            seen[item["id"]] = today
        for item in lowered:
            latched[item["id"]] = True
    return {"sent_activity_ids": seen, "price_latched": latched,
            "last_sent_at": datetime.now(timezone.utc).isoformat(timespec="seconds")
                            if activities or lowered else state.get("last_sent_at")}, len(activities), len(lowered)


def main():
    parser = argparse.ArgumentParser(description="OpenRadar 邮件提醒（仅成功刷新后的新活动/降价）")
    parser.add_argument("--catalog", type=Path, default=ROOT/"docs/catalog.json")
    parser.add_argument("--prices", type=Path, default=ROOT/"docs/prices.json")
    parser.add_argument("--state", type=Path, default=ROOT/"state/email.json")
    parser.add_argument("--activity-fresh", action="store_true")
    parser.add_argument("--price-fresh", action="store_true")
    parser.add_argument("--include-unverified", action="store_true")
    args = parser.parse_args()
    if not args.activity_fresh and not args.price_fresh:
        print("没有成功刷新，跳过邮件")
        return
    try:
        conf = smtp_config()
        state = load_json(args.state) if args.state.exists() else {}
        today = datetime.now(zone("Asia/Shanghai")).date().isoformat()
        updated, a, p = notify(load_json(args.catalog), load_json(args.prices), state, conf,
                               today, args.activity_fresh, args.price_fresh, args.include_unverified)
        write_json(args.state, updated)
        print(f"邮件通知：{a} 条活动，{p} 件降价")
    except EmailError as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
