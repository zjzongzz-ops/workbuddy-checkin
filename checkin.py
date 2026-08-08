#!/usr/bin/env python3
"""
WorkBuddy 每日积分自动签到脚本
纯标准库，零依赖，本地一行命令即可签到

用法:
  python checkin.py          # 自动从本地 auth 文件读取 token 并签到
  python checkin.py --token YOUR_TOKEN  # 手动指定 token

也可部署到 GitHub Actions 云端定时执行（电脑关机也能签到）
"""

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

API_BASE = "https://www.codebuddy.cn"
CHECKIN_STATUS_URL = f"{API_BASE}/v2/billing/meter/checkin-status"
DAILY_CHECKIN_URL = f"{API_BASE}/v2/billing/meter/daily-checkin"
TIMEOUT = 20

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


def load_token() -> str | None:
    """从本地 auth 文件读取 accessToken"""
    auth_path = AUTH_FILE_PATHS.get(sys.platform)
    if not auth_path or not auth_path.exists():
        log(f"[!] 未找到本地 auth 文件 ({auth_path})")
        return None
    try:
        data = json.loads(auth_path.read_text(encoding="utf-8"))
        token = data.get("auth", {}).get("accessToken", "").strip()
        if token:
            nickname = data.get("account", {}).get("nickname", "未知")
            log(f"   从本地 auth 读取到 token（账号: {nickname}）")
            return token
    except Exception as e:
        log(f"[!] 读取 auth 文件失败: {e}")
    return None


def api_post(url: str, token: str) -> dict:
    """发送 POST 请求到 WorkBuddy API"""
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "WorkBuddy-Checkin/1.0",
    }
    req = urllib.request.Request(url, data=b"{}", method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8")) or {}
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        log(f"   HTTP {e.code}: {body[:200]}")
        try:
            return json.loads(body) if body else {}
        except Exception:
            return {"code": e.code, "msg": body}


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


def checkin(token: str) -> bool:
    """执行签到流程"""
    log("=" * 50)
    log("  WorkBuddy 每日积分签到")
    log("=" * 50)

    # Step 1: 查询签到状态
    log("查询签到状态...")
    status = api_post(CHECKIN_STATUS_URL, token)
    if is_already_checked(status):
        log("[OK] 今日已签到，无需重复领取")
        return True

    data = status.get("data", {})
    if isinstance(data, dict):
        log(f"   状态: active={data.get('active')}, "
            f"today_checked_in={data.get('today_checked_in')}, "
            f"streak_days={data.get('streak_days')}")

    # Step 2: 领取签到
    log("领取签到积分...")
    result = api_post(DAILY_CHECKIN_URL, token)
    if is_already_checked(result):
        log("[OK] 今日已签到")
        return True

    code = result.get("code")
    if code is not None and code not in (0, 200):
        msg = result.get("msg", result.get("message", "未知错误"))
        log(f"[FAIL] 签到失败: code={code}, msg={msg}")
        return False

    # 尝试提取签到结果
    data = result.get("data", result)
    if isinstance(data, dict):
        credit = data.get("credit", data.get("points", data.get("today_credit", "?")))
        streak = data.get("streak_days", "?")
        log(f"[OK] 签到成功! 获得 {credit} 积分, 连续签到 {streak} 天")
    else:
        log(f"[OK] 签到响应: {result}")

    return True


def main():
    # 支持命令行传 token
    token = None
    if len(sys.argv) > 1:
        if sys.argv[1] == "--token" and len(sys.argv) > 2:
            token = sys.argv[2]
            log("使用命令行指定的 token")
        else:
            token = sys.argv[1]
            log("使用命令行参数作为 token")

    if not token:
        token = os.environ.get("WORKBUDDY_ACCESS_TOKEN", "").strip()
        if token:
            log("使用环境变量 WORKBUDDY_ACCESS_TOKEN")

    if not token:
        token = load_token()

    if not token:
        log("[FAIL] 未找到 token，请:")
        log("  方法1: 确保 WorkBuddy 桌面端已登录，token 会自动从本地读取")
        log("  方法2: python checkin.py --token YOUR_TOKEN")
        log("  方法3: 设置环境变量 WORKBUDDY_ACCESS_TOKEN")
        sys.exit(1)

    success = checkin(token)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    main()
