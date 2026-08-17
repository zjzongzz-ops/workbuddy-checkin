#!/usr/bin/env python3
"""
WorkBuddy 每日积分自动签到脚本
纯标准库，零依赖

功能:
  1. 每日签到领取积分（Buddy加油站）
  2. 自动发送一条对话（满足"8月连续登录"活动的"完成一次对话"要求）

用法:
  python checkin.py          # 自动从本地 auth 文件读取凭据并执行
  python checkin.py --skip-chat  # 只签到，不发送对话

也可部署到 GitHub Actions 云端定时执行（电脑关机也能签到）
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

API_BASE = "https://www.codebuddy.cn"
CHAT_API = "https://copilot.tencent.com/v2/chat/completions"
DAILY_CHECKIN_URL = f"{API_BASE}/v2/billing/meter/daily-checkin"
CHECKIN_ACTIVITY_STATUS_URL = f"{API_BASE}/v2/billing/meter/checkin-activity-status"
TIMEOUT = 60

# 对话用的模型 - deepseek-v4-flash 是最便宜的快速模型
CHAT_MODEL = os.environ.get("WORKBUDDY_CHAT_MODEL", "deepseek-v4-flash")
CHAT_MESSAGE = os.environ.get("WORKBUDDY_CHAT_MESSAGE", "你好，请回复 OK 两个字")

# WorkBuddy 桌面端本地 auth 文件路径
AUTH_FILE_PATHS = {
    "win32": Path(os.environ.get("LOCALAPPDATA", ""))
    / "CodeBuddyExtension/Data/Public/auth/workbuddy-desktop.info",
    "darwin": Path.home()
    / "Library/Application Support/CodeBuddyExtension/Data/Public/auth/workbuddy-desktop.info",
}


def log(msg: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def load_credentials() -> dict | None:
    """从本地 auth 文件读取 token/uid/domain"""
    auth_path = AUTH_FILE_PATHS.get(sys.platform)
    if not auth_path or not auth_path.exists():
        log(f"[!] 未找到本地 auth 文件 ({auth_path})")
        return None
    try:
        data = json.loads(auth_path.read_text(encoding="utf-8"))
        token = data.get("auth", {}).get("accessToken", "").strip()
        if not token:
            log("[!] auth 文件中未找到 accessToken")
            return None
        nickname = data.get("account", {}).get("nickname", "未知")
        log(f"   从本地 auth 读取到凭据（账号: {nickname}）")
        return {
            "token": token,
            "uid": data.get("account", {}).get("uid", "").strip(),
            "domain": data.get("auth", {}).get("domain", "www.codebuddy.cn").strip(),
        }
    except Exception as e:
        log(f"[!] 读取 auth 文件失败: {e}")
    return None


def load_credentials_from_env() -> dict | None:
    """从环境变量读取（GitHub Actions Secrets 场景）"""
    token = os.environ.get("WORKBUDDY_ACCESS_TOKEN", "").strip()
    if not token:
        return None
    return {
        "token": token,
        "uid": os.environ.get("WORKBUDDY_UID", "").strip(),
        "domain": os.environ.get("WORKBUDDY_DOMAIN", "www.codebuddy.cn").strip(),
    }


def build_headers(creds: dict) -> dict:
    headers = {
        "Authorization": f"Bearer {creds['token']}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "WorkBuddy-Checkin/1.1",
    }
    if creds.get("uid"):
        headers["X-User-Id"] = creds["uid"]
    if creds.get("domain"):
        headers["X-Domain"] = creds["domain"]
    return headers


def api_post(url: str, creds: dict, body: dict = None) -> dict:
    """发送 POST 请求到 WorkBuddy API"""
    payload = json.dumps(body or {}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST", headers=build_headers(creds))
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            if not raw.strip():
                return {}
            try:
                return json.loads(raw)
            except Exception:
                return {"raw": raw[:500]}
    except urllib.error.HTTPError as e:
        body_raw = ""
        try:
            body_raw = e.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        log(f"   HTTP {e.code}: {body_raw[:200]}")
        try:
            return json.loads(body_raw) if body_raw else {"code": e.code}
        except Exception:
            return {"code": e.code, "msg": body_raw}


def is_already_checked(resp: dict) -> bool:
    """判断是否今日已签到"""
    code = resp.get("code")
    msg = str(resp.get("msg") or resp.get("message") or "")
    if code == 10001 or "已签到" in msg:
        return True
    data = resp.get("data")
    if isinstance(data, dict):
        if data.get("today_checked_in") or data.get("checked_in"):
            return True
    return False


def verify_checkin(creds: dict) -> bool:
    """用新接口 checkin-activity-status 验证今日签到是否真实生效"""
    result = api_post(CHECKIN_ACTIVITY_STATUS_URL, creds)
    data = result.get("data")
    if isinstance(data, dict):
        checked = bool(data.get("today_checked_in"))
        streak = data.get("streak_days", "?")
        dates = data.get("checkin_dates") or []
        log(f"   验证: today_checked_in={checked}, streak_days={streak}")
        if dates:
            log(f"   签到记录: {', '.join(dates[-5:])}")
        return checked
    log(f"   [警告] 验证接口无数据: {result.get('code')} {result.get('msg', '')}")
    return False


def checkin(creds: dict) -> bool:
    """执行签到 - 直接领取 + 自检验证 + 自动重试

    策略: 领取后调用 checkin-activity-status 验证 today_checked_in,
    未生效则等待后重试(最多 MAX_RETRY 次), 彻底失败返回 False,
    让 GitHub Actions 变红触发邮件通知。
    """
    max_retry = int(os.environ.get("WORKBUDDY_MAX_RETRY", "3"))
    retry_wait = int(os.environ.get("WORKBUDDY_RETRY_WAIT", "30"))
    today = datetime.now().strftime("%Y-%m-%d")

    log("=" * 50)
    log(f"  步骤1/2: 领取每日签到积分 (重试上限 {max_retry} 次)")
    log("=" * 50)

    for attempt in range(1, max_retry + 1):
        log(f"[尝试 {attempt}/{max_retry}] 调用领取接口...")
        result = api_post(DAILY_CHECKIN_URL, creds)

        # 已签到：今天领过了，仍需验证
        if is_already_checked(result):
            log("   领取接口返回: 今日已签到（或重复请求）")
        else:
            code = result.get("code")
            if code is not None and code not in (0, 200):
                msg = result.get("msg", result.get("message", "未知错误"))
                log(f"   [FAIL] 领取请求失败: code={code}, msg={msg}")
            else:
                data = result.get("data", result)
                if isinstance(data, dict):
                    credit = data.get("credit", data.get("points", data.get("today_credit", "?")))
                    streak = data.get("streak_days", "?")
                    log(f"   [OK] 领取成功! 获得 {credit} 积分, 连续签到 {streak} 天")
                else:
                    log(f"   [OK] 领取响应: {result}")

        # 自检验证
        log("自检: 查询活动状态确认签到生效...")
        if verify_checkin(creds):
            log("[OK] 验证通过，今日签到确认生效")
            return True

        if attempt < max_retry:
            log(f"[!] 验证未通过，{retry_wait} 秒后重试...")
            time.sleep(retry_wait)

    log(f"[FAIL] 重试 {max_retry} 次后签到仍未生效，请人工检查！")
    return False


def send_chat(creds: dict) -> bool:
    """发送一条对话，满足连续登录活动的'完成一次对话'要求"""
    log("=" * 50)
    log(f"  步骤2/2: 发送对话 (模型: {CHAT_MODEL})")
    log("=" * 50)

    body = {
        "model": CHAT_MODEL,
        "messages": [{"role": "user", "content": CHAT_MESSAGE}],
        "stream": True,
        "stream_options": {"include_usage": True},
    }

    req = urllib.request.Request(
        CHAT_API,
        data=json.dumps(body).encode("utf-8"),
        method="POST",
        headers=build_headers(creds),
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            # 检查是否有内容响应（SSE 流）
            if "chat.completion.chunk" in raw or "choices" in raw:
                log("[OK] 对话发送成功")
                return True
            log(f"[!] 对话响应异常: {raw[:200]}")
            return False
    except urllib.error.HTTPError as e:
        body_raw = ""
        try:
            body_raw = e.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        log(f"[FAIL] 对话失败: HTTP {e.code}: {body_raw[:200]}")
        return False
    except Exception as e:
        log(f"[FAIL] 对话失败: {type(e).__name__}: {e}")
        return False


def query_activity_status(creds: dict) -> None:
    """查询活动状态（新接口，用于确认签到数据）"""
    log("查询活动状态...")
    result = api_post(CHECKIN_ACTIVITY_STATUS_URL, creds)
    data = result.get("data")
    if isinstance(data, dict):
        log(f"   活动: {data.get('theme_name', '?')} {data.get('activity_name', '')}")
        log(f"   连续签到: {data.get('streak_days')} 天, 今日: {'已签' if data.get('today_checked_in') else '未签'}")
        dates = data.get("checkin_dates") or []
        if dates:
            log(f"   签到记录: {', '.join(dates[-5:])}")
        log(f"   累计积分: {data.get('total_credits')}")
    else:
        log(f"   [提示] 活动状态查询无数据: {result.get('code')} {result.get('msg', '')}")


def main():
    skip_chat = "--skip-chat" in sys.argv
    show_status = "--status" in sys.argv

    # 加载凭据
    creds = load_credentials_from_env()
    if creds:
        log("使用环境变量中的凭据")
    else:
        creds = load_credentials()

    if not creds:
        log("[FAIL] 未找到凭据，请:")
        log("  方法1: 确保 WorkBuddy 桌面端已登录，凭据会自动从本地读取")
        log("  方法2: 设置环境变量 WORKBUDDY_ACCESS_TOKEN")
        sys.exit(1)

    ok = True

    if show_status:
        query_activity_status(creds)
        return

    # 步骤1: 签到
    if not checkin(creds):
        ok = False

    # 步骤2: 发送对话（连续登录记录）
    if not skip_chat:
        if not send_chat(creds):
            log("[!] 对话未成功，但签到可能已生效")

    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    main()
