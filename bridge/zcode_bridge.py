#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ZCode Mobile Bridge
===================
把本机 ZCode 桌面端的任务数据，以 HTTP + SSE 的方式暴露给手机端。

- 只读访问 ZCode 的 SQLite（session / message / part / todo），不修改任何任务数据
- SSE 实时推送：新消息、增量文本、工具调用状态、运行中状态
- 通过 ZCode 自带 CLI 新建任务；向已有会话下发时生成"接续任务"（带上下文）
- 内置手机端网页界面（web/ 目录）

依赖：Python 3.9+ 标准库，无第三方包。
"""

from __future__ import annotations

import ctypes
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import uuid
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlparse

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
LOG_DIR = ROOT / "logs"
CONFIG_PATH = ROOT / "config.json"
IDENTITY_PATH = ROOT / "identity.json"
DEVICES_PATH = ROOT / "devices.json"
TUNNEL_PATH = ROOT / "tunnel.json"

VERSION = "2.3.0"
DISCOVERY_PORT = 37020

DEFAULT_CONFIG = {
    "port": 8787,
    "host": "0.0.0.0",
    "db_path": os.path.expanduser(r"~\.zcode\cli\db\db.sqlite"),
    "task_index": os.path.expanduser(r"~\.zcode\v2\tasks-index.sqlite"),
    "zcode_cli": os.path.expandvars(r"%LOCALAPPDATA%\Programs\ZCode\resources\glm\zcode.cjs"),
    "node_path": "",
    "allow_send": True,
    "require_pairing": True,
    "device_name": "",
    "discovery": True,
    "tunnel_enabled": False,
    "cloudflared_path": "",
    "auto_provider_config": True,
    "send_mode": "continue_new",
    "auto_default_model": True,
    "default_provider_id": "new-provider",
    "default_model_id": "agnes-3.0-flash",
    "default_reasoning_level": "enabled",
    "context_max_chars": 6000,
    "default_mode": "yolo",
    "max_text_chars": 12000,
    "max_tool_chars": 8000,
}

_running_cache_lock = threading.Lock()
_pid_cache: dict[int, tuple[float, bool]] = {}
_list_cache_lock = threading.Lock()
_list_cache = {"ts": 0.0, "data": None}
_tunnel_url = {"url": ""}
_pair_guard_lock = threading.Lock()
_pair_fails: dict[str, list] = {}


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def log(msg: str) -> None:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    try:
        print(line, flush=True)
    except Exception:
        pass


def ensure_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
        except Exception:
            log("config.json 解析失败，使用默认配置")
    if not cfg.get("token"):
        cfg["token"] = secrets.token_urlsafe(16)
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        log(f"已生成配置文件：{CONFIG_PATH}")
    else:
        # 回写补齐缺省字段
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


CFG = ensure_config()
TOKEN = CFG["token"]
ZCODE_V2 = Path(os.path.expanduser("~")) / ".zcode" / "v2"


def _load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def zcode_desktop_running() -> bool:
    """桌面上 ZCode.exe 是否在跑（只用于提示，不代表远程面板已开启）。"""
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq ZCode.exe", "/NH"],
            capture_output=True, text=True, timeout=4, creationflags=flags,
        )
        return "zcode.exe" in (out.stdout or "").lower()
    except Exception:
        return False


def zcode_app_version() -> str:
    """读取 ZCode 桌面端版本（二维码里的 app_version 参数，缺失会被 relay 判为无效）。"""
    override = os.environ.get("ZCODE_APP_VERSION", "").strip()
    if override:
        return override
    local = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        Path(local) / "Programs" / "ZCode" / "ZCode.exe",
        Path("C:/Program Files/ZCode/ZCode.exe"),
    ]
    try:
        import ctypes
        from ctypes import wintypes

        class VS_FIXEDFILEINFO(ctypes.Structure):
            _fields_ = [
                ("dwSignature", wintypes.DWORD),
                ("dwStrucVersion", wintypes.DWORD),
                ("dwFileVersionMS", wintypes.DWORD),
                ("dwFileVersionLS", wintypes.DWORD),
                ("dwProductVersionMS", wintypes.DWORD),
                ("dwProductVersionLS", wintypes.DWORD),
                ("dwFileFlagsMask", wintypes.DWORD),
                ("dwFileFlags", wintypes.DWORD),
                ("dwFileOS", wintypes.DWORD),
                ("dwFileType", wintypes.DWORD),
                ("dwFileSubtype", wintypes.DWORD),
                ("dwFileDateMS", wintypes.DWORD),
                ("dwFileDateLS", wintypes.DWORD),
            ]

        ver = ctypes.windll.version
        for exe in candidates:
            if not exe.exists():
                continue
            size = ver.GetFileVersionInfoSizeW(str(exe), None)
            if not size:
                continue
            buf = ctypes.create_string_buffer(size)
            if not ver.GetFileVersionInfoW(str(exe), 0, size, buf):
                continue
            ptr = ctypes.c_void_p()
            length = ctypes.c_uint()
            if not ver.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)):
                continue
            info = ctypes.cast(ptr, ctypes.POINTER(VS_FIXEDFILEINFO)).contents
            ms, ls = info.dwProductVersionMS, info.dwProductVersionLS
            if ms:
                return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}"
    except Exception:
        pass
    return "4.1.2"


def official_remote_link():
    """
    ZCode 4.x 自带「移动端远程控制」：桌面端向 zcode.z.ai 注册 deviceSid，
    二维码内容就是 <origin>/remote/v4?sid=...&mid=...&name=...&app_version=...。
    这里只复用它已经落盘的 deviceSid，不伪造、不代签任何令牌。
    """
    setting = _load_json(ZCODE_V2 / "setting.json", {})
    dev = setting.get("webRemoteControlRelayV2Device") or {}
    if not isinstance(dev, dict):
        dev = {}
    sid = str(dev.get("deviceSid") or "").strip()
    if not sid:
        return None, "桌面端还没注册远程设备。先在 ZCode 里打开一次「移动端远程控制」。"
    origin = str(dev.get("endpointOrigin") or "https://zcode.z.ai").strip().rstrip("/")
    if origin and not origin.startswith("http"):
        origin = "https://" + origin
    tel = _load_json(ZCODE_V2 / "telemetry-state.json", {})
    mid = str(tel.get("deviceMid") or "").strip()
    params = {"sid": sid}
    if mid:
        params["mid"] = mid
    name = (IDENTITY.get("deviceName") or socket.gethostname() or "").strip()
    if name:
        params["name"] = name
    version = zcode_app_version()
    if version:
        params["app_version"] = version
    return origin + "/remote/v4?" + urlencode(params), ""


def remote_link_payload() -> dict:
    url, err = official_remote_link()
    if not url:
        return {"ok": False, "error": err}
    return {
        "ok": True,
        "url": url,
        "desktop": zcode_desktop_running(),
        "hint": "需要 ZCode 桌面端保持运行，并在「移动端远程控制」面板里等待连接；同一时间只允许一个手机页面。",
    }


# --------------------------------------------------------------------------- #
# 设备身份 / 配对 / 令牌
# --------------------------------------------------------------------------- #
def load_json(path: Path, default):
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        log(f"读取 {path.name} 失败：{e}")
    return default


def save_json(path: Path, data) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def ensure_identity() -> dict:
    data = load_json(IDENTITY_PATH, None)
    if not isinstance(data, dict) or not data.get("deviceId"):
        data = {
            "deviceId": "zc-" + secrets.token_hex(5),
            "deviceName": (CFG.get("device_name") or socket.gethostname() or "我的电脑").strip(),
            "pairCode": f"{secrets.randbelow(900000) + 100000}",
            "createdAt": int(time.time() * 1000),
        }
        save_json(IDENTITY_PATH, data)
        log(f"已生成设备身份：{data['deviceName']} / {data['deviceId']}")
    elif CFG.get("device_name") and data.get("deviceName") != CFG["device_name"]:
        data["deviceName"] = CFG["device_name"]
        save_json(IDENTITY_PATH, data)
    return data


IDENTITY = ensure_identity()

_dev_cache = {"mtime": 0.0, "devices": []}


def load_devices(force: bool = False) -> list:
    try:
        mtime = DEVICES_PATH.stat().st_mtime
    except Exception:
        mtime = 0.0
    with _pair_guard_lock:
        if not force and mtime == _dev_cache["mtime"] and _dev_cache["devices"]:
            return _dev_cache["devices"]
        data = load_json(DEVICES_PATH, {"devices": []})
        devices = data.get("devices") if isinstance(data, dict) else []
        if not isinstance(devices, list):
            devices = []
        _dev_cache["devices"] = devices
        _dev_cache["mtime"] = mtime
        return devices


def save_devices(devices: list) -> None:
    with _pair_guard_lock:
        save_json(DEVICES_PATH, {"devices": devices})
        _dev_cache["devices"] = devices
        try:
            _dev_cache["mtime"] = DEVICES_PATH.stat().st_mtime
        except Exception:
            _dev_cache["mtime"] = 0.0


def find_device(token: str):
    if not token:
        return None
    for d in load_devices():
        if secrets.compare_digest(str(d.get("token") or ""), token):
            return d
    return None


def valid_token(token: str) -> bool:
    if not token:
        return False
    if secrets.compare_digest(str(TOKEN), token):
        return True
    return find_device(token) is not None


def touch_device(device: dict) -> None:
    if not device:
        return
    now = int(time.time() * 1000)
    if now - int(device.get("lastSeen") or 0) < 60_000:
        return
    devices = load_devices(force=True)
    for d in devices:
        if d.get("id") == device.get("id"):
            d["lastSeen"] = now
            save_devices(devices)
            return


def register_device(name: str, platform: str) -> dict:
    devices = load_devices(force=True)
    dev = {
        "id": "d-" + secrets.token_hex(4),
        "name": (name or "手机").strip()[:40],
        "platform": (platform or "android").strip()[:20],
        "token": secrets.token_urlsafe(24),
        "createdAt": int(time.time() * 1000),
        "lastSeen": int(time.time() * 1000),
    }
    devices.append(dev)
    save_devices(devices)
    log(f"新设备已配对：{dev['name']} ({dev['platform']}) id={dev['id']}")
    return dev


def revoke_device(dev_id: str) -> bool:
    devices = load_devices(force=True)
    kept = [d for d in devices if d.get("id") != dev_id]
    if len(kept) == len(devices):
        return False
    save_devices(kept)
    log(f"已吊销设备：{dev_id}")
    return True


def rotate_pair_code() -> str:
    IDENTITY["pairCode"] = f"{secrets.randbelow(900000) + 100000}"
    save_json(IDENTITY_PATH, IDENTITY)
    return IDENTITY["pairCode"]


def pair_allowed(ip: str) -> bool:
    """同一 IP 一分钟内最多错 6 次，锁 60 秒。"""
    now = time.time()
    with _pair_guard_lock:
        rec = _pair_fails.get(ip) or []
        rec = [t for t in rec if now - t < 60]
        _pair_fails[ip] = rec
        return len(rec) < 6


def pair_failed(ip: str) -> None:
    with _pair_guard_lock:
        _pair_fails.setdefault(ip, []).append(time.time())


def check_pair_code(code: str) -> bool:
    return bool(code) and secrets.compare_digest(str(IDENTITY.get("pairCode") or ""), str(code).strip())


def public_url() -> str:
    return _tunnel_url.get("url") or ""


def pair_info() -> dict:
    return {
        "ok": True,
        "name": "zcode-link",
        "version": VERSION,
        "deviceId": IDENTITY["deviceId"],
        "deviceName": IDENTITY["deviceName"],
        "requireCode": bool(CFG.get("require_pairing", True)),
        "port": int(CFG.get("port") or 8787),
        "lan": lan_ips(),
        "publicUrl": public_url(),
    }


def start_discovery(port: int) -> None:
    """在 37020 上应答局域网探测，让手机不用手输 IP。"""
    if not CFG.get("discovery", True):
        log("局域网发现已关闭（config.json discovery=false）")
        return

    def run():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except Exception:
            pass
        try:
            sock.bind(("", DISCOVERY_PORT))
        except OSError as e:
            log(f"局域网发现端口 {DISCOVERY_PORT} 绑定失败（可能已有一个桥接在跑）：{e}")
            return
        log(f"局域网发现已启用（UDP {DISCOVERY_PORT}）")
        while True:
            try:
                data, addr = sock.recvfrom(2048)
                text = data.decode("utf-8", "ignore")
                if "ZCM?" not in text and '"probe"' not in text:
                    continue
                reply = {
                    "zcm": 2,
                    "id": IDENTITY["deviceId"],
                    "name": IDENTITY["deviceName"],
                    "port": port,
                    "lan": lan_ips(),
                    "publicUrl": public_url(),
                    "requireCode": bool(CFG.get("require_pairing", True)),
                }
                sock.sendto(json.dumps(reply, ensure_ascii=False).encode("utf-8"), addr)
            except Exception:
                time.sleep(0.2)

    threading.Thread(target=run, daemon=True, name="zcm-discovery").start()


def start_tunnel(port: int) -> None:
    """可选：用 cloudflared 快速隧道把 8787 暴露到公网（免账号，URL 每次变）。"""
    if not CFG.get("tunnel_enabled"):
        return
    exe = CFG.get("cloudflared_path") or shutil.which("cloudflared") or str(ROOT / "tools" / "cloudflared.exe")
    if not exe or not os.path.isfile(exe):
        log("已开启 tunnel_enabled，但没找到 cloudflared（tools/cloudflared.exe）")
        return

    def run():
        cmd = [exe, "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"]
        log("正在启动 cloudflared 隧道…")
        try:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
            )
        except Exception as e:
            log(f"cloudflared 启动失败：{e}")
            return
        for line in proc.stdout or []:
            m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line or "")
            if m and m.group(0) != _tunnel_url["url"]:
                _tunnel_url["url"] = m.group(0)
                save_json(TUNNEL_PATH, {"url": m.group(0), "updated": int(time.time() * 1000)})
                log(f"公网地址：{m.group(0)}")

    threading.Thread(target=run, daemon=True, name="zcm-tunnel").start()


def resolve_node() -> str:
    candidates = []
    if CFG.get("node_path"):
        candidates.append(CFG["node_path"])
    candidates.append(str(ROOT / "runtime" / "node.exe"))
    which = shutil.which("node") or shutil.which("node.exe")
    if which:
        candidates.append(which)
    base = Path.home() / "AppData/Local/Doubao/User Data/sandbox_runtime/bases"
    if base.exists():
        for p in base.glob("*/node/node.exe"):
            candidates.append(str(p))
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return ""


NODE_PATH = resolve_node()


def ensure_cli_provider_config() -> bool:
    """
    ZCode CLI 以独立 node 进程运行时，会按 zcode.cjs 所在目录找 provider/zcode-builtin.json。
    桌面端走 SEA 宿主不需要这个文件；我们补一份副本，让 CLI 能独立启动。
    仅新增文件，不修改 ZCode 原有文件。
    """
    if not CFG.get("auto_provider_config", True):
        return False
    cli = CFG.get("zcode_cli") or ""
    if not cli:
        return False
    app_root = Path(cli).resolve().parent.parent
    target = Path(cli).resolve().parent / "provider" / "zcode-builtin.json"
    source = app_root / "config" / "provider" / "zcode-builtin.json"
    if target.exists():
        return True
    if not source.exists():
        return False
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())
        log(f"已为 CLI 补充 provider 配置：{target}")
        return True
    except Exception as e:
        log(f"补充 provider 配置失败（不影响只读功能）：{e}")
        return False


def ensure_default_model() -> bool:
    """
    ZCode CLI 独立运行时没有"上次选的模型"，默认会落到 providerOrder 第一位的 zai-api。
    这里给 provider_config.json 补一个 defaultModelSelection（桌面端也可用），
    避免每次新建任务因为默认账号余额不足而失败。写入前自动备份。
    """
    if not CFG.get("auto_default_model", True):
        return False
    path = Path(os.path.expanduser("~/.zcode/v2/provider_config.json"))
    if not path.exists():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        cfg = data.setdefault("config", {})
        if cfg.get("defaultModelSelection"):
            return True
        selection = {
            "providerId": CFG.get("default_provider_id", "new-provider"),
            "modelId": CFG.get("default_model_id", "agnes-3.0-flash"),
            "options": {"reasoningLevel": CFG.get("default_reasoning_level", "enabled")},
        }
        backup = path.with_name(path.name + ".zcm-bak-" + time.strftime("%Y%m%d-%H%M%S"))
        shutil.copy2(path, backup)
        cfg["defaultModelSelection"] = selection
        tmp = path.with_name(path.name + ".zcm-tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)
        log(f"已为 CLI 设置默认模型：{selection['providerId']}/{selection['modelId']}（备份 {backup.name}）")
        return True
    except Exception as e:
        log(f"设置默认模型失败（不影响只读功能）：{e}")
        return False


# --------------------------------------------------------------------------- #
# 定时任务（ZCode 自动化）与模型
#
# 逆向结论：ZCode 桌面端的定时任务由独立进程 out/scheduler/index.js 直接轮询
# ~/.zcode/v2/tasks-index.sqlite 的 automations 表（20 秒一次），所以外部只要按
# 同样的字段写一行、并保证 next_run_at 是未来的时间，就会被桌面端认领执行，
# 不需要任何 IPC。全局上限 20 条（调度器 create() 里 COUNT(*) >= 20 会抛错）。
# --------------------------------------------------------------------------- #
AUTOMATION_LIMIT = 20
AUTOMATION_MODES = ("build", "edit", "plan", "yolo", "guarded")
REASONING_LEVELS = ("disabled", "enabled", "low", "high", "max")
PROVIDER_CONFIG_PATH = Path(os.path.expanduser(r"~\.zcode\v2\provider_config.json"))
SETTING_PATH = Path(os.path.expanduser(r"~\.zcode\v2\setting.json"))

_index_backup_lock = threading.Lock()
_index_backup_done = False
_model_override_lock = threading.Lock()


def index_db_path() -> str:
    return CFG.get("task_index") or os.path.expanduser(r"~\.zcode\v2\tasks-index.sqlite")


def connect_index(readonly: bool = True) -> sqlite3.Connection:
    path = index_db_path()
    if not os.path.isfile(path):
        raise RuntimeError(f"找不到 ZCode 任务索引库：{path}")
    uri = "file:" + path.replace("\\", "/").replace("?", "%3f").replace("#", "%23")
    uri += "?mode=ro" if readonly else "?mode=rwc"
    con = sqlite3.connect(uri, uri=True, timeout=20, check_same_thread=False)
    con.row_factory = sqlite3.Row
    if readonly:
        con.execute("PRAGMA query_only = 1")
    else:
        con.execute("PRAGMA busy_timeout = 20000")
    return con


def ensure_index_backup() -> str:
    """第一次写 tasks-index.sqlite 之前做一次整库热备份（sqlite backup API，WAL 安全）。"""
    global _index_backup_done
    with _index_backup_lock:
        if _index_backup_done:
            return ""
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        dst_path = LOG_DIR / f"tasks-index-backup-{time.strftime('%Y%m%d-%H%M%S')}.sqlite"
        src = connect_index(True)
        dst = sqlite3.connect(str(dst_path))
        try:
            src.backup(dst)
        finally:
            try:
                dst.close()
            except Exception:
                pass
            src.close()
        _index_backup_done = True
        log(f"已备份任务索引库：{dst_path.name}")
        return str(dst_path)


# ------------------------------ cron ------------------------------ #
_CRON_ALIASES = {
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
    "@monthly": "0 0 1 * *",
    "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly": "0 * * * *",
}
_WEEK_NAMES = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"]


def _parse_cron_field(spec: str, lo: int, hi: int) -> set:
    values = set()
    for part in str(spec).split(","):
        part = part.strip()
        if not part:
            raise ValueError("有空的字段")
        step = 1
        if "/" in part:
            part, step_s = part.split("/", 1)
            try:
                step = int(step_s)
            except ValueError:
                raise ValueError(f"步长不是数字：{step_s}")
            if step <= 0:
                raise ValueError("步长必须大于 0")
        if part in ("*", ""):
            start, end = lo, hi
        elif "-" in part:
            a, b = part.split("-", 1)
            try:
                start, end = int(a), int(b)
            except ValueError:
                raise ValueError(f"范围不是数字：{part}")
        else:
            try:
                start = end = int(part)
            except ValueError:
                raise ValueError(f"取值不是数字：{part}")
        if start < lo or end > hi or start > end:
            raise ValueError(f"取值超出范围 {lo}-{hi}：{part}")
        values.update(range(start, end + 1, step))
    if not values:
        raise ValueError("没有有效取值")
    return values


def parse_cron(expr: str) -> dict:
    raw = (expr or "").strip().lower()
    raw = _CRON_ALIASES.get(raw, raw)
    parts = raw.split()
    if len(parts) != 5:
        raise ValueError("需要 5 段：分 时 日 月 周，例如 30 9 * * *")
    minutes = _parse_cron_field(parts[0], 0, 59)
    hours = _parse_cron_field(parts[1], 0, 23)
    doms = _parse_cron_field(parts[2], 1, 31)
    months = _parse_cron_field(parts[3], 1, 12)
    dows = _parse_cron_field(parts[4], 0, 7)
    if 7 in dows:
        dows.discard(7)
        dows.add(0)
    return {
        "expr": " ".join(parts),
        "minutes": minutes,
        "hours": hours,
        "doms": doms,
        "months": months,
        "dows": dows,
        "dom_restricted": parts[2].strip() != "*",
        "dow_restricted": parts[4].strip() != "*",
    }


def next_cron_run(expr: str, after_ms: int | None = None) -> int | None:
    f = parse_cron(expr)
    base = int(after_ms if after_ms is not None else time.time() * 1000)
    dt = datetime.fromtimestamp(base / 1000.0) + timedelta(minutes=1)
    dt = dt.replace(second=0, microsecond=0)
    limit = dt + timedelta(days=366 * 4)
    while dt <= limit:
        if dt.month not in f["months"]:
            y, m = dt.year, dt.month + 1
            if m > 12:
                y, m = y + 1, 1
            dt = datetime(y, m, 1)
            continue
        dom_ok = dt.day in f["doms"]
        dow_ok = ((dt.weekday() + 1) % 7) in f["dows"]
        if f["dom_restricted"] and f["dow_restricted"]:
            day_ok = dom_ok or dow_ok
        elif f["dom_restricted"]:
            day_ok = dom_ok
        elif f["dow_restricted"]:
            day_ok = dow_ok
        else:
            day_ok = True
        if not day_ok:
            dt = (dt + timedelta(days=1)).replace(hour=0, minute=0)
            continue
        for h in sorted(f["hours"]):
            if h < dt.hour:
                continue
            for m in sorted(f["minutes"]):
                if h == dt.hour and m < dt.minute:
                    continue
                return int(dt.replace(hour=h, minute=m).timestamp() * 1000)
        dt = (dt + timedelta(days=1)).replace(hour=0, minute=0)
    return None


def describe_cron(expr: str) -> str:
    try:
        f = parse_cron(expr)
    except Exception:
        return expr or ""
    mm, hh, dom, mon, dow = f["expr"].split()

    def one(v: str) -> bool:
        return v.isdigit()

    if mm.startswith("*/") and hh == "*" and dom == "*" and mon == "*" and dow == "*":
        return f"每 {mm[2:]} 分钟"
    if mm.startswith("*/") and hh == "*" and dom == "*" and mon == "*" and dow != "*":
        days = "、".join(_WEEK_NAMES[d] for d in sorted(f["dows"]))
        return f"每 {mm[2:]} 分钟（{days}）"
    if one(mm) and hh.startswith("*/") and dom == "*" and mon == "*" and dow == "*":
        return f"每 {hh[2:]} 小时（{int(mm):02d} 分）"
    if one(mm) and one(hh) and dom == "*" and mon == "*" and dow == "*":
        return f"每天 {int(hh):02d}:{int(mm):02d}"
    if one(mm) and one(hh) and dom == "*" and mon == "*" and dow != "*":
        days = "、".join(_WEEK_NAMES[d] for d in sorted(f["dows"]))
        return f"每{days} {int(hh):02d}:{int(mm):02d}"
    if one(mm) and one(hh) and dom != "*" and mon == "*" and dow == "*":
        return f"每月 {dom} 日 {int(hh):02d}:{int(mm):02d}"
    if one(mm) and one(hh) and dom != "*" and mon != "*" and dow == "*":
        return f"每年 {int(mon)} 月 {dom} 日 {int(hh):02d}:{int(mm):02d}"
    return f"cron：{f['expr']}"


def cron_preview(expr: str, count: int = 3) -> list:
    out = []
    cur = int(time.time() * 1000)
    try:
        for _ in range(max(1, min(count, 5))):
            nxt = next_cron_run(expr, cur)
            if not nxt:
                break
            out.append(nxt)
            cur = nxt
    except Exception:
        return []
    return out


# ------------------------------ 模型 ------------------------------ #
def _load_json_file(path: Path, default):
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return default


def _builtin_provider_file() -> str:
    cands = []
    base = Path(os.path.expanduser(r"~/.zcode/v2/runtime/provider"))
    if base.exists():
        try:
            cands += sorted(base.glob("**/zcode-builtin.json"),
                            key=lambda p: p.stat().st_mtime, reverse=True)
        except Exception:
            pass
    cli = CFG.get("zcode_cli") or ""
    if cli:
        cands.append(Path(cli).resolve().parent.parent / "config" / "provider" / "zcode-builtin.json")
        cands.append(Path(cli).resolve().parent / "provider" / "zcode-builtin.json")
    for c in cands:
        try:
            if c.exists():
                return str(c)
        except Exception:
            continue
    return ""


def _reasoning_levels(model_id: str, provider_id: str, local_rules: list, builtin_rules: list) -> list:
    for r in local_rules or []:
        if r.get("providerId") == provider_id and r.get("modelId") == model_id:
            spec = ((r.get("config") or {}).get("optionSpecs") or {}).get("reasoningLevel")
            if spec and spec.get("values"):
                return list(spec["values"])
    for r in builtin_rules or []:
        if r.get("providerId") and r.get("providerId") != provider_id:
            continue
        pat = r.get("modelMatch")
        if not pat:
            continue
        try:
            if not re.search(pat, model_id):
                continue
        except Exception:
            continue
        spec = ((r.get("config") or {}).get("optionSpecs") or {}).get("reasoningLevel")
        if spec and spec.get("values"):
            return list(spec["values"])
    return []


def model_catalog() -> dict:
    pc = _load_json_file(PROVIDER_CONFIG_PATH, {})
    cfg = pc.get("config") or {}
    rules = ((cfg.get("providerConfigRules") or {}).get("providerRules")) or []
    order = cfg.get("providerOrder") or []
    templates = {}
    builtin_model_rules = []
    bf = _builtin_provider_file()
    if bf:
        b = _load_json_file(Path(bf), {})
        bcfg = b.get("config") or {}
        for t in ((bcfg.get("providerConfigRules") or {}).get("templateRules")) or []:
            templates[t.get("templateId")] = t
        builtin_model_rules = (bcfg.get("modelConfigRules") or {}).get("modelRules") or []
    local_model_rules = ((cfg.get("modelConfigRules") or {}).get("providerModelRules")) or []

    by_id = {}
    for r in rules:
        pid = r.get("providerId")
        if not pid:
            continue
        rc = r.get("config") or {}
        tid = r.get("templateId")
        tpl = templates.get(tid) or {}
        tname = ((tpl.get("templateNameMap") or {}).get("zh-CN")) or tid or pid
        models = list(rc.get("modelOrder") or rc.get("personalModelIds") or [])
        if not models:
            models = list(((tpl.get("config") or {}).get("builtinModelIds")) or [])
        seen = set()
        uniq = []
        for m in models:
            if m and m not in seen:
                seen.add(m)
                uniq.append(m)
        tcfg = tpl.get("config") or {}
        by_id[pid] = {
            "id": pid,
            "name": r.get("providerName") or tname,
            "templateId": tid or "",
            "access": ((rc.get("access") or {}).get("type")) or ((tcfg.get("access") or {}).get("type")) or "",
            "models": [{
                "id": m,
                "levels": _reasoning_levels(m, pid, local_model_rules, builtin_model_rules),
            } for m in uniq],
        }

    ordered = [by_id[p] for p in order if p in by_id]
    for pid, item in by_id.items():
        if pid not in order:
            ordered.append(item)

    return {
        "providers": ordered,
        "default": cfg.get("defaultModelSelection") or None,
        "levels": list(REASONING_LEVELS),
    }


def validate_model_selection(sel) -> tuple:
    if not isinstance(sel, dict):
        return None, "模型参数格式不对"
    pid = str(sel.get("providerId") or "").strip()
    mid = str(sel.get("modelId") or "").strip()
    lvl = str(sel.get("reasoningLevel") or "").strip()
    if not pid or not mid:
        return None, "缺少 providerId 或 modelId"
    cat = model_catalog()
    prov = next((p for p in cat["providers"] if p["id"] == pid), None)
    if not prov:
        return None, f"这台电脑上找不到模型供应商：{pid}"
    model = next((m for m in prov["models"] if m["id"] == mid), None)
    if not model:
        return None, f"「{prov['name']}」里没有模型 {mid}"
    if lvl and model["levels"] and lvl not in model["levels"]:
        lvl = model["levels"][0]
    out = {"providerId": pid, "modelId": mid}
    if lvl:
        out["options"] = {"reasoningLevel": lvl}
    return out, ""


def set_default_model(body: dict) -> dict:
    sel, err = validate_model_selection(body)
    if not sel:
        return {"ok": False, "error": err}
    if not PROVIDER_CONFIG_PATH.exists():
        return {"ok": False, "error": "找不到 provider_config.json"}
    try:
        data = json.loads(PROVIDER_CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        return {"ok": False, "error": f"读取模型配置失败：{e}"}
    cfg = data.setdefault("config", {})
    prev = cfg.get("defaultModelSelection")
    try:
        backup = PROVIDER_CONFIG_PATH.with_name(
            PROVIDER_CONFIG_PATH.name + ".zcm-bak-" + time.strftime("%Y%m%d-%H%M%S"))
        shutil.copy2(PROVIDER_CONFIG_PATH, backup)
        cfg["defaultModelSelection"] = sel
        tmp = PROVIDER_CONFIG_PATH.with_name(PROVIDER_CONFIG_PATH.name + ".zcm-tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, PROVIDER_CONFIG_PATH)
    except Exception as e:
        return {"ok": False, "error": f"写入模型配置失败：{e}"}
    log(f"默认模型已改为 {sel['providerId']}/{sel['modelId']}（原 {prev}）")
    return {"ok": True, "default": sel, "previous": prev}


def apply_model_override(sel) -> bool:
    """
    ZCode CLI 没有 --model 参数，新建会话时读 provider_config.json 的
    defaultModelSelection。所以下发时临时改写它，15 秒后自动还原。
    """
    if not sel:
        return False
    if not PROVIDER_CONFIG_PATH.exists():
        return False
    with _model_override_lock:
        try:
            data = json.loads(PROVIDER_CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return False
        cfg = data.setdefault("config", {})
        prev = cfg.get("defaultModelSelection")
        if prev == sel:
            return False
        try:
            backup = PROVIDER_CONFIG_PATH.with_name(
                PROVIDER_CONFIG_PATH.name + ".zcm-bak-" + time.strftime("%Y%m%d-%H%M%S"))
            shutil.copy2(PROVIDER_CONFIG_PATH, backup)
            cfg["defaultModelSelection"] = sel
            tmp = PROVIDER_CONFIG_PATH.with_name(PROVIDER_CONFIG_PATH.name + ".zcm-tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, PROVIDER_CONFIG_PATH)
        except Exception as e:
            log(f"临时切换模型失败：{e}")
            return False
        log(f"本次下发临时使用模型 {sel['providerId']}/{sel['modelId']}，15 秒后还原")

        def _restore():
            time.sleep(15)
            try:
                cur = json.loads(PROVIDER_CONFIG_PATH.read_text(encoding="utf-8"))
                c = cur.setdefault("config", {})
                if prev is None:
                    c.pop("defaultModelSelection", None)
                else:
                    c["defaultModelSelection"] = prev
                t2 = PROVIDER_CONFIG_PATH.with_name(PROVIDER_CONFIG_PATH.name + ".zcm-tmp2")
                t2.write_text(json.dumps(cur, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                os.replace(t2, PROVIDER_CONFIG_PATH)
                log("已还原默认模型")
            except Exception as e:
                log(f"还原默认模型失败：{e}")

        threading.Thread(target=_restore, daemon=True).start()
        return True


# ------------------------------ 自动化 CRUD ------------------------------ #
def _automation_dict(row, prov_by_id: dict, runs: list) -> dict:
    sel = None
    raw = row["model_selection"]
    if raw:
        try:
            sel = json.loads(raw)
        except Exception:
            sel = None
    pid = (sel or {}).get("providerId") or ""
    mid = (sel or {}).get("modelId") or ""
    prov = prov_by_id.get(pid)
    valid = bool(prov and any(m["id"] == mid for m in prov["models"]))
    return {
        "id": row["automation_id"],
        "title": row["title"] or "",
        "cron": row["cron_expr"] or "",
        "cronText": describe_cron(row["cron_expr"] or ""),
        "prompt": row["prompt"] or "",
        "mode": row["mode"] or "",
        "enabled": row["enabled"] == 1,
        "lifecycleStatus": row["lifecycle_status"] or "",
        "nextRunAt": row["next_run_at"],
        "lastRunAt": row["last_run_at"],
        "runCount": row["run_count"] or 0,
        "running": row["running"] == 1,
        "dispatchStatus": row["dispatch_status"] or "",
        "lastError": row["last_error"] or "",
        "workspacePath": row["workspace_path"] or "",
        "workspaceKey": row["workspace_key"] or "",
        "projectId": row["project_id"] or "",
        "hostId": row["host_id"] or "local",
        "targetTaskId": row["target_task_id"] or "",
        "recurring": row["recurring"] == 1,
        "maxRuns": row["max_runs"],
        "model": {
            "providerId": pid,
            "modelId": mid,
            "reasoningLevel": (((sel or {}).get("options") or {}).get("reasoningLevel")) or "",
            "providerName": (prov or {}).get("name") or "",
            "valid": valid,
        },
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "runs": [{
            "id": r["run_id"],
            "trigger": r["trigger"] or "",
            "status": r["dispatch_status"] or "",
            "outcome": r["outcome"] or "",
            "sessionId": r["session_id"] or "",
            "error": r["error"] or "",
            "scheduledAt": r["scheduled_at"],
            "createdAt": r["created_at"],
        } for r in runs],
    }


def list_automations() -> dict:
    con = connect_index(True)
    try:
        rows = con.execute(
            "SELECT * FROM automations "
            "ORDER BY enabled DESC, COALESCE(next_run_at, 9007199254740991) ASC, created_at DESC"
        ).fetchall()
        runs_map = {}
        for r in con.execute("SELECT * FROM automation_runs ORDER BY created_at DESC LIMIT 600"):
            runs_map.setdefault(r["automation_id"], []).append(r)
        total = len(rows)
    finally:
        con.close()
    cat = model_catalog()
    prov_by_id = {p["id"]: p for p in cat["providers"]}
    items = [_automation_dict(r, prov_by_id, runs_map.get(r["automation_id"], [])[:6]) for r in rows]
    return {
        "ok": True,
        "items": items,
        "total": total,
        "limit": AUTOMATION_LIMIT,
        "modes": list(AUTOMATION_MODES),
        "now": int(time.time() * 1000),
    }


def create_automation(body: dict) -> dict:
    if not CFG.get("allow_automation_write", True):
        return {"ok": False, "error": "配置中已关闭定时任务写入（allow_automation_write=false）"}
    title = str(body.get("title") or "").strip()
    cron = str(body.get("cron") or "").strip()
    prompt = str(body.get("prompt") or "").strip()
    ws = str(body.get("workspacePath") or "").strip()
    mode = str(body.get("mode") or CFG.get("default_mode", "yolo")).strip() or "yolo"
    target = str(body.get("targetTaskId") or "").strip() or None
    enabled = bool(body.get("enabled", True))
    if not prompt:
        return {"ok": False, "error": "任务指令不能为空"}
    if not ws or not os.path.isdir(ws):
        return {"ok": False, "error": f"工作区目录不存在：{ws}"}
    if mode not in AUTOMATION_MODES:
        return {"ok": False, "error": f"模式不支持：{mode}"}
    try:
        parse_cron(cron)
    except Exception as e:
        return {"ok": False, "error": f"定时表达式不对：{e}"}
    sel, err = validate_model_selection(body.get("model") or {})
    if not sel:
        return {"ok": False, "error": err}
    if not title:
        title = re.sub(r"\s+", " ", prompt)[:40]

    now = int(time.time() * 1000)
    try:
        next_run = next_cron_run(cron, now) if enabled else None
    except Exception as e:
        return {"ok": False, "error": f"定时表达式不对：{e}"}
    if enabled and not next_run:
        return {"ok": False, "error": "算不出下一次运行时间，换个表达式试试"}

    try:
        ensure_index_backup()
        con = connect_index(False)
    except Exception as e:
        return {"ok": False, "error": f"打开任务索引库失败：{e}"}
    try:
        con.execute("BEGIN IMMEDIATE")
        total = con.execute("SELECT COUNT(*) FROM automations").fetchone()[0]
        if total >= AUTOMATION_LIMIT:
            con.execute("ROLLBACK")
            return {"ok": False, "error": f"定时任务已达上限 {AUTOMATION_LIMIT} 个（ZCode 桌面端限制），先删掉几个再新建"}
        project_id = None
        row = con.execute("SELECT project_id FROM project_roots WHERE root_path = ?", (ws,)).fetchone()
        if row:
            project_id = row["project_id"]
        aid = "automation-" + str(uuid.uuid4())
        con.execute(
            """INSERT INTO automations (
                automation_id, title, cron_expr, prompt, model, provider, model_selection,
                workspace_key, workspace_path, workspace_identity, project_id, host_id,
                additional_directories, target_task_id, bot_delivery_target, location_kind,
                recurring, max_runs, end_at, schedule_rule, schedule_edited_by_user,
                run_count, scheduled_run_count, enabled, lifecycle_status, next_run_at,
                last_run_at, running, claimed_at, dispatch_status, dispatch_attempts,
                retry_at, last_error, mode, thought_level, created_at, updated_at
            ) VALUES (
                @id, @title, @cron, @prompt, NULL, NULL, @sel,
                @ws, @ws, NULL, @project_id, 'local',
                '[]', @target, NULL, 'local',
                1, NULL, NULL, NULL, 0,
                0, 0, @enabled, @lifecycle, @next_run,
                NULL, 0, NULL, 'idle', 0,
                NULL, NULL, @mode, NULL, @now, @now
            )""",
            {
                "id": aid, "title": title[:120], "cron": cron, "prompt": prompt,
                "sel": json.dumps(sel, ensure_ascii=False, separators=(",", ":")),
                "ws": ws, "project_id": project_id, "target": target,
                "enabled": 1 if enabled else 0,
                "lifecycle": "active" if enabled else "paused",
                "next_run": next_run, "mode": mode, "now": now,
            },
        )
        con.execute("COMMIT")
    except Exception as e:
        try:
            con.execute("ROLLBACK")
        except Exception:
            pass
        log("新建定时任务失败: " + traceback.format_exc())
        return {"ok": False, "error": f"写入失败：{e}"}
    finally:
        con.close()
    log(f"已新建定时任务 {aid}：{title[:40]}（{cron}）")
    return {"ok": True, "id": aid, "nextRunAt": next_run, "message": "定时任务已创建，ZCode 桌面端会自动认领"}


def update_automation(body: dict) -> dict:
    if not CFG.get("allow_automation_write", True):
        return {"ok": False, "error": "配置中已关闭定时任务写入（allow_automation_write=false）"}
    aid = str(body.get("id") or "").strip()
    if not aid:
        return {"ok": False, "error": "缺少 id"}
    try:
        ensure_index_backup()
        con = connect_index(False)
    except Exception as e:
        return {"ok": False, "error": f"打开任务索引库失败：{e}"}
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM automations WHERE automation_id = ?", (aid,)).fetchone()
        if not row:
            con.execute("ROLLBACK")
            return {"ok": False, "error": "定时任务不存在"}
        now = int(time.time() * 1000)
        sets = []
        params = {"id": aid, "now": now}
        cron = row["cron_expr"]
        enabled = row["enabled"] == 1
        cron_changed = False
        enabled_toggled_on = False

        if "title" in body:
            sets.append("title = @title")
            params["title"] = str(body.get("title") or "").strip()[:120]
        if "prompt" in body:
            p = str(body.get("prompt") or "").strip()
            if not p:
                con.execute("ROLLBACK")
                return {"ok": False, "error": "任务指令不能为空"}
            sets.append("prompt = @prompt")
            params["prompt"] = p
        if "mode" in body:
            m = str(body.get("mode") or "").strip()
            if m and m not in AUTOMATION_MODES:
                con.execute("ROLLBACK")
                return {"ok": False, "error": f"模式不支持：{m}"}
            if m:
                sets.append("mode = @mode")
                params["mode"] = m
        if body.get("cron"):
            new_cron = str(body["cron"]).strip()
            try:
                parse_cron(new_cron)
            except Exception as e:
                con.execute("ROLLBACK")
                return {"ok": False, "error": f"定时表达式不对：{e}"}
            if new_cron != cron:
                cron_changed = True
            sets.append("cron_expr = @cron")
            params["cron"] = new_cron
            cron = new_cron
        if "model" in body and body.get("model"):
            sel, err = validate_model_selection(body.get("model"))
            if not sel:
                con.execute("ROLLBACK")
                return {"ok": False, "error": err}
            sets.append("model_selection = @sel")
            params["sel"] = json.dumps(sel, ensure_ascii=False, separators=(",", ":"))
            sets.append("last_error = NULL")
        if "targetTaskId" in body:
            sets.append("target_task_id = @target")
            params["target"] = str(body.get("targetTaskId") or "").strip() or None
        if "enabled" in body:
            new_enabled = bool(body.get("enabled"))
            enabled_toggled_on = new_enabled and not enabled
            enabled = new_enabled
            sets.append("enabled = @enabled")
            params["enabled"] = 1 if enabled else 0
            sets.append("lifecycle_status = @lifecycle")
            params["lifecycle"] = "active" if enabled else "paused"

        cur_next = row["next_run_at"]
        need_next = enabled and (cron_changed or enabled_toggled_on) and (not cur_next or cur_next <= now or cron_changed)
        if need_next:
            nxt = next_cron_run(cron, now)
            if not nxt:
                con.execute("ROLLBACK")
                return {"ok": False, "error": "算不出下一次运行时间，换个表达式试试"}
            sets.append("next_run_at = @next_run")
            params["next_run"] = nxt

        sets.append("updated_at = @now")
        con.execute(f"UPDATE automations SET {', '.join(sets)} WHERE automation_id = @id", params)
        con.execute("COMMIT")
    except Exception as e:
        try:
            con.execute("ROLLBACK")
        except Exception:
            pass
        log("更新定时任务失败: " + traceback.format_exc())
        return {"ok": False, "error": f"更新失败：{e}"}
    finally:
        con.close()
    return {"ok": True, "id": aid, "message": "已保存"}


def delete_automation(body: dict) -> dict:
    if not CFG.get("allow_automation_write", True):
        return {"ok": False, "error": "配置中已关闭定时任务写入（allow_automation_write=false）"}
    aid = str(body.get("id") or "").strip()
    if not aid:
        return {"ok": False, "error": "缺少 id"}
    try:
        ensure_index_backup()
        con = connect_index(False)
    except Exception as e:
        return {"ok": False, "error": f"打开任务索引库失败：{e}"}
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute("DELETE FROM automation_runs WHERE automation_id = ?", (aid,))
        cur = con.execute("DELETE FROM automations WHERE automation_id = ?", (aid,))
        con.execute("COMMIT")
        if cur.rowcount == 0:
            return {"ok": False, "error": "定时任务不存在"}
    except Exception as e:
        try:
            con.execute("ROLLBACK")
        except Exception:
            pass
        return {"ok": False, "error": f"删除失败：{e}"}
    finally:
        con.close()
    log(f"已删除定时任务 {aid}")
    return {"ok": True, "id": aid, "message": "已删除"}


def run_automation_now(body: dict) -> dict:
    if not CFG.get("allow_automation_write", True):
        return {"ok": False, "error": "配置中已关闭定时任务写入（allow_automation_write=false）"}
    aid = str(body.get("id") or "").strip()
    if not aid:
        return {"ok": False, "error": "缺少 id"}
    try:
        ensure_index_backup()
        con = connect_index(False)
    except Exception as e:
        return {"ok": False, "error": f"打开任务索引库失败：{e}"}
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            "SELECT automation_id, workspace_key, running FROM automations WHERE automation_id = ?",
            (aid,)).fetchone()
        if not row:
            con.execute("ROLLBACK")
            return {"ok": False, "error": "定时任务不存在"}
        now = int(time.time() * 1000)
        run_id = f"{aid}:{now}"
        con.execute(
            """INSERT INTO automation_runs (
                run_id, automation_id, workspace_key, scheduled_at, trigger,
                model_selection, dispatch_status, outcome, session_id, error,
                attempts, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'manual', NULL, 'claimed', NULL, NULL, NULL, 0, ?, ?)""",
            (run_id, aid, row["workspace_key"], now, now, now),
        )
        con.execute("COMMIT")
    except Exception as e:
        try:
            con.execute("ROLLBACK")
        except Exception:
            pass
        return {"ok": False, "error": f"提交失败：{e}"}
    finally:
        con.close()
    log(f"已提交立即运行 {aid}（run {run_id}）")
    return {"ok": True, "runId": run_id,
            "message": "已提交，ZCode 调度器最迟 20 秒内开始执行"}


def list_workspaces() -> dict:
    items = []
    seen = set()
    try:
        con = connect_index(True)
        try:
            for r in con.execute(
                "SELECT pr.project_id, pr.root_path, p.name FROM project_roots pr "
                "JOIN projects p ON p.project_id = pr.project_id "
                "WHERE p.deleted = 0 ORDER BY p.position, pr.position"
            ):
                path = r["root_path"]
                if path in seen:
                    continue
                seen.add(path)
                items.append({"projectId": r["project_id"], "path": path, "name": r["name"]})
        finally:
            con.close()
    except Exception as e:
        return {"ok": False, "error": str(e), "items": []}
    setting = _load_json_file(SETTING_PATH, {})
    recent = setting.get("recentProjects") or []
    for path in recent:
        if isinstance(path, str) and path not in seen and os.path.isdir(path):
            seen.add(path)
            items.append({"projectId": "", "path": path, "name": os.path.basename(path) or path})
    return {"ok": True, "items": items}


def pid_alive(pid: int) -> bool:
    """判断 PID 是否仍存活（带 2 秒缓存）"""
    if not pid or pid <= 0:
        return False
    now = time.time()
    with _running_cache_lock:
        hit = _pid_cache.get(pid)
        if hit and now - hit[0] < 2.0:
            return hit[1]
    alive = False
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x00100000, False, int(pid))  # SYNCHRONIZE
        if handle:
            alive = True
            kernel32.CloseHandle(handle)
    except Exception:
        # 非 Windows 或权限不足时的退路
        try:
            os.kill(pid, 0)
            alive = True
        except Exception:
            alive = False
    with _running_cache_lock:
        _pid_cache[pid] = (now, alive)
    return alive


def connect_db() -> sqlite3.Connection:
    path = CFG["db_path"]
    if not os.path.isfile(path):
        raise RuntimeError(f"找不到 ZCode 数据库：{path}")
    uri = "file:" + path.replace("\\", "/").replace("#", "%23").replace("?", "%3F") + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=8, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only = 1")
    return con


def short(text, n):
    if text is None:
        return ""
    s = str(text)
    return s if len(s) <= n else s[:n] + f"\n…（已截断，共 {len(s)} 字符）"


def ms_to_iso(ms):
    return ms


# --------------------------------------------------------------------------- #
# 数据读取
# --------------------------------------------------------------------------- #
def fetch_presence(con) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    try:
        for row in con.execute("SELECT session_id, process_id FROM session_runtime_presence"):
            out.setdefault(row["session_id"], []).append(int(row["process_id"] or 0))
    except Exception:
        pass
    return out


def last_message_map(con, session_ids: list[str]) -> dict[str, dict]:
    if not session_ids:
        return {}
    out = {}
    chunk = 200
    for i in range(0, len(session_ids), chunk):
        part = session_ids[i:i + chunk]
        marks = ",".join("?" * len(part))
        sql = (
            "SELECT m.session_id AS sid, m.data AS data, m.time_created AS t "
            "FROM message m JOIN ("
            "  SELECT session_id, MAX(rowid) AS rid FROM message "
            f"  WHERE session_id IN ({marks}) GROUP BY session_id"
            ") x ON m.rowid = x.rid"
        )
        for row in con.execute(sql, part):
            try:
                out[row["sid"]] = json.loads(row["data"])
            except Exception:
                out[row["sid"]] = {}
    return out


def compute_running(session_row, presence_pids: list[int], last_msg: dict) -> bool:
    if not presence_pids:
        return False
    if not any(pid_alive(p) for p in presence_pids):
        return False
    updated = session_row["time_updated"] or 0
    if time.time() * 1000 - updated > 30 * 60 * 1000:
        return False
    if last_msg and last_msg.get("role") == "assistant":
        completed = (last_msg.get("time") or {}).get("completed")
        if completed:
            return False
    return True


SESSION_COLS = (
    "id, title, directory, project_id, parent_id, task_type, time_created, time_updated, "
    "last_outcome, summary_additions, summary_deletions, summary_files, permission, time_archived"
)


def load_sessions(limit: int = 400, include_children: bool = False) -> dict:
    con = connect_db()
    try:
        where = "time_deleted IS NULL AND time_archived IS NULL"
        if not include_children:
            where += " AND task_type <> 'subagent_child'"
        rows = con.execute(
            f"SELECT {SESSION_COLS} FROM session WHERE {where} ORDER BY time_updated DESC LIMIT ?",
            (limit,),
        ).fetchall()
        presence = fetch_presence(con)
        ids = [r["id"] for r in rows if r["id"] in presence]
        last_msgs = last_message_map(con, ids)
        items = []
        running_count = 0
        for r in rows:
            pids = presence.get(r["id"], [])
            running = compute_running(r, pids, last_msgs.get(r["id"], {}))
            if running:
                running_count += 1
            directory = r["directory"] or ""
            items.append({
                "id": r["id"],
                "title": (r["title"] or "未命名任务").strip(),
                "dir": directory,
                "workspace": os.path.basename(directory.rstrip("\\/")) or directory,
                "created": r["time_created"],
                "updated": r["time_updated"],
                "running": running,
                "outcome": r["last_outcome"],
                "add": r["summary_additions"],
                "del": r["summary_deletions"],
                "files": r["summary_files"],
                "type": r["task_type"],
                "parent": r["parent_id"],
                "child": r["task_type"] == "subagent_child",
            })
        return {"sessions": items, "running": running_count, "serverTime": int(time.time() * 1000)}
    finally:
        con.close()


def load_sessions_cached(ttl: float = 1.2) -> dict:
    now = time.time()
    with _list_cache_lock:
        if _list_cache["data"] is not None and now - _list_cache["ts"] < ttl:
            return _list_cache["data"]
    data = load_sessions()
    with _list_cache_lock:
        _list_cache["data"] = data
        _list_cache["ts"] = now
    return data


def normalize_part(raw: dict, full: bool = False) -> dict | None:
    if not isinstance(raw, dict):
        return None
    ptype = raw.get("type") or "unknown"
    if raw.get("synthetic") is True and ptype == "text":
        return None
    meta = raw.get("metadata") or {}
    if isinstance(meta, dict) and meta.get("visibility") == "model-only":
        return None
    base = {"type": ptype}
    if ptype == "text":
        base["text"] = raw.get("text") or "" if full else short(raw.get("text"), CFG["max_text_chars"])
    elif ptype == "reasoning":
        base["text"] = raw.get("text") or "" if full else short(raw.get("text"), 4000)
    elif ptype == "tool":
        state = raw.get("state") or {}
        inp = state.get("input") or {}
        out = state.get("output")
        base["tool"] = raw.get("tool") or "工具"
        base["callID"] = raw.get("callID")
        base["status"] = state.get("status") or "unknown"
        base["title"] = state.get("title") or ""
        base["input"] = inp if full else json.loads(short(json.dumps(inp, ensure_ascii=False), 4000))
        base["output"] = "" if out is None else (str(out) if full else short(out, CFG["max_tool_chars"]))
        base["error"] = state.get("error") or state.get("metadata", {}).get("error") if isinstance(state, dict) else None
        tm = state.get("time") or {}
        base["time"] = tm
    elif ptype == "step-start":
        base["step"] = raw.get("blockIndex")
    elif ptype == "step-finish":
        base["reason"] = raw.get("reason")
        base["tokens"] = raw.get("tokens")
        base["cost"] = raw.get("cost")
    elif ptype == "file":
        base["filename"] = raw.get("filename")
        base["mime"] = raw.get("mime")
        base["url"] = raw.get("url")
    elif ptype == "patch":
        base["hash"] = raw.get("hash")
        base["files"] = raw.get("files")
    elif ptype == "compaction":
        base["text"] = "上下文已压缩"
    elif ptype == "timeline":
        base["text"] = raw.get("text") or json.dumps(raw, ensure_ascii=False)[:2000]
    else:
        base["raw"] = json.dumps(raw, ensure_ascii=False)[:2000]
    return base


def load_session_detail(sid: str, limit: int = 24, before: int | None = None, full: bool = False) -> dict:
    con = connect_db()
    try:
        srow = con.execute(f"SELECT {SESSION_COLS} FROM session WHERE id = ?", (sid,)).fetchone()
        if not srow:
            raise KeyError(sid)
        mark = "AND time_created < ?" if before else ""
        params = (sid, before, limit) if before else (sid, limit)
        msgs = con.execute(
            "SELECT id, data, time_created, time_updated, sequence FROM message "
            f"WHERE session_id = ? {mark} ORDER BY time_created DESC, rowid DESC LIMIT ?",
            params,
        ).fetchall()
        msgs = list(reversed(msgs))
        has_more = False
        if len(msgs) == limit:
            oldest = msgs[0]["time_created"]
            n = con.execute(
                "SELECT count(*) FROM message WHERE session_id = ? AND time_created < ?", (sid, oldest)
            ).fetchone()[0]
            has_more = n > 0

        ids = [m["id"] for m in msgs]
        parts_by_msg: dict[str, list] = {i: [] for i in ids}
        if ids:
            marks = ",".join("?" * len(ids))
            for row in con.execute(
                f"SELECT id, message_id, data, time_created, time_updated, sequence FROM part "
                f"WHERE message_id IN ({marks}) ORDER BY sequence ASC, rowid ASC",
                ids,
            ):
                try:
                    raw = json.loads(row["data"])
                except Exception:
                    continue
                norm = normalize_part(raw, full=full)
                if norm is None:
                    continue
                norm["id"] = row["id"]
                norm["seq"] = row["sequence"]
                norm["t"] = row["time_created"]
                norm["mt"] = row["time_updated"]
                parts_by_msg.setdefault(row["message_id"], []).append(norm)

        messages = []
        for m in msgs:
            try:
                md = json.loads(m["data"])
            except Exception:
                md = {}
            meta = md.get("metadata") or {}
            if md.get("role") == "user" and isinstance(meta, dict) and meta.get("visibility") == "model-only":
                continue
            messages.append({
                "id": m["id"],
                "role": md.get("role") or "unknown",
                "created": m["time_created"],
                "updated": m["time_updated"],
                "completed": (md.get("time") or {}).get("completed"),
                "model": (md.get("modelSelection") or {}).get("modelId") or md.get("modelId"),
                "parts": parts_by_msg.get(m["id"], []),
            })

        presence = fetch_presence(con).get(sid, [])
        last = None
        if messages:
            last = {"role": messages[-1]["role"], "time": {"completed": messages[-1].get("completed")}}
        running = compute_running(srow, presence, last or {})

        todos = []
        try:
            for row in con.execute(
                "SELECT content, status, priority, position FROM todo WHERE session_id = ? ORDER BY position ASC",
                (sid,),
            ):
                todos.append({"content": row["content"], "status": row["status"], "priority": row["priority"]})
        except Exception:
            pass

        children = []
        try:
            for row in con.execute(
                "SELECT id, title, time_updated, last_outcome FROM session WHERE parent_id = ? ORDER BY time_created ASC",
                (sid,),
            ):
                children.append({"id": row["id"], "title": row["title"], "updated": row["time_updated"], "outcome": row["last_outcome"]})
        except Exception:
            pass

        return {
            "session": {
                "id": srow["id"],
                "title": srow["title"],
                "dir": srow["directory"],
                "workspace": os.path.basename((srow["directory"] or "").rstrip("\\/")),
                "created": srow["time_created"],
                "updated": srow["time_updated"],
                "outcome": srow["last_outcome"],
                "add": srow["summary_additions"],
                "del": srow["summary_deletions"],
                "files": srow["summary_files"],
                "running": running,
                "permission": srow["permission"],
                "type": srow["task_type"],
            },
            "messages": messages,
            "todos": todos,
            "children": children,
            "page": {"hasMore": has_more, "before": msgs[0]["time_created"] if msgs else None},
            "serverTime": int(time.time() * 1000),
        }
    finally:
        con.close()


def load_full_part(part_id: str) -> dict:
    con = connect_db()
    try:
        row = con.execute("SELECT id, message_id, data, sequence FROM part WHERE id = ?", (part_id,)).fetchone()
        if not row:
            raise KeyError(part_id)
        raw = json.loads(row["data"])
        norm = normalize_part(raw, full=True) or {}
        norm["id"] = row["id"]
        norm["seq"] = row["sequence"]
        return norm
    finally:
        con.close()


def session_meta(sid: str) -> dict:
    con = connect_db()
    try:
        row = con.execute(
            f"SELECT {SESSION_COLS} FROM session WHERE id = ?", (sid,)
        ).fetchone()
        if not row:
            raise KeyError(sid)
        presence = fetch_presence(con).get(sid, [])
        return {
            "id": row["id"],
            "title": row["title"],
            "updated": row["time_updated"],
            "outcome": row["last_outcome"],
            "add": row["summary_additions"],
            "del": row["summary_deletions"],
            "running": compute_running(row, presence, {}),
        }
    finally:
        con.close()


def spawn_cli(cmd: list[str], cwd: str, log_path: Path) -> subprocess.Popen:
    """
    启动 CLI，并把日志文件句柄保留到进程退出。
    Windows 下父进程提前回收句柄，会让子进程写 stdout 失败并静默退出。
    """
    creationflags = 0x08000000 if os.name == "nt" else 0
    fh = open(log_path, "w", encoding="utf-8", errors="replace")
    try:
        proc = subprocess.Popen(
            cmd, cwd=cwd, stdout=fh, stderr=subprocess.STDOUT,
            creationflags=creationflags, close_fds=(os.name != "nt"),
        )
    except Exception:
        fh.close()
        raise

    def _hold():
        try:
            proc.wait()
        except Exception:
            pass
        finally:
            try:
                fh.close()
            except Exception:
                pass

    threading.Thread(target=_hold, daemon=True).start()
    return proc


# --------------------------------------------------------------------------- #
# 下发指令
# --------------------------------------------------------------------------- #
CONTEXT_SKIP_MARKERS = (
    "# Environment",
    "You are powered by",
    "Available agent types",
    "<total_tokens>",
    "Today's date is",
    "Codebase and user instructions",
    "The following skills are available",
)


def build_session_context(sid: str, max_chars: int = 6000) -> str:
    """把原会话最近的对话与待办压缩成一段上下文，供"接续任务"使用。"""
    if max_chars <= 0:
        return ""
    con = connect_db()
    try:
        rows = con.execute(
            """
            SELECT m.data AS mdata, p.data AS pdata
            FROM part p JOIN message m ON m.id = p.message_id
            WHERE p.session_id = ?
            ORDER BY m.rowid DESC, p.rowid DESC
            LIMIT 80
            """,
            (sid,),
        ).fetchall()
        todos = con.execute(
            "SELECT content, status FROM todo WHERE session_id = ? ORDER BY position",
            (sid,),
        ).fetchall()
    finally:
        con.close()

    lines = []
    for row in reversed(rows):
        try:
            m = json.loads(row["mdata"])
            p = json.loads(row["pdata"])
        except Exception:
            continue
        if p.get("type") != "text":
            continue
        role = m.get("role")
        if role not in ("user", "assistant"):
            continue
        text = (p.get("text") or "").strip()
        if not text or any(mark in text for mark in CONTEXT_SKIP_MARKERS):
            continue
        text = re.sub(r"\n{3,}", "\n\n", text)
        if len(text) > 1500:
            text = text[:1500] + "…"
        lines.append(("用户" if role == "user" else "助手", text))

    body = "\n\n".join(f"[{r}] {t}" for r, t in lines)
    if len(body) > max_chars:
        body = "…（更早内容已省略）\n\n" + body[-max_chars:]

    todo_lines = [f"- [{t['status']}] {t['content']}" for t in todos if t["status"] != "completed"]
    parts = ["【原任务最近对话】", body or "（无）"]
    if todo_lines:
        parts += ["", "【未完成待办】", "\n".join(todo_lines[:20])]
    return "\n".join(parts)


def continue_as_new(sid: str, text: str, mode: str | None = None,
                    title: str = "", cwd: str = "", model: dict | None = None) -> dict:
    """
    ZCode CLI 的 --resume 不会继承会话模型（源码 resume 分支跳过默认选择），
    也没有 --model 参数，因此无法原地续发。这里改为：用同样的工作目录新建一个
    "接续任务"，把原任务最近的对话/待办作为上下文一起带上。
    """
    context = build_session_context(sid, int(CFG.get("context_max_chars", 6000)))
    if context:
        prompt = (
            f"这是从手机端继续之前的任务「{(title or sid)[:60]}」（原会话 {sid}）。\n"
            "下面是我能看到的原任务上下文，请在此基础上继续，不要从头重做：\n\n"
            f"{context}\n\n"
            "【新的指令】\n"
            f"{text}"
        )
    else:
        prompt = text
    ts = time.strftime("%Y%m%d-%H%M%S")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"cont-{ts}-{sid[:12]}.log"
    cmd = [NODE_PATH, CFG["zcode_cli"], "-p", prompt, "--cwd", cwd,
           "--mode", mode or CFG.get("default_mode", "yolo"), "--locale", "zh-CN"]
    started = int(time.time() * 1000)
    if model:
        apply_model_override(model)
    try:
        proc = spawn_cli(cmd, cwd, log_path)
    except Exception as e:
        return {"ok": False, "error": f"启动失败：{e}"}

    new_sid = ""
    deadline = time.time() + 10
    while time.time() < deadline:
        time.sleep(0.5)
        try:
            con = connect_db()
            try:
                row = con.execute(
                    "SELECT id FROM session WHERE directory = ? AND time_created >= ? "
                    "ORDER BY time_created DESC LIMIT 1",
                    (cwd, started),
                ).fetchone()
            finally:
                con.close()
            if row:
                new_sid = row["id"]
                break
        except Exception:
            continue
    log(f"接续任务 → 原 {sid} 新 {new_sid or '(未定位)'} pid={proc.pid} log={log_path.name}")
    return {
        "ok": True,
        "pid": proc.pid,
        "log": str(log_path),
        "continuation": True,
        "newSessionId": new_sid,
        "message": "已创建接续任务（携带原任务上下文），可在列表中查看进度",
    }


def send_to_session(sid: str, text: str, mode: str | None = None, force: bool = False,
                    model: dict | None = None) -> dict:
    if not CFG.get("allow_send"):
        return {"ok": False, "error": "配置中已关闭指令下发（allow_send=false）"}
    if not NODE_PATH:
        return {"ok": False, "error": "找不到 node 运行时，无法调用 ZCode CLI"}
    if not os.path.isfile(CFG["zcode_cli"]):
        return {"ok": False, "error": f"找不到 ZCode CLI：{CFG['zcode_cli']}"}

    sel = None
    if model:
        sel, err = validate_model_selection(model)
        if not sel:
            return {"ok": False, "error": err}

    con = connect_db()
    try:
        row = con.execute("SELECT id, directory, title, time_updated FROM session WHERE id = ?", (sid,)).fetchone()
        if not row:
            return {"ok": False, "error": "会话不存在"}
        cwd = row["directory"] or os.path.expanduser("~")
        title = row["title"] or ""
        if CFG.get("send_mode", "continue_new") != "resume":
            pass
        else:
            presence = fetch_presence(con).get(sid, [])
            last = con.execute(
                "SELECT data FROM message WHERE session_id = ? ORDER BY time_created DESC, rowid DESC LIMIT 1",
                (sid,),
            ).fetchone()
            last_data = {}
            if last:
                try:
                    last_data = json.loads(last["data"])
                except Exception:
                    last_data = {}
            if compute_running(row, presence, last_data) and not force:
                return {"ok": False, "error": "该任务正在运行中，等它停下再发送（或强制）", "running": True}
    finally:
        con.close()

    if CFG.get("send_mode", "continue_new") != "resume":
        return continue_as_new(sid, text, mode, title=title, cwd=cwd, model=sel)

    ts = time.strftime("%Y%m%d-%H%M%S")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"send-{ts}-{sid[:12]}.log"
    cmd = [
        NODE_PATH, CFG["zcode_cli"],
        "-p", text,
        "--resume", sid,
        "--cwd", cwd,
        "--mode", mode or CFG.get("default_mode", "yolo"),
        "--locale", "zh-CN",
    ]
    if sel:
        apply_model_override(sel)
    try:
        proc = spawn_cli(cmd, cwd, log_path)
    except Exception as e:
        return {"ok": False, "error": f"启动失败：{e}"}
    log(f"发送指令 → {sid} pid={proc.pid} log={log_path.name}")
    return {
        "ok": True,
        "pid": proc.pid,
        "log": str(log_path),
        "message": "指令已提交，Agent 开始执行后会在会话里实时显示",
    }


def create_session(cwd: str, text: str, mode: str | None = None,
                   model: dict | None = None) -> dict:
    if not CFG.get("allow_send"):
        return {"ok": False, "error": "配置中已关闭指令下发"}
    if not NODE_PATH or not os.path.isfile(CFG["zcode_cli"]):
        return {"ok": False, "error": "找不到 node 或 ZCode CLI"}
    if not os.path.isdir(cwd):
        return {"ok": False, "error": f"目录不存在：{cwd}"}
    ts = time.strftime("%Y%m%d-%H%M%S")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"new-{ts}.log"
    cmd = [NODE_PATH, CFG["zcode_cli"], "-p", text, "--cwd", cwd,
           "--mode", mode or CFG.get("default_mode", "yolo"), "--locale", "zh-CN"]
    if model:
        apply_model_override(model)
    try:
        proc = spawn_cli(cmd, cwd, log_path)
    except Exception as e:
        return {"ok": False, "error": f"启动失败：{e}"}
    return {"ok": True, "pid": proc.pid, "log": str(log_path), "message": "新任务已提交，稍后刷新列表"}


# --------------------------------------------------------------------------- #
# HTTP 处理
# --------------------------------------------------------------------------- #
def json_bytes(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ZCodeBridge/" + VERSION

    def log_message(self, fmt, *args):
        pass

    # ---------------- 鉴权 ----------------
    def _cookie_token(self) -> str:
        raw = self.headers.get("Cookie", "")
        for part in raw.split(";"):
            if "=" in part:
                k, v = part.strip().split("=", 1)
                if k == "zcm":
                    return v
        return ""

    def authorized(self, qs) -> bool:
        tok = self.auth_token(qs)
        if not valid_token(tok):
            return False
        dev = find_device(tok)
        if dev:
            touch_device(dev)
        return True

    def auth_token(self, qs) -> str:
        tok = qs.get("k", [""])[0]
        if not tok:
            tok = self.headers.get("X-Token") or ""
        if not tok:
            raw = self.headers.get("Authorization", "")
            if raw.lower().startswith("bearer "):
                tok = raw[7:].strip()
        if not tok:
            tok = self._cookie_token()
        return tok

    def send_json(self, obj, code=200, extra_headers=None):
        body = json_bytes(obj)
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Token")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def read_json(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > 2 * 1024 * 1024:
                return {}
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    # ---------------- 路由 ----------------
    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Token")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        try:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            path = parsed.path

            if path == "/api/health":
                return self.send_json({
                    "ok": True, "name": "zcode-mobile-bridge", "version": VERSION,
                    "device": IDENTITY["deviceName"], "deviceId": IDENTITY["deviceId"],
                    "node": bool(NODE_PATH), "allowSend": bool(CFG.get("allow_send")),
                })

            if path == "/api/pair/info":
                return self.send_json(pair_info())

            if path == "/":
                tok = qs.get("k", [""])[0]
                if tok and valid_token(tok) and self._cookie_token() != tok:
                    return self.send_json({"ok": True}, extra_headers={
                        "Set-Cookie": f"zcm={tok}; Path=/; Max-Age=2592000; SameSite=Lax",
                        "Location": "/",
                    }, code=302)
                return self.serve_static("index.html")

            if path.startswith("/api/"):
                if not self.authorized(qs):
                    return self.send_json({"ok": False, "error": "unauthorized"}, 401)
                return self.api_get(path, qs)

            return self.serve_static(path.lstrip("/") or "index.html")
        except BrokenPipeError:
            pass
        except Exception as e:
            log("GET 异常: " + traceback.format_exc())
            try:
                self.send_json({"ok": False, "error": str(e)}, 500)
            except Exception:
                pass

    def do_POST(self):
        try:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            path = parsed.path
            body = self.read_json()

            # 配对接口不需要令牌（凭 6 位配对码）
            if path == "/api/pair":
                ip = self.client_address[0] if self.client_address else "?"
                if not pair_allowed(ip):
                    return self.send_json({"ok": False, "error": "尝试次数太多，请等 60 秒再试"}, 429)
                code = str(body.get("code") or "").strip()
                if CFG.get("require_pairing", True) and not check_pair_code(code):
                    pair_failed(ip)
                    return self.send_json(
                        {"ok": False, "error": "配对码不对，看看电脑控制台上的 6 位数字"}, 403)
                dev = register_device(body.get("name") or "手机", body.get("platform") or "android")
                return self.send_json({
                    "ok": True,
                    "token": dev["token"],
                    "id": dev["id"],
                    "deviceId": IDENTITY["deviceId"],
                    "deviceName": IDENTITY["deviceName"],
                    "version": VERSION,
                })

            if not self.authorized(qs):
                return self.send_json({"ok": False, "error": "unauthorized"}, 401)

            if path == "/api/devices/revoke":
                dev_id = str(body.get("id") or "")
                if not revoke_device(dev_id):
                    return self.send_json({"ok": False, "error": "设备不存在"}, 404)
                return self.send_json({"ok": True})

            if path == "/api/pair/reset":
                return self.send_json({"ok": True, "code": rotate_pair_code()})

            if path == "/api/send":
                sid = body.get("sessionId") or ""
                text = (body.get("text") or "").strip()
                if not sid or not text:
                    return self.send_json({"ok": False, "error": "缺少 sessionId 或 text"}, 400)
                if len(text) > 20000:
                    return self.send_json({"ok": False, "error": "指令过长"}, 400)
                return self.send_json(send_to_session(sid, text, body.get("mode"), bool(body.get("force")),
                                                      body.get("model")))

            if path == "/api/new":
                cwd = (body.get("cwd") or "").strip()
                text = (body.get("text") or "").strip()
                if not cwd or not text:
                    return self.send_json({"ok": False, "error": "缺少 cwd 或 text"}, 400)
                return self.send_json(create_session(cwd, text, body.get("mode"), body.get("model")))

            if path == "/api/automations":
                return self.send_json(create_automation(body))

            if path == "/api/automations/update":
                return self.send_json(update_automation(body))

            if path == "/api/automations/delete":
                return self.send_json(delete_automation(body))

            if path == "/api/automations/run":
                return self.send_json(run_automation_now(body))

            if path == "/api/model/select":
                return self.send_json(set_default_model(body))

            if path == "/api/cron/preview":
                expr = str(body.get("cron") or "")
                try:
                    parse_cron(expr)
                except Exception as e:
                    return self.send_json({"ok": False, "error": f"定时表达式不对：{e}"})
                return self.send_json({
                    "ok": True, "text": describe_cron(expr), "next": cron_preview(expr, 5),
                })

            return self.send_json({"ok": False, "error": "not found"}, 404)
        except BrokenPipeError:
            pass
        except Exception as e:
            log("POST 异常: " + traceback.format_exc())
            try:
                self.send_json({"ok": False, "error": str(e)}, 500)
            except Exception:
                pass

    def api_get(self, path, qs):
        if path == "/api/devices":
            cur = find_device(self.auth_token(qs))
            return self.send_json({
                "ok": True,
                "current": (cur or {}).get("id") or "",
                "devices": [{
                    "id": d.get("id"),
                    "name": d.get("name"),
                    "platform": d.get("platform"),
                    "createdAt": d.get("createdAt"),
                    "lastSeen": d.get("lastSeen"),
                } for d in load_devices()],
            })

        if path == "/api/pair/state":
            return self.send_json({
                "ok": True,
                "code": IDENTITY["pairCode"],
                "deviceName": IDENTITY["deviceName"],
                "deviceId": IDENTITY["deviceId"],
                "publicUrl": public_url(),
                "lan": lan_ips(),
            })

        if path == "/api/sessions":
            include_children = qs.get("children", ["0"])[0] == "1"
            if include_children:
                return self.send_json(load_sessions(include_children=True))
            return self.send_json(load_sessions_cached())

        if path.startswith("/api/session/") and path.count("/") == 3:
            sid = path.rsplit("/", 1)[1]
            try:
                limit = min(max(int(qs.get("limit", ["24"])[0]), 1), 200)
            except Exception:
                limit = 24
            before = qs.get("before", [None])[0]
            before = int(before) if before and before.isdigit() else None
            full = qs.get("full", ["0"])[0] == "1"
            try:
                return self.send_json(load_session_detail(sid, limit, before, full))
            except KeyError:
                return self.send_json({"ok": False, "error": "session not found"}, 404)

        if path.startswith("/api/part/"):
            pid = path.rsplit("/", 1)[1]
            try:
                return self.send_json(load_full_part(pid))
            except KeyError:
                return self.send_json({"ok": False, "error": "part not found"}, 404)

        if path == "/api/events":
            return self.sse(qs)

        if path == "/api/avatar":
            return self.send_json({"ok": True})

        if path == "/api/remote-link":
            return self.send_json(remote_link_payload())

        if path == "/api/automations":
            try:
                return self.send_json(list_automations())
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e), "items": []}, 500)

        if path == "/api/models":
            try:
                cat = model_catalog()
                return self.send_json({"ok": True, **cat})
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e), "providers": []}, 500)

        if path == "/api/workspaces":
            return self.send_json(list_workspaces())

        return self.send_json({"ok": False, "error": "not found"}, 404)

    # ---------------- SSE ----------------
    def sse_headers(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-transform")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

    def sse_send(self, event, data):
        payload = f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        self.wfile.write(payload.encode("utf-8"))
        self.wfile.flush()

    def sse(self, qs):
        sid = qs.get("session", [""])[0]
        since = qs.get("since", ["0"])[0]
        try:
            since_ms = int(since)
        except Exception:
            since_ms = 0
        self.sse_headers()
        try:
            if sid:
                self.stream_session(sid, since_ms)
            else:
                self.stream_global()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        except Exception:
            log("SSE 异常: " + traceback.format_exc())

    def stream_session(self, sid, since_ms):
        seen: set[str] = set()
        last_part = since_ms
        last_msg = since_ms
        last_meta = 0
        last_todo_hash = None
        last_running = None
        self.wfile.write(b": connected\n\n")
        self.wfile.flush()
        start = time.time()
        while True:
            con = connect_db()
            try:
                rows = con.execute(
                    "SELECT id, message_id, data, time_created, time_updated, sequence FROM part "
                    "WHERE session_id = ? AND time_updated >= ? ORDER BY time_updated ASC, rowid ASC LIMIT 400",
                    (sid, last_part),
                ).fetchall()
                for row in rows:
                    if row["id"] in seen:
                        last_part = max(last_part, row["time_updated"])
                        continue
                    seen.add(row["id"])
                    try:
                        raw = json.loads(row["data"])
                    except Exception:
                        continue
                    norm = normalize_part(raw)
                    if not norm:
                        continue
                    norm.update({"id": row["id"], "messageId": row["message_id"],
                                 "seq": row["sequence"], "t": row["time_created"],
                                 "mt": row["time_updated"]})
                    self.sse_send("part", norm)
                    last_part = max(last_part, row["time_updated"])

                for row in con.execute(
                    "SELECT id, data, time_created, time_updated FROM message "
                    "WHERE session_id = ? AND time_updated >= ? ORDER BY time_updated ASC, rowid ASC LIMIT 50",
                    (sid, last_msg),
                ):
                    md = json.loads(row["data"])
                    meta = md.get("metadata") or {}
                    if md.get("role") == "user" and isinstance(meta, dict) and meta.get("visibility") == "model-only":
                        last_msg = max(last_msg, row["time_updated"])
                        continue
                    self.sse_send("message", {
                        "id": row["id"], "role": md.get("role"),
                        "created": row["time_created"], "updated": row["time_updated"],
                        "completed": (md.get("time") or {}).get("completed"),
                        "model": (md.get("modelSelection") or {}).get("modelId"),
                    })
                    last_msg = max(last_msg, row["time_updated"])

                meta_row = con.execute(
                    f"SELECT {SESSION_COLS} FROM session WHERE id = ?", (sid,)
                ).fetchone()
                if meta_row and meta_row["time_updated"] != last_meta:
                    last_meta = meta_row["time_updated"]
                    presence = fetch_presence(con).get(sid, [])
                    running = compute_running(meta_row, presence, {})
                    self.sse_send("session", {
                        "id": sid, "title": meta_row["title"], "updated": meta_row["time_updated"],
                        "outcome": meta_row["last_outcome"], "running": running,
                        "add": meta_row["summary_additions"], "del": meta_row["summary_deletions"],
                    })

                todos = con.execute(
                    "SELECT content, status, priority, position FROM todo WHERE session_id = ? ORDER BY position",
                    (sid,),
                ).fetchall()
                todo_list = [{"content": t["content"], "status": t["status"]} for t in todos]
                th = hash(tuple((t["content"], t["status"]) for t in todo_list))
                if th != last_todo_hash:
                    last_todo_hash = th
                    self.sse_send("todos", todo_list)

                presence = fetch_presence(con).get(sid, [])
                running_now = bool(presence) and any(pid_alive(p) for p in presence)
                if running_now != last_running:
                    last_running = running_now
                    self.sse_send("presence", {"running": running_now})
            finally:
                con.close()

            if time.time() - start > 10:
                self.wfile.write(b": ping\n\n")
                self.wfile.flush()
                start = time.time()
            time.sleep(0.45)

    def stream_global(self):
        last_sig = ""
        self.wfile.write(b": connected\n\n")
        self.wfile.flush()
        beat = time.time()
        while True:
            data = load_sessions_cached(ttl=1.0)
            sig = json.dumps([[s["id"], s["updated"], s["running"], s["outcome"]] for s in data["sessions"]],
                             ensure_ascii=False)
            if sig != last_sig:
                last_sig = sig
                self.sse_send("tasks", data)
            if time.time() - beat > 10:
                self.wfile.write(b": ping\n\n")
                self.wfile.flush()
                beat = time.time()
            time.sleep(1.0)

    # ---------------- 静态文件 ----------------
    def serve_static(self, rel: str):
        rel = rel.replace("\\", "/").lstrip("/")
        if rel in ("", "."):
            rel = "index.html"
        target = (WEB_DIR / rel).resolve()
        if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
            target = WEB_DIR / "index.html"
        data = target.read_bytes()
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


def lan_ips():
    """只返回 IPv4 局域网地址（手机端用 IPv4 直连）。"""
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            ips.append(ip)
    except Exception:
        pass
    try:
        host = socket.gethostname()
        for info in socket.getaddrinfo(host, None, socket.AF_INET):
            ip = info[4][0]
            if ip in ips or ip.startswith("127.") or ip.startswith("169.254."):
                continue
            ips.append(ip)
    except Exception:
        pass
    return ips


def main():
    port = int(os.environ.get("ZCM_PORT") or CFG.get("port") or 8787)
    host = CFG.get("host") or "0.0.0.0"
    ensure_cli_provider_config()
    ensure_default_model()

    # 上次的临时隧道地址已经失效，启动时清掉
    _tunnel_url["url"] = ""

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True

    start_discovery(port)
    start_tunnel(port)

    code = str(IDENTITY.get("pairCode") or "")
    pretty_code = (code[:3] + " " + code[3:]) if len(code) == 6 else code
    ips = lan_ips()
    try:
        db_mb = round(os.path.getsize(CFG["db_path"]) / 1024 / 1024)
    except Exception:
        db_mb = 0

    line = "=" * 62
    log(line)
    log(f" ZCode Link {VERSION}")
    log(f" 设备名   {IDENTITY['deviceName']}")
    log(f" 配对码   {pretty_code}")
    log("-" * 62)
    log(" 手机打开 App →「附近的电脑」里点这台 → 输入上面的 6 位码")
    log("-" * 62)
    for ip in ips:
        log(f" 局域网   http://{ip}:{port}")
    log(f" 本机     http://127.0.0.1:{port}/?k={TOKEN}")
    log(f" 数据库   {CFG['db_path']} ({db_mb} MB)")
    log(f" 节点     {NODE_PATH or '未找到（下发指令不可用）'}")
    log(f" 已配对设备 {len(load_devices())} 台")
    if not ips:
        log(" 提示     没有检测到局域网地址，检查网络连接")
    log(line)
    log(" 同一 WiFi 才能自动发现；在外面用请开 Tailscale，")
    log(" 或把 config.json 的 tunnel_enabled 改成 true（需 cloudflared）")
    log(line)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log("已停止")


if __name__ == "__main__":
    main()
