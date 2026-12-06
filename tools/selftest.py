#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ZCode Link 自检：配对 / 设备令牌 / 会话读取 / UDP 发现。"""
import json
import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:8787"


def call(path, data=None, token=None, timeout=8):
    body = None
    headers = {"Accept": "application/json"}
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(BASE + path, data=body, headers=headers,
                                 method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8"))
        except Exception:
            return e.code, {}


def udp_probe():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(2.0)
    try:
        s.sendto(b"ZCM?", ("127.0.0.1", 37020))
        data, addr = s.recvfrom(4096)
        return json.loads(data.decode("utf-8"))
    except Exception as e:
        return {"error": str(e)}
    finally:
        s.close()


def main():
    ok = True

    def check(name, cond, extra=""):
        nonlocal ok
        print(("  PASS  " if cond else "  FAIL  ") + name + ("  " + extra if extra else ""))
        ok = ok and bool(cond)

    print("[1] 健康检查")
    st, health = call("/api/health")
    check("HTTP 200", st == 200, str(st))
    check("识别为桥接", health.get("name") == "zcode-mobile-bridge")
    check("版本 2.x", str(health.get("version", "")).startswith("2."), str(health.get("version")))

    print("[2] 配对信息（免鉴权）")
    st, info = call("/api/pair/info")
    check("HTTP 200", st == 200, str(st))
    check("有设备名", bool(info.get("deviceName")), str(info.get("deviceName")))
    check("不泄露配对码", "pairCode" not in info and "code" not in info)
    check("只有 IPv4", all(":" not in str(ip) for ip in (info.get("lan") or [])), str(info.get("lan")))

    print("[3] 错误配对码应被拒绝")
    st, bad = call("/api/pair", {"code": "000000", "name": "selftest", "platform": "test"})
    check("HTTP 403 或 429", st in (403, 429), str(st))

    print("[4] 正确配对码换令牌")
    ident = json.loads((ROOT / "identity.json").read_text(encoding="utf-8"))
    st, pair = call("/api/pair", {"code": ident["pairCode"], "name": "自检脚本", "platform": "test"})
    check("HTTP 200", st == 200, str(st))
    token = pair.get("token") or ""
    check("拿到设备令牌", len(token) > 20, token[:6] + "…")

    print("[5] 令牌可用 / 无令牌被拒")
    st, _ = call("/api/sessions")
    check("无令牌 401", st == 401, str(st))
    st, s = call("/api/sessions", token=token)
    check("Bearer 可用", st == 200 and "sessions" in s, str(st))
    sessions = s.get("sessions") or []
    print("        会话数 =", len(sessions), " 运行中 =", s.get("running"))
    if sessions:
        one = sessions[0]
        st, detail = call("/api/session/" + one["id"] + "?limit=6", token=token)
        check("会话详情可读", st == 200 and "messages" in detail, str(st))
        print("        标题 =", (one.get("title") or "")[:40], "| 状态 =", one.get("outcome"))

    print("[6] 设备列表 / 吊销")
    st, devs = call("/api/devices", token=token)
    check("设备列表", st == 200 and any(d["name"] == "自检脚本" for d in devs.get("devices", [])))
    my = next((d for d in devs.get("devices", []) if d["name"] == "自检脚本"), None)
    if my:
        st, _ = call("/api/devices/revoke", {"id": my["id"]}, token=token)
        check("吊销自己", st == 200, str(st))
        st, _ = call("/api/sessions", token=token)
        check("吊销后立即失效", st == 401, str(st))

    print("[7] UDP 局域网发现")
    disc = udp_probe()
    check("收到应答", disc.get("zcm") == 2, str(disc)[:160])
    if disc.get("zcm") == 2:
        check("设备名一致", disc.get("name") == info.get("deviceName"))

    print("\n结果：" + ("全部通过" if ok else "有失败项"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
