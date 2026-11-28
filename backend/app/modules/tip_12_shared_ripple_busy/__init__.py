# -*- coding: utf-8 -*-
"""刀口十二：传播涟漪拒卸（shared ripple busy）。

病灶：对端忙点未清，本端卸灯先绿，对端投影还能命中本挂 —— 涟漪假成功（RIPPLE_LIE）。

定死正确性：本端卸载宣称一旦对外生效，禁止「本端已卸」与「对端投影仍命中本挂」
长期分叉且无对齐证据；收口完成前任何已卸宣称必须能核回忙点联查或缺口证据。

对齐证据只落一条物化（两臂互斥，拼装半截即破）：

- clear_same_tx 对端忙点联查同行清投影臂：卸本端时同事务联查对端忙点并同票摘除
  对端投影；忙点仍在或投影未摘则整拒，本端水位不动，拒包写入 peer_ns 与 busy_id。
- ripple_gap 对端对齐缺口行冻结臂：先写本端卸意图，同票插入对齐缺口行
  （peer_ns / busy_id / frozen_claim），冻住已卸灯与对端已对齐灯；
  缺口核销前禁止宣称卸成功。

硬约束：卸载写与对端投影、忙点联查交错失败闭（BEGIN IMMEDIATE 抢锁，锁冲突即 409）；
对端仍占 busy 时本端卸提交失败闭；半截卸整笔回到卸前已挂水位；禁止只改本端状态文案；
邻名空间忙点号禁止串用（联查只认本挂在投投影上的忙点）；本刀口禁复用懒卸
lazy-fin- 令号（本刀口令号前缀：proj- / gap- / raud-）。
"""
from __future__ import annotations

import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.db import 连接

错码 = "RIPPLE_LIE"
冻结宣称 = "已卸灯+对端已对齐灯"
臂_同票 = "clear_same_tx"
臂_缺口 = "ripple_gap"

建表 = """
CREATE TABLE IF NOT EXISTS 投影账 (
  投影号 TEXT PRIMARY KEY,
  源挂载号 TEXT NOT NULL,
  对端名空间键 TEXT NOT NULL,
  状态 TEXT NOT NULL DEFAULT '在投',
  挂投时 TEXT NOT NULL,
  摘投时 TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS 投影在投唯一
  ON 投影账(源挂载号, 对端名空间键) WHERE 状态='在投';
CREATE TABLE IF NOT EXISTS 涟漪缺口账 (
  缺口号 TEXT PRIMARY KEY,
  挂载号 TEXT NOT NULL,
  peer_ns TEXT NOT NULL,
  busy_id TEXT NOT NULL DEFAULT '',
  frozen_claim TEXT NOT NULL,
  状态 TEXT NOT NULL DEFAULT '开口',
  开口时 TEXT NOT NULL,
  核销时 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 涟漪审计 (
  审计号 TEXT PRIMARY KEY,
  挂载号 TEXT NOT NULL,
  臂 TEXT NOT NULL,
  动作 TEXT NOT NULL,
  peer_ns TEXT NOT NULL DEFAULT '',
  busy_id TEXT NOT NULL DEFAULT '',
  错码 TEXT NOT NULL DEFAULT '',
  详情 TEXT NOT NULL DEFAULT '',
  记录时 TEXT NOT NULL
);
"""


def 迁移(c: sqlite3.Connection) -> None:
    """建表 + 忙点闸补投影号列（邻名空间忙点号经投影号归位，禁止串用）。"""
    c.executescript(建表)
    列 = {r["name"] for r in c.execute("PRAGMA table_info(忙点闸)").fetchall()}
    if "投影号" not in 列:
        c.execute("ALTER TABLE 忙点闸 ADD COLUMN 投影号 TEXT NOT NULL DEFAULT ''")


def 此刻() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 行(r) -> dict:
    return dict(r) if r is not None else {}


@contextmanager
def 写事务():
    """BEGIN IMMEDIATE：联查与卸载写同票；锁冲突向上抛 OperationalError 失败闭。"""
    c = 连接()
    try:
        c.isolation_level = None
        c.execute("BEGIN IMMEDIATE")
        yield c
        c.execute("COMMIT")
    except BaseException:
        try:
            c.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        c.close()


@contextmanager
def 读事务():
    c = 连接()
    try:
        yield c
    finally:
        c.close()


def 拒文案(peer_ns: str, busy_id: str) -> str:
    """稳定拒文案：含对端键与忙点号；拒包与核证同源（同一函数、同一审计行）。"""
    return f"RIPPLE_LIE 拒卸：对端 {peer_ns} 忙点 {busy_id} 未清，本端水位不动"


def 拒包(挂载号: str, 臂: str, peer_ns: str, busy_id: str, 本端态: str = "已挂") -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content={
            "错码": 错码,
            "文案": 拒文案(peer_ns, busy_id),
            "挂载号": 挂载号,
            "臂": 臂,
            "peer_ns": peer_ns,
            "busy_id": busy_id,
            "本端态": 本端态,
        },
    )


def 记审计(c, 挂载号: str, 臂: str, 动作: str, peer_ns: str = "", busy_id: str = "",
          错码值: str = "", 详情: str = "") -> None:
    c.execute(
        """INSERT INTO 涟漪审计(审计号,挂载号,臂,动作,peer_ns,busy_id,错码,详情,记录时)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        ("raud-" + uuid.uuid4().hex[:8], 挂载号, 臂, 动作, peer_ns, busy_id,
         错码值, 详情, 此刻()),
    )


# ---------------------------------------------------------------- 投影账联动

def 挂载补投影(c, 挂载号: str) -> None:
    """为 shared 已挂挂载向所有其它名空间补在投投影（幂等，同票）。"""
    m = c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (挂载号,)).fetchone()
    if not m or m["状态"] != "已挂" or m["传播"] != "shared":
        return
    for p in c.execute(
        "SELECT 名空间键 FROM 名空间册 WHERE 名空间键<>?", (m["名空间键"],)
    ).fetchall():
        在投 = c.execute(
            "SELECT 1 FROM 投影账 WHERE 源挂载号=? AND 对端名空间键=? AND 状态='在投'",
            (挂载号, p["名空间键"]),
        ).fetchone()
        if not 在投:
            c.execute(
                "INSERT INTO 投影账(投影号,源挂载号,对端名空间键,状态,挂投时) VALUES (?,?,?,'在投',?)",
                ("proj-" + uuid.uuid4().hex[:8], 挂载号, p["名空间键"], 此刻()),
            )


def 新名空间补投影(c, 名空间键: str) -> None:
    """新名空间入册：所有 shared 已挂挂载向其补投影（涟漪扩散）。"""
    for r in c.execute(
        "SELECT 挂载号 FROM 挂载账 WHERE 传播='shared' AND 状态='已挂' AND 名空间键<>?",
        (名空间键,),
    ).fetchall():
        挂载补投影(c, r["挂载号"])


def 联查对端忙点(c, 挂载号: str) -> list[dict]:
    """对端忙点联查：只认本挂在投投影上的占用忙点（邻名空间忙点号禁止串用）。"""
    return [
        行(r)
        for r in c.execute(
            """SELECT b.忙点号 busy_id, p.对端名空间键 peer_ns, b.投影号,
                      b.占用说明, b.占用时
               FROM 投影账 p JOIN 忙点闸 b ON b.投影号 = p.投影号
               WHERE p.源挂载号=? AND p.状态='在投' AND b.状态='占用'
               ORDER BY b.占用时, b.忙点号""",
            (挂载号,),
        ).fetchall()
    ]


def 设传播(c, 挂载号: str, 新传播: str):
    """传播切换联动：入 shared 同票补投影；离 shared 同票摘投影，对端忙点未清失败闭。"""
    m = c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (挂载号,)).fetchone()
    if not m:
        raise HTTPException(404, "挂载不存在")
    if m["状态"] == "卸意中":
        raise HTTPException(409, "卸意中禁止改传播：对齐缺口未核销")
    if m["状态"] != "已挂":
        raise HTTPException(400, "仅已挂可改传播")
    if 新传播 == m["传播"]:
        return 行(m)
    if m["传播"] == "shared":
        忙 = 联查对端忙点(c, 挂载号)
        if 忙:
            头 = 忙[0]
            记审计(c, 挂载号, 臂_同票, "联查拒切", 头["peer_ns"], 头["busy_id"],
                   错码, 拒文案(头["peer_ns"], 头["busy_id"]))
            return 拒包(挂载号, 臂_同票, 头["peer_ns"], 头["busy_id"])
        c.execute(
            "UPDATE 投影账 SET 状态='已摘', 摘投时=? WHERE 源挂载号=? AND 状态='在投'",
            (此刻(), 挂载号),
        )
    c.execute("UPDATE 挂载账 SET 传播=? WHERE 挂载号=?", (新传播, 挂载号))
    if 新传播 == "shared":
        挂载补投影(c, 挂载号)
    return 行(c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (挂载号,)).fetchone())


# ---------------------------------------------------------------- 两臂卸载

def 共享卸载(c, m: dict, 臂: str):
    """shared 挂载卸载：按臂落对齐证据；返回账行 dict 或 409 拒包。"""
    挂载号 = m["挂载号"]
    本端忙 = c.execute(
        "SELECT COUNT(*) n FROM 忙点闸 WHERE 挂载号=? AND 状态='占用' AND 投影号=''",
        (挂载号,),
    ).fetchone()["n"]
    if 本端忙:
        raise HTTPException(409, f"忙点占用中({本端忙})，拒绝卸载")
    if 臂 == 臂_同票:
        return _臂_同票清投(c, m)
    if 臂 == 臂_缺口:
        return _臂_缺口冻结(c, m)
    raise HTTPException(400, "臂须为 clear_same_tx|ripple_gap")


def _臂_同票清投(c, m: dict):
    """clear_same_tx：联查对端忙点并同票清投影；忙点仍在则整拒，本端水位不动。"""
    挂载号 = m["挂载号"]
    忙 = 联查对端忙点(c, 挂载号)
    if 忙:
        头 = 忙[0]
        记审计(c, 挂载号, 臂_同票, "联查拒卸", 头["peer_ns"], 头["busy_id"],
               错码, 拒文案(头["peer_ns"], 头["busy_id"]))
        return 拒包(挂载号, 臂_同票, 头["peer_ns"], 头["busy_id"])
    在投 = c.execute(
        "SELECT COUNT(*) n FROM 投影账 WHERE 源挂载号=? AND 状态='在投'", (挂载号,)
    ).fetchone()["n"]
    now = 此刻()
    # 同票：摘对端投影 + 本端卸，一笔提交，两端投影长度同减
    c.execute(
        "UPDATE 投影账 SET 状态='已摘', 摘投时=? WHERE 源挂载号=? AND 状态='在投'",
        (now, 挂载号),
    )
    c.execute("UPDATE 挂载账 SET 状态='已卸', 卸载时=? WHERE 挂载号=?", (now, 挂载号))
    记审计(c, 挂载号, 臂_同票, "同票清投",
           详情=f"同票摘对端投影 {在投} 条，本端已卸，两端投影长度同减")
    return 行(c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (挂载号,)).fetchone())


def _臂_缺口冻结(c, m: dict):
    """ripple_gap：先写卸意图，同票插缺口行并冻住已卸灯与对端已对齐灯。"""
    挂载号 = m["挂载号"]
    在投 = c.execute(
        "SELECT * FROM 投影账 WHERE 源挂载号=? AND 状态='在投' ORDER BY 挂投时, 投影号",
        (挂载号,),
    ).fetchall()
    if not 在投:
        now = 此刻()
        c.execute("UPDATE 挂载账 SET 状态='已卸', 卸载时=? WHERE 挂载号=?", (now, 挂载号))
        记审计(c, 挂载号, 臂_缺口, "同票清投", 详情="无在投投影，免缺口直卸")
        return 行(c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (挂载号,)).fetchone())
    忙表 = {}
    for b in 联查对端忙点(c, 挂载号):
        忙表.setdefault(b["投影号"], b)
    now = 此刻()
    c.execute("UPDATE 挂载账 SET 状态='卸意中' WHERE 挂载号=?", (挂载号,))
    缺口们 = []
    for p in 在投:
        gid = "gap-" + uuid.uuid4().hex[:8]
        b = 忙表.get(p["投影号"])
        busy_id = b["busy_id"] if b else ""
        c.execute(
            """INSERT INTO 涟漪缺口账(缺口号,挂载号,peer_ns,busy_id,frozen_claim,状态,开口时)
               VALUES (?,?,?,?,?,'开口',?)""",
            (gid, 挂载号, p["对端名空间键"], busy_id, 冻结宣称, now),
        )
        记审计(c, 挂载号, 臂_缺口, "开缺口", p["对端名空间键"], busy_id,
               详情=f"卸意图登记，冻结{冻结宣称}；缺口核销前禁止宣称卸成功")
        缺口们.append({
            "缺口号": gid, "peer_ns": p["对端名空间键"], "busy_id": busy_id,
            "frozen_claim": 冻结宣称, "状态": "开口",
        })
    return {
        "状态": "卸意中",
        "挂载号": 挂载号,
        "臂": 臂_缺口,
        "缺口": 缺口们,
        "文案": "卸意图已登记并同票冻结已卸灯与对端已对齐灯；缺口核销前禁止宣称卸成功",
    }


def 核销缺口(c, 缺口号: str):
    """核销缺口：对端仍占 busy 失败闭；同票摘投影、销缺口，齐口后本端方落已卸。"""
    g = c.execute("SELECT * FROM 涟漪缺口账 WHERE 缺口号=?", (缺口号,)).fetchone()
    if not g:
        raise HTTPException(404, "缺口不存在")
    if g["状态"] != "开口":
        raise HTTPException(400, "缺口已核销")
    挂载号 = g["挂载号"]
    p = c.execute(
        "SELECT * FROM 投影账 WHERE 源挂载号=? AND 对端名空间键=? AND 状态='在投'",
        (挂载号, g["peer_ns"]),
    ).fetchone()
    if p:
        忙 = [
            行(r)
            for r in c.execute(
                "SELECT 忙点号 busy_id FROM 忙点闸 WHERE 投影号=? AND 状态='占用' "
                "ORDER BY 占用时, 忙点号",
                (p["投影号"],),
            ).fetchall()
        ]
        if 忙:
            头 = 忙[0]
            记审计(c, 挂载号, 臂_缺口, "联查拒核销", g["peer_ns"], 头["busy_id"],
                   错码, 拒文案(g["peer_ns"], 头["busy_id"]))
            return 拒包(挂载号, 臂_缺口, g["peer_ns"], 头["busy_id"], 本端态="卸意中")
        c.execute(
            "UPDATE 投影账 SET 状态='已摘', 摘投时=? WHERE 投影号=?",
            (此刻(), p["投影号"]),
        )
    now = 此刻()
    c.execute("UPDATE 涟漪缺口账 SET 状态='已核销', 核销时=? WHERE 缺口号=?", (now, 缺口号))
    记审计(c, 挂载号, 臂_缺口, "核销缺口", g["peer_ns"], g["busy_id"],
           详情="对端投影已摘，缺口核销")
    余开口 = c.execute(
        "SELECT COUNT(*) n FROM 涟漪缺口账 WHERE 挂载号=? AND 状态='开口'", (挂载号,)
    ).fetchone()["n"]
    余在投 = c.execute(
        "SELECT COUNT(*) n FROM 投影账 WHERE 源挂载号=? AND 状态='在投'", (挂载号,)
    ).fetchone()["n"]
    if 余开口 == 0 and 余在投 == 0:
        c.execute(
            "UPDATE 挂载账 SET 状态='已卸', 卸载时=? WHERE 挂载号=? AND 状态='卸意中'",
            (now, 挂载号),
        )
    return 核证(c, 挂载号)


# ---------------------------------------------------------------- 核证与差异键

def 差异键单挂(m: dict, 在投: list, 开口: list) -> list[str]:
    """RIPPLE_LIE 差异键：已卸仍有在投投影；或卸意中缺对齐缺口证据。"""
    差异 = []
    mid = m["挂载号"]
    if m["状态"] == "已卸" and 在投:
        差异.append(f"RIPPLE_LIE:{mid}:已卸宣称与对端在投投影分叉")
    if m["状态"] == "卸意中":
        覆盖 = {g["peer_ns"] for g in 开口}
        缺证 = sorted(p["对端名空间键"] for p in 在投 if p["对端名空间键"] not in 覆盖)
        if 缺证:
            差异.append(f"RIPPLE_LIE:{mid}:卸意中缺对齐缺口证据({','.join(缺证)})")
    return 差异


def 核证(c, 挂载号: str) -> dict:
    """核证：回本端态、对端忙点、缺口有无、valid；缺口行键 peer_ns/busy_id/frozen_claim 一字不差。"""
    r = c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (挂载号,)).fetchone()
    if not r:
        raise HTTPException(404, "挂载不存在")
    m = 行(r)
    投影 = [
        行(x)
        for x in c.execute(
            "SELECT * FROM 投影账 WHERE 源挂载号=? ORDER BY 挂投时, 投影号", (挂载号,)
        ).fetchall()
    ]
    在投 = [p for p in 投影 if p["状态"] == "在投"]
    缺口 = [
        行(x)
        for x in c.execute(
            "SELECT * FROM 涟漪缺口账 WHERE 挂载号=? ORDER BY 开口时, 缺口号", (挂载号,)
        ).fetchall()
    ]
    开口 = [g for g in 缺口 if g["状态"] == "开口"]
    差异 = 差异键单挂(m, 在投, 开口)
    if m["状态"] == "已卸":
        已卸灯 = "绿"
    elif 开口:
        已卸灯 = "冻结"
    else:
        已卸灯 = "灰"
    if 开口:
        对齐灯 = "冻结"
    elif m["传播"] == "shared" or 投影:
        对齐灯 = "灰" if 在投 else "绿"
    else:
        对齐灯 = "灰"
    最近 = c.execute(
        "SELECT * FROM 涟漪审计 WHERE 挂载号=? ORDER BY rowid DESC LIMIT 1", (挂载号,)
    ).fetchone()
    return {
        "挂载号": 挂载号,
        "本端态": m["状态"],
        "传播": m["传播"],
        "对端投影": 投影,
        "对端投影长度": len(在投),
        "对端忙点": 联查对端忙点(c, 挂载号),
        "缺口": 缺口,
        "缺口有无": bool(开口),
        "已卸灯": 已卸灯,
        "对端已对齐灯": 对齐灯,
        "valid": not 差异,
        "差异键": 差异,
        "最近联查": 行(最近) if 最近 else None,
    }


def 全部差异键(c) -> list[str]:
    out: list[str] = []
    for r in c.execute("SELECT * FROM 挂载账").fetchall():
        m = 行(r)
        在投 = [
            行(x)
            for x in c.execute(
                "SELECT * FROM 投影账 WHERE 源挂载号=? AND 状态='在投'", (m["挂载号"],)
            ).fetchall()
        ]
        开口 = [
            行(x)
            for x in c.execute(
                "SELECT * FROM 涟漪缺口账 WHERE 挂载号=? AND 状态='开口'", (m["挂载号"],)
            ).fetchall()
        ]
        out += 差异键单挂(m, 在投, 开口)
    return sorted(out)


# ---------------------------------------------------------------- 路由

涟漪 = APIRouter()


class 投影忙点入(BaseModel):
    投影号: str
    占用说明: str = "对端演示占用"


class 抹证据入(BaseModel):
    缺口号: str


def _锁失败闭(e: sqlite3.OperationalError) -> HTTPException:
    return HTTPException(409, f"写交错失败闭：{e}")


@涟漪.get("/ripple/busy/{mount_id}")
def 核证接口(mount_id: str):
    with 读事务() as c:
        return 核证(c, mount_id)


@涟漪.get("/投影账")
def 投影列表(源挂载号: str = "", 对端名空间键: str = "", 状态: str = ""):
    sql = "SELECT * FROM 投影账 WHERE 1=1"
    参: list = []
    if 源挂载号:
        sql += " AND 源挂载号=?"; 参.append(源挂载号)
    if 对端名空间键:
        sql += " AND 对端名空间键=?"; 参.append(对端名空间键)
    if 状态:
        sql += " AND 状态=?"; 参.append(状态)
    sql += " ORDER BY 挂投时, 投影号"
    with 读事务() as c:
        return [行(r) for r in c.execute(sql, 参).fetchall()]


@涟漪.get("/涟漪缺口")
def 缺口列表(挂载号: str = "", 状态: str = ""):
    sql = "SELECT * FROM 涟漪缺口账 WHERE 1=1"
    参: list = []
    if 挂载号:
        sql += " AND 挂载号=?"; 参.append(挂载号)
    if 状态:
        sql += " AND 状态=?"; 参.append(状态)
    sql += " ORDER BY 开口时, 缺口号"
    with 读事务() as c:
        return [行(r) for r in c.execute(sql, 参).fetchall()]


@涟漪.get("/涟漪审计")
def 审计列表(挂载号: str = ""):
    sql = "SELECT * FROM 涟漪审计"
    参: list = []
    if 挂载号:
        sql += " WHERE 挂载号=?"; 参.append(挂载号)
    sql += " ORDER BY rowid"
    with 读事务() as c:
        return [行(r) for r in c.execute(sql, 参).fetchall()]


@涟漪.post("/演示/占投影忙点")
def 占投影忙点(body: 投影忙点入):
    try:
        with 写事务() as c:
            p = c.execute("SELECT * FROM 投影账 WHERE 投影号=?", (body.投影号,)).fetchone()
            if not p:
                raise HTTPException(404, "投影不存在")
            if p["状态"] != "在投":
                raise HTTPException(400, "投影已摘，禁止占忙")
            m = c.execute(
                "SELECT 状态 FROM 挂载账 WHERE 挂载号=?", (p["源挂载号"],)
            ).fetchone()
            if not m or m["状态"] == "已卸":
                raise HTTPException(400, "源挂载已卸，禁止占忙")
            bid = "busy-" + uuid.uuid4().hex[:8]
            c.execute(
                "INSERT INTO 忙点闸(忙点号,挂载号,投影号,占用说明,状态,占用时) "
                "VALUES (?,?,?,?,'占用',?)",
                (bid, "", body.投影号, body.占用说明, 此刻()),
            )
            return 行(c.execute("SELECT * FROM 忙点闸 WHERE 忙点号=?", (bid,)).fetchone())
    except sqlite3.OperationalError as e:
        raise _锁失败闭(e)


@涟漪.post("/ripple/gap/{gap_id}/resolve")
def 核销缺口接口(gap_id: str):
    try:
        with 写事务() as c:
            return 核销缺口(c, gap_id)
    except sqlite3.OperationalError as e:
        raise _锁失败闭(e)


@涟漪.post("/演示/重置")
def 演示重置():
    """演示专用：清空演示账（名空间/挂载/忙点/投影/缺口/审计），空桩册不动。"""
    try:
        with 写事务() as c:
            for t in ("涟漪审计", "涟漪缺口账", "投影账", "忙点闸", "挂载账", "名空间册"):
                c.execute(f"DELETE FROM {t}")
            return {"ok": True}
    except sqlite3.OperationalError as e:
        raise _锁失败闭(e)


@涟漪.post("/演示/抹证据")
def 抹证据(body: 抹证据入):
    """演示篡改：抹掉缺口行。此后核证/载界验必须检出 RIPPLE_LIE 分叉。"""
    try:
        with 写事务() as c:
            g = c.execute(
                "SELECT * FROM 涟漪缺口账 WHERE 缺口号=?", (body.缺口号,)
            ).fetchone()
            if not g:
                raise HTTPException(404, "缺口不存在")
            c.execute("DELETE FROM 涟漪缺口账 WHERE 缺口号=?", (body.缺口号,))
            记审计(c, g["挂载号"], 臂_缺口, "抹证据", g["peer_ns"], g["busy_id"],
                   详情=f"缺口行 {body.缺口号} 被抹除（演示篡改），核证将检出分叉")
            return {"ok": True, "已抹": body.缺口号}
    except sqlite3.OperationalError as e:
        raise _锁失败闭(e)
