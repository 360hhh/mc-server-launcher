#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MC Server Launcher — Python GUI 我的世界开服器"""

import sys
import os

# ──── 检查 tkinter ────
try:
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog, simpledialog
except ImportError as e:
    print("=" * 60)
    print("缺少 tkinter 图形库!")
    print("=" * 60)
    print()
    print("请安装带 tkinter 的 Python 版本：")
    print()
    print("  方法 1: 从 python.org 下载官方安装包")
    print("          https://www.python.org/downloads/")
    print("          安装时勾选 'tcl/tk and IDLE'")
    print()
    print("  方法 2: 使用 pip 安装 (部分系统):")
    print("          pip install tk")
    print()
    print(f"原始错误: {e}")
    print("=" * 60)
    input("按 Enter 退出...")
    sys.exit(1)
import json
import os
import re
import sys
import time
import hmac
import secrets
import shutil
import signal
import zipfile
import subprocess
import threading
import queue
import locale
import gzip
from pathlib import Path
from datetime import datetime, timedelta, date
from collections import deque

try:
    import psutil
    HAS_PSUTIL = True
except ImportError:
    psutil = None
    HAS_PSUTIL = False

# ──── 常量 ────
APP_NAME = "MC Server Launcher"
APP_VERSION = "1.2"
APP_AUTHOR = "360hhh"
CONFIG_FILE = "launcher_config.json"

# 应用图标: 深色圆角方块 + 方块图案 (64x64 PNG, 内嵌免外部文件)
# 透明 ICO: 标题栏/任务栏不显示方块 (透明 PNG 在 Windows 上 alpha 会被丢弃画成黑块,
# 必须用真正的 .ico + iconbitmap)
_APP_ICON_ICO = "AAABAAIAEBAAAAAAIABLAAAAJgAAACAgAAAAACAAUwAAAHEAAACJUE5HDQoaCgAAAA1JSERSAAAAEAAAABAIBgAAAB/z/2EAAAASSURBVHicY2AYBaNgFIwCCAAABBAAAVU3WtAAAAAASUVORK5CYIKJUE5HDQoaCgAAAA1JSERSAAAAIAAAACAIBgAAAHN6evQAAAAaSURBVHic7cEBAQAAAIIg/69uSEABAAAA7wYQIAABGUM07gAAAABJRU5ErkJggg=="


def _script_dir():
    """启动器脚本自己所在的文件夹。相对路径一律以它为基准, 不受启动方式/工作目录影响。
    约定: 脚本就放在服务端根目录 (与核心 jar 同层), 所以默认 "." 就是服务端根目录。"""
    return os.path.dirname(os.path.abspath(__file__))


def _config_file_path():
    return CONFIG_FILE if os.path.isabs(CONFIG_FILE) else os.path.join(_script_dir(), CONFIG_FILE)
DEFAULT_CONFIG = {
    "server_dir": ".",
    "java_path": "java",
    "server_jar": "server.jar",
    "xms": 1024,
    "xmx": 4096,
    "jvm_args": "",
    "auto_restart": False,
    "restart_delay": 10,
    "port": 25565,
    "max_players": 20,
    "online_mode": True,
    "whitelist": False,
    "allow_flight": False,
    "difficulty": "normal",
    "gamemode": "survival",
    "motd": "A Minecraft Server",
    "view_distance": 10,
    "backup_dir": "backups",
    "backup_keep": 10,
    "web_remote": False,
    "web_port": 8080,
    "web_token": "",
}

# 令牌字符集（去掉易混淆的 0/O/1/I/L 等）
TOKEN_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _local_ip():
    try:
        import socket as _sock
        sock = _sock.socket(_sock.AF_INET, _sock.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except Exception:
        return "127.0.0.1"


def _split_args(text):
    """拆 JVM 参数。Windows 下用 posix=False 保住路径里的反斜杠, 再去掉包裹引号。"""
    import shlex
    if sys.platform == "win32":
        parts = shlex.split(text, posix=False)
        return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in ('"', "'") else p
                for p in parts]
    return shlex.split(text)


def _generate_token(length=16):
    """生成随机访问令牌"""
    return "".join(secrets.choice(TOKEN_CHARS) for _ in range(length))

# ──── Java 自动检测 ────
def find_java_installations():
    """扫描常见 Java 安装路径"""
    candidates = []
    search_dirs = [
        os.environ.get("JAVA_HOME", ""),
        r"C:\Program Files\Java",
        r"C:\Program Files (x86)\Java",
        r"C:\Program Files\Eclipse Adoptium",
        r"C:\Program Files\Microsoft",
        r"C:\Program Files\Zulu",
        r"C:\Program Files\Amazon Corretto",
        r"C:\Program Files\BellSoft",
        os.path.expandvars(r"%USERPROFILE%\.jdks"),
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Eclipse Adoptium"),
    ]
    for base in search_dirs:
        if not base or not os.path.isdir(base):
            continue
        # base 本身就是 JDK 根目录的情况 (例如 JAVA_HOME 直接指向一个 JDK)
        for exe_name in ("java.exe", "javaw.exe", "java"):
            direct = os.path.join(base, "bin", exe_name)
            if os.path.isfile(direct):
                candidates.append(direct)
                break
        # 只扫一层子目录 (JDK 都在这一层), 不全盘 walk 卡界面
        try:
            for d in os.listdir(base):
                java_exe = os.path.join(base, d, "bin", "java.exe")
                if os.path.isfile(java_exe):
                    candidates.append(java_exe)
        except Exception:
            pass
    # 去重排序
    seen = set()
    result = []
    for p in candidates:
        pp = os.path.normpath(p)
        if pp not in seen:
            seen.add(pp)
            result.append(pp)
    return sorted(result)


class SettingsDialog(tk.Toplevel):
    """设置对话框"""

    def __init__(self, parent, config):
        super().__init__(parent)
        self.config = config
        self.result = None
        self.title("服务器设置")
        self.geometry("680x560")
        self.minsize(640, 520)
        self.resizable(True, False)
        self.transient(parent)
        self.grab_set()

        self._build_ui()
        self._load_values()
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

    def _build_ui(self):
        pad = {"padx": 10, "pady": 5}
        main = ttk.Frame(self, padding=10)
        main.pack(fill="both", expand=True)

        # Server Dir
        f0 = ttk.LabelFrame(main, text="服务端目录", padding=8)
        f0.pack(fill="x", **pad)
        row = ttk.Frame(f0)
        row.pack(fill="x")
        ttk.Label(row, text="目录:", width=10).pack(side="left")
        self.dir_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.dir_var, width=44).pack(side="left", fill="x", expand=True, padx=4)
        ttk.Button(row, text="浏览…", width=8, command=self._browse_dir).pack(side="left")

        # Java
        f = ttk.LabelFrame(main, text="Java 虚拟机", padding=8)
        f.pack(fill="x", **pad)
        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Label(row, text="Java 路径:", width=10).pack(side="left")
        self.java_var = tk.StringVar()
        self.java_combo = ttk.Combobox(row, textvariable=self.java_var, width=42)
        self.java_combo.pack(side="left", fill="x", expand=True, padx=4)
        self.java_combo.bind("<FocusIn>", self._refresh_java_list)
        ttk.Button(row, text="浏览…", width=8, command=self._browse_java).pack(side="left")

        # Server JAR
        row = ttk.Frame(f)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text="核心 JAR:", width=10).pack(side="left")
        self.jar_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.jar_var, width=44).pack(side="left", fill="x", expand=True, padx=4)
        ttk.Button(row, text="浏览…", width=8, command=self._browse_jar).pack(side="left")

        # Memory
        f2 = ttk.LabelFrame(main, text="内存分配 (MB)", padding=8)
        f2.pack(fill="x", **pad)
        row = ttk.Frame(f2)
        row.pack(fill="x")
        ttk.Label(row, text="最小:", width=10).pack(side="left")
        self.xms_var = tk.IntVar(value=1024)
        ttk.Scale(row, from_=256, to=32768, variable=self.xms_var, command=self._on_xms).pack(side="left", fill="x", expand=True, padx=4)
        self.xms_lbl = ttk.Label(row, text="1024 MB", width=8)
        self.xms_lbl.pack(side="left")

        row = ttk.Frame(f2)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text="最大:", width=10).pack(side="left")
        self.xmx_var = tk.IntVar(value=4096)
        ttk.Scale(row, from_=256, to=65536, variable=self.xmx_var, command=self._on_xmx).pack(side="left", fill="x", expand=True, padx=4)
        self.xmx_lbl = ttk.Label(row, text="4096 MB", width=8)
        self.xmx_lbl.pack(side="left")

        # JVM args
        row = ttk.Frame(f2)
        row.pack(fill="x")
        ttk.Label(row, text="JVM 参数:", width=10).pack(side="left")
        self.jvm_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.jvm_var, width=44).pack(side="left", fill="x", expand=True, padx=4)

        hint = ttk.Frame(f2)
        hint.pack(fill="x", pady=(2, 0))
        ttk.Label(hint, text="", width=10).pack(side="left")
        self.jvm_hint_var = tk.StringVar(value="可留空。点右侧按钮可填入 Aikar 推荐参数 (按当前最大内存自动选档)。")
        ttk.Label(hint, textvariable=self.jvm_hint_var,
                  foreground="#777777", font=("", 8)).pack(side="left", padx=4)
        ttk.Button(hint, text="填入推荐参数", command=self._apply_recommended_jvm).pack(side="right")
        ttk.Button(hint, text="清空", command=self._clear_jvm).pack(side="right", padx=4)

        # Auto restart
        f3 = ttk.LabelFrame(main, text="崩溃自动重启", padding=8)
        f3.pack(fill="x", **pad)
        self.auto_restart_var = tk.BooleanVar()
        ttk.Checkbutton(f3, text="启用自动重启", variable=self.auto_restart_var).pack(anchor="w")
        row = ttk.Frame(f3)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="延迟秒数:").pack(side="left")
        self.restart_delay_var = tk.IntVar(value=10)
        ttk.Spinbox(row, from_=3, to=120, textvariable=self.restart_delay_var, width=6).pack(side="left", padx=6)

        # Buttons
        btn_row = ttk.Frame(main)
        btn_row.pack(fill="x", pady=(12, 0))
        ttk.Button(btn_row, text="保存", command=self._on_save).pack(side="right", padx=4)
        ttk.Button(btn_row, text="取消", command=self._on_cancel).pack(side="right", padx=4)

    # Aikar 推荐参数 (https://mcflags.emc.gs), 按最大内存分两档
    _AIKAR_COMMON = ("-XX:+UseG1GC -XX:+ParallelRefProcEnabled -XX:MaxGCPauseMillis=200 "
                     "-XX:+UnlockExperimentalVMOptions -XX:+DisableExplicitGC -XX:+AlwaysPreTouch "
                     "-XX:G1HeapWastePercent=5 -XX:G1MixedGCCountTarget=4 "
                     "-XX:InitiatingHeapOccupancyPercent=15 -XX:G1MixedGCLiveThresholdPercent=90 "
                     "-XX:G1RSetUpdatingPauseTimePercent=5 -XX:SurvivorRatio=32 "
                     "-XX:+PerfDisableSharedMem -XX:MaxTenuringThreshold=1 "
                     "-Dusing.aikars.flags=https://mcflags.emc.gs -Daikars.new.flags=true")
    _AIKAR_SMALL = ("-XX:G1NewSizePercent=30 -XX:G1MaxNewSizePercent=40 "
                    "-XX:G1HeapRegionSize=8M -XX:G1ReservePercent=20")
    _AIKAR_LARGE = ("-XX:G1NewSizePercent=40 -XX:G1MaxNewSizePercent=50 "
                    "-XX:G1HeapRegionSize=16M -XX:G1ReservePercent=15")

    def _apply_recommended_jvm(self):
        xmx = int(self.xmx_var.get())
        tier = self._AIKAR_LARGE if xmx >= 12288 else self._AIKAR_SMALL
        self.jvm_var.set(f"{tier} {self._AIKAR_COMMON}")
        # Aikar 参数要求 Xms 与 Xmx 一致, 一并对齐并同步滑杆读数
        self.xms_var.set(xmx)
        self.xms_lbl.config(text=f"{xmx} MB")
        self.jvm_hint_var.set(f"已填入推荐参数 ({'大内存档' if xmx >= 12288 else '小内存档'}, 按 {xmx} MB), 最小内存已对齐到 {xmx} MB。保存后生效。")

    def _clear_jvm(self):
        self.jvm_var.set("")
        self.jvm_hint_var.set("可留空。点右侧按钮可填入 Aikar 推荐参数 (按当前最大内存自动选档)。")

    def _refresh_java_list(self, event=None):
        javas = find_java_installations()
        if not javas:
            javas = ["java"]
        self.java_combo["values"] = javas

    def _browse_dir(self):
        p = filedialog.askdirectory(title="选择服务端所在目录")
        if p:
            self.dir_var.set(p)

    def _browse_java(self):
        p = filedialog.askopenfilename(title="选择 java.exe 或 javaw.exe",
                                       filetypes=[("Java 可执行文件", "java.exe javaw.exe"), ("所有文件", "*.*")])
        if p:
            self.java_var.set(p)

    def _browse_jar(self):
        p = filedialog.askopenfilename(title="选择服务端核心 JAR",
                                       filetypes=[("JAR 文件", "*.jar"), ("所有文件", "*.*")])
        if p:
            self.jar_var.set(p)

    def _on_xms(self, v):
        self.xms_lbl.config(text=f"{int(float(v))} MB")

    def _on_xmx(self, v):
        self.xmx_lbl.config(text=f"{int(float(v))} MB")

    def _load_values(self):
        c = self.config
        self.dir_var.set(c.get("server_dir", "."))
        self.java_var.set(c.get("java_path", "java"))
        self.java_combo["values"] = find_java_installations() or ["java"]
        self.jar_var.set(c.get("server_jar", "server.jar"))
        self.xms_var.set(int(c.get("xms", 1024)))
        self.xms_lbl.config(text=f"{int(c.get('xms', 1024))} MB")
        self.xmx_var.set(int(c.get("xmx", 4096)))
        self.xmx_lbl.config(text=f"{int(c.get('xmx', 4096))} MB")
        self.jvm_var.set(c.get("jvm_args", ""))
        self.auto_restart_var.set(c.get("auto_restart", False))
        self.restart_delay_var.set(int(c.get("restart_delay", 10)))

    def _on_save(self):
        self.result = {
            "server_dir": self.dir_var.get().strip() or ".",
            "java_path": self.java_var.get().strip(),
            "server_jar": self.jar_var.get().strip(),
            "xms": self.xms_var.get(),
            "xmx": self.xmx_var.get(),
            "jvm_args": self.jvm_var.get().strip(),
            "auto_restart": self.auto_restart_var.get(),
            "restart_delay": self.restart_delay_var.get(),
        }
        self.destroy()

    def _on_cancel(self):
        self.result = None
        self.destroy()


class PropertiesDialog(tk.Toplevel):
    """服务器属性编辑器"""

    def __init__(self, parent, config):
        super().__init__(parent)
        self.config = config
        self.result = None
        self.title("服务器属性编辑")
        self.geometry("540x520")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self._build_ui()
        self._load_values()
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

    def _build_ui(self):
        pad = {"padx": 10, "pady": 5}
        main = ttk.Frame(self, padding=10)
        main.pack(fill="both", expand=True)

        f = ttk.LabelFrame(main, text="网络设置", padding=8)
        f.pack(fill="x", **pad)
        self._row(f, "服务器端口:", self._spin_var(25565, 1, 65535), "port")
        self._row(f, "最大玩家数:", self._spin_var(20, 1, 1000), "max_players")
        self._row(f, "视距 (chunks):", self._spin_var(10, 3, 32), "view_distance")

        f = ttk.LabelFrame(main, text="安全与访问", padding=8)
        f.pack(fill="x", **pad)
        self._toggle_row(f, "正版验证:", "online_mode")
        self._toggle_row(f, "白名单:", "whitelist")
        self._toggle_row(f, "允许飞行:", "allow_flight")

        f = ttk.LabelFrame(main, text="游戏设置", padding=8)
        f.pack(fill="x", **pad)
        row = ttk.Frame(f)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="难度:", width=16).pack(side="left")
        self.diff_var = tk.StringVar()
        ttk.Combobox(row, textvariable=self.diff_var, values=["peaceful", "easy", "normal", "hard"], width=14, state="readonly").pack(side="left", padx=4)

        row = ttk.Frame(f)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="游戏模式:", width=16).pack(side="left")
        self.gm_var = tk.StringVar()
        ttk.Combobox(row, textvariable=self.gm_var, values=["survival", "creative", "adventure", "spectator"], width=14, state="readonly").pack(side="left", padx=4)

        row = ttk.Frame(f)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="MOTD:", width=16).pack(side="left")
        self.motd_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.motd_var, width=32).pack(side="left", padx=4)

        # Buttons
        btn_row = ttk.Frame(main)
        btn_row.pack(fill="x", pady=(12, 0))
        ttk.Button(btn_row, text="保存到 server.properties", command=self._on_save).pack(side="right", padx=4)
        ttk.Button(btn_row, text="取消", command=self._on_cancel).pack(side="right", padx=4)

    def _row(self, parent, label, var_holder, key):
        r = ttk.Frame(parent)
        r.pack(fill="x", pady=2)
        ttk.Label(r, text=label, width=16).pack(side="left")
        if isinstance(var_holder, tuple):
            var, kwargs = var_holder
            w = ttk.Spinbox(r, textvariable=var, **kwargs, width=10)
            w.pack(side="left", padx=4)
            setattr(self, f"_{key}_var", var)
        else:
            var = var_holder
            e = ttk.Entry(r, textvariable=var, width=14)
            e.pack(side="left", padx=4)
            setattr(self, f"_{key}_var", var)

    def _spin_var(self, default, minv, maxv):
        var = tk.IntVar(value=default)
        return (var, {"from_": minv, "to": maxv})

    def _toggle_row(self, parent, label, key):
        r = ttk.Frame(parent)
        r.pack(fill="x", pady=2)
        ttk.Label(r, text=label, width=16).pack(side="left")
        var = tk.BooleanVar()
        cb = ttk.Checkbutton(r, variable=var)
        cb.pack(side="left", padx=4)
        setattr(self, f"_{key}_var", var)

    def _load_values(self):
        c = self.config
        for k in ["port", "max_players", "view_distance"]:
            v = getattr(self, f"_{k}_var", None)
            if v:
                v.set(int(c.get(k, DEFAULT_CONFIG[k])))
        for k in ["online_mode", "whitelist", "allow_flight"]:
            v = getattr(self, f"_{k}_var", None)
            if v:
                v.set(c.get(k, DEFAULT_CONFIG[k]))
        self.diff_var.set(c.get("difficulty", "normal"))
        self.gm_var.set(c.get("gamemode", "survival"))
        self.motd_var.set(c.get("motd", "A Minecraft Server"))

    def _on_save(self):
        self.result = {
            "port": int(getattr(self, "_port_var").get()),
            "max_players": int(getattr(self, "_max_players_var").get()),
            "view_distance": int(getattr(self, "_view_distance_var").get()),
            "online_mode": getattr(self, "_online_mode_var").get(),
            "whitelist": getattr(self, "_whitelist_var").get(),
            "allow_flight": getattr(self, "_allow_flight_var").get(),
            "difficulty": self.diff_var.get(),
            "gamemode": self.gm_var.get(),
            "motd": self.motd_var.get(),
        }
        self.destroy()

    def _on_cancel(self):
        self.result = None
        self.destroy()


import json as _json

# ──── 玩家 UUID 解析 ────
def _offline_uuid(name):
    """按原版离线模式算法计算 UUID: MD5("OfflinePlayer:<name>") 的 version-3 UUID"""
    import hashlib, uuid as _uuid
    digest = bytearray(hashlib.md5(f"OfflinePlayer:{name}".encode("utf-8")).digest())
    digest[6] = (digest[6] & 0x0F) | 0x30
    digest[8] = (digest[8] & 0x3F) | 0x80
    return str(_uuid.UUID(bytes=bytes(digest)))


def _resolve_player_uuid(name, server_dir):
    """尽量查到玩家真实 UUID: 先查服务端 usercache.json, 再按 online-mode 查 Mojang / 算离线 UUID。
    查不到时返回 None (由调用方保留原值或提示用户)。"""
    # 1) usercache.json —— 服务器自己记录的, 最可信
    try:
        cache_file = os.path.join(server_dir, "usercache.json")
        if os.path.isfile(cache_file):
            with open(cache_file, "r", encoding="utf-8") as f:
                for entry in _json.load(f):
                    if str(entry.get("name", "")).lower() == name.lower() and entry.get("uuid"):
                        return entry["uuid"]
    except Exception:
        pass
    # 2) 判断 online-mode (默认 true)
    online = True
    try:
        props_file = os.path.join(server_dir, "server.properties")
        if os.path.isfile(props_file):
            with open(props_file, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.strip().lower().startswith("online-mode"):
                        online = line.split("=", 1)[1].strip().lower() != "false"
                        break
    except Exception:
        pass
    if not online:
        return _offline_uuid(name)
    # 3) 正版: Mojang 官方接口
    try:
        import urllib.request as _ur
        req = _ur.Request(f"https://api.mojang.com/users/profiles/minecraft/{name}",
                          headers={"User-Agent": "MC-Server-Launcher"})
        with _ur.urlopen(req, timeout=5) as resp:
            data = _json.loads(resp.read().decode("utf-8"))
        raw = data.get("id", "")
        if len(raw) == 32:
            return f"{raw[0:8]}-{raw[8:12]}-{raw[12:16]}-{raw[16:20]}-{raw[20:32]}"
    except Exception:
        pass
    return None


class OpsDialog(tk.Toplevel):
    """OP 管理"""

    def __init__(self, parent, server_dir):
        super().__init__(parent)
        self.server_dir = server_dir
        self.ops_file = os.path.join(server_dir, "ops.json")
        self._original = {}  # name.lower() -> 原始记录, 保存时保留 UUID 等字段
        self._load_error = None
        self.server_running = False
        self.title("OP 管理")
        self.geometry("500x420")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self._build_ui()
        self._load_data()

    def _build_ui(self):
        pad = {"padx": 10, "pady": 5}
        main = ttk.Frame(self, padding=10)
        main.pack(fill="both", expand=True)

        # 表格
        cols = ("name", "level", "bypass")
        self.tree = ttk.Treeview(main, columns=cols, show="headings", height=10)
        self.tree.heading("name", text="玩家名")
        self.tree.heading("level", text="权限等级")
        self.tree.heading("bypass", text="跳过玩家上限")
        self.tree.column("name", width=180)
        self.tree.column("level", width=100, anchor="center")
        self.tree.column("bypass", width=120, anchor="center")
        self.tree.pack(fill="both", expand=True, **pad)

        # 按钮
        btn_row = ttk.Frame(main)
        btn_row.pack(fill="x", pady=(4, 0))
        ttk.Button(btn_row, text="添加 OP", command=self._add_op).pack(side="left", padx=4)
        ttk.Button(btn_row, text="移除 OP", command=self._remove_op).pack(side="left", padx=4)
        ttk.Button(btn_row, text="保存", command=self._save).pack(side="right", padx=4)

    def _load_data(self):
        self.tree.delete(*self.tree.get_children())
        ops = []
        if os.path.isfile(self.ops_file):
            try:
                with open(self.ops_file, "r", encoding="utf-8") as f:
                    ops = _json.load(f)
            except Exception as e:
                self._load_error = str(e)
        for op in ops:
            if isinstance(op, dict) and op.get("name"):
                self._original[str(op["name"]).lower()] = dict(op)
            bypass = "是" if op.get("bypassesPlayerLimit", False) else "否"
            self.tree.insert("", "end", values=(op.get("name", "?"), op.get("level", 4), bypass))

    def _add_op(self):
        name = simpledialog.askstring("添加 OP", "玩家名称:", parent=self)
        if not name:
            return
        level = simpledialog.askinteger("权限等级", "OP 等级 (1-4):", parent=self, minvalue=1, maxvalue=4, initialvalue=4)
        if level is None:
            return
        bypass = messagebox.askyesno("跳过上限", f"让 {name} 可以跳过玩家上限吗?", parent=self)
        self.tree.insert("", "end", values=(name, level, "是" if bypass else "否"))

    def _remove_op(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("提示", "请先选择一个玩家")
            return
        for item in sel:
            self.tree.delete(item)

    def _save(self):
        if self._load_error:
            messagebox.showerror("文件损坏", f"ops.json 解析失败: {self._load_error}\n为避免覆盖丢失名单, 本次不能保存。请先修复或备份该文件。", parent=self)
            return
        if getattr(self, "server_running", False):
            if not messagebox.askyesno("服务器正在运行", "服务器内存里也有一份 OP 名单, 关服或下次名单变动时会覆盖这个文件。仍要保存吗?", parent=self):
                return
        ops = []
        unresolved = []
        for item in self.tree.get_children():
            vals = self.tree.item(item, "values")
            name = vals[0]
            orig = self._original.get(str(name).lower(), {})
            uuid_val = orig.get("uuid")
            if not uuid_val or uuid_val == "00000000-0000-0000-0000-000000000000":
                uuid_val = _resolve_player_uuid(name, self.server_dir)
            if not uuid_val:
                unresolved.append(name)
                uuid_val = orig.get("uuid", "00000000-0000-0000-0000-000000000000")
            ops.append({
                "uuid": uuid_val,
                "name": name,
                "level": int(vals[1]),
                "bypassesPlayerLimit": vals[2] == "是",
            })
        if unresolved:
            messagebox.showwarning("部分 UUID 未查到",
                "以下玩家没查到真实 UUID (未进过服且 Mojang 查询失败), 其记录可能不生效:\n"
                + ", ".join(unresolved), parent=self)
        with open(self.ops_file + ".tmp", "w", encoding="utf-8") as f:
            _json.dump(ops, f, indent=2, ensure_ascii=False)
        os.replace(self.ops_file + ".tmp", self.ops_file)
        messagebox.showinfo("保存成功", f"已保存 {len(ops)} 个 OP 到 ops.json")
        self.destroy()


class BannedDialog(tk.Toplevel):
    """封禁管理"""

    def __init__(self, parent, server_dir):
        super().__init__(parent)
        self.server_dir = server_dir
        self.ban_file = os.path.join(server_dir, "banned-players.json")
        self._original = {}  # name.lower() -> 原始记录
        self._load_error = None
        self.server_running = False
        self.title("封禁管理")
        self.geometry("600x440")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self._build_ui()
        self._load_data()

    def _build_ui(self):
        pad = {"padx": 10, "pady": 5}
        main = ttk.Frame(self, padding=10)
        main.pack(fill="both", expand=True)

        cols = ("name", "reason", "created")
        self.tree = ttk.Treeview(main, columns=cols, show="headings", height=12)
        self.tree.heading("name", text="玩家名")
        self.tree.heading("reason", text="封禁原因")
        self.tree.heading("created", text="封禁时间")
        self.tree.column("name", width=140)
        self.tree.column("reason", width=260)
        self.tree.column("created", width=130, anchor="center")
        self.tree.pack(fill="both", expand=True, **pad)

        btn_row = ttk.Frame(main)
        btn_row.pack(fill="x", pady=(4, 0))
        ttk.Button(btn_row, text="封禁玩家", command=self._add_ban).pack(side="left", padx=4)
        ttk.Button(btn_row, text="解封", command=self._remove_ban).pack(side="left", padx=4)
        ttk.Button(btn_row, text="保存", command=self._save).pack(side="right", padx=4)

    def _load_data(self):
        self.tree.delete(*self.tree.get_children())
        bans = []
        if os.path.isfile(self.ban_file):
            try:
                with open(self.ban_file, "r", encoding="utf-8") as f:
                    bans = _json.load(f)
            except Exception as e:
                self._load_error = str(e)
        for b in bans:
            if isinstance(b, dict) and b.get("name"):
                self._original[str(b["name"]).lower()] = dict(b)
            self.tree.insert("", "end", values=(b.get("name", "?"), b.get("reason", ""), b.get("created", "")))

    def _add_ban(self):
        name = simpledialog.askstring("封禁玩家", "玩家名称:", parent=self)
        if not name:
            return
        reason = simpledialog.askstring("封禁原因", "原因 (可选):", parent=self) or ""
        created = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
        self.tree.insert("", "end", values=(name, reason, created))

    def _remove_ban(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("提示", "请先选择一个玩家")
            return
        for item in sel:
            self.tree.delete(item)

    def _save(self):
        if self._load_error:
            messagebox.showerror("文件损坏", f"banned-players.json 解析失败: {self._load_error}\n为避免覆盖丢失名单, 本次不能保存。请先修复或备份该文件。", parent=self)
            return
        if getattr(self, "server_running", False):
            if not messagebox.askyesno("服务器正在运行", "服务器内存里也有一份封禁名单, 关服或下次名单变动时会覆盖这个文件。仍要保存吗?", parent=self):
                return
        bans = []
        unresolved = []
        for item in self.tree.get_children():
            vals = self.tree.item(item, "values")
            name = vals[0]
            orig = self._original.get(str(name).lower(), {})
            uuid_val = orig.get("uuid")
            if not uuid_val or uuid_val == "00000000-0000-0000-0000-000000000000":
                uuid_val = _resolve_player_uuid(name, self.server_dir)
            if not uuid_val:
                unresolved.append(name)
                uuid_val = orig.get("uuid", "00000000-0000-0000-0000-000000000000")
            bans.append({
                "uuid": uuid_val,
                "name": name,
                "created": vals[2] or orig.get("created", ""),
                "source": orig.get("source", "Server"),
                "expires": orig.get("expires", "forever"),
                "reason": vals[1],
            })
        if unresolved:
            messagebox.showwarning("部分 UUID 未查到",
                "以下玩家没查到真实 UUID, 其封禁记录可能不生效:\n" + ", ".join(unresolved), parent=self)
        with open(self.ban_file + ".tmp", "w", encoding="utf-8") as f:
            _json.dump(bans, f, indent=2, ensure_ascii=False)
        os.replace(self.ban_file + ".tmp", self.ban_file)
        messagebox.showinfo("保存成功", f"已保存 {len(bans)} 条封禁到 banned-players.json")
        self.destroy()


class WebRemoteDialog(tk.Toplevel):
    """手机远程控制"""

    def __init__(self, parent, launcher):
        super().__init__(parent)
        self.launcher = launcher
        self.title("手机远程控制")
        self.geometry("480x360")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self._build_ui()
        self._load_values()

    def _build_ui(self):
        pad = {"padx": 10, "pady": 5}
        main = ttk.Frame(self, padding=10)
        main.pack(fill="both", expand=True)

        self.remote_var = tk.BooleanVar()
        ttk.Checkbutton(main, text="启用手机远程控制", variable=self.remote_var,
                        command=self._on_toggle).pack(anchor="w", **pad)

        row = ttk.Frame(main)
        row.pack(fill="x", **pad)
        ttk.Label(row, text="端口:").pack(side="left")
        self.port_var = tk.IntVar(value=8080)
        ttk.Spinbox(row, from_=1024, to=65535, textvariable=self.port_var, width=8).pack(side="left", padx=8)

        # 访问令牌
        tok_row = ttk.Frame(main)
        tok_row.pack(fill="x", **pad)
        ttk.Label(tok_row, text="访问令牌:").pack(side="left")
        self.token_var = tk.StringVar()
        self.token_entry = ttk.Entry(tok_row, textvariable=self.token_var, show="•",
                                     width=14, font=("Consolas", 11), justify="center")
        self.token_entry.pack(side="left", padx=8)
        self.show_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(tok_row, text="显示", variable=self.show_var, command=self._on_show).pack(side="left")
        ttk.Button(tok_row, text="重新生成", command=self._on_regen).pack(side="left", padx=10)

        # 状态显示
        self.status_label = ttk.Label(main, text="", font=("", 10))
        self.status_label.pack(fill="x", **pad)

        self.url_label = ttk.Label(main, text="", foreground="#555555", font=("Consolas", 10),
                                   wraplength=430, justify="left")
        self.url_label.pack(fill="x", **pad)

        btn_row = ttk.Frame(main)
        btn_row.pack(fill="x", pady=(12, 0))
        ttk.Button(btn_row, text="保存", command=self._on_save).pack(side="right", padx=4)
        ttk.Button(btn_row, text="取消", command=self._on_cancel).pack(side="right", padx=4)

    def _load_values(self):
        c = self.launcher.config
        self.remote_var.set(c.get("web_remote", False))
        self.port_var.set(int(c.get("web_port", 8080)))
        token = c.get("web_token", "")
        if not token:
            token = _generate_token()
            self.launcher.config["web_token"] = token
            self.launcher._save_config()
        self.token_var.set(token)
        self._update_status()

    def _on_toggle(self):
        self._update_status()

    def _on_show(self):
        self.token_entry.config(show="" if self.show_var.get() else "•")

    def _on_regen(self):
        self.token_var.set(_generate_token())
        self._update_status()

    def _update_status(self):
        if self.remote_var.get():
            self.status_label.config(text="服务启动后支持 HTTPS（需令牌访问）：", foreground="#2e7d32")
            url = f"https://{_local_ip()}:{self.port_var.get()}"
            self.url_label.config(text=f"   {url}/?token={self.token_var.get()}")
        else:
            self.status_label.config(text="远程控制已关闭", foreground="#888")
            self.url_label.config(text="")

    def _on_save(self):
        self.launcher.config["web_remote"] = self.remote_var.get()
        self.launcher.config["web_port"] = self.port_var.get()
        token = self.token_var.get().strip().upper()
        if token and len(token) < 8:
            messagebox.showwarning("令牌太短",
                                   "访问令牌至少 8 位, 太短容易被猜。已为你生成一个随机令牌。",
                                   parent=self)
            token = _generate_token()
        self.launcher.config["web_token"] = token if token else _generate_token()
        self.launcher._save_config()
        self.launcher._apply_web_remote()
        self.destroy()

    def _on_cancel(self):
        self.destroy()


# ──── 手机远程 Web 控制台 ────

MOBILE_HTML = r"""<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<meta name="theme-color" content="#0b0e14">
<title>MC 远程控制</title>
<style>
:root{
  --bg:#f4f4f5; --panel:#ffffff; --panel2:#f0f0f2; --border:#dcdce0;
  --txt:#1d1d1f; --muted:#6e6e73; --accent:#1d1d1f;
  --green:#2e7d32; --red:#b3261e; --orange:#8a6d1a; --yellow:#8a6d1a;
}
*{margin:0;padding:0;box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html{-webkit-text-size-adjust:100%}
body{
  background:var(--bg);
  color:var(--txt);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"PingFang SC","Microsoft YaHei",sans-serif;
  min-height:100vh;max-width:560px;margin:0 auto;padding:16px 14px 96px;
}
header{display:flex;align-items:center;justify-content:space-between;padding:2px 2px 14px}
header .brand{display:flex;align-items:center;gap:10px}
.logo{width:34px;height:34px;border-radius:8px;background:var(--accent);color:#fff;
  display:flex;align-items:center;justify-content:center;font-size:.78rem;font-weight:700;letter-spacing:.5px}
header h1{font-size:1rem;font-weight:600}
header .sub{font-size:.72rem;color:var(--muted);margin-top:2px}
.conn{display:flex;align-items:center;gap:6px;font-size:.72rem;color:var(--muted)}
.conn .c-dot{width:8px;height:8px;border-radius:50%;background:var(--green)}
.conn.off .c-dot{background:var(--red)}

.card{background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:14px 16px;margin-bottom:10px}
.card h3{font-size:.78rem;color:var(--muted);font-weight:600;margin-bottom:10px}

.hero{display:flex;align-items:center;gap:14px}
.hero .pill{display:flex;align-items:center;gap:7px;padding:6px 12px;border-radius:999px;font-weight:600;font-size:.88rem;border:1px solid var(--border)}
.pill.run{background:#e6f2e7;color:var(--green)}
.pill.stop{background:#f9e9e8;color:var(--red)}
.pill .dot{width:8px;height:8px;border-radius:50%;display:inline-block}
.pill.run .dot{background:var(--green)}
.pill.stop .dot{background:var(--red)}
.hero .addr{font-size:.76rem;color:var(--muted);margin-top:5px;font-family:ui-monospace,Consolas,monospace}
.hero .motd{font-size:.92rem;color:var(--txt);margin-top:2px;word-break:break-all}

.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}
.stat{background:var(--panel2);border-radius:8px;padding:9px 6px;text-align:center}
.stat .v{font-size:1.05rem;font-weight:600;color:var(--txt);line-height:1.2}
.stat .k{font-size:.66rem;color:var(--muted);margin-top:3px}
.stat .v.good{color:var(--green)} .stat .v.bad{color:var(--red)} .stat .v.mid{color:var(--orange)}

.actions{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
.act{border:1px solid var(--border);border-radius:8px;padding:11px 6px;font-size:.9rem;font-weight:600;cursor:pointer;
  background:var(--panel);color:var(--txt);transition:background .12s}
.act:active{background:var(--panel2)}
.act.start{background:var(--green);border-color:var(--green);color:#fff}
.act.stop{background:var(--red);border-color:var(--red);color:#fff}
.act:disabled{opacity:.45;cursor:not-allowed}
.act.busy{opacity:.6;pointer-events:none}

.players{display:flex;flex-wrap:wrap;gap:6px;min-height:10px}
.player-tag{background:var(--panel2);color:var(--txt);border:1px solid var(--border);padding:4px 11px;border-radius:999px;font-size:.8rem}
.empty{color:var(--muted);font-size:.8rem}

.console-tools{display:flex;align-items:center;gap:12px;margin-bottom:10px}
.console-tools h3{margin:0}
.console-tools .spacer{flex:1}
.tgl{display:flex;align-items:center;gap:5px;font-size:.72rem;color:var(--muted);cursor:pointer;user-select:none}
.tgl input{accent-color:var(--accent);width:14px;height:14px}
.iconbtn{background:var(--panel);border:1px solid var(--border);color:var(--muted);border-radius:6px;
  padding:4px 10px;font-size:.72rem;cursor:pointer}
.iconbtn:active{color:var(--txt)}
.console{background:#1b1b1b;border-radius:8px;padding:12px;color:#d4d4d4;
  font-family:ui-monospace,Consolas,"Courier New",monospace;font-size:.72rem;height:300px;overflow-y:auto;
  white-space:pre-wrap;word-break:break-all;line-height:1.55}
.console .ln{display:block}
.console .t{color:#7a7a7a;margin-right:6px}
.console .ln.err{color:#e08a85}
.console .ln.warn{color:#d3b26a}
.console .ln.ok{color:#93c493}
.console .ln.player{color:#a9bedd}
.console .ln.cmd{color:#d4d4d4;font-weight:600}
.console::-webkit-scrollbar{width:6px}
.console::-webkit-scrollbar-thumb{background:#3a3a3a;border-radius:3px}
.console .hint{color:#6a6a6a}

.cmdbar{position:fixed;left:0;right:0;bottom:0;max-width:560px;margin:0 auto;padding:10px 14px calc(10px + env(safe-area-inset-bottom));
  background:var(--bg)}
.cmdbar .wrap{display:flex;gap:8px;background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:5px}
.cmdbar input{flex:1;background:transparent;border:none;outline:none;color:var(--txt);font-size:.92rem;padding:9px 8px;min-width:0}
.cmdbar button{border:none;border-radius:7px;background:var(--accent);
  color:#fff;font-weight:600;padding:0 16px;font-size:.88rem;cursor:pointer}
.cmdbar button:disabled{opacity:.45}

#toast{position:fixed;top:16px;left:50%;transform:translateX(-50%) translateY(-80px);z-index:99;
  background:var(--panel);border:1px solid var(--border);color:var(--txt);padding:9px 16px;border-radius:8px;
  font-size:.84rem;transition:transform .25s;max-width:88vw}
#toast.show{transform:translateX(-50%) translateY(0)}
#toast.err{border-color:var(--red);color:var(--red)}
#toast.ok{border-color:var(--green);color:var(--green)}

#lock{position:fixed;inset:0;background:var(--bg);z-index:50;
  display:flex;align-items:center;justify-content:center;padding:24px}
#lock.hide{display:none}
#lock .box{width:100%;max-width:320px;background:var(--panel);border:1px solid var(--border);border-radius:12px;
  padding:24px 22px;text-align:center}
#lock .logo{width:48px;height:48px;font-size:.85rem;margin:0 auto 14px;border-radius:10px;
  background:var(--accent);color:#fff;display:flex;align-items:center;justify-content:center}
#lock h2{font-size:1.05rem;font-weight:600;margin-bottom:6px}
#lock p{font-size:.78rem;color:var(--muted);margin-bottom:18px}
#lock input{width:100%;background:var(--panel);border:1px solid var(--border);border-radius:8px;color:var(--txt);
  padding:11px 14px;font-size:1.05rem;text-align:center;letter-spacing:4px;font-family:ui-monospace,Consolas,monospace;
  text-transform:uppercase;outline:none}
#lock input:focus{border-color:var(--accent)}
#lock button{margin-top:12px;width:100%;border:none;border-radius:8px;padding:12px;font-size:.92rem;font-weight:600;
  color:#fff;background:var(--accent);cursor:pointer}
#lock .err{color:var(--red);font-size:.76rem;margin-top:10px;min-height:1em}

footer{text-align:center;color:var(--muted);font-size:.7rem;margin-top:8px}
</style>
</head>
<body>
<div id="lock">
  <div class="box">
    <div class="logo">MC</div>
    <h2>访问受保护</h2>
    <p>请输入访问令牌以继续</p>
    <input id="tokenInput" type="text" autocomplete="off" spellcheck="false" enterkeyhint="done" placeholder="访问令牌">
    <button onclick="unlock()">进入控制台</button>
    <div class="err" id="lockErr"></div>
  </div>
</div>

<header>
  <div class="brand">
    <div class="logo">MC</div>
    <div>
      <h1>MC 远程控制</h1>
      <div class="sub" id="subtitle">正在连接…</div>
    </div>
  </div>
  <div class="conn" id="conn"><span class="c-dot"></span><span id="connTxt">连接中</span></div>
</header>

<div class="card">
  <div class="hero">
    <div class="pill stop" id="pill"><span class="dot"></span><span id="status">已停止</span></div>
    <div>
      <div class="motd" id="motd">—</div>
      <div class="addr" id="addr"></div>
    </div>
  </div>
</div>

<div class="card">
  <h3>实时状态</h3>
  <div class="stats">
    <div class="stat"><div class="v" id="stPlayers">0</div><div class="k">玩家</div></div>
    <div class="stat"><div class="v" id="stMem">--</div><div class="k">内存</div></div>
    <div class="stat"><div class="v" id="stTps">--</div><div class="k">TPS</div></div>
    <div class="stat"><div class="v" id="stUptime">--</div><div class="k">运行</div></div>
  </div>
</div>

<div class="card">
  <h3>控制</h3>
  <div class="actions">
    <button class="act start" id="btnStart" onclick="doAction('start')">启动</button>
    <button class="act stop" id="btnStop" onclick="doAction('stop')" disabled>停止</button>
    <button class="act restart" id="btnRestart" onclick="doAction('restart')" disabled>重启</button>
  </div>
</div>

<div class="card">
  <h3>在线玩家 <span id="playerCount" style="color:var(--muted)">0/0</span></h3>
  <div class="players" id="playerList"><span class="empty">暂无玩家</span></div>
</div>

<div class="card">
  <div class="console-tools">
    <h3>控制台</h3>
    <div class="spacer"></div>
    <label class="tgl"><input type="checkbox" id="autoScroll" checked>自动滚动</label>
    <button class="iconbtn" onclick="clearConsole()">清空</button>
    <button class="iconbtn" onclick="lock()">锁定</button>
  </div>
  <div class="console" id="console"><span class="hint">加载中…</span></div>
</div>

<footer>数据每 2 秒自动刷新 · 仅限局域网使用</footer>

<div class="cmdbar">
  <div class="wrap">
    <input id="cmd" placeholder="输入服务器命令… (↑/↓ 历史)" autocomplete="off" enterkeyhint="send">
    <button id="sendBtn" onclick="sendCmd()" disabled>发送</button>
  </div>
</div>

<div id="toast"></div>

<script>
var state={running:false,lastConsole:'',hist:[],hIdx:-1,seenConsole:new Set()};
var AUTH='';
var $=function(id){return document.getElementById(id)};
function getToken(){if(!AUTH)AUTH=localStorage.getItem('mc_token')||'';return AUTH}
function authHeaders(extra){var h={'X-Auth-Token':getToken()};if(extra)for(var k in extra)h[k]=extra[k];return h}
function lock(){AUTH='';localStorage.removeItem('mc_token');$('lock').classList.remove('hide');setOnline(false);$('tokenInput').focus()}
async function unlock(){
  var v=$('tokenInput').value.trim().toUpperCase();
  $('lockErr').textContent='';
  if(!v){$('lockErr').textContent='请输入访问令牌';return}
  try{
    var r=await fetch('/api/status',{headers:{'X-Auth-Token':v}});
    if(r.status===401){$('lockErr').textContent='令牌错误，请重试';return}
    AUTH=v;localStorage.setItem('mc_token',v);
    $('lock').classList.add('hide');$('tokenInput').value='';
    refresh();
  }catch(e){$('lockErr').textContent='无法连接服务器'}
}
function toast(msg,type){
  var t=$('toast');t.textContent=msg;t.className='';
  if(type)t.className=type;
  t.classList.add('show');
  clearTimeout(t._tm);t._tm=setTimeout(function(){t.classList.remove('show')},2200);
}
function fmtUptime(s){
  if(!s)return '--';
  var d=Math.floor(s/86400),h=Math.floor(s%86400/3600),m=Math.floor(s%3600/60);
  if(d)return d+'天'+h+'时';
  if(h)return h+'时'+m+'分';
  if(m)return m+'分';
  return s+'秒';
}
function setPill(run){
  $('pill').className='pill '+(run?'run':'stop');
  $('status').textContent=run?'运行中':'已停止';
  $('btnStart').disabled=run;
  $('btnStop').disabled=!run;
  $('btnRestart').disabled=!run;
  $('sendBtn').disabled=!run;
  state.running=run;
}
function renderPlayers(d){
  var pl=$('playerList');pl.innerHTML='';
  var names=(d.playerNames||[]).slice(0,50);
  $('playerCount').textContent=d.playerCount+'/'+d.maxPlayers;
  if(!names.length){pl.innerHTML='<span class="empty">暂无玩家</span>';return}
  names.forEach(function(n){
    var t=document.createElement('span');t.className='player-tag';
    t.textContent=n;
    pl.appendChild(t);
  });
}
function escapeHtml(s){return String(s).replace(/[&<>"']/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
function setStat(id,val,cls){
  var el=$(id);el.textContent=val;el.className='v'+(cls?' '+cls:'');
}
function renderStatus(d){
  setPill(d.running);
  $('motd').textContent=d.motd||'—';
  $('addr').textContent=(d.host||'')+':'+d.port;
  setStat('stPlayers',d.playerCount);
  var mem=d.memory||'--';
  setStat('stMem',mem);
  var tps=d.tps;
  if(tps==null||tps<=0){setStat('stTps','--')}
  else{setStat('stTps',tps.toFixed(1),tps>=19?'good':tps>=15?'mid':'bad')}
  setStat('stUptime',fmtUptime(d.uptime));
  renderPlayers(d);
}
function renderConsole(lines,levels){
  var el=$('console');
  var key=lines.join('\n');
  if(key===state.lastConsole)return;
  state.lastConsole=key;
  if(!lines.length){el.innerHTML='<span class="hint">(空)</span>';return}
  el.innerHTML=lines.map(function(l,i){
    var lv=levels&&levels[i]||'info';
    var cls=lv==='error'?'err':lv==='warn'?'warn':lv==='success'?'ok':lv==='player'?'player':lv==='command'?'cmd':'';
    var m=l.match(/^\[(\d\d:\d\d:\d\d)\]\s?/);
    var t=m?m[1]:'';var body=m?l.slice(m[0].length):l;
    return '<span class="ln '+(cls?' '+cls:'')+'">'+(t?'<span class="t">'+t+'</span>':'')+escapeHtml(body)+'</span>';
  }).join('');
  if($('autoScroll').checked)el.scrollTop=el.scrollHeight;
}
async function refresh(){
  try{
    var r=await fetch('/api/status',{headers:authHeaders()});
    if(r.status===401){lock();return}
    var d=await r.json();
    renderStatus(d);
    var cr=await fetch('/api/console',{headers:authHeaders()});
    var cd=await cr.json();
    renderConsole(cd.lines||[],cd.levels||[]);
    setOnline(true);
  }catch(e){setOnline(false)}
}
function setOnline(on){
  var c=$('conn');c.className='conn'+(on?'':' off');
  $('connTxt').textContent=on?'已连接':'连接断开';
  $('subtitle').textContent=on?(state.running?'服务器运行中':'服务器已停止'):'无法连接服务器';
}
async function doAction(action){
  if(action==='stop'||action==='restart'){
    if(!confirm(action==='stop'?'确定要停止服务器吗？':'确定要重启服务器吗？'))return;
  }
  var busy=document.querySelector('.act.busy');
  try{
    var r=await fetch('/api/'+action,{method:'POST',headers:authHeaders({'Content-Type':'application/json'})});
    if(r.status===401){lock();return}
    var d=await r.json();
    if(d&&d.message)toast(d.message,d.success===false?'err':'ok');
  }catch(e){toast('请求失败', 'err')}
}
async function sendCmd(){
  var inp=$('cmd');var c=inp.value.trim();
  if(!c)return;
  state.hist.push(c);state.hIdx=state.hist.length;
  inp.value='';
  try{
    var r=await fetch('/api/command',{method:'POST',body:JSON.stringify({cmd:c}),headers:authHeaders({'Content-Type':'application/json'})});
    if(r.status===401){lock();return}
    var d=await r.json();
    if(d&&d.message)toast(d.message,d.success===false?'err':'ok');
  }catch(e){toast('发送失败','err')}
  refresh();
}
function clearConsole(){state.lastConsole='__reset__';$('console').innerHTML='<span class="hint">(已清空显示，服务器日志仍在记录)</span>'}
document.addEventListener('keydown',function(e){
  if(document.activeElement!==$('cmd'))return;
  if(e.key==='ArrowUp'){if(state.hist.length){state.hIdx=Math.max(0,state.hIdx-1);$('cmd').value=state.hist[state.hIdx]||''}e.preventDefault()}
  else if(e.key==='ArrowDown'){if(state.hist.length){state.hIdx=Math.min(state.hist.length,state.hIdx+1);$('cmd').value=state.hist[state.hIdx]||''}e.preventDefault()}
});
setInterval(function(){if($('lock').classList.contains('hide'))refresh()},2000);
$('tokenInput').addEventListener('keydown',function(e){if(e.key==='Enter')unlock()});
(function(){
  var m=location.search.match(/[?&]token=([^&]+)/i);
  if(m){var t=decodeURIComponent(m[1]).trim().toUpperCase();if(t){AUTH=t;localStorage.setItem('mc_token',t)}}
})();
if(getToken()){$('lock').classList.add('hide');refresh();}else{$('tokenInput').focus()}
</script>
</body>
</html>"""


import http.server as _http_server
import urllib.parse as _urlparse
import socket as _socket
import ssl as _ssl


def _ensure_ssl_cert(launcher):
    """确保 SSL 证书存在，不存在则自签"""
    cert_dir = launcher._server_path()
    cert_path = os.path.join(cert_dir, "server.cert")
    key_path = os.path.join(cert_dir, "server.key")
    if os.path.isfile(cert_path) and os.path.isfile(key_path):
        return cert_path, key_path
    # 尝试用 openssl 生成
    try:
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048",
            "-keyout", key_path, "-out", cert_path,
            "-days", "3650", "-nodes",
            "-subj", "/CN=MC-Server-Launcher",
            "-addext", f"subjectAltName=DNS:localhost,IP:127.0.0.1,IP:{_local_ip()}"
        ], capture_output=True, timeout=10, check=True)
        return cert_path, key_path
    except Exception:
        pass
    # 回退：纯 Python 生成 PEM
    try:
        from cryptography import x509
        from cryptography.x509.oid import NameOID
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        import datetime

        import ipaddress as _ipaddr
        _san_list = [x509.DNSName("localhost"), x509.IPAddress(_ipaddr.IPv4Address("127.0.0.1"))]
        try:
            _lan = _local_ip()
            if _lan != "127.0.0.1":
                _san_list.append(x509.IPAddress(_ipaddr.IPv4Address(_lan)))
        except Exception:
            pass
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "MC-Server-Launcher")])
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(datetime.datetime.utcnow())
            .not_valid_after(datetime.datetime.utcnow() + datetime.timedelta(days=3650))
            .add_extension(x509.SubjectAlternativeName(_san_list), critical=False)
            .sign(key, hashes.SHA256())
        )
        with open(key_path, "wb") as f:
            f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
        with open(cert_path, "wb") as f:
            f.write(cert.public_bytes(serialization.Encoding.PEM))
        return cert_path, key_path
    except ImportError:
        pass
    except Exception:
        pass

    # 注: 不再自动 pip 安装 cryptography (离线会卡住且来源不可控);
    # 没有 openssl 也没有 cryptography 时返回 None, 上层会降级为 HTTP 并给出提示。
    return None, None


class WebServer:
    """内置 HTTP/HTTPS 服务器，提供手机端远程控制"""

    def __init__(self, launcher, host="0.0.0.0", port=8080):
        self.launcher = launcher
        self.host = host
        self.port = port
        self.server = None
        self.thread = None
        self._console_lines = []
        self._console_levels = []
        self._ssl_cert = None
        self._ssl_key = None

    def start(self):
        if self.server:
            return
        handler = self._make_handler()
        _http_server.ThreadingHTTPServer.daemon_threads = True
        self.server = _http_server.ThreadingHTTPServer((self.host, self.port), handler)
        # 尝试加载 SSL 证书
        cert_path, key_path = _ensure_ssl_cert(self.launcher)
        if cert_path and key_path:
            try:
                ctx = _ssl.SSLContext(_ssl.PROTOCOL_TLS_SERVER)
                ctx.load_cert_chain(cert_path, key_path)
                self.server.socket = ctx.wrap_socket(self.server.socket, server_side=True)
                self._ssl_cert = cert_path
                self._ssl_key = key_path
            except Exception:
                pass
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        server, self.server = self.server, None
        if server:
            def _shutdown():
                try:
                    server.shutdown()
                except Exception:
                    pass
                try:
                    server.server_close()
                except Exception:
                    pass
            threading.Thread(target=_shutdown, daemon=True).start()

    def is_running(self):
        return self.server is not None

    def has_ssl(self):
        return self._ssl_cert is not None

    def _make_handler(self):
        outer = self

        class Handler(_http_server.BaseHTTPRequestHandler):
            timeout = 30   # 慢连接超时, 防连接洪水耗尽线程
            def log_message(inner_self, *args):
                pass  # 静默

            def _json(inner_self, data, code=200):
                inner_self.send_response(code)
                inner_self.send_header("Content-Type", "application/json; charset=utf-8")
                inner_self.end_headers()
                inner_self.wfile.write(_json.dumps(data, ensure_ascii=False).encode("utf-8"))

            def _read_body(inner_self):
                try:
                    length = int(inner_self.headers.get("Content-Length", 0))
                except Exception:
                    return {}
                if length <= 0:
                    return {}
                if length > 65536:
                    return {}
                try:
                    return _json.loads(inner_self.rfile.read(length))
                except Exception:
                    return {}

            def _authorized(inner_self):
                expected = outer.launcher.config.get("web_token", "")
                if not expected:
                    return False  # 没设置令牌时拒绝, 不放行
                token = (inner_self.headers.get("X-Auth-Token") or "").strip()
                if token:
                    return hmac.compare_digest(token, expected)
                auth = (inner_self.headers.get("Authorization") or "").strip()
                if auth.lower().startswith("bearer "):
                    return hmac.compare_digest(auth[7:].strip(), expected)
                q = _urlparse.parse_qs(_urlparse.urlparse(inner_self.path).query)
                qt = (q.get("token") or [""])[0]
                if qt:
                    return hmac.compare_digest(qt, expected)
                return False

            def do_GET(inner_self):
                p = _urlparse.urlparse(inner_self.path).path
                if p == "/":
                    inner_self.send_response(200)
                    inner_self.send_header("Content-Type", "text/html; charset=utf-8")
                    inner_self.end_headers()
                    inner_self.wfile.write(MOBILE_HTML.encode("utf-8"))
                    return
                if not inner_self._authorized():
                    inner_self._json({"error": "unauthorized"}, 401)
                    return
                if p == "/api/status":
                    launcher = outer.launcher
                    uptime = 0
                    if launcher.running and launcher.start_time:
                        uptime = int(time.time() - launcher.start_time)
                    names = sorted(launcher._player_names) if launcher.running else []
                    inner_self._json({
                        "running": launcher.running,
                        "playerCount": launcher.player_count if launcher.running else 0,
                        "playerNames": names,
                        "maxPlayers": launcher.config.get("max_players", 20),
                        "memory": getattr(launcher, "_mem_text", "--"),
                        "port": launcher.config.get("port", 25565),
                        "host": outer.get_local_ip(),
                        "motd": launcher.config.get("motd", "A Minecraft Server"),
                        "tps": launcher.tps if (time.time() - getattr(launcher, "_tps_time", 0) <= 60) else 0,
                        "uptime": uptime,
                    })
                elif p == "/api/console":
                    inner_self._json({
                        "lines": list(outer._console_lines)[-60:],
                        "levels": list(outer._console_levels)[-60:],
                    })
                else:
                    inner_self._json({"error": "not found"}, 404)

            def do_POST(inner_self):
                p = _urlparse.urlparse(inner_self.path).path
                if not inner_self._authorized():
                    inner_self._json({"error": "unauthorized"}, 401)
                    return
                body = inner_self._read_body()
                launcher = outer.launcher

                if p == "/api/start":
                    if launcher.running:
                        inner_self._json({"success": False, "message": "已在运行"})
                    else:
                        launcher.root.after(0, launcher._start_server)
                        inner_self._json({"success": True, "message": "正在启动"})
                elif p == "/api/stop":
                    launcher.root.after(0, launcher._stop_server)
                    inner_self._json({"success": True, "message": "正在停止"})
                elif p == "/api/restart":
                    launcher.root.after(0, launcher._restart_server)
                    inner_self._json({"success": True, "message": "正在重启"})
                elif p == "/api/command":
                    cmd = body.get("cmd", "").strip()
                    if cmd and launcher.running and launcher._write_stdin(cmd):
                        inner_self._json({"success": True, "message": f"已发送: {cmd}"})
                    else:
                        inner_self._json({"success": False, "message": "服务端未运行"})
                else:
                    inner_self._json({"error": "not found"}, 404)

        return Handler

    def get_local_ip(self):
        try:
            s = _socket.socket(_socket.AF_INET, _socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return "127.0.0.1"

    def get_url(self):
        proto = "https" if self._ssl_cert else "http"
        return f"{proto}://{self.get_local_ip()}:{self.port}"


def _decode_server_line(raw, local_enc="utf-8"):
    """解码一行服务端输出。Java 在中文 Windows (Java 17) 输出 GBK, Java 21 又默认 UTF-8,
    而且 GBK 字节有时也能被 UTF-8 "成功"解码成乱码, 所以候选编码都试一遍再打分选:
    常用汉字和 ASCII 加分, 生僻字不加分, 替换符/西里尔等乱码常见区扣分。
    (短句里生僻字组合是乱码的典型特征, 真中文以常用字为主。)"""
    _COMMON = set(
        "的一是了不在有个人这上中大为来我到出要以时和地们得可下对生也子就过能他会多发说而于自之用年行家方后作成开面事好小心前所道法如进着同经分定都然与本还其当起动已两点从问里主实天高去现长此三将无国全文每个平来代么间种世明尔东山万体命此想看因些向并提直员做车活更门头总数问先新通物手析期目区究达续组政象域数罗克格申方确候导师统观先压型确育状提管置县统器温个积局济整史圆始周厂查素府际半须红引买制究攻转展府置随坐接破车难过响求亚太千美获较响技完件世界启动服务端玩家加入离开游戏正在加载准备完成错误警告失败成功停止重启备份恢复设置目录文件路径核心版本内存参数网络连接断开超时登录退出聊天命令广播系统信息调试测试用户密码令牌远程控制本地局域网公网手机网页浏览器显示隐藏点击选择输入输出保存读取删除修改添加更新刷新状态运行关闭开启禁用启用默认自定义简单困难和平创造生存冒险旁观模式难度规则权限管理封禁白名单黑名单名单地址端口数字时间日期秒分小时天周年月日早上下午晚上今天明天昨天现在已经如果因为所以但是而且或者虽然然后之前之后自己别人大家我们你们他们这个那个哪个什么怎么为什么多少可以需要应该必须想要知道觉得希望喜欢谢谢请问问题回答知道认识朋友家人老师学生工作学习生活快乐健康平安区块生物村民铁傀儡末影龙凋灵苦力怕僵尸骷髅蜘蛛洞穴矿工钻石黄金铁石木头泥土沙子水火岩浆地狱下界末地要塞神殿村庄农场刷怪塔红石活塞漏斗箱子附魔经验等级生命饥饿攻击防御武器工具盔甲剑弓箭盾牌药水信标地图种子坐标高度深度宽度长度速度力量跳跃挖掘建造破坏放置合成熔炉工作台铁砧附魔台酿造台零一二三四五六七八九十百千万亿上下左右前后里外大小多少长短高低远近快慢轻重新旧好坏对错开关来去上下"
    )

    def _score(t):
        sc = 0
        for ch in t:
            o = ord(ch)
            if ch in _COMMON:
                sc += 3
            elif 0x4E00 <= o <= 0x9FFF:
                sc += 0
            elif 0x20 <= o < 0x7F:
                sc += 1
            elif o == 0xFFFD or 0x0370 <= o <= 0x04FF or 0xE000 <= o <= 0xF8FF:
                sc -= 3 if o == 0xFFFD else 2
            elif o < 0x20 and ch != "\t":
                sc -= 2
        return sc

    candidates = []
    for enc in dict.fromkeys(["utf-8", local_enc, "gbk"]):
        try:
            candidates.append(raw.decode(enc))
        except (UnicodeDecodeError, LookupError):
            pass
    if not candidates:
        return raw.decode(local_enc, errors="replace")
    return max(candidates, key=_score)


# ──── 玩家日志查询 ────
# 数据来源: 服务端 logs/ 下的 latest.log 与按日期轮转的 YYYY-MM-DD-N.log(.gz),
# 服务器不用开着也能查。只认系统消息格式 (和在线人数统计同一原则),
# 玩家在聊天里打出同样的字不会误记; 聊天本身按 <名字> 内容 格式单独记录。
# 登录行里带玩家 IP, 这里不展示。
# 兼容两种日志格式: 原版/Spigot/Paper 的 [HH:MM:SS] [线程/等级]: 与
# Forge/NeoForge 的 [31Jul2026 21:07:20.524] [线程/等级] [记录器/]: (中文系统月份写作 7月)。

_LOG_LINE_RE = re.compile(
    r"^\[(?:(\d{1,2})\s*([A-Za-z]{3,9}|\d{1,2}月|[一二三四五六七八九十]{1,2}月)\s*(\d{4})\s+)?"
    r"(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?\] \[[^\]]+\](?: \[[^\]]*\])?: (.*)$")
_MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
           "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
           "一月": 1, "二月": 2, "三月": 3, "四月": 4, "五月": 5, "六月": 6,
           "七月": 7, "八月": 8, "九月": 9, "十月": 10, "十一月": 11, "十二月": 12}
_LOG_FILE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})-(\d+)\.log(\.gz)?$")
_UUID_FULL_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_UUID_RAW_RE = re.compile(r"^[0-9a-fA-F]{32}$")
_PNAME = r"([\w\u4e00-\u9fff]{1,32})"
_RE_JOIN = re.compile(rf"^{_PNAME} (?:has )?joined the game$")
_RE_LEAVE = re.compile(rf"^{_PNAME} left the game$")
_RE_UUID_LINE = re.compile(rf"^UUID of player {_PNAME} is ([0-9a-fA-F-]{{36}})$")
_RE_CHAT = re.compile(rf"^(?:\[Not Secure\] )?<{_PNAME}> (.*)$")
_RE_COMMAND = re.compile(rf"^{_PNAME} issued server command: (.*)$")
_RE_COMMAND_FEEDBACK = re.compile(rf"^\[{_PNAME}: (.*)\]$")
_RE_ADVANCEMENT = re.compile(
    rf"^{_PNAME} has (?:made the advancement|completed the challenge|reached the goal) \[(.+)\]$")
_RE_ACHIEVEMENT_OLD = re.compile(
    rf"^{_PNAME} has just earned the achievement \[(.+)\]$")   # 1.12 之前
_RE_DISCONNECT = re.compile(rf"^{_PNAME} lost connection: (.*)$")
_RE_KICKED_A = re.compile(rf"^Kicked {_PNAME} from the game:?\s*(.*)$")
_RE_KICKED_B = re.compile(rf"^{_PNAME} was kicked(?: from the game)?:?\s*(.*)$")

# 原版死亡消息的开头 (名字之后的部分); 只对正在查询的玩家判定, 误判面很小
_DEATH_STARTERS = (
    "was slain", "was shot", "was killed", "was fireballed", "was pummeled",
    "was pricked", "walked into", "drowned", "suffocated", "was squished",
    "was squashed", "experienced kinetic energy", "blew up", "was blown up",
    "hit the ground", "fell ", "was doomed to fall", "was impaled",
    "went up in flames", "burned to death", "was burnt", "went off with a bang",
    "tried to swim in lava", "was struck by lightning",
    "discovered the floor was lava", "starved to death", "was poked to death",
    "was stung", "was obliterated", "died", "withered away",
    "was frozen to death", "froze to death", "was skewered", "was roasted",
)

# 事件类型 -> 过滤器分组
_LOG_EVENT_GROUPS = {
    "上线": "上下线", "下线": "上下线", "聊天": "聊天", "指令": "指令",
    "成就": "成就", "死亡": "死亡", "击杀": "死亡",
    "断线": "断线", "被踢": "断线",
}


def _parse_log_line(line):
    """解析一行日志 -> (日期或None, 时, 分, 秒, 消息); 不是日志行返回 None。
    Forge/NeoForge 的行里自带日期, 原版/Spigot/Paper 只有时间, 日期靠文件名推。"""
    m = _LOG_LINE_RE.match(line)
    if not m:
        return None
    explicit = None
    if m.group(3):
        mon_text = m.group(2).lower()
        month = _MONTHS.get(mon_text[:3]) or _MONTHS.get(mon_text)
        if month is None and mon_text.endswith("月") and mon_text[:-1].isdigit():
            month = int(mon_text[:-1])
        if month:
            try:
                explicit = date(int(m.group(3)), month, int(m.group(1)))
            except ValueError:
                explicit = None
    return (explicit, int(m.group(4)), int(m.group(5)), int(m.group(6)), m.group(7))


def _fmt_duration(seconds):
    if seconds is None:
        return "未知"
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}秒"
    if seconds < 3600:
        return f"{seconds // 60}分{seconds % 60}秒"
    if seconds < 86400:
        return f"{seconds // 3600}小时{seconds % 3600 // 60}分"
    return f"{seconds // 86400}天{seconds % 86400 // 3600}小时"


def _normalize_uuid(text):
    """把带/不带连字符的 UUID 统一成小写带连字符形式; 不是 UUID 返回 None。"""
    t = (text or "").strip()
    if _UUID_FULL_RE.match(t):
        return t.lower()
    if _UUID_RAW_RE.match(t):
        t = t.lower()
        return f"{t[0:8]}-{t[8:12]}-{t[12:16]}-{t[16:20]}-{t[20:32]}"
    return None


def _log_files(server_dir, days=None):
    """列出要扫的日志文件, 按时间先后排好。
    返回 [(路径, 基准日期或None, 是否latest)]; latest.log 基准日期未知, 扫完再推。"""
    logs_dir = os.path.join(server_dir, "logs")
    dated, latest = [], None
    try:
        names = os.listdir(logs_dir)
    except OSError:
        return []
    cutoff = None
    if days:
        cutoff = datetime.now().date() - timedelta(days=days - 1)
    for name in names:
        path = os.path.join(logs_dir, name)
        if not os.path.isfile(path):
            continue
        if name == "latest.log":
            latest = (path, None, True)
            continue
        m = _LOG_FILE_RE.match(name)
        if not m:
            continue
        try:
            base = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        if cutoff and base < cutoff:
            continue
        dated.append((base, int(m.group(4)), path))
    dated.sort()
    result = [(path, base, False) for base, _seq, path in dated]
    if latest:
        result.append(latest)
    return result


def _known_players_from_json(server_dir):
    """从 usercache / ops / 封禁 / 白名单里收集已知玩家 name.lower() -> {name, uuid}。"""
    players = {}
    for fname in ("usercache.json", "ops.json", "banned-players.json", "whitelist.json"):
        try:
            with open(os.path.join(server_dir, fname), "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        if not isinstance(data, list):
            continue
        for entry in data:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "").strip()
            if not name:
                continue
            rec = players.setdefault(name.lower(), {"name": name, "uuid": None})
            if entry.get("uuid") and not rec["uuid"]:
                rec["uuid"] = _normalize_uuid(str(entry["uuid"]))
    return players


def _candidate_needles(want_names):
    """要在原始字节里找的关键词 (小写): (字节串, 是否要求名字边界)。
    模组服日志动辄几百万行刷屏, 逐行解码处理会把界面拖卡;
    先用 bytes.find 在 C 层定位候选行, 只解码真正相关的那几行。"""
    if want_names is None:
        return [(b"joined the game", False), (b"uuid of player", False)]
    needles = []
    for name in want_names:
        for enc in ("utf-8", "gbk"):
            try:
                needles.append((name.encode(enc).lower(), True))
            except Exception:
                pass
    needles += [(b"stopping the server", False), (b"stopping server", False)]
    return needles


def _is_name_boundary(data, start, end):
    """名字前后必须是分隔符, 避免玩家名叫 x 时匹配到刷屏行里的 x=坐标。"""
    before = data[start - 1:start] if start > 0 else b" "
    after = data[end:end + 1] if end < len(data) else b" "
    return before in b" <[:" and after in b" >:]\r\n"


def _candidate_lines(path, needles):
    """取出一个日志文件里所有候选行 (bytes, 不含换行), 按出现顺序。
    额外带上每天 00:00 那一分钟的行作日期锚点, 帮原版格式判断跨零点。"""
    try:
        size = os.path.getsize(path)
    except OSError:
        return []
    if size > 64 * 1024 * 1024 or path.endswith(".gz"):
        # 超大文件逐行筛, 周期性让出 GIL 不拖界面
        lines = []
        try:
            opener = gzip.open if path.endswith(".gz") else open
            with opener(path, "rb") as f:
                for i, raw in enumerate(f):
                    low = raw.lower()
                    if b"[00:00:" in low[:10] or any(
                            n in low and (not b or _is_name_boundary(
                                low, low.find(n), low.find(n) + len(n)))
                            for n, b in needles):
                        lines.append(raw.rstrip(b"\r\n"))
                    if i % 50000 == 49999:
                        time.sleep(0.001)
        except Exception:
            pass
        return lines
    try:
        opener = gzip.open if path.endswith(".gz") else open
        with opener(path, "rb") as f:
            data = f.read()
    except Exception:
        return []
    lowered = data.lower()
    starts = set()
    for needle, boundary in needles:
        pos = lowered.find(needle)
        while pos != -1:
            if not boundary or _is_name_boundary(lowered, pos, pos + len(needle)):
                starts.add(lowered.rfind(b"\n", 0, pos) + 1)
            pos = lowered.find(needle, pos + 1)
    pos = lowered.find(b"\n[00:00:")
    while pos != -1:
        starts.add(pos + 1)
        pos = lowered.find(b"\n[00:00:", pos + 1)
    if lowered.startswith(b"[00:00:"):
        starts.add(0)
    lines = []
    for start in sorted(starts):
        end = data.find(b"\n", start)
        lines.append(data[start:end if end != -1 else len(data)].rstrip(b"\r"))
    return lines


def _scan_logs(server_dir, days=None, want_names=None, progress=None):
    """扫一遍日志。
    want_names 为 None 时只建玩家索引 (谁上过线、UUID、次数、首末时间);
    给定名字集合 (小写) 时同时收集这些玩家的全部事件。
    返回 (index, events); index: name.lower() -> {name, uuid, joins, first, last}
    events: [{dt, type, name, detail}] 按时间先后; 服务器停止记为内部事件 _stop。"""
    index = {}
    events = []
    files = _log_files(server_dir, days)
    total = len(files)
    needles = _candidate_needles(want_names)
    local_enc = locale.getpreferredencoding(False) or "utf-8"
    for idx, (path, base_date, is_latest) in enumerate(files):
        if progress:
            progress(f"正在扫描 {os.path.basename(path)} ({idx + 1}/{total})…")
        parsed = []   # (显式日期或None, 时, 分, 秒, msg)
        for raw in _candidate_lines(path, needles):
            if not raw:
                continue
            line = raw.decode("ascii") if raw.isascii() else _decode_server_line(raw, local_enc)
            item = _parse_log_line(line)
            if item:
                parsed.append(item)
        if not parsed:
            continue
        if is_latest and all(p[0] is None for p in parsed):
            # 原版格式的 latest.log 没有日期: 以文件最后修改日为最后一天往回推
            rollovers = 0
            prev_sec = None
            for _d, hh, mm, ss, _msg in parsed:
                cur = hh * 3600 + mm * 60 + ss
                if prev_sec is not None and cur < prev_sec - 3600:
                    rollovers += 1
                prev_sec = cur
            try:
                mtime_date = datetime.fromtimestamp(os.path.getmtime(path)).date()
            except OSError:
                mtime_date = datetime.now().date()
            base_date = mtime_date - timedelta(days=rollovers)
        offset = 0
        prev_sec = None
        for explicit_date, hh, mm, ss, msg in parsed:
            cur_sec = hh * 3600 + mm * 60 + ss
            if explicit_date is not None:
                day = explicit_date
                base_date = explicit_date
                offset = 0
            else:
                # 时间大幅倒退 = 跨过零点, 日期往后推一天
                if prev_sec is not None and cur_sec < prev_sec - 3600:
                    offset += 1
                day = base_date + timedelta(days=offset)
            prev_sec = cur_sec
            dt = datetime.combine(day, datetime.min.time()).replace(
                hour=hh, minute=mm, second=ss)
            _handle_log_msg(msg, dt, index,
                            events if want_names is not None else None, want_names)
        time.sleep(0)   # 文件之间让一下界面线程
    return index, events


def _handle_log_msg(msg, dt, index, events, want_names):
    """处理一行日志消息: 更新索引, 需要时收集事件。"""
    # UUID 行: 建 name <-> uuid 对应 (改名玩家靠它串起来)
    if "UUID of player" in msg:
        m = _RE_UUID_LINE.match(msg)
        if m:
            rec = index.setdefault(m.group(1).lower(),
                                   {"name": m.group(1), "uuid": None,
                                    "joins": 0, "first": None, "last": None})
            rec["uuid"] = _normalize_uuid(m.group(2)) or rec["uuid"]
        return

    if msg.endswith("joined the game"):
        m = _RE_JOIN.match(msg)
        if m:
            name = m.group(1)
            rec = index.setdefault(name.lower(),
                                   {"name": name, "uuid": None,
                                    "joins": 0, "first": None, "last": None})
            rec["joins"] += 1
            if rec["first"] is None:
                rec["first"] = dt
            rec["last"] = dt
            if events is not None and name.lower() in want_names:
                events.append({"dt": dt, "type": "上线", "name": name, "detail": "上线"})
            return

    if events is None:
        return

    # 服务器停止: 内部事件, 用来给没下线记录的会话收尾, 不展示
    if msg.startswith(("Stopping the server", "Stopping server")):
        events.append({"dt": dt, "type": "_stop", "name": "", "detail": ""})
        return

    # 只关心目标玩家: 名字不在这行里就不用往下匹配了 (击杀行里目标是凶手, 也含名字)
    hit_names = [n for n in want_names
                 if re.search(rf"\b{re.escape(n)}\b", msg, re.IGNORECASE)]
    if not hit_names:
        return

    def _add(etype, name, detail):
        if name.lower() in want_names:
            events.append({"dt": dt, "type": etype, "name": name, "detail": detail})

    if msg.startswith("<") or msg.startswith("[Not Secure] <"):
        m = _RE_CHAT.match(msg)
        if m:
            _add("聊天", m.group(1), m.group(2))
        return
    if msg.startswith("["):
        # Forge/NeoForge 没有 issued server command, 指令以反馈行形式出现: [名字: 内容]
        m = _RE_COMMAND_FEEDBACK.match(msg)
        if m:
            _add("指令", m.group(1), m.group(2))
        return
    if msg.endswith("left the game"):
        m = _RE_LEAVE.match(msg)
        if m:
            _add("下线", m.group(1), "下线")
            return
    if "issued server command:" in msg:
        m = _RE_COMMAND.match(msg)
        if m:
            _add("指令", m.group(1), m.group(2))
            return
    if "has made the advancement" in msg or "has completed the challenge" in msg \
            or "has reached the goal" in msg or "has just earned the achievement" in msg:
        m = _RE_ADVANCEMENT.match(msg) or _RE_ACHIEVEMENT_OLD.match(msg)
        if m:
            _add("成就", m.group(1), f"达成成就 [{m.group(2)}]")
            return
    if "lost connection:" in msg:
        m = _RE_DISCONNECT.match(msg)
        if m:
            _add("断线", m.group(1), m.group(2))
            return
    if "kicked" in msg.lower():
        m = _RE_KICKED_A.match(msg) or _RE_KICKED_B.match(msg)
        if m:
            reason = (m.group(2) or "").strip().strip("'\"")
            _add("被踢", m.group(1), f"被踢出服务器" + (f": {reason}" if reason else ""))
            return
    # 死亡: 名字开头 + 死亡句式; 击杀: 别人死于目标玩家之手
    for lower in hit_names:
        found = re.search(rf"\b{re.escape(lower)}\b", msg, re.IGNORECASE)
        orig = found.group(0) if found else lower
        if msg.startswith(orig + " "):
            rest = msg[len(orig) + 1:]
            if rest.startswith(_DEATH_STARTERS):
                _add("死亡", orig, msg)
                return
        elif re.search(rf"\bby {re.escape(orig)}(?:\s|$)", msg):
            _add("击杀", orig, msg)
            return


def _build_sessions(events, server_running=False, now=None):
    """把事件配成上线会话, 并给下线事件补上本次在线时长、合并断线原因。
    返回 (展示用事件, 会话列表); 会话: {name, start, end, seconds, note}"""
    now = now or datetime.now()
    # 断线原因紧跟下线 (15 秒内) 时并入下线行, 不单独占一行
    merged = []
    for i, ev in enumerate(events):
        if ev["type"] == "断线":
            nxt = events[i + 1] if i + 1 < len(events) else None
            if nxt and nxt["type"] == "下线" and nxt["name"].lower() == ev["name"].lower() \
                    and (nxt["dt"] - ev["dt"]).total_seconds() <= 15:
                nxt = dict(nxt)
                nxt["detail"] = f"下线 ({ev['detail']})" if ev["detail"] else "下线"
                events[i + 1] = nxt
                continue
        merged.append(ev)

    sessions = []
    open_sessions = {}   # name.lower() -> session
    shown = []
    for ev in merged:
        if ev["type"] == "_stop":
            for sess in open_sessions.values():
                sess["end"] = ev["dt"]
                sess["seconds"] = (ev["dt"] - sess["start"]).total_seconds()
                sess["note"] = "服务器关闭"
            open_sessions.clear()
            continue
        shown.append(ev)
        key = ev["name"].lower()
        if ev["type"] == "上线":
            if key in open_sessions:
                old = open_sessions.pop(key)
                old["end"] = ev["dt"]
                old["seconds"] = (ev["dt"] - old["start"]).total_seconds()
                old["note"] = "无下线记录"
            sess = {"name": ev["name"], "start": ev["dt"], "end": None,
                    "seconds": None, "note": ""}
            sessions.append(sess)
            open_sessions[key] = sess
        elif ev["type"] == "下线" and key in open_sessions:
            sess = open_sessions.pop(key)
            sess["end"] = ev["dt"]
            sess["seconds"] = (ev["dt"] - sess["start"]).total_seconds()
            ev["detail"] += f" · 本次在线 {_fmt_duration(sess['seconds'])}"
    for sess in open_sessions.values():
        if server_running:
            sess["seconds"] = (now - sess["start"]).total_seconds()
            sess["note"] = "在线中"
        else:
            sess["note"] = "未正常下线"
    return shown, sessions


class PlayerLogDialog(tk.Toplevel):
    """玩家日志查询: 按角色名或 UUID 查上下线时间与玩家动态。"""

    _RANGES = [("全部日志", None), ("最近 90 天", 90), ("最近 30 天", 30)]
    _GROUPS = ["上下线", "聊天", "指令", "成就", "死亡", "断线"]

    def __init__(self, parent, server_dir, server_running=False):
        super().__init__(parent)
        self.server_dir = server_dir
        self.server_running = server_running
        self.title("玩家日志查询")
        self.geometry("900x580")
        self.minsize(720, 440)
        self.transient(parent)
        self._index = {}            # 日志索引 name.lower() -> 记录
        self._json_players = {}     # usercache 等文件里的已知玩家
        self._merged = {}
        self._events = []           # 当前玩家展示用事件 (时间正序)
        self._sessions = []
        self._summary_text = ""
        self._scan_token = 0
        self._result_queue = queue.Queue()
        self._closed = False
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._poll_results)
        self._start_index_scan()

    # ──── 界面 ────
    def _build_ui(self):
        main = ttk.Frame(self, padding=10)
        main.pack(fill="both", expand=True)

        top = ttk.Frame(main)
        top.pack(fill="x")
        ttk.Label(top, text="玩家名或 UUID:").pack(side="left")
        self.query_var = tk.StringVar()
        entry = ttk.Entry(top, textvariable=self.query_var, width=38)
        entry.pack(side="left", padx=6)
        entry.bind("<Return>", lambda e: self._do_query())
        entry.focus_set()
        self.query_btn = ttk.Button(top, text="查询", style="Primary.TButton",
                                    command=self._do_query)
        self.query_btn.pack(side="left", padx=2)
        ttk.Label(top, text="范围:").pack(side="left", padx=(14, 4))
        self.range_var = tk.StringVar(value=self._RANGES[0][0])
        range_box = ttk.Combobox(top, textvariable=self.range_var, state="readonly",
                                 values=[r[0] for r in self._RANGES], width=10)
        range_box.pack(side="left")
        range_box.bind("<<ComboboxSelected>>", lambda e: self._start_index_scan())

        body = ttk.Frame(main)
        body.pack(fill="both", expand=True, pady=(8, 0))

        # 左侧玩家列表
        left = ttk.Frame(body)
        left.pack(side="left", fill="y")
        ttk.Label(left, text="上过线的玩家").pack(anchor="w")
        list_frame = ttk.Frame(left)
        list_frame.pack(fill="both", expand=True, pady=(4, 0))
        self.player_list = tk.Listbox(
            list_frame, width=24, exportselection=False,
            background="#1c1f20", foreground="#e6e9ec",
            selectbackground="#054754", selectforeground="#f4f7f8",
            relief="flat", highlightthickness=0,
            font=("Microsoft YaHei", 9))
        self.player_list.pack(side="left", fill="both", expand=True)
        list_scroll = ttk.Scrollbar(list_frame, command=self.player_list.yview)
        list_scroll.pack(side="right", fill="y")
        self.player_list.configure(yscrollcommand=list_scroll.set)
        self.player_list.bind("<<ListboxSelect>>", self._on_list_select)
        self._list_names = []

        # 右侧汇总 + 过滤 + 时间线
        right = ttk.Frame(body)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))
        self.summary_label = ttk.Label(right, text="正在扫描日志…", justify="left")
        self.summary_label.pack(anchor="w", fill="x")
        # 汇总行比较长, 按窗口宽度自动换行, 免得右边被截掉
        def _wrap(event):
            width = max(300, event.width - 4)
            if int(self.summary_label.cget("wraplength") or 0) != width:
                self.summary_label.config(wraplength=width)
        self.summary_label.bind("<Configure>", _wrap)

        filter_row = ttk.Frame(right)
        filter_row.pack(fill="x", pady=(6, 4))
        ttk.Label(filter_row, text="显示:").pack(side="left")
        self.filter_vars = {}
        for group in self._GROUPS:
            var = tk.BooleanVar(value=True)
            self.filter_vars[group] = var
            ttk.Checkbutton(filter_row, text=group, variable=var,
                            command=self._redraw_events).pack(side="left", padx=3)

        tree_frame = ttk.Frame(right)
        tree_frame.pack(fill="both", expand=True)
        cols = ("time", "type", "detail")
        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings")
        self.tree.heading("time", text="时间")
        self.tree.heading("type", text="类型")
        self.tree.heading("detail", text="内容")
        self.tree.column("time", width=140, stretch=False)
        self.tree.column("type", width=56, stretch=False, anchor="center")
        self.tree.column("detail", width=480)
        self.tree.pack(side="left", fill="both", expand=True)
        tree_scroll = ttk.Scrollbar(tree_frame, command=self.tree.yview)
        tree_scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=tree_scroll.set)
        for tag, color in (("上线", "#5f8f5f"), ("下线", "#888888"),
                           ("指令", "#8a7f5c"), ("成就", "#7a6a9a"),
                           ("死亡", "#c0504d"), ("击杀", "#c0504d"),
                           ("断线", "#b98a1c"), ("被踢", "#b98a1c")):
            self.tree.tag_configure(tag, foreground=color)

        bottom = ttk.Frame(main)
        bottom.pack(fill="x", pady=(8, 0))
        self.status_label = ttk.Label(bottom, text="", style="Muted.TLabel")
        self.status_label.pack(side="left")
        ttk.Button(bottom, text="关闭", command=self._on_close).pack(side="right", padx=4)
        ttk.Button(bottom, text="导出记录", command=self._export).pack(side="right", padx=4)

    # ──── 扫描 (后台线程, 结果经队列回主线程) ────
    def _days(self):
        for label, days in self._RANGES:
            if label == self.range_var.get():
                return days
        return None

    def _set_status(self, text):
        self.status_label.config(text=text)

    def _start_index_scan(self):
        self._scan_token += 1
        token = self._scan_token
        self._events = []
        self._sessions = []
        self._redraw_events()
        self.summary_label.config(text="正在扫描日志…")
        self.query_btn.config(state="disabled")
        days = self._days()   # tkinter 变量只能在主线程读, 先取好再传给子线程

        def _work():
            try:
                json_players = _known_players_from_json(self.server_dir)
                index, _ = _scan_logs(
                    self.server_dir, days,
                    progress=lambda t: self._result_queue.put(("status", token, t)))
                self._result_queue.put(("index", token, (index, json_players)))
            except Exception as e:
                self._result_queue.put(("error", token, str(e)))

        threading.Thread(target=_work, daemon=True).start()

    def _start_event_scan(self, names, uuid, display):
        self._scan_token += 1
        token = self._scan_token
        self.query_btn.config(state="disabled")
        self._set_status(f"正在查询 {display} 的记录…")
        days = self._days()

        def _work():
            try:
                _, events = _scan_logs(
                    self.server_dir, days, want_names=set(names),
                    progress=lambda t: self._result_queue.put(("status", token, t)))
                self._result_queue.put(("events", token, (events, names, uuid, display)))
            except Exception as e:
                self._result_queue.put(("error", token, str(e)))

        threading.Thread(target=_work, daemon=True).start()

    def _poll_results(self):
        if self._closed:
            return
        try:
            while True:
                kind, token, payload = self._result_queue.get_nowait()
                if token != self._scan_token:
                    continue
                if kind == "status":
                    self._set_status(payload)
                elif kind == "index":
                    self._on_index_done(*payload)
                elif kind == "events":
                    self._on_events_done(*payload)
                elif kind == "error":
                    self.query_btn.config(state="normal")
                    self._set_status(f"扫描出错: {payload}")
        except queue.Empty:
            pass
        self.after(100, self._poll_results)

    def _on_index_done(self, index, json_players):
        self._index = index
        self._json_players = json_players
        self.query_btn.config(state="normal")
        # 合并: 日志里上过线的 + 文件里已知但日志里没出现的
        merged = dict(index)
        for lower, rec in json_players.items():
            if lower not in merged:
                merged[lower] = {"name": rec["name"], "uuid": rec["uuid"],
                                 "joins": 0, "first": None, "last": None}
            elif not merged[lower].get("uuid") and rec["uuid"]:
                merged[lower]["uuid"] = rec["uuid"]
        self._merged = merged
        ordered = sorted(merged.values(),
                         key=lambda r: (r["last"] is None,
                                        -(r["last"].timestamp() if r["last"] else 0)))
        self.player_list.delete(0, "end")
        self._list_names = []
        for rec in ordered:
            suffix = f"  ({rec['joins']}次)" if rec["joins"] else "  (日志中无记录)"
            self.player_list.insert("end", rec["name"] + suffix)
            self._list_names.append(rec["name"])
        if not ordered:
            self.summary_label.config(
                text="没扫到玩家记录。确认服务端目录选对了, 且 logs 文件夹里有日志。")
            self._set_status("")
        else:
            self.summary_label.config(text="点左侧玩家, 或在上方输入玩家名 / UUID 查询。")
            self._set_status(f"共 {len(ordered)} 个玩家")

    # ──── 查询 ────
    def _on_list_select(self, event=None):
        sel = self.player_list.curselection()
        if not sel:
            return
        name = self._list_names[sel[0]]
        self.query_var.set(name)
        self._do_query()

    def _do_query(self):
        query = self.query_var.get().strip()
        if not query:
            return
        merged = self._merged
        uuid = _normalize_uuid(query)
        if uuid:
            names = [lower for lower, rec in merged.items() if rec.get("uuid") == uuid]
            if not names:
                self._set_status("这个 UUID 在日志和 usercache 里都没出现过, 查不到对应玩家。")
                return
            display = " / ".join(merged[n]["name"] for n in names)
            self._start_event_scan(names, uuid, display)
            return
        lower = query.lower()
        if lower in merged:
            rec = merged[lower]
            # 同一 UUID 的其他名字 (改过名) 一起查
            names = [lower]
            if rec.get("uuid"):
                names = [n for n, r in merged.items() if r.get("uuid") == rec["uuid"]]
            self._start_event_scan(names, rec.get("uuid"), rec["name"])
            return
        candidates = [rec["name"] for n, rec in merged.items() if lower in n]
        if len(candidates) == 1:
            self.query_var.set(candidates[0])
            self._do_query()
        elif candidates:
            self._set_status("找到多个相近玩家: " + ", ".join(sorted(candidates)[:8])
                             + " — 点左侧列表选择。")
        else:
            self._set_status(f"没找到玩家「{query}」。可以输完整 UUID 再试。")

    def _on_events_done(self, events, names, uuid, display):
        self.query_btn.config(state="normal")
        shown, sessions = _build_sessions(events, self.server_running)
        self._events = shown
        self._sessions = sessions
        self._summary_text = self._make_summary(names, uuid, display, shown, sessions)
        self.summary_label.config(text=self._summary_text)
        self._set_status(f"共 {len(shown)} 条记录 (最近的在最上面)")
        self._redraw_events()

    def _make_summary(self, names, uuid, display, events, sessions):
        lines = [display + (f"    UUID: {uuid}" if uuid else "    UUID: 未知")]
        if len(names) > 1:
            lines[0] += "    (含曾用名, 已合并)"
        if sessions:
            total = sum(s["seconds"] or 0 for s in sessions)
            longest = max((s["seconds"] or 0) for s in sessions)
            first = sessions[0]["start"].strftime("%Y-%m-%d %H:%M")
            last = sessions[-1]["start"].strftime("%Y-%m-%d %H:%M")
            lines.append(f"首次上线 {first} · 最近上线 {last} · 上线 {len(sessions)} 次"
                         f" · 累计在线 {_fmt_duration(total)} · 最长一次 {_fmt_duration(longest)}")
            last_sess = sessions[-1]
            if last_sess["note"] == "在线中":
                lines.append(f"当前在线中, 本次已在线 {_fmt_duration(last_sess['seconds'])}")
            elif last_sess["note"]:
                lines.append(f"最近一次会话: {last_sess['note']}"
                             + (f", 在线 {_fmt_duration(last_sess['seconds'])}"
                                if last_sess["seconds"] is not None else ""))
        elif events:
            lines.append("日志里有这个玩家的动态, 但没有完整的上线记录 (可能在所选范围之前就已上线)。")
        else:
            lines.append("所选范围内没有这个玩家的记录。")
        return "\n".join(lines)

    def _redraw_events(self):
        if not hasattr(self, "tree"):
            return
        self.tree.delete(*self.tree.get_children())
        enabled = {g for g, var in self.filter_vars.items() if var.get()}
        for ev in reversed(self._events):
            if _LOG_EVENT_GROUPS.get(ev["type"]) not in enabled:
                continue
            self.tree.insert("", "end",
                             values=(ev["dt"].strftime("%Y-%m-%d %H:%M:%S"),
                                     ev["type"], ev["detail"]),
                             tags=(ev["type"],))

    def _export(self):
        if not self._events:
            self._set_status("还没有可导出的记录, 先查询一个玩家。")
            return
        path = filedialog.asksaveasfilename(
            parent=self, title="导出玩家记录", defaultextension=".txt",
            filetypes=[("文本文件", "*.txt")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self._summary_text + "\n\n")
                for ev in self._events:
                    f.write(f"{ev['dt'].strftime('%Y-%m-%d %H:%M:%S')}  "
                            f"[{ev['type']}]  {ev['detail']}\n")
            self._set_status(f"已导出到 {path}")
        except Exception as e:
            self._set_status(f"导出失败: {e}")

    def _on_close(self):
        self._closed = True
        self.destroy()


# ── 主题: 深色为基准色, 浅色靠颜色映射表整体换装 ──
THEME_NAME = "dark"
LIGHT_MAP = {
    "#111314": "#eef1f5",   # 主区底
    "#1c1f20": "#fdfefe",   # 侧边栏/卡片/控制台
    "#1f2224": "#e3e8ee",   # 标签栏/搜索框
    "#191b1d": "#f4f6f9",   # 弹窗底
    "#222628": "#e8ecf1",   # 按钮
    "#24282a": "#f0f4f8",   # 卡片悬停
    "#333739": "#d5dbe2",   # 分隔线/边框
    "#364c52": "#cde9f1",   # 标签选中
    "#054754": "#c7e8f2",   # 导航选中/主按钮
    "#0a5a6e": "#b5dfea",
    "#04333d": "#9fd3e4",
    "#94cad6": "#0e7c94",   # 强调色
    "#e6e9ec": "#232b36",   # 主文字
    "#f4f7f8": "#141a21",
    "#ffffff": "#10151c",
    "#eef1f4": "#1a212b",
    "#d6dae0": "#2b333e",   # 控制台文字
    "#c9d1d8": "#4a5563",   # 导航图标
    "#acb5b8": "#68727e",   # 次要文字
    "#98a2a6": "#76828e",
    "#565e68": "#9aa5b1",   # 弱文字
    "#6b7280": "#a3adb8",   # 禁用标题
    "#3d444d": "#c3ccd5",   # 禁用圆点
    "#1a1e24": "#e9edf2",   # 禁用按钮
    "#2e3540": "#dbe2ea",
    "#3d4654": "#c9d3dd",
    "#ff9d97": "#c0392b",   # 危险/已停止
    "#e08a84": "#d1605a",
    "#7bc47f": "#2e9e4f",   # 运行中
    "#f2c14e": "#d99a16",
    "#7fb3d5": "#3d7fb8",
    "#9a9a9a": "#6a737d",   # 控制台日志色
    "#b98a1c": "#a8740a",
    "#c0504d": "#b3261e",
    "#5f8f5f": "#2e7d43",
    "#7a90b8": "#3d6396",
    "#8a7f5c": "#7a6a3c",
    "#3a2326": "#f3d9d7",
    "#2e2126": "#f6e3e1",
}
DARK_MAP = {v: k for k, v in LIGHT_MAP.items()}


def _c(color):
    """当前主题下该基准色应显示的颜色。"""
    if THEME_NAME == "light":
        return LIGHT_MAP.get(color.lower(), color)
    return color


def _round_rect(canvas, x1, y1, x2, y2, r, **kw):
    """在 Canvas 上画圆角矩形 (tkinter 没有现成的)。"""
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
           x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
           x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return canvas.create_polygon(pts, smooth=True, **kw)


class NavItem(tk.Canvas):
    """侧边栏导航项: 线条图标 + 小字标签, 选中时青色圆角底。"""

    W, H = 80, 56

    def __init__(self, parent, text, icon, command, selected=False):
        super().__init__(parent, width=self.W, height=self.H,
                         background=_c("#1c1f20"), highlightthickness=0,
                         cursor="hand2")
        self.text = text
        self.icon = icon
        self.command = command
        self.selected = selected
        self._hover = False
        self._draw()
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonRelease-1>", self._on_click)

    def _set_hover(self, hover):
        self._hover = hover
        self._draw()

    def _on_click(self, event):
        if 0 <= event.x <= self.W and 0 <= event.y <= self.H and self.command:
            self.command()

    def set_text(self, text):
        self.text = text
        self._draw()

    def _draw_icon(self, cx, cy, color):
        w = 2
        kind = self.icon
        if kind == "home":
            self.create_line(cx - 9, cy + 1, cx, cy - 9, cx + 9, cy + 1,
                             fill=color, width=w, capstyle="round")
            self.create_line(cx - 6, cy - 2, cx - 6, cy + 8, cx + 6, cy + 8,
                             cx + 6, cy - 2, fill=color, width=w)
        elif kind == "list":
            for dy in (-7, 0, 7):
                self.create_oval(cx - 10, cy + dy - 1, cx - 8, cy + dy + 1,
                                 fill=color, outline="")
                self.create_line(cx - 4, cy + dy, cx + 10, cy + dy,
                                 fill=color, width=w, capstyle="round")
        elif kind == "gear":
            self.create_oval(cx - 5, cy - 5, cx + 5, cy + 5,
                             outline=color, width=w)
            for dx, dy in ((0, -10), (0, 10), (-10, 0), (10, 0),
                           (-7, -7), (7, -7), (-7, 7), (7, 7)):
                self.create_line(cx + dx * 0.75, cy + dy * 0.75,
                                 cx + dx, cy + dy, fill=color, width=w,
                                 capstyle="round")
        elif kind == "sliders":
            for dy, knob in ((-7, -3), (0, 4), (7, -5)):
                self.create_line(cx - 10, cy + dy, cx + 10, cy + dy,
                                 fill=color, width=w, capstyle="round")
                self.create_oval(cx + knob - 3, cy + dy - 3,
                                 cx + knob + 3, cy + dy + 3,
                                 fill=_c("#1c1f20"), outline=color, width=w)
        elif kind == "star":
            pts = []
            import math
            for i in range(10):
                r = 10 if i % 2 == 0 else 4.5
                a = -math.pi / 2 + i * math.pi / 5
                pts += [cx + r * math.cos(a), cy + r * math.sin(a)]
            self.create_polygon(pts, outline=color, fill="", width=w)
        elif kind == "ban":
            self.create_oval(cx - 9, cy - 9, cx + 9, cy + 9,
                             outline=color, width=w)
            self.create_line(cx - 6, cy + 6, cx + 6, cy - 6,
                             fill=color, width=w, capstyle="round")
        elif kind == "archive":
            self.create_rectangle(cx - 10, cy - 8, cx + 10, cy - 2,
                                  outline=color, width=w)
            self.create_line(cx - 8, cy - 2, cx - 8, cy + 9, cx + 8, cy + 9,
                             cx + 8, cy - 2, fill=color, width=w)
            self.create_line(cx - 3, cy + 3, cx + 3, cy + 3,
                             fill=color, width=w, capstyle="round")
        elif kind == "remote":
            self.create_rectangle(cx - 6, cy - 10, cx + 6, cy + 10,
                                  outline=color, width=w)
            self.create_line(cx - 2, cy + 6, cx + 2, cy + 6,
                             fill=color, width=w, capstyle="round")
        elif kind == "theme":
            self.create_oval(cx - 8, cy - 8, cx + 8, cy + 8,
                             outline=color, width=w)
            self.create_arc(cx - 8, cy - 8, cx + 8, cy + 8, start=90,
                            extent=180, fill=color, outline="")
        elif kind == "help":
            self.create_oval(cx - 9, cy - 9, cx + 9, cy + 9,
                             outline=color, width=w)
            self.create_text(cx, cy + 1, text="?", fill=color,
                             font=("Microsoft YaHei", 11, "bold"))

    def _draw(self):
        self.delete("all")
        if self.selected:
            _round_rect(self, 6, 4, self.W - 6, self.H - 4, 14, fill=_c("#054754"))
            color = _c("#94cad6")
            label = _c("#f4f7f8")
        elif self._hover:
            _round_rect(self, 6, 4, self.W - 6, self.H - 4, 14, fill=_c("#24282a"))
            color = _c("#e6e9ec")
            label = _c("#e6e9ec")
        else:
            color = _c("#c9d1d8")
            label = _c("#acb5b8")
        self._draw_icon(self.W // 2, 21, color)
        self.create_text(self.W // 2, 45, text=self.text, fill=label,
                         font=("Microsoft YaHei", 8))


class CardButton(tk.Canvas):
    """圆角卡片按钮: 左侧状态圆点 + 标题 + 说明, 右侧状态字。
    悬停时卡片微微抬起并变亮, 按下压回。"""

    def __init__(self, parent, title, subtitle, dot, command, enabled=True):
        super().__init__(parent, height=84, background=_c("#111314"),
                         highlightthickness=0,
                         cursor="hand2" if enabled else "")
        self.title = title
        self.subtitle = subtitle
        self.dot = dot
        self.command = command
        self.enabled = enabled
        self.state_text = ""
        self._lift = 0.0
        self._hover = False
        self._anim_id = None
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonPress-1>", lambda e: self.enabled and self._animate_to(1))
        self.bind("<ButtonRelease-1>", self._on_release)

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w < 60:
            return
        lift = self._lift
        if not self.enabled:
            bg, title_c, sub_c, dot_c = "#191b1d", "#6b7280", "#565e68", "#3d444d"
        elif self._hover:
            bg, title_c, sub_c, dot_c = "#24282a", "#ffffff", "#acb5b8", self.dot
        else:
            bg, title_c, sub_c, dot_c = "#1c1f20", "#eef1f4", "#98a2a6", self.dot
        bg, title_c, sub_c, dot_c = _c(bg), _c(title_c), _c(sub_c), _c(dot_c)
        _round_rect(self, 1, 3 - lift, w - 1, 81 - lift, 14, fill=bg)
        cy = 42 - lift
        self.create_oval(20, cy - 4, 28, cy + 4, fill=dot_c, outline="")
        self.create_text(40, cy - 11, text=self.title, anchor="w", fill=title_c,
                         font=("Microsoft YaHei", 12, "bold"))
        self.create_text(40, cy + 13, text=self.subtitle, anchor="w", fill=sub_c,
                         font=("Microsoft YaHei", 8))
        if self.state_text:
            self.create_text(w - 18, cy + 13, text=self.state_text, anchor="e",
                             fill=sub_c, font=("Microsoft YaHei", 8))

    def _animate_to(self, target):
        if self._anim_id is not None:
            self.after_cancel(self._anim_id)
            self._anim_id = None
        start, steps = self._lift, 6

        def _step(i=1):
            t = i / steps
            self._lift = start + (target - start) * (1 - (1 - t) ** 2)
            self._draw()
            if i < steps:
                self._anim_id = self.after(16, _step, i + 1)
            else:
                self._anim_id = None
        _step()

    def _set_hover(self, hover):
        self._hover = hover
        if self.enabled:
            self._animate_to(3 if hover else 0)
        else:
            self._draw()

    def _on_release(self, event):
        if not self.enabled:
            return
        self._animate_to(3 if self._hover else 0)
        if 0 <= event.x <= self.winfo_width() and 0 <= event.y <= 84 \
                and self.command:
            self.command()

    def set_enabled(self, enabled, state_text=None):
        self.enabled = enabled
        if state_text is not None:
            self.state_text = state_text
        self.config(cursor="hand2" if enabled else "")
        if not enabled:
            self._lift = 0.0
        self._draw()



class ServerLauncher:
    """主应用"""

    def __init__(self):
        self.root = tk.Tk()
        self.root.title(f"{APP_NAME} v{APP_VERSION}  —  by {APP_AUTHOR}")
        self._icon_tmp_path = None
        try:
            import base64 as _b64
            import tempfile as _tempfile
            # 写到系统临时目录, 不污染服务端目录; 关闭启动器时删除
            ico_path = os.path.join(_tempfile.gettempdir(), "mc_launcher_icon.ico")
            with open(ico_path, "wb") as _f:
                _f.write(_b64.b64decode(_APP_ICON_ICO))
            self._icon_tmp_path = ico_path
            if sys.platform == "win32":
                self.root.iconbitmap(ico_path)
        except Exception:
            pass
        self.root.geometry("1180x700")
        self.root.minsize(1000, 540)

        # 状态
        self.process = None
        self.running = False
        self.restarting = False
        self._stdin_lock = threading.Lock()
        self._backup_lock = threading.Lock()   # 同一时间只允许一个备份
        self._save_done_event = threading.Event()   # 等服务端存档完成再打包  # 所有往服务端写命令的地方共用一把锁, 防命令拼行
        self._intentional_stop = False  # 用户主动停止/退出, 不触发自动重启
        self._restart_pending = False   # 已请求重启, 等进程真正退出后由监控线程拉起
        self._closing = False
        self.output_queue = queue.Queue()
        self.config = self._load_config()
        self.player_count = 0
        self.backup_history = deque(maxlen=20)
        self.web_server = None
        self._console_buffer = deque(maxlen=200)
        self._console_entries = deque(maxlen=3000)   # (行, 等级), 供分类过滤重绘
        self._console_levels = deque(maxlen=200)
        self.start_time = None
        self.tps = 0.0
        self._player_names = set()
        self._mem_text = "--"
        self._tps_time = 0
        self._status_tick = 0
        self._log_dialog = None

        # 样式
        self.style = ttk.Style()
        try:
            self.style.theme_use("clam")
        except Exception:
            pass  # 用系统默认主题
        self._setup_styles()
        self._setup_tags()

        self._build_ui()
        self._apply_titlebar_color()
        self.root.bind_all("<Map>", self._on_any_map, add="+")
        if self.config.get("theme", "dark") == "light":
            self._apply_theme("light", save=False)
        try:
            self._apply_config_to_server_properties()
        except Exception as e:
            self.log(f"[警告] 同步 server.properties 失败: {e}", "warn")
        self._poll_queue()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        if getattr(self, "_first_run", False):
            self.root.after(400, self._show_first_run_guide)

    # ──── 路径辅助 ────
    def _server_path(self, *parts):
        """返回服务端目录下的完整路径。配置里的相对路径 (包括默认 ".")
        以脚本所在文件夹为基准解析, 换任何方式启动都指向同一个地方。"""
        base = self.config.get("server_dir", ".") or "."
        if not os.path.isabs(base):
            base = os.path.join(_script_dir(), base)
        return os.path.join(os.path.normpath(base), *parts)

    # ──── 配置管理 ────
    def _load_config(self):
        cfg_path = _config_file_path()
        # 首次启动 (还没有配置文件) 时弹出引导, 之后不再出现
        self._first_run = not os.path.isfile(cfg_path)
        if os.path.isfile(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                for k, v in DEFAULT_CONFIG.items():
                    cfg.setdefault(k, v)
                    # 手改配置把数字写成字符串之类, 按默认值类型纠正, 防各处抛异常
                    try:
                        if isinstance(v, bool):
                            cfg[k] = bool(cfg[k]) if not isinstance(cfg[k], str) \
                                else cfg[k].lower() == "true"
                        elif isinstance(v, int):
                            cfg[k] = int(cfg[k])
                        elif isinstance(v, str):
                            cfg[k] = str(cfg[k])
                    except Exception:
                        cfg[k] = v
                return cfg
            except Exception as e:
                # 配置损坏: 先备份坏文件再用默认值, 不静默丢配置
                try:
                    shutil.copy(cfg_path, cfg_path + ".corrupt.bak")
                except Exception:
                    pass
                try:
                    self.log(f"[警告] 配置文件损坏 ({e}), 已备份为 {CONFIG_FILE}.corrupt.bak, 本次使用默认配置", "warn")
                except Exception:
                    print(f"配置文件损坏: {e}")
        return dict(DEFAULT_CONFIG)

    def _save_config(self):
        try:
            with open(_config_file_path(), "w", encoding="utf-8") as f:
                json.dump(self.config, f, indent=2, ensure_ascii=False)
        except Exception as e:
            self.log(f"[警告] 保存配置失败: {e}", "warn")

    def _apply_config_to_server_properties(self, overwrite=False):
        """同步配置到 server.properties。
        overwrite=False (启动时): 只补缺失的键, 不覆盖已有值, 不改动原文件其他内容。
        overwrite=True (用户在属性窗口点保存时): 按配置更新对应键, 保留注释和原有行序。"""
        props_path = self._server_path("server.properties")
        mapping = {
            "server-port": "port",
            "max-players": "max_players",
            "online-mode": "online_mode",
            "white-list": "whitelist",
            "allow-flight": "allow_flight",
            "difficulty": "difficulty",
            "gamemode": "gamemode",
            "motd": "motd",
            "view-distance": "view_distance",
        }
        target = {}
        for prop_key, cfg_key in mapping.items():
            val = self.config.get(cfg_key, DEFAULT_CONFIG[cfg_key])
            if isinstance(val, bool):
                val = "true" if val else "false"
            elif isinstance(val, (int, float)):
                val = str(val)
            target[prop_key] = val

        lines = []
        seen = set()
        if os.path.isfile(props_path):
            # latin-1 一一映射字节, 读进来再写出去不会破坏原有编码 (GBK 注释等)
            with open(props_path, "r", encoding="latin-1") as f:
                lines = f.read().splitlines()
        existing = {}
        for line in lines:
            s = line.strip()
            if s and not s.startswith("#") and "=" in s:
                k, v = s.split("=", 1)
                existing[k.strip()] = v.strip()
        # 1.13 之前 difficulty/gamemode 是数字 (0-3); 原文件是数字就按数字写,
        # 写字符串老服务端不认会回落默认值
        _diff_num = {"peaceful": "0", "easy": "1", "normal": "2", "hard": "3"}
        _gm_num = {"survival": "0", "creative": "1", "adventure": "2", "spectator": "3"}
        if existing.get("difficulty", "").isdigit():
            target["difficulty"] = _diff_num.get(str(target["difficulty"]).lower(),
                                                 existing["difficulty"])
        if existing.get("gamemode", "").isdigit():
            target["gamemode"] = _gm_num.get(str(target["gamemode"]).lower(),
                                             existing["gamemode"])
        # MOTD 含非 ASCII 时转 unicode 转义, 新老版本都正确显示
        motd = str(target.get("motd", ""))
        if any(ord(ch) > 127 for ch in motd):
            target["motd"] = "".join(
                ch if ord(ch) < 128 else f"\\u{ord(ch):04x}" for ch in motd)
        out = []
        for line in lines:
            stripped = line.strip()
            key = None
            if stripped and not stripped.startswith("#") and "=" in stripped:
                key = stripped.split("=", 1)[0].strip()
            if key in target:
                seen.add(key)
                if overwrite:
                    out.append(f"{key}={target[key]}")
                else:
                    out.append(line)
            else:
                out.append(line)
        for key, val in target.items():
            if key not in seen:
                out.append(f"{key}={val}")
        new_text = "\n".join(out) + "\n"
        old_text = "\n".join(lines) + "\n" if lines else None
        if new_text != old_text:
            with open(props_path, "w", encoding="latin-1", errors="replace") as f:
                f.write(new_text)

    # ──── UI 构建 ────
    def _setup_tags(self):
        self.log_colors = {
            "info": "#9a9a9a",
            "warn": "#b98a1c",
            "error": "#c0504d",
            "success": "#5f8f5f",
            "player": "#7a90b8",
            "command": "#8a7f5c",
        }

    def _setup_styles(self):
        """深色现代风: 近黑底 + 深灰卡片 + 青色点缀, 圆角靠 Canvas 组件实现。"""
        ink, muted, border = _c("#e6e9ec"), _c("#acb5b8"), _c("#333739")
        bg, panel, field = _c("#191b1d"), _c("#1c1f20"), _c("#111314")
        base_font = ("Microsoft YaHei", 9)
        s = self.style
        s.configure(".", background=bg, foreground=ink, font=base_font,
                    bordercolor=border, focuscolor=bg)
        s.configure("TFrame", background=bg)
        s.configure("White.TFrame", background=panel)
        s.configure("TLabel", background=bg, foreground=ink)
        s.configure("White.TLabel", background=panel, foreground=ink)
        s.configure("Muted.TLabel", background=bg, foreground=muted)
        s.configure("TButton", background=_c("#222628"), foreground=ink,
                    bordercolor=border, relief="flat", padding=(10, 5),
                    focusthickness=0)
        s.map("TButton",
              background=[("pressed", _c("#2e3540")), ("active", _c("#333739")),
                          ("disabled", _c("#1a1e24"))],
              foreground=[("disabled", _c("#565e68"))])
        s.configure("Primary.TButton", background=_c("#054754"), foreground=_c("#94cad6"),
                    bordercolor=_c("#054754"), relief="flat", padding=(12, 5),
                    focusthickness=0)
        s.map("Primary.TButton",
              background=[("pressed", _c("#04333d")), ("active", _c("#0a5a6e")),
                          ("disabled", _c("#1a1e24"))],
              foreground=[("disabled", _c("#565e68"))])
        s.configure("Danger.TButton", background=_c("#222628"), foreground=_c("#ff9d97"),
                    bordercolor=border, relief="flat", padding=(10, 5),
                    focusthickness=0)
        s.map("Danger.TButton",
              background=[("pressed", _c("#3a2326")), ("active", _c("#2e2126")),
                          ("disabled", _c("#1a1e24"))],
              foreground=[("disabled", _c("#565e68"))])
        s.configure("TEntry", fieldbackground=field, foreground=ink,
                    bordercolor=border, padding=5, insertcolor=ink)
        s.configure("TSpinbox", fieldbackground=_c("#111314"),
                    foreground=_c("#e6e9ec"), bordercolor=_c("#333739"),
                    padding=5, arrowcolor=_c("#acb5b8"), insertcolor=_c("#e6e9ec"))
        s.map("TSpinbox", fieldbackground=[("disabled", _c("#191b1d"))],
              foreground=[("disabled", _c("#565e68"))])
        s.configure("TCombobox", fieldbackground=field, foreground=ink,
                    bordercolor=border, padding=4, arrowcolor=muted)
        s.map("TCombobox", fieldbackground=[("readonly", field)],
              foreground=[("readonly", ink)])
        s.configure("TCheckbutton", background=bg, foreground=ink,
                    focusthickness=0, indicatorbackground=field,
                    indicatorforeground=_c("#94cad6"))
        s.map("TCheckbutton", background=[("active", bg)])
        s.configure("TRadiobutton", background=bg, foreground=ink,
                    focusthickness=0, indicatorbackground=field,
                    indicatorforeground=_c("#94cad6"))
        s.map("TRadiobutton", background=[("active", bg)])
        s.configure("Treeview", background=panel, fieldbackground=panel,
                    foreground=ink, rowheight=23, bordercolor=border,
                    relief="flat")
        s.configure("Treeview.Heading", background=_c("#222628"), foreground=muted,
                    relief="flat", padding=(6, 4), font=base_font)
        s.map("Treeview", background=[("selected", _c("#054754"))],
              foreground=[("selected", _c("#f4f7f8"))])
        s.map("Treeview.Heading", background=[("active", _c("#333739"))])
        s.configure("TSeparator", background=border)
        for orient in ("Vertical", "Horizontal"):
            s.configure(f"{orient}.TScrollbar", background=_c("#2e3540"),
                        troughcolor=bg, bordercolor=bg, arrowcolor=muted,
                        relief="flat")
            s.map(f"{orient}.TScrollbar", background=[("active", _c("#3d4654"))])
        self.root.configure(background=_c("#111314"))
        self.root.option_add("*Toplevel.background", _c("#191b1d"))
        s.configure("TLabelframe", background=_c("#191b1d"),
                    bordercolor=_c("#333739"), relief="solid", borderwidth=1)
        s.configure("TLabelframe.Label", background=_c("#191b1d"),
                    foreground=_c("#acb5b8"))
        s.configure("TScale", background=_c("#191b1d"),
                    troughcolor=_c("#111314"))
        # 下拉列表等弹出部分
        self.root.option_add("*TCombobox*Listbox.background", panel)
        self.root.option_add("*TCombobox*Listbox.foreground", ink)
        self.root.option_add("*TCombobox*Listbox.selectBackground", _c("#054754"))
        self.root.option_add("*TCombobox*Listbox.selectForeground", _c("#f4f7f8"))

    def _build_ui(self):
        # ── 左侧边栏: 图标 + 导航 ──
        sidebar = tk.Frame(self.root, background="#1c1f20", width=96)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        tk.Frame(sidebar, background="#1c1f20", height=14).pack()
        nav_items = [
            ("控制台", "home", None, True),
            ("日志", "list", self._open_player_log, False),
            ("设置", "gear", self._open_settings, False),
            ("属性", "sliders", self._open_properties, False),
            ("OP", "star", self._open_ops, False),
            ("封禁", "ban", self._open_bans, False),
            ("备份", "archive", self._do_backup, False),
            ("远程", "remote", self._open_web_remote, False),
            ("说明", "help", self._open_help, False),
        ]
        self._nav_items = []
        for text, icon, command, selected in nav_items:
            item = NavItem(sidebar, text, icon, command, selected)
            item.pack(pady=2)
            self._nav_items.append(item)
        self.theme_nav = NavItem(
            sidebar, "浅色" if self.config.get("theme", "dark") == "dark" else "深色",
            "theme", self._toggle_theme)
        self.theme_nav.pack(side="bottom", pady=(2, 6))
        tk.Label(sidebar, text=f"v{APP_VERSION}", background="#1c1f20",
                 foreground="#565e68",
                 font=("Microsoft YaHei", 8)).pack(side="bottom", pady=10)

        # ── 右侧主区 ──
        main = tk.Frame(self.root, background="#111314")
        main.pack(side="left", fill="both", expand=True)

        # 顶栏: 标题 + 状态
        header = tk.Frame(main, background="#111314")
        header.pack(fill="x", padx=20, pady=(18, 4))
        title_box = tk.Frame(header, background="#111314")
        title_box.pack(side="left")
        tk.Label(title_box, text="服务器控制台", background="#111314",
                 foreground="#ffffff",
                 font=("Microsoft YaHei", 16, "bold")).pack(anchor="w")
        self.jar_label = tk.Label(
            title_box,
            text=f"{self.config.get('server_jar', '')} · 端口 {self.config.get('port', 25565)}",
            background="#111314", foreground="#98a2a6",
            font=("Microsoft YaHei", 9))
        self.jar_label.pack(anchor="w", pady=(2, 0))
        status_box = tk.Frame(header, background="#111314")
        status_box.pack(side="right", pady=8)
        self.status_dot = tk.Canvas(status_box, width=12, height=12,
                                    highlightthickness=0, background="#111314")
        self.status_dot.pack(side="left", padx=(0, 7))
        self._draw_dot(_c("#ff9d97"))
        self.status_label = tk.Label(status_box, text="已停止",
                                     background="#111314", foreground="#ff9d97",
                                     font=("Microsoft YaHei", 11, "bold"))
        self.status_label.pack(side="left")

        # 服务器控制卡片
        cards = tk.Frame(main, background="#111314")
        cards.pack(fill="x", padx=16, pady=(10, 2))
        for col in range(4):
            cards.columnconfigure(col, weight=1, uniform="cards")
        self.start_btn = CardButton(cards, "启动", "启动服务器", "#7bc47f",
                                    self._start_server)
        self.start_btn.grid(row=0, column=0, sticky="ew", padx=4)
        self.stop_btn = CardButton(cards, "停止", "保存并关闭", "#f2c14e",
                                   self._stop_server, enabled=False)
        self.stop_btn.grid(row=0, column=1, sticky="ew", padx=4)
        self.restart_btn = CardButton(cards, "重启", "停止后自动启动", "#7fb3d5",
                                      self._restart_server, enabled=False)
        self.restart_btn.grid(row=0, column=2, sticky="ew", padx=4)
        self.kill_btn = CardButton(cards, "强制结束", "卡死时才用", "#e08a84",
                                   self._force_kill)
        self.kill_btn.grid(row=0, column=3, sticky="ew", padx=4)

        # 状态栏 + 命令栏先从底部占位, 控制台最后吃剩余空间
        status_bar = tk.Frame(main, background="#111314")
        status_bar.pack(side="bottom", fill="x", padx=20, pady=(8, 12))
        self.mem_label = tk.Label(status_bar, text="内存: --",
                                  background="#111314", foreground="#98a2a6",
                                  font=("Microsoft YaHei", 9))
        self.mem_label.pack(side="left")
        tk.Label(status_bar, text="·", background="#111314",
                 foreground="#565e68").pack(side="left", padx=8)
        self.player_label = tk.Label(status_bar, text="玩家: 0/0",
                                     background="#111314", foreground="#98a2a6",
                                     font=("Microsoft YaHei", 9))
        self.player_label.pack(side="left")
        self.port_label = tk.Label(
            status_bar, text=f"端口: {self.config.get('port', 25565)}",
            background="#111314", foreground="#98a2a6",
            font=("Microsoft YaHei", 9))
        self.port_label.pack(side="right")

        cmd_frame = tk.Frame(main, background="#1c1f20")
        cmd_frame.pack(side="bottom", fill="x", padx=20, pady=(10, 0))
        tk.Label(cmd_frame, text=">", background="#1c1f20", foreground="#94cad6",
                 font=("Consolas", 11, "bold")).pack(side="left", padx=(12, 0))
        self.cmd_entry = tk.Entry(cmd_frame, font=("Consolas", 11),
                                  background="#1c1f20", foreground="#e6e9ec",
                                  insertbackground="#e6e9ec", relief="flat",
                                  borderwidth=0, highlightthickness=0)
        self.cmd_entry.pack(side="left", fill="x", expand=True, padx=8, pady=9)
        self.cmd_entry.bind("<Return>", self._send_command)
        ttk.Button(cmd_frame, text="发送", style="Primary.TButton", width=6,
                   command=self._send_command).pack(side="left", padx=(0, 6), pady=5)

        # 控制台分类标签 + 搜索
        filter_row = tk.Frame(main, background="#111314")
        filter_row.pack(fill="x", padx=20, pady=(12, 0))
        tab_bar = tk.Frame(filter_row, background="#1f2224")
        tab_bar.pack(side="left")
        self._console_filter = "all"
        self._filter_tabs = {}
        for key, label in (("all", "全部"), ("info", "信息"), ("warn", "警告"),
                           ("error", "错误"), ("player", "玩家")):
            tab = tk.Frame(tab_bar, background="#1f2224", cursor="hand2")
            tab.pack(side="left", padx=2, pady=3)
            text_lbl = tk.Label(tab, text=label, background="#1f2224",
                                foreground="#acb5b8",
                                font=("Microsoft YaHei", 9), padx=14, pady=4)
            text_lbl.pack()
            indicator = tk.Frame(tab, background="#1f2224", height=2)
            indicator.pack(fill="x", padx=10)
            self._filter_tabs[key] = (tab, text_lbl, indicator)
            for widget in (tab, text_lbl):
                widget.bind("<ButtonRelease-1>",
                            lambda e, k=key: self._set_console_filter(k))
        self._refresh_filter_tabs()

        search_box = tk.Frame(filter_row, background="#1f2224")
        search_box.pack(side="right")
        tk.Label(search_box, text="⌕", background="#1f2224",
                 foreground="#acb5b8",
                 font=("Microsoft YaHei", 11)).pack(side="left", padx=(10, 2))
        self.search_entry = tk.Entry(search_box, width=18,
                                     font=("Microsoft YaHei", 9),
                                     background="#1f2224", foreground="#e6e9ec",
                                     insertbackground="#e6e9ec", relief="flat",
                                     borderwidth=0, highlightthickness=0)
        self.search_entry.pack(side="left", padx=(0, 10), pady=6)
        self.search_entry.bind("<Return>", lambda e: self._search_console())

        # 控制台
        console_border = tk.Frame(main, background="#333739")
        console_border.pack(fill="both", expand=True, padx=20, pady=(10, 0))
        console_frame = tk.Frame(console_border, background="#1c1f20")
        console_frame.pack(fill="both", expand=True, padx=1, pady=1)
        self.console = tk.Text(console_frame, bg="#1c1f20", fg="#d6dae0",
                               insertbackground="#ffffff",
                               selectbackground="#054754",
                               font=("Consolas", 10),
                               wrap="none", state="disabled", relief="flat",
                               borderwidth=0, highlightthickness=0,
                               padx=12, pady=10, spacing3=2)
        self.console.grid(row=0, column=0, sticky="nsew")
        v_scroll = ttk.Scrollbar(console_frame, command=self.console.yview)
        v_scroll.grid(row=0, column=1, sticky="ns")
        h_scroll = ttk.Scrollbar(console_frame, orient="horizontal",
                                 command=self.console.xview)
        h_scroll.grid(row=1, column=0, sticky="ew")
        console_frame.rowconfigure(0, weight=1)
        console_frame.columnconfigure(0, weight=1)
        self.console.configure(yscrollcommand=v_scroll.set,
                               xscrollcommand=h_scroll.set)
        for tag, color in self.log_colors.items():
            self.console.tag_config(tag, foreground=_c(color))

    # ──── 主题切换 ────
    def _apply_titlebar_color(self):
        if sys.platform != "win32":
            return
        try:
            import ctypes
            color = "#111314" if THEME_NAME == "dark" else "#eef1f5"
            r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            value = ctypes.c_int((b << 16) | (g << 8) | r)
            # DWMWA_CAPTION_COLOR = 35, Win11 才支持
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 35, ctypes.byref(value), ctypes.sizeof(value))
        except Exception:
            pass

    def _toggle_theme(self):
        self._apply_theme("light" if THEME_NAME == "dark" else "dark")

    def _apply_theme(self, name, save=True):
        global THEME_NAME
        if name == THEME_NAME:
            return
        THEME_NAME = name
        self._apply_titlebar_color()
        mapping = LIGHT_MAP if name == "light" else DARK_MAP
        self._setup_styles()
        self._theme_walk(self.root, mapping)
        for item in getattr(self, "_nav_items", []):
            item.config(background=_c("#1c1f20"))
            item._draw()
        if getattr(self, "theme_nav", None) is not None:
            self.theme_nav.config(background=_c("#1c1f20"))
            self.theme_nav.set_text("浅色" if name == "dark" else "深色")
        for btn in (self.start_btn, self.stop_btn, self.restart_btn,
                    self.kill_btn):
            btn.config(background=_c("#111314"))
            btn._draw()
        for tag, color in self.log_colors.items():
            self.console.tag_config(tag, foreground=_c(color))
        self._refresh_filter_tabs()
        self._set_ui_state(getattr(self, "_ui_state", "stopped"))
        for child in self.root.winfo_children():
            if isinstance(child, tk.Toplevel):
                child._themed_light = name == "light"
        if save:
            self.config["theme"] = name
            self._save_config()

    def _theme_walk(self, widget, mapping):
        """递归把控件的深/浅色互换 (ttk 控件由样式负责, 这里跳过)。"""
        opts = ("background", "foreground", "insertbackground",
                "selectbackground", "selectforeground", "highlightbackground",
                "highlightcolor", "activebackground", "activeforeground",
                "disabledforeground", "readonlybackground")
        for opt in opts:
            try:
                value = str(widget.cget(opt)).lower()
            except Exception:
                continue
            if value in mapping:
                try:
                    widget.config(**{opt: mapping[value]})
                except Exception:
                    pass
        if isinstance(widget, tk.Canvas):
            for item in widget.find_all():
                for opt in ("fill", "outline"):
                    try:
                        value = str(widget.itemcget(item, opt)).lower()
                    except Exception:
                        continue
                    if value in mapping:
                        widget.itemconfig(item, **{opt: mapping[value]})
        if isinstance(widget, tk.Text):
            for tag in widget.tag_names():
                for opt in ("foreground", "background"):
                    try:
                        value = str(widget.tag_cget(tag, opt)).lower()
                    except Exception:
                        continue
                    if value in mapping:
                        widget.tag_config(tag, **{opt: mapping[value]})
        for child in widget.winfo_children():
            self._theme_walk(child, mapping)

    def _on_any_map(self, event):
        # 浅色模式下新打开的弹窗: 出现时整体换装
        widget = event.widget
        if THEME_NAME == "light" and isinstance(widget, tk.Toplevel) \
                and not getattr(widget, "_themed_light", False):
            widget._themed_light = True
            self._theme_walk(widget, LIGHT_MAP)

    def _draw_dot(self, color):
        self.status_dot.delete("all")
        self.status_dot.create_oval(1, 1, 11, 11, fill=color, outline="")

    # ──── 日志 ────
    def log(self, text, level="info"):
        # 服务端刷屏时 (如 1.8 save-all flush 那种) 不能让队列无限涨把启动器拖死:
        # 超过上限直接丢弃并计数, 界面恢复后补一行说明。服务端自己的日志文件不受影响。
        if self.output_queue.qsize() > 30000:
            self._dropped_logs = getattr(self, "_dropped_logs", 0) + 1
            return
        self.output_queue.put((text, level))

    MAX_CONSOLE_LINES = 5000

    def _write_log_batch(self, entries):
        """批量写入日志，减少 UI 刷新次数"""
        self.console.configure(state="normal")
        for text, level in entries:
            ts = datetime.now().strftime("%H:%M:%S")
            line = f"[{ts}] {text}"
            self._console_entries.append((line, level))
            if self._level_matches(level):
                self.console.insert("end", line + "\n", level)
            self._console_buffer.append(line)
            self._console_levels.append(level)
        # 限制行数，删除旧内容
        line_count = int(self.console.index("end-1c").split(".")[0])
        if line_count > self.MAX_CONSOLE_LINES:
            excess = line_count - self.MAX_CONSOLE_LINES
            self.console.delete("1.0", f"{excess}.0")
        self.console.see("end")
        self.console.configure(state="disabled")

    def _level_matches(self, level):
        f = getattr(self, "_console_filter", "all")
        if f == "all":
            return True
        if f == "info":
            return level in ("info", "success", "command")
        return level == f

    def _refresh_filter_tabs(self):
        for key, (tab, text_lbl, indicator) in self._filter_tabs.items():
            selected = key == self._console_filter
            bg = _c("#364c52") if selected else _c("#1f2224")
            tab.config(background=bg)
            text_lbl.config(background=bg,
                            foreground=_c("#f4f7f8") if selected else _c("#acb5b8"))
            indicator.config(background=_c("#94cad6") if selected else bg)

    def _set_console_filter(self, key):
        self._console_filter = key
        self._refresh_filter_tabs()
        self.console.configure(state="normal")
        self.console.delete("1.0", "end")
        for line, level in self._console_entries:
            if self._level_matches(level):
                self.console.insert("end", line + "\n", level)
        self.console.see("end")
        self.console.configure(state="disabled")

    def _search_console(self):
        query = self.search_entry.get().strip()
        self.console.tag_remove("search", "1.0", "end")
        if not query:
            return
        self.console.tag_config("search", background=_c("#054754"),
                                foreground=_c("#f4f7f8"))
        start, first = "1.0", None
        while True:
            pos = self.console.search(query, start, stopindex="end",
                                      nocase=True)
            if not pos:
                break
            end = f"{pos}+{len(query)}c"
            self.console.tag_add("search", pos, end)
            if first is None:
                first = pos
            start = end
        if first:
            self.console.see(first)

    def _poll_queue(self):
        entries = []
        try:
            while len(entries) < 1500:   # 每轮限量, 刷屏时界面保持响应
                entries.append(self.output_queue.get_nowait())
        except queue.Empty:
            pass
        dropped = getattr(self, "_dropped_logs", 0)
        if dropped and self.output_queue.qsize() < 5000:
            entries.append((f"[启动器] 日志刷屏过快, 已省略 {dropped} 行显示 "
                            f"(服务端日志文件完整)", "warn"))
            self._dropped_logs = 0
        if entries:
            self._write_log_batch(entries)
        self.root.after(100, self._poll_queue)

    # ──── 对话框 ────
    def _finish_first_run(self):
        """引导只出现一次: 关掉引导就把默认配置写下来, 下次启动有配置文件便不再弹。"""
        if getattr(self, "_first_run", False):
            self._first_run = False
            self._save_config()

    def _show_text_dialog(self, title, text, buttons):
        """简单的文字说明窗口。buttons 为 [(文字, 回调), ...], 点任意按钮都会关窗。"""
        dlg = tk.Toplevel(self.root)
        dlg.title(title)
        dlg.resizable(False, False)
        dlg.transient(self.root)
        ttk.Label(dlg, text=text, justify="left", wraplength=460).pack(
            padx=16, pady=(14, 10), anchor="w")
        row = ttk.Frame(dlg)
        row.pack(padx=16, pady=(0, 14), anchor="e")
        for label, cb in buttons:
            def _click(cb=cb):
                dlg.destroy()
                if cb:
                    cb()
            ttk.Button(row, text=label, command=_click).pack(side="left", padx=4)
        dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
        dlg.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dlg.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dlg.winfo_height()) // 2
        dlg.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        dlg.grab_set()

    def _show_first_run_guide(self):
        text = (
            "第一次使用, 先确认三件事:\n\n"
            "1. 这个脚本要放在服务端根目录, 和核心 jar (如 spigot-1.19.1.jar) 同一层。\n"
            "2. 在「设置」里选好核心 jar 和 Java。Java 版本要和服务端匹配: "
            "1.18–1.20.4 用 Java 17, 1.20.5–1.21.x 用 Java 21, 26.x 用 Java 25。\n"
            "3. 内存按机器情况填, 人少时默认 1024 / 4096 MB 就够, JVM 参数可以先留空。\n\n"
            "都确认好之后, 点主界面的「启动」就可以了。\n"
            "这个引导只出现一次, 以后想看说明点主界面的「使用说明」。"
        )
        def _to_settings():
            self._finish_first_run()
            self._open_settings()
        self._show_text_dialog("首次使用引导", text,
                               [("打开设置", _to_settings),
                                ("知道了", self._finish_first_run)])

    def _open_help(self):
        text = (
            "设置: 服务端目录、Java、核心 jar、内存和 JVM 参数。目录填 . 表示脚本所在文件夹。\n"
            "属性: 编辑 server.properties (端口、人数、游戏模式等), 改完重启生效。\n"
            "备份: 把世界存档打包备份, 自动保留最近 10 份。\n"
            "启动 / 停止 / 重启: 启停服务器; 停止会等存档完成, 强制结束只在卡死时用。\n"
            "打开目录: 打开服务端文件夹。\n"
            "OP / 封禁: 管理管理员和封禁名单, 服务器运行时改动可能要重启才生效。\n"
            "日志: 按玩家名或 UUID 查上下线时间和玩家动态 (聊天、指令、成就、死亡), 数据来自 logs 文件夹, 服务器不开也能查。\n"
            "远程: 手机网页控制台, 用令牌登录。令牌相当于钥匙, 不要把带令牌的链接发给别人; "
            "用内网穿透暴露到公网时, 建议在穿透服务上再加一层验证。\n\n"
            "下方输入框可以直接发服务器命令, 回车发送。"
        )
        self._show_text_dialog("使用说明", text, [("关闭", None)])

    def _open_settings(self):
        dlg = SettingsDialog(self.root, self.config)
        self.root.wait_window(dlg)
        if dlg.result:
            self.config.update(dlg.result)
            self._save_config()
            self.log("设置已保存", "success")
            self.port_label.config(text=f"端口: {self.config.get('port', 25565)}")
            self.jar_label.config(
                text=f"{self.config.get('server_jar', '')} · 端口 {self.config.get('port', 25565)}")

    def _open_properties(self):
        if self.running:
            if not messagebox.askyesno("服务器正在运行", "服务器属性要重启后才生效, 运行中修改也可能被服务端覆盖。仍要编辑吗?"):
                return
        props_cfg = dict(self.config)
        try:
            _pp = self._server_path("server.properties")
            if os.path.isfile(_pp):
                _rev = {"server-port": ("port", int), "max-players": ("max_players", int),
                        "view-distance": ("view_distance", int),
                        "online-mode": ("online_mode", lambda v: v == "true"),
                        "white-list": ("whitelist", lambda v: v == "true"),
                        "allow-flight": ("allow_flight", lambda v: v == "true"),
                        "difficulty": ("difficulty", str), "gamemode": ("gamemode", str),
                        "motd": ("motd", str)}
                _diff_s = {"0": "peaceful", "1": "easy", "2": "normal", "3": "hard"}
                _gm_s = {"0": "survival", "1": "creative", "2": "adventure", "3": "spectator"}
                with open(_pp, "r", encoding="latin-1") as _f:
                    for _ln in _f:
                        _s = _ln.strip()
                        if _s and not _s.startswith("#") and "=" in _s:
                            _k, _v = _s.split("=", 1)
                            _k, _v = _k.strip(), _v.strip()
                            if _k in _rev:
                                _ck, _conv = _rev[_k]
                                try:
                                    _val = _conv(_v)
                                except Exception:
                                    continue
                                if _ck == "difficulty":
                                    _val = _diff_s.get(_val, _val)
                                if _ck == "gamemode":
                                    _val = _gm_s.get(_val, _val)
                                props_cfg[_ck] = _val
        except Exception:
            pass
        dlg = PropertiesDialog(self.root, props_cfg)
        self.root.wait_window(dlg)
        if dlg.result and dlg.result.get("online_mode") != props_cfg.get("online_mode"):
            if not messagebox.askyesno(
                    "正版验证变更",
                    "切换正版验证 (online-mode) 会改变玩家 UUID 体系: "
                    "已有玩家的背包/位置数据可能对不上, OP 名单也可能失效。\n"
                    "确定要改吗?"):
                return
        if dlg.result:
            self.config.update(dlg.result)
            self._save_config()
            self._apply_config_to_server_properties(overwrite=True)
            self.log("服务器属性已更新并写入 server.properties", "success")
            self.port_label.config(text=f"端口: {self.config.get('port', 25565)}")
            self.jar_label.config(
                text=f"{self.config.get('server_jar', '')} · 端口 {self.config.get('port', 25565)}")

    def _apply_web_remote(self):
        """根据配置启用/停用 Web 远程控制"""
        if self.web_server:
            self.web_server.stop()
            self.web_server = None
        if self.config.get("web_remote"):
            if not self.config.get("web_token"):
                self.config["web_token"] = _generate_token()
                self._save_config()
            port = self.config.get("web_port", 8080)
            self.web_server = WebServer(self, port=port)
            self.web_server._console_lines = self._console_buffer
            self.web_server._console_levels = self._console_levels
            # 后台线程启动，避免证书生成阻塞 UI
            self.log("正在启动 Web 远程服务...", "info")
            def _start():
                try:
                    self.web_server.start()
                    if self.web_server.has_ssl():
                        self.log(f"Web 远程已启用 (HTTPS): {self.web_server.get_url()} (令牌在 [远程] 窗口里查看, 不要把带令牌的链接发给别人)", "success")
                    else:
                        self.log("[警告] Web 远程未能启用 HTTPS, 现在是明文 HTTP: "
                                 "令牌和命令在网络上裸奔, 不要通过内网穿透暴露到公网!", "error")
                        self.log(f"Web 远程已启用 (HTTP): {self.web_server.get_url()}", "warn")
                except Exception as e:
                    self.log(f"Web 远程启动失败: {e} (端口 {port} 可能被占用)", "error")
                    self.web_server = None
            threading.Thread(target=_start, daemon=True).start()

    def _open_ops(self):
        server_dir = self._server_path()
        dlg = OpsDialog(self.root, server_dir)
        dlg.server_running = self.running
        self.root.wait_window(dlg)

    def _open_bans(self):
        server_dir = self._server_path()
        dlg = BannedDialog(self.root, server_dir)
        dlg.server_running = self.running
        self.root.wait_window(dlg)

    def _open_player_log(self):
        if self._log_dialog is not None:
            try:
                self._log_dialog.lift()
                self._log_dialog.focus_set()
                return
            except Exception:
                self._log_dialog = None
        dlg = PlayerLogDialog(self.root, self._server_path(), self.running)
        self._log_dialog = dlg
        dlg.bind("<Destroy>", lambda e: setattr(self, "_log_dialog", None)
                 if e.widget is dlg else None)

    def _open_web_remote(self):
        dlg = WebRemoteDialog(self.root, self)
        self.root.wait_window(dlg)

    # ──── 检测启动模式 ────
    def _detect_launch_mode(self, server_dir):
        """自动检测启动模式: 返回 (mode, version, win_args_path, args_ref)
        支持新版 Forge 与 NeoForge 的参数文件模式, 版本按数字段比较 (47.10 > 47.2)。"""
        def _ver_key(v):
            return [(0, int(t), "") if t.isdigit() else (1, 0, t) for t in re.split(r"[.\-_]", v)]

        for lib_group, lib_name in (("minecraftforge", "forge"), ("neoforged", "neoforge")):
            libs = os.path.join(server_dir, "libraries", "net", lib_group, lib_name)
            if os.path.isdir(libs):
                try:
                    versions = [d for d in os.listdir(libs)
                                if os.path.isdir(os.path.join(libs, d))]
                    versions.sort(key=_ver_key, reverse=True)
                    for ver in versions:
                        win_args = os.path.join(libs, ver, "win_args.txt")
                        unix_args = os.path.join(libs, ver, "unix_args.txt")
                        args_file = win_args if (sys.platform == "win32" or os.path.isfile(win_args)) else unix_args
                        if os.path.isfile(args_file):
                            ref = os.path.relpath(args_file, server_dir).replace(os.sep, "/")
                            return ("args", ver, args_file, "@" + ref)
                except Exception:
                    pass
        return ("jar", None, None, None)

    # ──── 启动前检查 ────
    def _check_java(self, java):
        """返回 (ok, 版本描述)。启动前跑 java -version, 找不到 Java 时给明确提示。"""
        try:
            r = subprocess.run([java, "-version"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=10)
            text_out = (r.stderr or "") + (r.stdout or "")
        except FileNotFoundError:
            messagebox.showerror("找不到 Java", f"找不到 Java 可执行文件:\n{java}\n\n请在设置里选择正确的 java.exe, 新版服务端一般需要 Java 21, 26.x 服务端需要 Java 25。")
            return False, ""
        except Exception as e:
            self.log(f"[警告] Java 检测失败: {e}", "warn")
            return True, ""
        m = re.search(r'version "(\d+)(?:\.(\d+))?', text_out)
        if m:
            major = int(m.group(1))
            if major == 1 and m.group(2):
                major = int(m.group(2))  # 1.8 -> 8
            self._java_is_openj9 = "openj9" in text_out.lower()
            self._java_major = major
            self.log(f"Java 版本: {major} ({text_out.splitlines()[0] if text_out.splitlines() else ''})", "info")
            if major < 17:
                self.log("[提示] Java 版本低于 17: 1.18+ 服务端需要 17, 1.20.5+ 需要 21, 26.x 需要 25, 版本不对会启动失败。", "warn")
            return True, str(major)
        return True, ""

    def _ensure_eula(self, server_dir):
        """检查 eula.txt。未同意时弹窗询问, 同意则写好, 不同意则取消启动。"""
        eula_path = os.path.join(server_dir, "eula.txt")
        current = None
        other_lines = []
        if os.path.isfile(eula_path):
            try:
                with open(eula_path, "r", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        if line.strip().lower().startswith("eula="):
                            current = line.split("=", 1)[1].strip().lower() == "true"
                        else:
                            other_lines.append(line.rstrip("\n"))
            except Exception:
                pass
        if current is True:
            return True
        if not messagebox.askyesno("Minecraft EULA",
                "服务端需要同意 Minecraft EULA 才能启动 (eula.txt 未同意)。\n\n是否同意并由启动器写入 eula=true?\n协议全文: https://aka.ms/MinecraftEULA"):
            self.log("未同意 EULA, 已取消启动", "warn")
            return False
        try:
            with open(eula_path, "w", encoding="utf-8") as f:
                for line in other_lines:
                    f.write(line + "\n")
                f.write("eula=true\n")
            self.log("已写入 eula=true", "success")
            return True
        except Exception as e:
            messagebox.showerror("写入失败", f"写入 eula.txt 失败: {e}")
            return False

    def _write_stdin(self, text):
        """统一的命令发送入口 (带锁)。成功返回 True。"""
        proc = self.process
        if not proc or not proc.stdin:
            return False
        try:
            _enc = "utf-8"
            if sys.platform == "win32" and getattr(self, "_java_major", 21) < 21:
                _enc = locale.getpreferredencoding(False) or "gbk"
            data = (text if text.endswith("\n") else text + "\n").encode(_enc, errors="replace")
            with self._stdin_lock:
                proc.stdin.write(data)
                proc.stdin.flush()
            return True
        except Exception:
            return False

    # ──── 进程管理 ────
    def _start_server(self):
        if self.running:
            return
        if getattr(self, "_backup_in_progress", False):
            if not messagebox.askyesno(
                    "备份进行中", "备份正在打包, 现在启动服务端会边写边打包, "
                                  "备份可能不一致。仍要启动吗?"):
                return

        server_dir = self._server_path()
        java = self.config.get("java_path", "java")
        xms = self.config.get("xms", 1024)
        xmx = self.config.get("xmx", 4096)
        jvm_args = self.config.get("jvm_args", "")

        if int(xms) > int(xmx):
            messagebox.showerror("内存设置错误", f"最小内存 ({xms} MB) 不能大于最大内存 ({xmx} MB), 请在设置里改好。")
            return
        if HAS_PSUTIL:
            try:
                _phys = psutil.virtual_memory().total // 1048576
                if int(xmx) > _phys * 0.9:
                    if not messagebox.askyesno(
                            "内存可能过大",
                            f"最大内存 {xmx} MB 已接近或超过物理内存 {_phys} MB, "
                            f"可能导致整机卡死。仍要启动吗?"):
                        return
            except Exception:
                pass
        ok_java, _ver = self._check_java(java)
        if not ok_java:
            return
        _jm = getattr(self, "_java_major", None)
        _mc = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?",
                        str(self.config.get("server_jar", "")))
        if _jm and _mc and int(_mc.group(1)) >= 26 and _jm < 25:
            if not messagebox.askyesno(
                    "Java 版本不匹配",
                    f"核心看起来是 {int(_mc.group(1))}.x 版本, 需要 Java 25 或更高, "
                    f"当前是 Java {_jm}, 大概率启动失败。\n仍要继续吗?"):
                return
        if _jm and _mc and int(_mc.group(1)) == 1:
            _minor = int(_mc.group(2))
            _patch = int(_mc.group(3) or 0)
            _need = 8 if _minor <= 16 else 16 if _minor == 17 else \
                21 if (_minor, _patch) >= (20, 5) else 17
            if _jm < _need:
                if not messagebox.askyesno(
                        "Java 版本不匹配",
                        f"核心看起来是 1.{_minor} 版本, 需要 Java {_need} 或更高, "
                        f"当前是 Java {_jm}, 大概率启动失败。\n仍要继续吗?"):
                    return
            elif _minor <= 16 and _jm >= 21:
                if not messagebox.askyesno(
                        "Java 版本不匹配",
                        f"核心看起来是 1.{_minor} 老版本, 用 Java {_jm} 跑老 Forge/插件"
                        f"经常出问题, 一般用 Java 8/11/17。\n仍要继续吗?"):
                    return
        if getattr(self, "_java_is_openj9", False) and "G1" in str(jvm_args):
            if not messagebox.askyesno(
                    "JVM 参数不兼容",
                    "检测到 OpenJ9 的 Java, 而 JVM 参数里有 HotSpot 的 G1GC 参数"
                    "(如推荐参数), OpenJ9 不认识会直接启动失败。\n\n"
                    "建议在设置里清空 JVM 参数。仍要继续启动吗?"):
                return
        if not self._ensure_eula(server_dir):
            return

        mode, forge_ver, win_args, args_ref = self._detect_launch_mode(server_dir)
        if mode == "args":
            # 目录里残留旧 Forge 的 libraries 时不能劫持核心选择:
            # 用户选了存在的非 Forge/NeoForge jar, 就按那个 jar 启动
            jar_raw = str(self.config.get("server_jar", ""))
            jar_path = jar_raw if os.path.isabs(jar_raw) else os.path.join(server_dir, jar_raw)
            jar_lower = os.path.basename(jar_raw).lower()
            if os.path.isfile(jar_path) and "forge" not in jar_lower:
                self.log(f"检测到 Forge 参数文件, 但设置里选的是 {os.path.basename(jar_raw)}, "
                         f"按所选核心启动 (想用 Forge 请在设置里选 forge 核心)", "warn")
                mode = "jar"

        if mode == "args":
            # ──── 新版 Forge（参数文件模式）────
            # 写入 user_jvm_args.txt
            jvm_file = os.path.join(server_dir, "user_jvm_args.txt")
            kept = []
            if os.path.isfile(jvm_file):
                try:
                    with open(jvm_file, "r", encoding="utf-8", errors="replace") as f:
                        for ln in f.read().splitlines():
                            s = ln.strip()
                            if s.startswith("-Xms") or s.startswith("-Xmx"):
                                continue   # 这两行归启动器管
                            kept.append(ln)
                except Exception:
                    pass
            lines = [f"-Xms{xms}M", f"-Xmx{xmx}M"]
            if jvm_args:
                lines.extend(_split_args(jvm_args))
            lines.extend(kept)
            try:
                with open(jvm_file, "w", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")
            except Exception as e:
                messagebox.showerror("写入失败",
                                     f"写入 user_jvm_args.txt 失败, 已取消启动:\n{e}")
                return

            cmd = [java,
                   "@user_jvm_args.txt",
                   args_ref,
                   "nogui"]

            self.log(f"启动模式: Forge 参数文件 ({forge_ver})", "info")
        else:
            # ──── 传统 jar 模式 ────
            jar_raw = self.config.get("server_jar", "server.jar")
            if os.path.isabs(jar_raw):
                jar = jar_raw
            else:
                jar = os.path.join(server_dir, jar_raw)

            if not os.path.isfile(jar):
                messagebox.showerror("找不到服务端核心",
                    f"找不到服务端核心:\n{jar}\n\n"
                    "请确认脚本放在服务端根目录 (和核心 jar 同一层), "
                    "或在「设置」里重新选择核心 jar。")
                return

            cmd = [java, f"-Xms{xms}M", f"-Xmx{xmx}M"]
            if jvm_args:
                cmd.extend(_split_args(jvm_args))
            cmd.extend(["-jar", jar, "nogui"])

            self.log(f"启动模式: 传统 JAR", "info")

        _jar_lower = str(self.config.get("server_jar", "")).lower()
        _core = ("NeoForge" if mode == "args" and "neoforge" in str(args_ref)
                 else "Forge" if mode == "args" or "forge" in _jar_lower
                 else "Fabric" if "fabric" in _jar_lower
                 else "Quilt" if "quilt" in _jar_lower
                 else "Paper" if "paper" in _jar_lower or "purpur" in _jar_lower
                 else "Spigot" if "spigot" in _jar_lower else "原版/其他")
        _mods_dir = os.path.join(server_dir, "mods")
        _mod_count = 0
        if os.path.isdir(_mods_dir):
            try:
                _mod_count = sum(1 for f in os.listdir(_mods_dir)
                                 if f.lower().endswith(".jar"))
            except Exception:
                pass
        self.log(f"核心类型: {_core}" + (f", mods 文件夹 {_mod_count} 个 mod" if _mod_count else ""), "info")
        self.log(f"工作目录: {server_dir}", "info")
        self.log(f"启动命令: {' '.join(cmd)}", "info")
        self.log("正在启动服务端...", "info")

        try:
            self._intentional_stop = False
            self.process = subprocess.Popen(
                cmd,
                cwd=server_dir,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                # 二进制管道 + 逐行解码 (见 _read_output): Java 在中文 Windows 上
                # 一部分输出是 GBK、一部分是 UTF-8, 写死一种编码必然有一边乱码
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
            self.running = True
            self.restarting = False
            self.start_time = time.time()
            self.tps = 0.0
            self.player_count = 0
            self._player_names = set()
            self._set_ui_state("running")

            # 读取线程
            self._saw_stopping = False
            self._saw_watchdog = False
            self.reader_thread = threading.Thread(
                target=self._read_output, args=(self.process,), daemon=True)
            self.reader_thread.start()

            # 进程监控线程
            self.monitor_thread = threading.Thread(
                target=self._monitor_process, args=(self.process,), daemon=True)
            self.monitor_thread.start()

        except Exception as e:
            self.log(f"启动失败: {e}", "error")
            messagebox.showerror("启动失败", str(e))

    def _read_output(self, proc=None):
        """异步读取进程输出 (二进制逐行, UTF-8 优先、本地编码兜底解码)"""
        proc = proc or self.process
        local_enc = locale.getpreferredencoding(False) or "utf-8"
        try:
            for raw in iter(proc.stdout.readline, b""):
                if proc is not self.process:
                    break   # 已经是新进程了, 旧线程退出
                if not self.running:
                    break
                line = _decode_server_line(raw, local_enc)
                line = line.rstrip("\n\r")
                if line:
                    if "Stopping server" in line or "Stopping the server" in line:
                        self._saw_stopping = True
                    if "Watchdog" in line and "stopped responding" in line:
                        self._saw_watchdog = True
                    if "unknown command" in line.lower() and \
                            time.time() - getattr(self, "_last_tps_probe", 0) < 5:
                        self._tps_disabled = True   # 核心不支持 tps, 不再周期性误发
                    if any(m in line for m in ("Saved the world", "Saved the game",
                                                "All chunks are saved",
                                                "Saved the server")):
                        self._save_done_event.set()
                    level = self._classify_line(line)
                    self.log(line, level)
                    # 检测玩家加入/离开
                    self._parse_player_event(line)
                    # 解析 TPS
                    self._parse_tps(line)
        except Exception:
            pass

    def _classify_line(self, line):
        # 玩家聊天行 ( "...]: <名字> 内容" ) 一律普通显示, 不被内容里的关键词染色
        if "]: " in line:
            _msg = line.split("]: ", 1)[1]
            if _msg.startswith("<"):
                return "info"
            # 控制台 say 的广播 / Rcon 回显: "[Not Secure] [Server] 内容"、"[Server] 内容"、"[Rcon] 内容"
            # 这是把内容原样播出来, 不按内容里的关键词染色
            if re.match(r"^\[(Not Secure|Server|Rcon)\]", _msg):
                return "info"
        lower = line.lower()
        if any(k in lower for k in ["error", "exception", "fail", "crash", "fatal"]):
            return "error"
        if any(k in lower for k in ["warn", "warning"]):
            return "warn"
        if any(k in lower for k in ["joined the game", "logged in"]):
            return "player"
        if any(k in lower for k in ["left the game", "disconnected"]):
            return "player"
        if any(k in lower for k in ["done", "started", "ready"]):
            return "success"
        if line.startswith(">"):
            return "command"
        return "info"

    def _parse_player_event(self, line):
        """只认系统消息格式的加入/离开, 玩家聊天里打同样的字不会误判。
        系统行形如: [12:00:00] [Server thread/INFO]: Steve joined the game"""
        msg = line.split("]: ", 1)[1] if "]: " in line else line.strip()
        if msg.startswith("<"):
            return
        m = re.fullmatch(r"(\w{1,16}) joined the game", msg.strip())
        if m:
            self._player_names.add(m.group(1))
            self.player_count = len(self._player_names)
            return
        m = re.fullmatch(r"(\w{1,16}) left the game", msg.strip())
        if m:
            self._player_names.discard(m.group(1))
            self.player_count = len(self._player_names)

    def _parse_tps(self, line):
        """从日志解析 TPS（支持 Paper / Spigot / Forge 等常见格式）"""
        m = re.search(r"TPS from last 1m, 5m, 15m:\s*\*?\s*([\d.]+)", line)
        if m:
            self.tps = float(m.group(1))
            self._tps_time = time.time()
            return
        m = re.search(r"Current TPS[:\s]*([\d.]+)", line)
        if m:
            self.tps = float(m.group(1))
            self._tps_time = time.time()
            return
        m = re.search(r"Mean tick time:\s*([\d.]+)", line)
        if m:
            # mean tick time (ms) → TPS = 1000 / mean（约）
            try:
                mt = float(m.group(1))
                self.tps = round(1000.0 / mt, 1) if mt > 0 else 0.0
                if mt > 0:
                    self._tps_time = time.time()
            except Exception:
                pass


    def _monitor_process(self, proc=None):
        """监控进程退出"""
        proc = proc or self.process
        proc.wait()
        if proc is not self.process:
            return   # 强杀后已启动新进程, 旧监控线程不要动新进程状态
        self.running = False
        self.start_time = None
        self.tps = 0.0
        self._player_names = set()
        exit_code = proc.returncode

        self.log(f"服务端已退出 (exit code: {exit_code})",
                 "success" if exit_code == 0 else "error")
        if exit_code != 0 or getattr(self, "_saw_watchdog", False):
            try:
                _crash_dir = self._server_path("crash-reports")
                if os.path.isdir(_crash_dir):
                    _reports = [os.path.join(_crash_dir, f)
                                for f in os.listdir(_crash_dir) if f.endswith(".txt")]
                    if _reports:
                        _latest = max(_reports, key=os.path.getmtime)
                        if time.time() - os.path.getmtime(_latest) < 300:
                            self.log(f"崩溃报告: {os.path.abspath(_latest)}", "warn")
            except Exception:
                pass

        self.root.after(0, lambda: self._set_ui_state("stopped"))

        # 请求重启: 进程已经真正退出, 现在拉起是安全的
        if self._restart_pending:
            self._restart_pending = False
            self.restarting = False
            self.log("正在重启服务端...", "warn")
            self.root.after(1000, self._start_server)
            return

        # 自动重启 (仅崩溃/异常退出; 主动停止不重启)
        # 防崩溃循环: 起不来还无限重启会把日志和磁盘写爆, 10 分钟内最多 5 次
        now = time.time()
        self._auto_restart_times = [t for t in getattr(self, "_auto_restart_times", [])
                                    if now - t < 600]
        if self.config.get("auto_restart") and not self.restarting and not self._intentional_stop \
                and len(self._auto_restart_times) >= 5:
            self.log("[警告] 10 分钟内已自动重启 5 次仍异常退出, 停止自动重启, 请检查服务端日志", "error")
            return
        _normal_stop = exit_code == 0 and getattr(self, "_saw_stopping", False) \
            and not getattr(self, "_saw_watchdog", False)
        if _normal_stop and self.config.get("auto_restart") and not self._intentional_stop:
            self.log("服务端正常关闭, 不自动重启", "info")
            return
        if self.config.get("auto_restart") and not self.restarting and not self._intentional_stop:
            self._auto_restart_times.append(now)
            delay = self.config.get("restart_delay", 10)
            self.log(f"将在 {delay} 秒后自动重启...", "warn")
            for i in range(delay, 0, -1):
                if not self.config.get("auto_restart") or self._intentional_stop:
                    return
                self.log(f"重启倒计时: {i} 秒", "warn")
                time.sleep(1)
            self.log("正在自动重启...", "warn")
            self.root.after(0, self._start_server)

    def _stop_server(self):
        if not self.running or not self.process:
            return
        self._intentional_stop = True
        self._restart_pending = False
        self.restarting = False
        self.log("正在停止服务端...", "warn")
        if not self._write_stdin("stop"):
            self._force_kill(confirm=False)
        else:
            self._watch_stop_timeout(self.process)

    def _restart_server(self):
        if not self.running:
            self._start_server()
            return
        # 只登记"要重启", 等 _monitor_process 确认进程退出后再拉起,
        # 避免固定延时太短、旧进程未退时启动失败。
        self.restarting = True
        self._restart_pending = True
        self._intentional_stop = False
        self.log("正在重启服务端 (等当前进程完全退出后自动启动)...", "warn")
        if not self._write_stdin("stop"):
            # 写失败也保留重启意图: 强杀后由监控线程拉起
            self._restart_pending = True
            self._force_kill(confirm=False)
            self._restart_pending = True
            self._intentional_stop = False
        else:
            self._watch_stop_timeout(self.process)

    def _force_kill(self, confirm=True):
        if confirm and self.running and not messagebox.askyesno(
                "强制结束", "强制结束会直接杀掉服务端进程, 未保存的数据会丢失。\n"
                            "确定要强制结束吗?"):
            return
        self._intentional_stop = True
        self._restart_pending = False
        proc = self.process
        if proc:
            try:
                proc.kill()
                self.log("已强制终止进程", "error")
            except Exception:
                pass
            # 等进程真正退出再置 stopped, 防止立刻重启时新旧进程串台
            def _wait_dead():
                try:
                    proc.wait(timeout=10)
                except Exception:
                    pass
                if proc is self.process:
                    self.running = False
                    self.start_time = None
                    self.tps = 0.0
                    self.root.after(0, lambda: self._set_ui_state("stopped"))
            threading.Thread(target=_wait_dead, daemon=True).start()

    def _watch_stop_timeout(self, proc):
        """stop 后 60 秒还没退出, 问用户是否强杀 (服务端卡死时不无限挂着)。"""
        def _check():
            try:
                proc.wait(timeout=60)
                return
            except Exception:
                pass
            if proc is self.process and self.running:
                def _ask():
                    if messagebox.askyesno(
                            "服务端无响应",
                            "停止命令发出 60 秒了服务端还没退出, 可能卡死了。\n"
                            "要强制结束吗? 未保存的数据会丢失。"):
                        self._force_kill(confirm=False)
                self.root.after(0, _ask)
        threading.Thread(target=_check, daemon=True).start()

    def _send_command(self, event=None):
        cmd = self.cmd_entry.get().strip()
        if not cmd:
            return
        if self.running and self._write_stdin(cmd):
            self.log(f"> {cmd}", "command")
        else:
            self.log("服务端未运行", "warn")
        self.cmd_entry.delete(0, "end")

    def _set_ui_state(self, state):
        self._ui_state = state
        if state == "running":
            self.start_btn.set_enabled(False, "运行中")
            self.stop_btn.set_enabled(True, "可停止")
            self.restart_btn.set_enabled(True, "可重启")
            self._draw_dot(_c("#7bc47f"))
            self.status_label.config(text="运行中", foreground=_c("#7bc47f"))
        else:
            self.start_btn.set_enabled(True, "可启动")
            self.stop_btn.set_enabled(False, "")
            self.restart_btn.set_enabled(False, "")
            self._draw_dot(_c("#ff9d97"))
            self.status_label.config(text="已停止", foreground=_c("#ff9d97"))

    # ──── 备份 ────
    def _do_backup(self):
        # 扫描所有世界目录: 按 server.properties 的 level-name (默认 world) 及其下界/末地
        server_dir = self._server_path()
        level_name = "world"
        try:
            props_file = os.path.join(server_dir, "server.properties")
            if os.path.isfile(props_file):
                with open(props_file, "r", encoding="utf-8", errors="replace") as f:
                    for ln in f:
                        if ln.strip().lower().startswith("level-name"):
                            level_name = ln.split("=", 1)[1].strip() or "world"
                            break
        except Exception:
            pass
        world_dirs = []
        for name in dict.fromkeys([level_name, f"{level_name}_nether", f"{level_name}_the_end",
                                   "world", "world_nether", "world_the_end"]):
            p = os.path.join(server_dir, name)
            if os.path.isdir(p):
                world_dirs.append(p)
        # 也扫描其他 world_* 目录
        try:
            for entry in os.listdir(server_dir):
                ep = os.path.join(server_dir, entry)
                if os.path.isdir(ep) and entry.startswith("world_") and ep not in world_dirs:
                    world_dirs.append(ep)
        except Exception:
            pass

        if not world_dirs:
            messagebox.showwarning("备份失败", f"在 {server_dir} 下找不到任何 world 目录!")
            return

        backup_root = self._server_path(self.config.get("backup_dir", "backups"))
        os.makedirs(backup_root, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"world_backup_{ts}.zip"
        backup_path = os.path.join(backup_root, backup_name)

        dir_names = [os.path.basename(d) for d in world_dirs]
        self.log(f"正在备份 {', '.join(dir_names)} → {backup_name} ...", "info")

        was_running = self.running and self.process and self.process.stdin
        def _do():
            if not self._backup_lock.acquire(blocking=False):
                self.log("已有备份正在进行, 跳过本次", "warn")
                return
            saved_off = False
            self._backup_in_progress = True
            try:
                if was_running:
                    # 先暂停自动存档, 再触发一次存档并等它真正落盘。
                    # 注意: 绝不能用 save-all flush —— 1.8 服务端会逐 region
                    # 打印 All chunks are saved, 能把 latest.log 写到 GB 级
                    # 并触发 Watchdog 强停。普通 save-all 所有版本都认。
                    if self._write_stdin("save-off"):
                        saved_off = True
                        self._save_done_event.clear()
                        if self._write_stdin("save-all"):
                            _mods = os.path.join(server_dir, "mods")
                            _wait = 60 if os.path.isdir(_mods) and os.listdir(_mods) else 15
                            if not self._save_done_event.wait(_wait):
                                self.log(f"等待保存完成超时({_wait}s), 继续打包", "warn")
                stored_exts = {".mca", ".mcc", ".dat", ".nbt", ".zip", ".jar"}
                backup_root_abs = os.path.abspath(backup_root)
                tmp_path = backup_path + ".tmp"
                with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zf:
                    for world_dir in world_dirs:
                        for root, dirs, files in os.walk(world_dir):
                            # 不把备份目录自己打包进去
                            dirs[:] = [d for d in dirs
                                       if os.path.abspath(os.path.join(root, d)) != backup_root_abs]
                            for f in files:
                                if f == "session.lock":
                                    continue
                                fp = os.path.join(root, f)
                                if os.path.abspath(fp) == os.path.abspath(backup_path):
                                    continue
                                try:
                                    os.stat(fp)
                                except OSError:
                                    continue   # 扫描期间消失的文件跳过
                                arc = os.path.relpath(fp, server_dir)
                                ct = zipfile.ZIP_STORED if os.path.splitext(f)[1].lower() in stored_exts else zipfile.ZIP_DEFLATED
                                try:
                                    zf.write(fp, arc, compress_type=ct)
                                except (OSError, FileNotFoundError):
                                    continue
                # mod 服还原光有世界不够: 把 config 目录和 mod 清单一起打进去
                # (mods 本体可能几个 GB, 不打包, 只记清单方便对照版本)
                try:
                    with zipfile.ZipFile(tmp_path, "a", zipfile.ZIP_DEFLATED) as zf:
                        _cfg_dir = os.path.join(server_dir, "config")
                        if os.path.isdir(_cfg_dir):
                            for _root, _dirs, _files in os.walk(_cfg_dir):
                                for _f in _files:
                                    _fp = os.path.join(_root, _f)
                                    try:
                                        zf.write(_fp, os.path.relpath(_fp, server_dir))
                                    except OSError:
                                        continue
                        _mods_dir = os.path.join(server_dir, "mods")
                        if os.path.isdir(_mods_dir):
                            _mod_names = sorted(
                                f for f in os.listdir(_mods_dir)
                                if f.lower().endswith(".jar"))
                            if _mod_names:
                                zf.writestr("modlist.txt",
                                            "\n".join(_mod_names) + "\n")
                                self.log(f"备份附带 config 目录和 mod 清单 "
                                         f"({len(_mod_names)} 个 mod, 本体未打包)", "info")
                except Exception:
                    pass
                os.replace(tmp_path, backup_path)
                size = os.path.getsize(backup_path)
                # 只保留最近 backup_keep 份, 自动删旧备份防磁盘塞满
                try:
                    keep = int(self.config.get("backup_keep", 10))
                    all_backups = sorted(
                        (os.path.join(backup_root, fn) for fn in os.listdir(backup_root)
                         if fn.startswith("world_backup_") and fn.endswith(".zip")),
                        key=lambda p_: os.path.getmtime(p_))
                    for old in all_backups[:-keep] if keep > 0 else []:
                        os.remove(old)
                        self.log(f"已清理旧备份: {os.path.basename(old)}", "info")
                except Exception:
                    pass
                self.log(f"备份完成: {backup_name} ({size // 1048576} MB)", "success")
                self.log(f"   路径: {os.path.abspath(backup_path)}", "info")
                self.backup_history.append((backup_name, size, ts))
            except Exception as e:
                try:
                    os.remove(backup_path + ".tmp")
                except Exception:
                    pass
                self.log(f"备份失败: {e}", "error")
            finally:
                self._backup_in_progress = False
                if saved_off and self.running:
                    self._write_stdin("save-on")
                self._backup_lock.release()

        threading.Thread(target=_do, daemon=True).start()

    def _open_dir(self):
        """跨平台打开当前目录"""
        path = self._server_path()
        try:
            if sys.platform == "win32":
                os.startfile(path)  # noqa: S606
            elif sys.platform == "darwin":
                subprocess.run(["open", path], check=False)
            else:
                subprocess.run(["xdg-open", path], check=False)
        except Exception as e:
            self.log(f"打开目录失败: {e}", "error")

    def _cleanup_icon_tmp(self):
        path = getattr(self, "_icon_tmp_path", None)
        if path:
            try:
                os.remove(path)
            except Exception:
                pass
            self._icon_tmp_path = None

    def _on_close(self):
        if self._closing:
            return
        if not self.running:
            if self.web_server:
                self.web_server.stop()
            self._cleanup_icon_tmp()
            self.root.destroy()
            return
        if not messagebox.askyesno("确认退出", "服务端正在运行，确定要退出吗？\n退出前会自动停止服务端 (最多等 30 秒存档)。"):
            return
        self._closing = True
        self._intentional_stop = True
        self._restart_pending = False
        self.restarting = False
        self._write_stdin("stop")

        def _wait_and_close():
            # 后台等进程退出, 最多 30 秒, 超时再强杀; 不阻塞界面线程
            proc = self.process
            if proc is not None:
                try:
                    proc.wait(timeout=30)
                except Exception:
                    try:
                        proc.kill()
                        proc.wait(timeout=5)
                    except Exception:
                        pass
            if self.web_server:
                try:
                    self.web_server.stop()
                except Exception:
                    pass
            self._cleanup_icon_tmp()
            self.root.after(0, self.root.destroy)

        threading.Thread(target=_wait_and_close, daemon=True).start()

    # ──── 状态栏更新 ────
    def _update_status_bar(self):
        # 每 ~30 秒向支持的服务端主动查一次 TPS (原版没有 tps 命令, 不发, 避免刷未知命令)
        self._status_tick += 1
        if self.running and self.process and self.process.stdin and self._status_tick % 15 == 0:
            try:
                sd = self._server_path()
                jar_name = str(self.config.get("server_jar", "")).lower()
                if not getattr(self, "_tps_disabled", False) and \
                        any(k in jar_name for k in ("paper", "spigot", "purpur")):
                    self._last_tps_probe = time.time()
                    self._write_stdin("tps")
            except Exception:
                pass
        if self.running and HAS_PSUTIL:
            try:
                proc = psutil.Process(self.process.pid)
                mem_mb = proc.memory_info().rss / 1048576
                xmx = self.config.get("xmx", 4096)
                self.mem_label.config(text=f"内存: {mem_mb:.0f}M / {xmx}M")
                self._mem_text = f"{mem_mb:.0f}M / {xmx}M"
            except Exception:
                self.mem_label.config(text="内存: --")
        else:
            self.mem_label.config(text="内存: --")

        mp = self.config.get("max_players", 20)
        self.player_label.config(text=f"玩家: {self.player_count}/{mp}")

        self.root.after(2000, self._update_status_bar)

    def run(self):
        self._update_status_bar()
        self.root.mainloop()


if __name__ == "__main__":
    import traceback

    # 快速测试 tkinter 是否能正常工作
    try:
        test_root = tk.Tk()
        test_root.withdraw()
        test_root.destroy()
    except Exception as e:
        print(f"tkinter 初始化失败: {e}")
        print("请确认 Python 安装时包含了 tcl/tk 组件")
        input("按 Enter 退出...")
        sys.exit(1)

    try:
        app = ServerLauncher()
        app.run()
    except Exception as e:
        # 窗口崩溃时保存错误日志
        err_msg = traceback.format_exc()
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "launcher_error.log"), "w", encoding="utf-8") as f:
            f.write(err_msg)
        # 尝试弹窗
        try:
            import tkinter.messagebox as mb
            mb.showerror("启动失败", f"发生错误，详情见 launcher_error.log\n\n{e}")
        except Exception:
            pass
        print(err_msg)
        input("按 Enter 退出...")
