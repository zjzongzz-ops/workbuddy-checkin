# WorkBuddy 每日自动签到

通过 WorkBuddy 官方 API 每天自动领取每日签到积分，无需打开桌面客户端，电脑关机也能跑。

## 三种使用方式

| 方式 | 适用场景 | 配置难度 |
|------|---------|---------|
| **GitHub Actions**（推荐） | 电脑关机也要签到 | ⭐⭐ |
| Windows 计划任务 | 电脑常开 | ⭐ |
| 双击 bat 手动跑 | 临时手动 | 0 |

---

## 方式一：GitHub Actions 云端自动（推荐）

完全云端运行，电脑关机也照签。免费额度每天跑一次绰绰有余。

### Step 1：新建 GitHub 仓库

1. 打开 https://github.com/new
2. 仓库名随便起，比如 `workbuddy-checkin`
3. 选 **Private**（私有），避免 token 泄露
4. 不要勾选任何初始化选项，直接创建

### Step 2：推送代码到仓库

把这个文件夹的所有内容推上去（**注意：不要推送 config.json**）：

```bash
cd workbuddy-auto-checkin
git init
git commit -m "init"
git branch -M main
git remote add origin https://github.com/你的用户名/workbuddy-checkin.git
git push -u origin main
```

### Step 3：从本地提取 token

打开 PowerShell，运行：

```powershell
Get-Content "$env:LOCALAPPDATA\CodeBuddyExtension\Data\Public\auth\workbuddy-desktop.info"
```

复制里面 `auth.accessToken` 的值（很长一段，是 eyJ 开头的 JWT 字符串）。

你的其他信息：

| 字段 | 在 auth 文件里找 |
|------|----------------|
| `accessToken` | `auth.accessToken`（必须） |
| `uid` | `account.uid`（建议） |
| 账号名 | `account.nickname`（可选，仅用于日志） |

### Step 4：在 GitHub 添加 Secrets

打开仓库页面 → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**

依次添加：

| Secret 名称 | 值 |
|------------|-----|
| `WORKBUDDY_ACCESS_TOKEN` | Step 3 复制的 token |
| `WORKBUDDY_UID` | Step 3 复制的 uid |
| `WORKBUDDY_ACCOUNT_NAME` | 中（你的昵称） |

### Step 5：手动测试一次

仓库页面 → **Actions** → 左侧选 **WorkBuddy 每日签到** → **Run workflow**

几秒钟后看日志：
- 绿色 ✅ 表示签到成功或今日已签到
- 红色 ❌ 表示失败（一般是 token 过期，重新提取更新即可）

### Step 6：完事

之后每天北京时间 09:05 自动运行，电脑关着也签到。

---

## 方式二：Windows 计划任务

适合电脑每天开机的场景。

1. 右键 `setup-schedule.bat`
2. 选择 **以管理员身份运行**
3. 提示创建成功即可

之后每天 09:00 自动签到。要修改时间，搜「任务计划程序」找到「WorkBuddy每日签到」调整。

---

## 方式三：手动跑

双击 `checkin.bat` 即可。会自动从本地 auth 文件读 token，调 API 签到。

---

## Token 过期怎么办

Token 有效期大概 30-90 天，过期时 GitHub Actions 会报错。

**解决办法**：

1. 在桌面端重新登录一下 WorkBuddy（会刷新 token）
2. 重新按 Step 3 提取新 token
3. 更新 GitHub Secret 里的 `WORKBUDDY_ACCESS_TOKEN`
4. 完事，不用动代码

---

## 常见问题

**Q: 跑成功了但是没到账？**
A: 看一下返回的 `code`，`10001` 是「今天已签到请明天再来」，正常。如果真的是失败，重新跑一次。

**Q: 能不能一天跑多次？**
A: 不能，WorkBuddy 每天只能签到一次，重复请求会被拒。

**Q: GitHub Actions 免费额度够用吗？**
A: 这个脚本每天跑不到 10 秒，GitHub 每月免费 2000 分钟，绰绰有余。

**Q: 用私人仓库会不会泄露 token？**
A: 仓库私有 + Secrets 加密存储，GitHub 官方不会泄露你的 token。注意不要把 token 写进任何代码文件里。