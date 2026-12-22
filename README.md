# Telegram 账号助手（Telegram Archive）

一款运行在 Windows 10/11 的本地 Telegram 多账号**登录信息管理**工具。

它只做三件事：

1. 保存多个 Telegram 账号的登录 Session 与 API 凭据；
2. 连接后查看各账号收到的会话和消息，只在本机本次运行内显示；
3. 需要回复时，由你本人在界面上输入并点击发送。

**不长期保存聊天记录**：消息只在内存中，退出程序即清空；不下载附件、不导出聊天、不做自动发送、群发、定时投放或任何绕过平台限制的逻辑。

## 功能

- 多账号：手机号验证码登录、二维码登录、两步验证密码；每个账号独立 Session 文件。
- 账号迁移：导出加密账号包（Session + API 凭据），换电脑导入后直接连接，无需再次输入验证码。
- 实时状态：登录状态与 Telegram 连接状态分开显示，断线自动重连，单账号异常不影响其他账号。
- 消息查看：同步会话、按需加载历史、实时接收新消息、未读统计；退出后不保留。
- 人工发送：在消息页选中会话后手动发送单条文本；附件仅在双击时临时下载。
- 群链接：消息里的 t.me 邀请链接和 @用户名可直接点击，先看群名、类型、成员数和简介，再决定是否加入；用户链接可直接打开会话发消息。
- 后台运行：关闭窗口可留在托盘，账号保持在线；支持开机启动与启动后恢复连接。
- 远程更新：从 GitHub Releases 检查正式版，无 VPN 时自动改用内置 Pages 镜像，优先下载轻量补丁。

## 运行（开发环境）

```bat
run.bat
```

首次运行会创建 `data/`。在「软件设置」填写 `api_id` 与 `api_hash`
（在 https://my.telegram.org → API development tools 申请），然后在「账号管理」添加账号并登录。
如需代理，可在设置里填写 SOCKS5/HTTP 代理。

## 打包 EXE

```bat
build_exe.bat
```

产物：

- `dist/Telegram_Archive/Telegram_Archive.exe`（onedir，双击即可运行，目标电脑不需要 Python/Node.js）
- `release/TelegramArchive_EXE_v1.1.1.zip`
- `release/TelegramArchive_Patch_v1.1.1.zip`
- `release/TelegramArchive_Source_v1.1.1.zip`
- `release/SHA256SUMS.txt`

## 数据目录与迁移

默认数据目录是程序目录下的 `data/`，只长期保存账号信息：

```
data/
├── archive.db           # 账号、连接事件、日志（不含聊天表）
├── settings.json        # 配置与 API 凭据（敏感项加密保存）
├── sessions/            # 每个账号独立的 Telethon Session
├── backups/             # 自动/手动账号包快照
├── media/               # 手动双击下载的附件（可选清理）
├── app.log              # 运行日志（滚动，不记录完整 Session）
└── updates/             # 下载的更新包
```

迁移到新电脑：

1. 旧电脑「账号数据」→ 设置账号包密码 → 导出账号包；
2. 新电脑安装并首次运行程序；
3. 「账号数据」→ 选择账号包 → 输入同一密码 → 导入；
4. 程序自动重启并连接账号，不需要再次输入验证码。

账号包使用 AES-256-GCM + Argon2id 加密，内含账号清单、Session 与 `api_id/api_hash`；不含聊天记录、联系人或附件。忘记密码无法恢复。

## 远程更新

默认仓库：`https://github.com/NotSeeChangAn/Telegram-Archive`。
在「关于 → 版本与更新」检查、下载并安装；更新源与仓库已内置，无需填写令牌或代理。
GitHub 不可达时会自动改用内置的 `https://notseechangan.github.io/Telegram-Archive/`
更新镜像，并优先下载只替换 EXE 的轻量补丁；运行库不匹配时再回退完整包。
更新进程会先备份程序文件，保留 `data/` 与用户数据；新版本启动失败时回滚。

## 目录结构

```
main.py                 程序入口（含 --update-apply 更新模式）
tgarchive/
├── paths.py            程序/数据目录
├── settings.py         配置与敏感项加解密
├── store.py            账号数据库 + 内存消息缓存
├── backup.py           账号包导出/导入
├── autostart.py        开机启动
├── updater.py          GitHub 更新与替换/回滚
├── bridge.py           界面与后台桥
├── telegram/
│   ├── worker.py       单账号 Telethon 客户端
│   └── manager.py      多账号调度与看门狗
└── ui/                 PySide6 界面
tests/                  单元测试
tools/                  打包与发布脚本
```

## 已知边界

- Telegram 账号能否长期在线取决于官方服务器、网络与登录状态；程序只能自动重连，不能保证永远在线。
- 登录失效、被其他设备踢下线、两步验证变更都需要重新人工登录。
- Session 属于敏感凭证，请只导入自己导出的账号包，不要上传到公开仓库或聊天群。
- 仅支持文本人工发送；不提供群发、定时发送或自动回复。

## 许可

MIT，见 `LICENSE`。


