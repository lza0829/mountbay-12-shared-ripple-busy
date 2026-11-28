#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""传播涟漪拒卸 · 对端投影自动化核证（assert_peer_proj）。

逐条跑 fixtures/12-shared-ripple-busy 下两臂夹具并断言：
- clear_same_tx/ 对端忙点联查同行清投影臂：拒则本端水位不动、拒文案稳定同源；
  成则两端同票清理、投影长度对拍同减；清忙与卸交错失败闭。
- ripple_gap/ 对端对齐缺口行冻结臂：卸意图同票插缺口行（peer_ns/busy_id/
  frozen_claim 一字不差）并冻结双灯；抹缺口再读投影必出 RIPPLE_LIE 差异键。

用法：
  python3 assert_peer_proj.py [--base http://127.0.0.1:12200] [夹具.json ...]
不带参数时跑 clear_same_tx/ 与 ripple_gap/ 下全部夹具；每个夹具前调 /演示/重置 隔离。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:12200"


class 夹具失败(AssertionError):
    pass


def 请求(方法: str, 路径: str, 体=None, 查=None, 望=200):
    """发请求；望=None 时不验状态码。返回 (状态码, 解析体)。"""
    url = BASE + urllib.parse.quote(路径, safe="/")
    if 查:
        url += "?" + urllib.parse.urlencode(查)
    data = None if 体 is None else json.dumps(体).encode()
    req = urllib.request.Request(
        url, data=data, method=方法, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req) as r:
            码, 文 = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        码, 文 = e.code, e.read().decode()
    if 望 is not None and 码 != 望:
        raise 夹具失败(f"{方法} {路径} 望状态 {望}，实得 {码}：{文[:400]}")
    try:
        return 码, json.loads(文)
    except json.JSONDecodeError:
        return 码, {"_文本": 文}


def 解(v, 存):
    """解析 "$名.字段.下标" 引用；列表/字典递归。"""
    if isinstance(v, str) and v.startswith("$"):
        部 = v[1:].split(".")
        if 部[0] not in 存:
            raise 夹具失败(f"引用未存之名：{v}")
        cur = 存[部[0]]
        for k in 部[1:]:
            cur = cur[int(k)] if isinstance(cur, list) else cur[k]
        return cur
    if isinstance(v, list):
        return [解(x, 存) for x in v]
    if isinstance(v, dict):
        return {k: 解(x, 存) for k, x in v.items()}
    return v


# ---------------------------------------------------------------- 步骤

def 步_入册(st, 存):
    _, r = 请求("POST", "/演示/入册", {"别名": st.get("别名", "夹具名空间"), "类型": "主机"})
    存[st["存为"]] = r


def 步_申请挂载(st, 存):
    _, r = 请求("POST", "/演示/申请挂载", {
        "名空间键": 解(st["名空间"], 存),
        "源路径": st.get("源路径", "/var/demo"),
        "目标路径": st.get("目标路径", "/mnt/demo"),
        "传播": st.get("传播", "private"),
    })
    存[st["存为"]] = r


def 步_设传播(st, 存):
    mid = 解(st["挂载"], 存)
    _, r = 请求("POST", f"/mnt/{mid}/prop", {"传播": st["传播"]}, 望=st.get("望状态", 200))
    if "存为" in st:
        存[st["存为"]] = r


def 步_查投影(st, 存):
    查 = {"源挂载号": 解(st["挂载"], 存), "状态": st.get("状态", "在投")}
    if "对端" in st:
        查["对端名空间键"] = 解(st["对端"], 存)
    _, rows = 请求("GET", "/投影账", 查=查)
    if not rows:
        raise 夹具失败(f"查投影为空：{查}")
    存[st["存为"]] = rows[0]


def 步_占投影忙点(st, 存):
    _, r = 请求("POST", "/演示/占投影忙点", {
        "投影号": 解(st["投影号"], 存), "占用说明": st.get("占用说明", "夹具对端占用"),
    })
    存[st["存为"]] = r


def 步_占忙点(st, 存):
    _, r = 请求("POST", "/演示/占忙点", {"挂载号": 解(st["挂载"], 存)})
    存[st["存为"]] = r


def 步_释放忙点(st, 存):
    请求("POST", f"/busy/{解(st['忙点'], 存)}/release", 望=st.get("望状态", 200))


def 步_卸载(st, 存):
    mid = 解(st["挂载"], 存)
    _, 体 = 请求("POST", f"/mnt/{mid}/umount",
                 查={"臂": st.get("臂", "clear_same_tx")}, 望=st.get("望状态", 200))
    _验拒包(st, 体, 存)
    if "存为" in st:
        存[st["存为"]] = 体


def 步_核销缺口(st, 存):
    if "缺口" in st:
        gid = 解(st["缺口"], 存)
    else:
        _, rows = 请求("GET", "/涟漪缺口", 查={"挂载号": 解(st["挂载"], 存), "状态": "开口"})
        if not rows:
            raise 夹具失败("无开口缺口可核销")
        gid = rows[0]["缺口号"]
    _, 体 = 请求("POST", f"/ripple/gap/{gid}/resolve", 望=st.get("望状态", 200))
    _验拒包(st, 体, 存)
    if "存为" in st:
        存[st["存为"]] = 体


def 步_抹证据(st, 存):
    请求("POST", "/演示/抹证据", {"缺口号": 解(st["缺口"], 存)}, 望=st.get("望状态", 200))


def 步_查缺口(st, 存):
    _, rows = 请求("GET", "/涟漪缺口",
                   查={"挂载号": 解(st["挂载"], 存), "状态": st.get("状态", "开口")})
    if not rows:
        raise 夹具失败("查缺口为空")
    存[st["存为"]] = rows[0]


def _验拒包(st, 体, 存):
    if "望错码" in st and 体.get("错码") != st["望错码"]:
        raise 夹具失败(f"错码 {体.get('错码')!r} ≠ 望 {st['望错码']!r}：{体}")
    for s in 解(st.get("望文案含", []), 存):
        if s not in 体.get("文案", ""):
            raise 夹具失败(f"文案未含 {s!r}：{体.get('文案')!r}")


def 步_核证(st, 存):
    _, v = 请求("GET", f"/ripple/busy/{解(st['挂载'], 存)}")
    for 望k, k in [("望本端态", "本端态"), ("望已卸灯", "已卸灯"),
                   ("望对端已对齐灯", "对端已对齐灯"), ("望对端投影长度", "对端投影长度"),
                   ("望缺口有无", "缺口有无"), ("望valid", "valid")]:
        if 望k in st and v[k] != st[望k]:
            raise 夹具失败(f"核证 {k}={v[k]!r} ≠ 望 {st[望k]!r}：{json.dumps(v, ensure_ascii=False)[:300]}")
    if "望对端忙点数" in st and len(v["对端忙点"]) != st["望对端忙点数"]:
        raise 夹具失败(f"核证对端忙点数={len(v['对端忙点'])} ≠ 望 {st['望对端忙点数']}")
    if "望差异键含" in st and not any(st["望差异键含"] in d for d in v["差异键"]):
        raise 夹具失败(f"核证差异键未含 {st['望差异键含']}：{v['差异键']}")
    if "存为" in st:
        存[st["存为"]] = v


def 步_载界验(st, 存):
    _, v = 请求("GET", "/载界验")
    if "望valid" in st and v["valid"] != st["望valid"]:
        raise 夹具失败(f"载界验 valid={v['valid']} ≠ 望 {st['望valid']}：{v.get('差异键')}")
    键 = v.get("差异键", [])
    if "望差异键含" in st and not any(st["望差异键含"] in d for d in 键):
        raise 夹具失败(f"载界验差异键未含 {st['望差异键含']}：{键}")
    if "望差异键无" in st and any(st["望差异键无"] in d for d in 键):
        raise 夹具失败(f"载界验差异键不应含 {st['望差异键无']}：{键}")


def 步_对拍投影长度(st, 存):
    """两端投影长度对拍：核证视图 ≡ 投影账视图 ≡ 望长度；对端行数同减。"""
    mid = 解(st["挂载"], 存)
    peer = 解(st["对端"], 存)
    望 = int(st["望长度"])
    _, v = 请求("GET", f"/ripple/busy/{mid}")
    _, 账 = 请求("GET", "/投影账", 查={"源挂载号": mid, "状态": "在投"})
    _, 端 = 请求("GET", "/投影账", 查={"源挂载号": mid, "对端名空间键": peer, "状态": "在投"})
    if v["对端投影长度"] != 望 or len(账) != 望:
        raise 夹具失败(f"对拍失败：核证 {v['对端投影长度']} / 账 {len(账)} ≠ 望 {望}")
    if len(端) != (1 if 望 > 0 else 0):
        raise 夹具失败(f"对端 {peer} 在投行数 {len(端)} 与望长度 {望} 不同减")


def 步_断言缺口(st, 存):
    """缺口行字段 peer_ns/busy_id/frozen_claim 与核证键一字不差。"""
    mid = 解(st["挂载"], 存)
    peer = 解(st["对端"], 存)
    忙点 = 解(st["忙点"], 存) if "忙点" in st else ""
    _, v = 请求("GET", f"/ripple/busy/{mid}")
    开口 = [g for g in v["缺口"] if g["状态"] == "开口" and g["peer_ns"] == peer]
    if not 开口:
        raise 夹具失败(f"无开口缺口覆盖对端 {peer}：{v['缺口']}")
    g = 开口[0]
    for k in ("peer_ns", "busy_id", "frozen_claim"):
        if k not in g:
            raise 夹具失败(f"缺口行缺键 {k}（须一字不差）：{sorted(g)}")
    if g["busy_id"] != 忙点:
        raise 夹具失败(f"缺口 busy_id {g['busy_id']!r} ≠ 望 {忙点!r}")
    if g["frozen_claim"] != "已卸灯+对端已对齐灯":
        raise 夹具失败(f"frozen_claim 不符：{g['frozen_claim']!r}")


def 步_拒文案同源(st, 存):
    """clear_same_tx 臂拒文案与核证同源：拒包文案 ≡ 核证最近联查详情。"""
    mid = 解(st["挂载"], 存)
    拒 = 解(st["拒包"], 存)
    if 拒.get("错码") != "RIPPLE_LIE":
        raise 夹具失败(f"拒包错码须 RIPPLE_LIE：{拒}")
    for k in ("peer_ns", "busy_id"):
        if not 拒.get(k) or 拒[k] not in 拒.get("文案", ""):
            raise 夹具失败(f"拒文案未含 {k}={拒.get(k)!r}：{拒.get('文案')!r}")
    _, v = 请求("GET", f"/ripple/busy/{mid}")
    近 = v.get("最近联查") or {}
    if 近.get("详情") != 拒.get("文案"):
        raise 夹具失败(f"拒文案与核证不同源：拒包={拒.get('文案')!r} 核证={近.get('详情')!r}")


def 步_断言相等(st, 存):
    左, 右 = 解(st["左"], 存), 解(st["右"], 存)
    if 左 != 右:
        raise 夹具失败(f"断言相等失败：{左!r} ≠ {右!r}")


def 步_望无令号(st, 存):
    """本刀口禁复用懒卸 lazy-fin- 令号：核证/缺口/投影/审计账证全扫。"""
    mid = 解(st["挂载"], 存)
    令 = st["令号"]
    _, v = 请求("GET", f"/ripple/busy/{mid}")
    _, 缺 = 请求("GET", "/涟漪缺口", 查={"挂载号": mid})
    _, 投 = 请求("GET", "/投影账", 查={"源挂载号": mid})
    _, 审 = 请求("GET", "/涟漪审计", 查={"挂载号": mid})
    blob = json.dumps([v, 缺, 投, 审], ensure_ascii=False)
    if 令 in blob:
        raise 夹具失败(f"禁复用令号 {令!r} 出现于本刀口账证")


def 步_并发清忙卸(st, 存):
    """清忙与卸本端交错失败闭：每轮屏障同放 释放忙点/卸载本挂，
    只许 200/409；水位要么整笔已挂在投=1，要么同票已卸在投=0。"""
    mid = 解(st["挂载"], 存)
    pid = 解(st["投影号"], 存)
    轮数 = int(st.get("轮数", 40))
    成 = 拒 = 0
    for 轮 in range(1, 轮数 + 1):
        _, 闸 = 请求("GET", "/忙点闸")
        for b in 闸:
            if b.get("投影号") == pid and b["状态"] == "占用":
                请求("POST", f"/busy/{b['忙点号']}/release")
        _, b = 请求("POST", "/演示/占投影忙点", {"投影号": pid, "占用说明": f"交错轮{轮}"})
        bid = b["忙点号"]
        果: dict = {}
        栏 = threading.Barrier(2)

        def t释():
            栏.wait()
            果["释"] = 请求("POST", f"/busy/{bid}/release", 望=None)

        def t卸():
            栏.wait()
            果["卸"] = 请求("POST", f"/mnt/{mid}/umount", 望=None)

        ts = [threading.Thread(target=t释), threading.Thread(target=t卸)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        for 名, (码, 体) in 果.items():
            if 码 not in (200, 409):
                raise 夹具失败(f"轮{轮}{名} 状态码 {码} 非失败闭(200/409)：{体}")
        _, v = 请求("GET", f"/ripple/busy/{mid}")
        if v["本端态"] == "已挂":
            拒 += 1
            if v["对端投影长度"] != 1 or not v["valid"]:
                raise 夹具失败(f"轮{轮} 半截卸：已挂水位须整笔在投=1 且 valid：{v}")
        elif v["本端态"] == "已卸":
            成 += 1
            if v["对端投影长度"] != 0 or not v["valid"]:
                raise 夹具失败(f"轮{轮} 同票清理后不得在投：{v}")
            _, 闸2 = 请求("GET", "/忙点闸")
            该 = next((x for x in 闸2 if x["忙点号"] == bid), None)
            if not 该 or 该["状态"] != "已释放":
                raise 夹具失败(f"轮{轮} 卸成而忙点未释，违反同票序：{该}")
            print(f"    轮{轮} 收敛：释{果['释'][0]} 卸{果['卸'][0]}（成{成} 拒{拒}）")
            return
        else:
            raise 夹具失败(f"轮{轮} 同票臂不得出现 {v['本端态']!r}")
    raise 夹具失败(f"{轮数} 轮内同票臂未放行一次（成{成} 拒{拒}）")


步表 = {
    "入册": 步_入册,
    "申请挂载": 步_申请挂载,
    "设传播": 步_设传播,
    "查投影": 步_查投影,
    "占投影忙点": 步_占投影忙点,
    "占忙点": 步_占忙点,
    "释放忙点": 步_释放忙点,
    "卸载": 步_卸载,
    "核销缺口": 步_核销缺口,
    "抹证据": 步_抹证据,
    "查缺口": 步_查缺口,
    "核证": 步_核证,
    "载界验": 步_载界验,
    "对拍投影长度": 步_对拍投影长度,
    "断言缺口": 步_断言缺口,
    "拒文案同源": 步_拒文案同源,
    "断言相等": 步_断言相等,
    "望无令号": 步_望无令号,
    "并发清忙卸": 步_并发清忙卸,
}


def 跑夹具(路径: str) -> None:
    with open(路径, encoding="utf-8") as f:
        夹 = json.load(f)
    print(f"▶ {夹.get('名') or os.path.basename(路径)}")
    请求("POST", "/演示/重置")  # 夹具间隔离
    存: dict = {}
    for i, st in enumerate(夹["步骤"], 1):
        try:
            步表[st["做"]](st, 存)
        except 夹具失败 as e:
            raise 夹具失败(f"步{i}[{st['做']}] {e}") from e
        except KeyError as e:
            raise 夹具失败(f"步{i}[{st['做']}] 缺键 {e}：{st}") from e
    print(f"  ✔ 过（{len(夹['步骤'])} 步）")


def main() -> None:
    global BASE
    ap = argparse.ArgumentParser(description="传播涟漪拒卸 · 对端投影自动化核证")
    ap.add_argument("--base", default=os.environ.get("BASE", BASE))
    ap.add_argument("夹具", nargs="*")
    args = ap.parse_args()
    BASE = args.base.rstrip("/")
    根 = os.path.dirname(os.path.abspath(__file__))
    路径们 = args.夹具 or sorted(
        glob.glob(os.path.join(根, "clear_same_tx", "*.json"))
        + glob.glob(os.path.join(根, "ripple_gap", "*.json"))
    )
    if not 路径们:
        print("无夹具可跑", file=sys.stderr)
        sys.exit(2)
    败 = 0
    for p in 路径们:
        try:
            跑夹具(p)
        except Exception as e:  # noqa: BLE001 - 夹具汇总继续跑
            败 += 1
            print(f"  ✘ {os.path.basename(p)}: {e}")
    print("=" * 46)
    if 败:
        print(f"FAIL {败}/{len(路径们)} 夹具未过")
        sys.exit(1)
    print(f"OK 全部 {len(路径们)} 夹具通过")


if __name__ == "__main__":
    main()
