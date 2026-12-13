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
from pathlib import Path
from datetime import datetime
from collections import deque

try:
    import psutil
    HAS_PSUTIL = True
except ImportError:
    psutil = None
    HAS_PSUTIL = False

# ──── 常量 ────
APP_NAME = "MC Server Launcher"
APP_VERSION = "1.0"
APP_AUTHOR = "360hhh"
CONFIG_FILE = "launcher_config.json"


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
        for root, dirs, files in os.walk(base):
            for d in list(dirs):
                java_exe = os.path.join(root, d, "bin", "java.exe")
                java_w = os.path.join(root, d, "bin", "javaw.exe")
                if os.path.isfile(java_exe):
                    candidates.append(java_exe)
                elif os.path.isfile(java_w):
                    candidates.append(java_w)
            if len(candidates) > 10:
                break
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
        with open(self.ops_file, "w", encoding="utf-8") as f:
            _json.dump(ops, f, indent=2, ensure_ascii=False)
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
        with open(self.ban_file, "w", encoding="utf-8") as f:
            _json.dump(bans, f, indent=2, ensure_ascii=False)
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
        if self.server:
            try:
                self.server.shutdown()
            except Exception:
                pass
            try:
                self.server.server_close()
            except Exception:
                pass
            self.server = None

    def is_running(self):
        return self.server is not None

    def has_ssl(self):
        return self._ssl_cert is not None

    def _make_handler(self):
        outer = self

        class Handler(_http_server.BaseHTTPRequestHandler):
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


class ServerLauncher:
    """主应用"""

    def __init__(self):
        self.root = tk.Tk()
        self.root.title(f"{APP_NAME} v{APP_VERSION}  —  by {APP_AUTHOR}")
        self.root.geometry("880x620")
        self.root.minsize(600, 400)

        # 状态
        self.process = None
        self.running = False
        self.restarting = False
        self._stdin_lock = threading.Lock()  # 所有往服务端写命令的地方共用一把锁, 防命令拼行
        self._intentional_stop = False  # 用户主动停止/退出, 不触发自动重启
        self._restart_pending = False   # 已请求重启, 等进程真正退出后由监控线程拉起
        self._closing = False
        self.output_queue = queue.Queue()
        self.config = self._load_config()
        self.player_count = 0
        self.backup_history = deque(maxlen=20)
        self.web_server = None
        self._console_buffer = deque(maxlen=200)
        self._console_levels = deque(maxlen=200)
        self.start_time = None
        self.tps = 0.0
        self._player_names = set()
        self._mem_text = "--"
        self._tps_time = 0
        self._status_tick = 0

        # 样式
        self.style = ttk.Style()
        try:
            self.style.theme_use("clam")
        except Exception:
            pass  # 用系统默认主题
        self._setup_tags()

        self._build_ui()
        self._apply_config_to_server_properties()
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
            with open(props_path, "r", encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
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
        with open(props_path, "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")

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

    def _build_ui(self):
        # 工具栏
        toolbar = ttk.Frame(self.root)
        toolbar.pack(fill="x", padx=6, pady=(6, 0))

        left = ttk.Frame(toolbar)
        left.pack(side="left")
        ttk.Button(left, text="设置", command=self._open_settings).pack(side="left", padx=2)
        ttk.Button(left, text="属性", command=self._open_properties).pack(side="left", padx=2)
        ttk.Button(left, text="备份", command=self._do_backup).pack(side="left", padx=2)
        ttk.Separator(left, orient="vertical").pack(side="left", padx=8, fill="y")

        # 控制按钮
        self.start_btn = ttk.Button(left, text="启动", command=self._start_server)
        self.start_btn.pack(side="left", padx=2)
        self.stop_btn = ttk.Button(left, text="停止", command=self._stop_server, state="disabled")
        self.stop_btn.pack(side="left", padx=2)
        self.restart_btn = ttk.Button(left, text="重启", command=self._restart_server, state="disabled")
        self.restart_btn.pack(side="left", padx=2)
        ttk.Button(left, text="强制结束", command=self._force_kill).pack(side="left", padx=2)
        ttk.Separator(left, orient="vertical").pack(side="left", padx=8, fill="y")

        ttk.Button(left, text="打开目录", command=lambda: self._open_dir()).pack(side="left", padx=2)
        ttk.Button(left, text="OP", command=self._open_ops).pack(side="left", padx=2)
        ttk.Button(left, text="封禁", command=self._open_bans).pack(side="left", padx=2)
        ttk.Button(left, text="远程", command=self._open_web_remote).pack(side="left", padx=2)
        ttk.Button(left, text="使用说明", command=self._open_help).pack(side="left", padx=2)

        right = ttk.Frame(toolbar)
        right.pack(side="right")
        self.status_dot = tk.Canvas(right, width=16, height=16, highlightthickness=0)
        self.status_dot.pack(side="left", padx=4)
        self._draw_dot("red")
        self.status_label = ttk.Label(right, text="已停止", font=("", 10, "bold"))
        self.status_label.pack(side="left")

        # 控制台
        console_frame = ttk.Frame(self.root)
        console_frame.pack(fill="both", expand=True, padx=6, pady=4)

        self.console = tk.Text(console_frame, bg="#1b1b1b", fg="#d0d0d0",
                               insertbackground="white", font=("Consolas", 10),
                               wrap="none", state="disabled", relief="flat",
                               borderwidth=0, padx=8, pady=8)
        self.console.pack(fill="both", expand=True)

        # 垂直滚动条
        v_scroll = ttk.Scrollbar(console_frame, command=self.console.yview)
        v_scroll.pack(side="right", fill="y")
        # 水平滚动条
        h_scroll = ttk.Scrollbar(console_frame, orient="horizontal", command=self.console.xview)
        h_scroll.pack(side="bottom", fill="x")
        self.console.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

        # 颜色标签
        for tag, color in self.log_colors.items():
            self.console.tag_config(tag, foreground=color)

        # 命令输入
        cmd_frame = ttk.Frame(self.root)
        cmd_frame.pack(fill="x", padx=6, pady=(0, 2))

        ttk.Label(cmd_frame, text=">", font=("Consolas", 11)).pack(side="left")
        self.cmd_entry = ttk.Entry(cmd_frame, font=("Consolas", 11))
        self.cmd_entry.pack(side="left", fill="x", expand=True, padx=4)
        self.cmd_entry.bind("<Return>", self._send_command)
        ttk.Button(cmd_frame, text="发送", command=self._send_command).pack(side="left")

        # 状态栏
        status_bar = ttk.Frame(self.root)
        status_bar.pack(fill="x", padx=6, pady=(0, 4))

        self.mem_label = ttk.Label(status_bar, text="内存: --")
        self.mem_label.pack(side="left", padx=8)
        ttk.Separator(status_bar, orient="vertical").pack(side="left", fill="y", padx=4)
        self.player_label = ttk.Label(status_bar, text="玩家: 0/0")
        self.player_label.pack(side="left", padx=8)
        ttk.Separator(status_bar, orient="vertical").pack(side="left", fill="y", padx=4)
        self.port_label = ttk.Label(status_bar, text=f"端口: {self.config.get('port', 25565)}")
        self.port_label.pack(side="left", padx=8)

    def _draw_dot(self, color):
        self.status_dot.delete("all")
        r = 6
        self.status_dot.create_oval(2, 2, 14, 14, fill=color, outline="")

    # ──── 日志 ────
    def log(self, text, level="info"):
        self.output_queue.put((text, level))

    MAX_CONSOLE_LINES = 5000

    def _write_log_batch(self, entries):
        """批量写入日志，减少 UI 刷新次数"""
        self.console.configure(state="normal")
        for text, level in entries:
            ts = datetime.now().strftime("%H:%M:%S")
            line = f"[{ts}] {text}"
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

    def _poll_queue(self):
        entries = []
        try:
            while True:
                entries.append(self.output_queue.get_nowait())
        except queue.Empty:
            pass
        if entries:
            self._write_log_batch(entries)
            self.root.update_idletasks()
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
            "1.18–1.20.4 用 Java 17, 1.20.5 起用 Java 21。\n"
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

    def _open_properties(self):
        if self.running:
            if not messagebox.askyesno("服务器正在运行", "服务器属性要重启后才生效, 运行中修改也可能被服务端覆盖。仍要编辑吗?"):
                return
        dlg = PropertiesDialog(self.root, self.config)
        self.root.wait_window(dlg)
        if dlg.result:
            self.config.update(dlg.result)
            self._save_config()
            self._apply_config_to_server_properties(overwrite=True)
            self.log("服务器属性已更新并写入 server.properties", "success")
            self.port_label.config(text=f"端口: {self.config.get('port', 25565)}")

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
                    ssl_status = "HTTPS" if self.web_server.has_ssl() else "HTTP"
                    self.log(f"Web 远程已启用 ({ssl_status}): {self.web_server.get_url()} (令牌在 [远程] 窗口里查看, 不要把带令牌的链接发给别人)", "success")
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
            messagebox.showerror("找不到 Java", f"找不到 Java 可执行文件:\n{java}\n\n请在设置里选择正确的 java.exe, 新版服务端一般需要 Java 21。")
            return False, ""
        except Exception as e:
            self.log(f"[警告] Java 检测失败: {e}", "warn")
            return True, ""
        m = re.search(r'version "(\d+)(?:\.(\d+))?', text_out)
        if m:
            major = int(m.group(1))
            if major == 1 and m.group(2):
                major = int(m.group(2))  # 1.8 -> 8
            self.log(f"Java 版本: {major} ({text_out.splitlines()[0] if text_out.splitlines() else ''})", "info")
            if major < 17:
                self.log("[提示] Java 版本低于 17: 1.18+ 服务端需要 17, 1.20.5+ 需要 21, 版本不对会启动失败。", "warn")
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
            data = (text if text.endswith("\n") else text + "\n").encode("utf-8", errors="replace")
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

        server_dir = self._server_path()
        java = self.config.get("java_path", "java")
        xms = self.config.get("xms", 1024)
        xmx = self.config.get("xmx", 4096)
        jvm_args = self.config.get("jvm_args", "")

        if int(xms) > int(xmx):
            messagebox.showerror("内存设置错误", f"最小内存 ({xms} MB) 不能大于最大内存 ({xmx} MB), 请在设置里改好。")
            return
        ok_java, _ver = self._check_java(java)
        if not ok_java:
            return
        if not self._ensure_eula(server_dir):
            return

        mode, forge_ver, win_args, args_ref = self._detect_launch_mode(server_dir)

        if mode == "args":
            # ──── 新版 Forge（参数文件模式）────
            # 写入 user_jvm_args.txt
            jvm_file = os.path.join(server_dir, "user_jvm_args.txt")
            lines = [f"-Xms{xms}M", f"-Xmx{xmx}M"]
            if jvm_args:
                lines.extend(__import__("shlex").split(jvm_args))
            try:
                with open(jvm_file, "w", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")
            except Exception as e:
                self.log(f"写入 JVM 参数失败: {e}", "error")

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
                cmd.extend(__import__("shlex").split(jvm_args))
            cmd.extend(["-jar", jar, "nogui"])

            self.log(f"启动模式: 传统 JAR", "info")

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
            self.reader_thread = threading.Thread(target=self._read_output, daemon=True)
            self.reader_thread.start()

            # 进程监控线程
            self.monitor_thread = threading.Thread(target=self._monitor_process, daemon=True)
            self.monitor_thread.start()

        except Exception as e:
            self.log(f"启动失败: {e}", "error")
            messagebox.showerror("启动失败", str(e))

    def _read_output(self):
        """异步读取进程输出 (二进制逐行, UTF-8 优先、本地编码兜底解码)"""
        local_enc = locale.getpreferredencoding(False) or "utf-8"
        try:
            for raw in iter(self.process.stdout.readline, b""):
                if not self.running:
                    break
                line = _decode_server_line(raw, local_enc)
                line = line.rstrip("\n\r")
                if line:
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


    def _monitor_process(self):
        """监控进程退出"""
        self.process.wait()
        self.running = False
        self.start_time = None
        self.tps = 0.0
        self._player_names = set()
        exit_code = self.process.returncode

        self.log(f"服务端已退出 (exit code: {exit_code})",
                 "success" if exit_code == 0 else "error")

        self.root.after(0, lambda: self._set_ui_state("stopped"))

        # 请求重启: 进程已经真正退出, 现在拉起是安全的
        if self._restart_pending:
            self._restart_pending = False
            self.restarting = False
            self.log("正在重启服务端...", "warn")
            self.root.after(1000, self._start_server)
            return

        # 自动重启 (仅崩溃/异常退出; 主动停止不重启)
        if self.config.get("auto_restart") and not self.restarting and not self._intentional_stop:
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
            self._force_kill()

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
            self._force_kill()

    def _force_kill(self):
        self._intentional_stop = True
        self._restart_pending = False
        if self.process:
            try:
                self.process.kill()
                self.log("已强制终止进程", "error")
            except Exception:
                pass
            self.running = False
            self.start_time = None
            self.tps = 0.0
            self._set_ui_state("stopped")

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
        if state == "running":
            self.start_btn.config(state="disabled")
            self.stop_btn.config(state="normal")
            self.restart_btn.config(state="normal")
            self._draw_dot("#2e7d32")
            self.status_label.config(text="运行中", foreground="#2e7d32")
        else:
            self.start_btn.config(state="normal")
            self.stop_btn.config(state="disabled")
            self.restart_btn.config(state="disabled")
            self._draw_dot("red")
            self.status_label.config(text="已停止", foreground="#b3261e")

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
            try:
                if was_running:
                    # 让服务端先落盘并暂停存档, 避免打包到写一半的 region 文件
                    if self._write_stdin("save-off") and self._write_stdin("save-all flush"):
                        time.sleep(3)
                stored_exts = {".mca", ".dat", ".nbt", ".zip", ".jar"}
                with zipfile.ZipFile(backup_path, "w", zipfile.ZIP_DEFLATED) as zf:
                    for world_dir in world_dirs:
                        for root, dirs, files in os.walk(world_dir):
                            for f in files:
                                fp = os.path.join(root, f)
                                arc = os.path.relpath(fp, server_dir)
                                ct = zipfile.ZIP_STORED if os.path.splitext(f)[1].lower() in stored_exts else zipfile.ZIP_DEFLATED
                                zf.write(fp, arc, compress_type=ct)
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
                self.log(f"备份失败: {e}", "error")
            finally:
                if was_running:
                    self._write_stdin("save-on")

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

    def _on_close(self):
        if self._closing:
            return
        if not self.running:
            if self.web_server:
                self.web_server.stop()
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
                if (os.path.isfile(os.path.join(sd, "spigot.yml"))
                        or os.path.isfile(os.path.join(sd, "config", "paper-global.yml"))
                        or any(k in jar_name for k in ("paper", "spigot", "purpur"))):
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
