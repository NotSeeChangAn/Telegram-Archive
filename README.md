# Telegram 消息存档（Telegram Archive）

一款运行在 Windows 10/11 的本地 Telegram 多账号**消息存档与人工收发**工具。

它只做三件事：

1. 登录多个 Telegram 账号，把每个账号能看到的会话和消息保存到本机 SQLite；
2. 按账号、私聊、群组、频道浏览存档，支持关键词搜索和查看上下文；
3. 需要回复时，由你本人在界面上输入并点击发送。

**不包含**自动发送、群发、定时投放、素材轮播、群组顺序发言或任何绕过平台限制的逻辑。

## 功能

- 多账号：手机号验证码登录、二维码登录、两步验证密码；独立 Session 文件。
- 实时状态：登录状态与 Telegram 连接状态分开显示，断线自动重连，单账号异常不影响其他账号。
- 消息存档：同步会话、按需拉取历史、实时接收新消息、未读统计、按账号/类型/关键词筛选。
- 人工发送：在消息页选中会话后手动发送单条文本；附件可双击下载到 `data/media`。
- 后台运行：关闭窗口可留在托盘，账号继续接收；支持开机启动与启动后恢复连接。
- 数据管理：AES-256-GCM + Argon2id 加密备份，导出/导入 ZIP，跨电脑迁移；导入前自动快照。
- 远程更新：从 GitHub Releases 检查正式版、下载、SHA-256 校验、独立进程替换与失败回滚。
- 全中文界面，浅色/深色主题。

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
- `release/TelegramArchive_EXE_v1.0.5.zip`
- `release/TelegramArchive_Patch_v1.0.5.zip`
- `release/TelegramArchive_Source_v1.0.5.zip`
- `release/SHA256SUMS.txt`

## 数据目录与迁移

默认数据目录是程序目录下的 `data/`，包含：

```
data/
├── archive.db           # 账号、会话、消息、连接事件、日志
├── settings.json        # 配置（api_hash 等敏感项加密保存）
├── sessions/            # 每个账号独立的 Telethon Session
├── backups/             # 自动/手动/导入前快照
├── media/               # 手动下载的附件
├── app.log              # 运行日志（滚动，不记录完整 Session）
└── updates/             # 下载的更新包
```

迁移到新电脑：

1. 旧电脑「数据管理」→ 设置备份密码 → 导出加密 ZIP；
2. 新电脑安装并首次运行程序；
3. 「数据管理」→ 选择 ZIP → 输入同一密码 → 恢复；
4. 程序重启后自动检查已登录账号的连接状态。

备份密码使用 Argon2id 派生密钥，Session 不会以明文写入 ZIP；忘记密码无法恢复。
`api_id/api_hash` 因与本机 DPAPI 绑定，跨电脑导入后需要在设置里重新填写一次。

## 远程更新

默认仓库：`https://github.com/NotSeeChangAn/Telegram-Archive`。
在「关于 → 版本与更新」检查、下载并安装。GitHub 不可达时会自动改用内置的
`https://notseechangan.github.io/Telegram-Archive/` 更新镜像，并优先下载只替换
EXE 的轻量补丁；运行库不匹配时再回退完整包。更新进程会先备份程序文件，
保留 `data/` 与用户数据；新版本启动失败时回滚。私有仓库可在关于页配置只读令牌，
令牌不会写进 EXE，也不会上传到仓库。

## 目录结构

```
main.py                 程序入口（含 --update-apply 更新模式）
tgarchive/
├── paths.py            程序/数据目录
├── settings.py         配置与敏感项加解密
├── store.py            SQLite 存档
├── backup.py           加密备份/恢复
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
- 首次同步只拉取最近若干个会话（默认 100，可调），更早的消息需在会话里点「拉取历史 / 加载更早」。
- 仅支持文本人工发送；不提供群发、定时发送或自动回复。

## 许可

MIT，见 `LICENSE`。
