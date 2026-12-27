# Minecraft 服务器开服器 / MC Server Launcher

[中文](#中文) | [English](#english)

---

## 中文

一个单文件的 Python 图形界面开服器，适合自己开小服（比如几个朋友一起玩）时用。把脚本放到服务端根目录、和核心 jar 同一层，双击运行即可，不用装一堆东西。

### 功能

- 启动 / 停止 / 重启服务器，崩溃自动重启
- 自动检测 Java，也可手动指定 Java 路径
- 内存（Xms / Xmx）和 JVM 参数设置，带一键填入推荐参数（Aikar 参数，按内存大小自动选档）
- `server.properties` 图形化编辑，保存时保留原文件注释和顺序
- 在线玩家、内存占用、TPS 状态显示（Paper / Spigot / Purpur 可主动查询 TPS）
- OP 管理和封禁管理，保存时保留玩家 UUID
- 世界备份：备份前自动落盘（普通 `save-all`，兼容 1.8 等老版本），自动清理旧备份（默认保留最近 10 份）；mod 服备份附带 `config/` 和 mod 清单
- 手机网页远程控制台：令牌验证，支持 HTTPS（需要 `cryptography` 库，见下）
- 控制台日志按类型着色，自动处理中文 Windows 下 Java 输出的 GBK / UTF-8 编码，不乱码
- 玩家日志查询（桌面端）：按玩家名或 UUID 查上下线、聊天、指令、成就、死亡和断线记录，含在线时长统计，可导出为文本；支持原版 / Spigot 和 Forge / NeoForge 两种日志格式，包括轮转的 `.log.gz` 历史日志
- 控制台分类筛选（全部 / 信息 / 警告 / 错误 / 玩家）和关键词搜索高亮
- 深色 / 浅色界面模式切换，选择会记住
- 核心识别：原版 / Spigot / Paper / Purpur / Forge / NeoForge / Fabric / Quilt，启动时显示核心类型和 mods 数量；服务端崩溃时提示最新 crash-reports 路径
- 首次启动引导（只出现一次）和主界面“使用说明”按钮

### 环境要求

- Windows（在中文 Windows 上开发和实测）
- Python 3（自带 tkinter 即可，无需额外安装）
- Java：版本要和服务端核心匹配。例如 Minecraft 1.18–1.20.4 用 Java 17，1.20.5–1.21.x 需要 Java 21，26.x 需要 Java 25
- 可选：`pip install cryptography` 后网页远程控制台可使用 HTTPS；不装则自动退回 HTTP

实测环境：Spigot 1.19.1 + Zulu Java 17 + Windows，5 人小服。其他核心（Paper、Purpur、Forge、NeoForge、Fabric、Quilt）代码里有相应处理，但没有逐一实测。

### 使用方法

1. 把 `mc_server_launcher.py` 放到服务端根目录，和核心 jar（如 `spigot-1.19.1.jar`）放在同一层。
2. 运行它：双击脚本，或在命令行执行 `python mc_server_launcher.py`。
3. 第一次打开会弹出简短的首次使用引导（只出现一次），按提示在“设置”里确认服务端目录（默认 `.`，就是脚本所在文件夹）、Java 路径和核心 jar，保存后点“启动”。以后想看说明，点主界面的“使用说明”。

可选：`launch.vbs` 可以无黑窗口启动开服器，把它和脚本放在同一文件夹，双击即可。

配置文件 `launcher_config.json` 会生成在脚本旁边，里面包含网页远程的访问令牌，**不要把这个文件分享或上传到公开仓库**。

### 网页远程控制台与安全

开启网页远程后，手机浏览器打开对应地址、输入令牌即可看日志、发命令、启停服务器。

注意：这个控制台能执行任意服务器命令，令牌就相当于钥匙。

- 不要把带令牌的链接发给别人
- 如果用内网穿透把端口暴露到公网，建议同时在穿透服务上再加一层验证或白名单
- 怀疑令牌泄露时，在设置里重新生成一个

### 说明

- 这是个人小服用的工具，没有做成面板那种多用户、权限分级的东西
- JVM 推荐参数不是必开的：人少、内存不大时默认参数就够了，乱填参数反而可能更差

### 许可证

MIT，见 [LICENSE](LICENSE)。

---

## English

A single-file Python GUI launcher for running a small Minecraft server (for example, a few friends playing together). Put the script in the server root, next to the server jar, and run it. Nothing else to install.

### Features

- Start / stop / restart the server, with automatic restart on crash
- Automatic Java detection, or set the Java path manually
- Memory (Xms / Xmx) and JVM argument settings, with one-click recommended Aikar flags chosen by heap size
- GUI editor for `server.properties` that preserves comments and line order when saving
- Online players, memory usage, and TPS display (active TPS queries on Paper / Spigot / Purpur)
- OP and ban management that preserves player UUIDs when saving
- World backups: saved to disk before archiving (plain `save-all`, safe on old versions such as 1.8), old backups pruned automatically (keeps the latest 10 by default); modded-server backups also include `config/` and a mod list
- Mobile web remote console with token authentication and optional HTTPS (requires the `cryptography` package, see below)
- Color-coded console log; handles GBK / UTF-8 output from Java on Chinese Windows without garbled text
- Player log lookup (desktop only): search by player name or UUID for join/leave, chat, commands, advancements, deaths, and disconnects, with online-time stats and text export; reads both vanilla/Spigot and Forge/NeoForge log formats, including rotated `.log.gz` history
- Console category filters (All / Info / Warnings / Errors / Players) and keyword search with highlighting
- Dark / light UI mode toggle, remembered between launches
- Core detection for vanilla / Spigot / Paper / Purpur / Forge / NeoForge / Fabric / Quilt, showing core type and mod count at startup; points to the latest crash-reports file after a crash
- First-run setup guide (shown once) and a help button on the main window

### Requirements

- Windows (developed and tested on Chinese Windows)
- Python 3 (bundled tkinter is enough, nothing extra to install)
- Java matching your server version, e.g. Java 17 for Minecraft 1.18–1.20.4, Java 21 for 1.20.5–1.21.x, Java 25 for 26.x
- Optional: `pip install cryptography` enables HTTPS for the web remote console; without it, it falls back to HTTP

Tested with Spigot 1.19.1 + Zulu Java 17 on Windows, a 5-player server. Paper, Purpur, Forge, NeoForge, Fabric, and Quilt have handling in the code but have not each been tested.

### Usage

1. Put `mc_server_launcher.py` in the server root, next to the server jar (e.g. `spigot-1.19.1.jar`).
2. Run it by double-clicking, or with `python mc_server_launcher.py`.
3. On first launch a short setup guide appears (once only). Follow it to confirm the server directory (default `.`, the script's own folder), Java path, and server jar in Settings, save, then click Start. The help button on the main window has the details later.

Optional: `launch.vbs` starts the launcher without a console window. Keep it in the same folder as the script and double-click it.

The config file `launcher_config.json` is created next to the script and contains the web remote access token. **Never share it or commit it to a public repository.**

### Web Remote Console & Security

With the web remote enabled, open its address in a phone browser and enter the token to view logs, send commands, and start or stop the server.

Note: this console can run arbitrary server commands. The token is effectively the key.

- Never share a link containing the token
- If you expose the port to the internet through a tunnel, add authentication or an allowlist on the tunnel service as well
- Regenerate the token in Settings if you suspect it has leaked

### Notes

- This is a tool for a personal small server, not a multi-user hosting panel with roles and permissions
- The recommended JVM flags are optional. With few players and modest memory, the defaults are fine, and mismatched flags can make things worse

### License

MIT. See [LICENSE](LICENSE).
