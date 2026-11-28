#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抢锁脚本 race_busy_umount：清忙与卸本端交错，验证失败闭与整笔水位。

每轮：占一个对端忙点 → 屏障同步两线程同放（释放忙点 / 卸载本挂）→ 核证不变式：
    已挂 ∧ 在投=1（整笔回到卸前已挂水位，可核）
  XOR
    已卸 ∧ 在投=0 ∧ 该轮忙点已释放（同票清理）
任何 5xx、卸意中残留于同票臂、已卸却在投，即判 RIPPLE_LIE 级失败，退出码 1。

用法：python3 race_busy_umount.py [--base http://127.0.0.1:12200] [--rounds 40]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:12200"


def 请求(方法: str, 路径: str, 体=None, 查=None):
    url = BASE + urllib.parse.quote(路径, safe="/")
    if 查:
        url += "?" + urllib.parse.urlencode(查)
    data = None if 体 is None else json.dumps(体).encode()
    req = urllib.request.Request(
        url, data=data, method=方法, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode())
        except Exception:  # noqa: BLE001
            return e.code, {}


def 失败(消息: str) -> None:
    print(f"RACE FAIL {消息}", file=sys.stderr)
    sys.exit(1)


def main() -> None:
    global BASE
    ap = argparse.ArgumentParser(description="清忙与卸本端交错抢锁核证")
    ap.add_argument("--base", default=os.environ.get("BASE", BASE))
    ap.add_argument("--rounds", type=int, default=40)
    args = ap.parse_args()
    BASE = args.base.rstrip("/")

    码, _ = 请求("POST", "/演示/重置")
    if 码 != 200:
        失败(f"重置失败 {码}")
    _, nsA = 请求("POST", "/演示/入册", {"别名": "竞速本端"})
    _, nsB = 请求("POST", "/演示/入册", {"别名": "竞速对端"})
    _, m = 请求("POST", "/演示/申请挂载", {
        "名空间键": nsA["名空间键"], "源路径": "/var/race",
        "目标路径": "/mnt/race", "传播": "shared",
    })
    mid = m["挂载号"]
    _, 投 = 请求("GET", "/投影账", 查={"源挂载号": mid, "状态": "在投"})
    if len(投) != 1:
        失败(f"shared 两端应在投=1，实得 {len(投)}")
    pid = 投[0]["投影号"]

    成 = 拒 = 0
    for 轮 in range(1, args.rounds + 1):
        _, 闸 = 请求("GET", "/忙点闸")
        for b in 闸:
            if b.get("投影号") == pid and b["状态"] == "占用":
                请求("POST", f"/busy/{b['忙点号']}/release")
        _, b = 请求("POST", "/演示/占投影忙点", {"投影号": pid, "占用说明": f"抢锁轮{轮}"})
        bid = b["忙点号"]
        果: dict = {}
        栏 = threading.Barrier(2)

        def t释():
            栏.wait()
            果["释"] = 请求("POST", f"/busy/{bid}/release")

        def t卸():
            栏.wait()
            果["卸"] = 请求("POST", f"/mnt/{mid}/umount")

        ts = [threading.Thread(target=t释), threading.Thread(target=t卸)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        for 名, (码, 体) in 果.items():
            if 码 not in (200, 409):
                失败(f"轮{轮}{名} 状态码 {码} 非失败闭(200/409)：{体}")
        _, v = 请求("GET", f"/ripple/busy/{mid}")
        if v["本端态"] == "已挂":
            拒 += 1
            if v["对端投影长度"] != 1 or not v["valid"]:
                失败(f"轮{轮} 半截卸：已挂水位须整笔在投=1 且 valid：{v}")
        elif v["本端态"] == "已卸":
            成 += 1
            if v["对端投影长度"] != 0 or not v["valid"]:
                失败(f"轮{轮} 已卸却在投，涟漪假成功：{v}")
            _, 闸2 = 请求("GET", "/忙点闸")
            该 = next((x for x in 闸2 if x["忙点号"] == bid), None)
            if not 该 or 该["状态"] != "已释放":
                失败(f"轮{轮} 卸成而忙点未释，违反同票序：{该}")
            break
        else:
            失败(f"轮{轮} 同票臂不得出现 {v['本端态']!r}")
    else:
        失败(f"{args.rounds} 轮内同票臂未放行一次（成{成} 拒{拒}）")

    _, 验 = 请求("GET", "/载界验")
    if not 验["valid"] or any("RIPPLE_LIE" in d for d in 验.get("差异键", [])):
        失败(f"载界验须无 RIPPLE_LIE：{验.get('差异键')}")
    print(f"RACE OK 收敛轮={轮} 成{成} 拒{拒} 挂载={mid} 投影={pid}")


if __name__ == "__main__":
    main()
