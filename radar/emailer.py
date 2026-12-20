"""Independent SMTP digest channel; no credentials or recipient in public state."""
import argparse
import os
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from radar.clock import zone

from radar.main import load_json, write_json

ROOT = Path(__file__).resolve().parent.parent


class EmailError(RuntimeError):
    pass


def smtp_config(env=None):
    env = os.environ if env is None else env
    names = ("SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_TO")
    if any(not env.get(name) for name in names):
        raise EmailError("SMTP 配置不完整；未发送任何邮件")
    mode = env.get("SMTP_SECURITY", "ssl").lower()
    try:
        port = int(env.get("SMTP_PORT", "465" if mode == "ssl" else "587"))
    except ValueError:
        raise EmailError("SMTP 端口不合法") from None
    if (mode, port) not in (("ssl", 465), ("starttls", 587)):
        raise EmailError("仅支持 SSL 465 或 STARTTLS 587")
    sender, recipient = env.get("SMTP_FROM") or env["SMTP_USERNAME"], env["SMTP_TO"]
    if any(any(c in value for c in "\r\n,;<>") or "@" not in value or " " in value
           for value in (sender, recipient)):
        raise EmailError("发件人与收件人须为单一邮箱地址")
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
    try:
        client = (smtplib.SMTP_SSL(config["host"], config["port"], timeout=25, context=ctx)
                  if config["mode"] == "ssl" else smtplib.SMTP(config["host"], config["port"], timeout=25))
        with client:
            if config["mode"] == "starttls":
                client.ehlo()
                client.starttls(context=ctx)
                client.ehlo()
            client.login(config["username"], config["password"])
            if client.send_message(message):
                raise EmailError("SMTP 拒绝收件人")
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        # Do not log recipient, username, host response, or credential.
        raise EmailError(f"SMTP 发送失败：{type(exc).__name__}") from None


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
        for activity in catalog.get("items", []):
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
