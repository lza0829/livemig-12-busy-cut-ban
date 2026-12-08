from __future__ import annotations

import json
from pathlib import Path

from app.db import connect, rows
from app.seed import 预置目录, 初始化库


def _next(con, prefix: str, table: str, col: str) -> str:
    n = con.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"] + 1
    return f"{prefix}{n:03d}"


def 总览() -> dict:
    con = connect()
    out = {
        "客机": rows(con, "SELECT * FROM 客机档 ORDER BY 机号"),
        "迁程": rows(con, "SELECT * FROM 迁程条 ORDER BY 程号"),
        "预拷": rows(con, "SELECT * FROM 预拷流水 ORDER BY 流水号"),
        "脏页": rows(con, "SELECT * FROM 脏页环 ORDER BY 环号"),
        "切轨": rows(con, "SELECT * FROM 切轨窗 ORDER BY 窗号"),
        "认领": rows(con, "SELECT * FROM 认领席 ORDER BY 席号"),
        "页差": rows(con, "SELECT * FROM 页差帘 ORDER BY 帘号"),
        "空桩": [r["名"] for r in rows(con, "SELECT 名 FROM 空桩名录 ORDER BY 名")],
        "迁成核": 迁成核(con),
    }
    con.close()
    # feature 12：忙点停机拒切五面（切轨窗/客机档/认领席/迁程眉/迁成核 + 忙拒证/灯）
    try:
        from app import busy_cut_service as 忙切

        out["忙切"] = 忙切.忙切快照()
    except Exception as exc:  # 扩展接线不得拖垮基础总览
        out["忙切"] = {"ok": False, "err": f"忙切面不可用: {exc}"}
    return out


def 迁成核(con=None) -> dict:
    own = con is None
    if own:
        con = connect()
    程 = rows(con, "SELECT * FROM 迁程条 WHERE 态 IN ('成','认领','切轨','追赶','预拷') ORDER BY 程号 DESC LIMIT 1")
    if not 程:
        程 = rows(con, "SELECT * FROM 迁程条 ORDER BY 程号 DESC LIMIT 1")
    if not 程:
        out = {"通过": False, "原因": "无迁程", "预拷已入": False, "追赶收敛": False, "切轨已合": False, "对端已起": False}
        if own:
            con.close()
        return out
    程号 = 程[0]["程号"]
    预拷已入 = bool(rows(con, "SELECT 1 FROM 预拷流水 WHERE 程号=?", (程号,)))
    环 = rows(con, "SELECT * FROM 脏页环 WHERE 程号=? ORDER BY 迭代 DESC LIMIT 1", (程号,))
    追赶收敛 = bool(环 and 环[0]["收敛"] == "是")
    窗 = rows(con, "SELECT * FROM 切轨窗 WHERE 程号=? ORDER BY 窗号 DESC LIMIT 1", (程号,))
    切轨已合 = bool(窗 and 窗[0]["态"] == "合")
    席 = rows(con, "SELECT * FROM 认领席 WHERE 程号=? ORDER BY 席号 DESC LIMIT 1", (程号,))
    对端已起 = bool(席 and 席[0]["态"] == "起")
    通过 = 预拷已入 and 追赶收敛 and 切轨已合 and 对端已起
    out = {
        "通过": 通过,
        "程号": 程号,
        "预拷已入": 预拷已入,
        "追赶收敛": 追赶收敛,
        "切轨已合": 切轨已合,
        "对端已起": 对端已起,
        "原因": "" if 通过 else "迁程未齐：需预拷→收敛→切轨合→对端起",
    }
    if own:
        con.close()
    return out


def 迁面卸净() -> dict:
    con = connect()
    for t in ("页差帘", "认领席", "切轨窗", "脏页环", "预拷流水", "迁程条", "客机档"):
        con.execute(f"DELETE FROM {t}")
    gen = int(con.execute("SELECT 值 FROM 元 WHERE 键='迁面世代'").fetchone()["值"]) + 1
    con.execute("UPDATE 元 SET 值=? WHERE 键='迁面世代'", (str(gen),))
    con.commit()
    con.close()
    return {"ok": True, "迁面世代": gen}


def 纳入客机() -> dict:
    con = connect()
    if rows(con, "SELECT 1 FROM 客机档 LIMIT 1"):
        con.close()
        return {"ok": True, "msg": "客机已在档"}
    path = 预置目录() / "预置客机.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for g in data:
        con.execute(
            "INSERT INTO 客机档(机号,名文,内存页估,态) VALUES (?,?,?,?)",
            (g["机号"], g["名文"], int(g["内存页估"]), "闲"),
        )
    con.commit()
    con.close()
    return {"ok": True, "纳入": len(data)}


def 开迁程(机号: str = "机甲", 源宿: str = "宿甲", 对端宿: str = "宿乙") -> dict:
    con = connect()
    g = rows(con, "SELECT * FROM 客机档 WHERE 机号=?", (机号,))
    if not g:
        con.close()
        return {"ok": False, "err": "无此客机"}
    if g[0]["态"] == "迁中":
        con.close()
        return {"ok": False, "err": "客机已在迁中"}
    活 = rows(con, "SELECT * FROM 迁程条 WHERE 机号=? AND 态 NOT IN ('成','废')", (机号,))
    if 活:
        con.close()
        return {"ok": False, "err": "同机已有未完迁程"}
    程号 = _next(con, "程", "迁程条", "程号")
    页 = int(g[0]["内存页估"])
    con.execute(
        "INSERT INTO 迁程条(程号,机号,源宿,对端宿,世代,态) VALUES (?,?,?,?,1,?)",
        (程号, 机号, 源宿, 对端宿, "预拷"),
    )
    con.execute("UPDATE 客机档 SET 态='迁中' WHERE 机号=?", (机号,))
    流水号 = _next(con, "流", "预拷流水", "流水号")
    con.execute(
        "INSERT INTO 预拷流水(流水号,程号,轮次,页数,字节估) VALUES (?,?,?,?,?)",
        (流水号, 程号, 1, 页, 页 * 4096),
    )
    con.commit()
    con.close()
    return {"ok": True, "程号": 程号, "流水号": 流水号}


def 追赶一轮(程号: str | None = None) -> dict:
    con = connect()
    if not 程号:
        活 = rows(con, "SELECT * FROM 迁程条 WHERE 态 IN ('预拷','追赶') ORDER BY 程号 DESC LIMIT 1")
        if not 活:
            con.close()
            return {"ok": False, "err": "无追赶中的迁程"}
        程号 = 活[0]["程号"]
    程 = rows(con, "SELECT * FROM 迁程条 WHERE 程号=?", (程号,))
    if not 程 or 程[0]["态"] not in ("预拷", "追赶"):
        con.close()
        return {"ok": False, "err": "迁程不可追赶"}
    预 = rows(con, "SELECT * FROM 预拷流水 WHERE 程号=? ORDER BY 轮次 DESC LIMIT 1", (程号,))
    if not 预:
        con.close()
        return {"ok": False, "err": "无预拷不可追赶"}
    既有 = rows(con, "SELECT * FROM 脏页环 WHERE 程号=? ORDER BY 迭代 DESC LIMIT 1", (程号,))
    迭代 = (既有[0]["迭代"] + 1) if 既有 else 1
    # 收敛：第二轮起脏页压到阈值阈值的 5% 以下（模拟）
    基 = max(1, int(预[0]["页数"]))
    脏 = max(0, 基 // (8 * 迭代))
    收敛 = "是" if 脏 <= max(1, 基 // 64) or 迭代 >= 3 else "否"
    环号 = _next(con, "环", "脏页环", "环号")
    con.execute(
        "INSERT INTO 脏页环(环号,程号,迭代,脏页数,收敛) VALUES (?,?,?,?,?)",
        (环号, 程号, 迭代, 脏, 收敛),
    )
    con.execute("UPDATE 迁程条 SET 态='追赶' WHERE 程号=?", (程号,))
    con.commit()
    con.close()
    return {"ok": True, "环号": 环号, "迭代": 迭代, "脏页数": 脏, "收敛": 收敛}


def 开窗切轨(程号: str | None = None) -> dict:
    con = connect()
    if not 程号:
        活 = rows(con, "SELECT * FROM 迁程条 WHERE 态='追赶' ORDER BY 程号 DESC LIMIT 1")
        if not 活:
            con.close()
            return {"ok": False, "err": "无追赶中迁程"}
        程号 = 活[0]["程号"]
    环 = rows(con, "SELECT * FROM 脏页环 WHERE 程号=? AND 收敛='是' ORDER BY 迭代 DESC LIMIT 1", (程号,))
    if not 环:
        con.close()
        return {"ok": False, "err": "脏页未收敛，拒切轨"}
    窗号 = _next(con, "窗", "切轨窗", "窗号")
    con.execute(
        "INSERT INTO 切轨窗(窗号,程号,停机毫秒,态) VALUES (?,?,?,?)",
        (窗号, 程号, 180, "合"),
    )
    con.execute("UPDATE 迁程条 SET 态='切轨' WHERE 程号=?", (程号,))
    con.execute("UPDATE 客机档 SET 态='已切' WHERE 机号=(SELECT 机号 FROM 迁程条 WHERE 程号=?)", (程号,))
    con.commit()
    con.close()
    return {"ok": True, "窗号": 窗号, "停机毫秒": 180}


def 对端认领起卷(程号: str | None = None) -> dict:
    con = connect()
    if not 程号:
        活 = rows(con, "SELECT * FROM 迁程条 WHERE 态='切轨' ORDER BY 程号 DESC LIMIT 1")
        if not 活:
            con.close()
            return {"ok": False, "err": "无已切轨迁程"}
        程号 = 活[0]["程号"]
    窗 = rows(con, "SELECT * FROM 切轨窗 WHERE 程号=? AND 态='合'", (程号,))
    if not 窗:
        con.close()
        return {"ok": False, "err": "切轨窗未合"}
    程 = rows(con, "SELECT * FROM 迁程条 WHERE 程号=?", (程号,))[0]
    预 = rows(con, "SELECT * FROM 预拷流水 WHERE 程号=? ORDER BY 轮次 DESC LIMIT 1", (程号,))[0]
    环 = rows(con, "SELECT * FROM 脏页环 WHERE 程号=? ORDER BY 迭代 DESC LIMIT 1", (程号,))[0]
    源页 = int(预["页数"])
    对端页 = 源页 - int(环["脏页数"])  # 追赶后对端已齐主体；差数记脏页
    席号 = _next(con, "席", "认领席", "席号")
    卷号 = f"卷-{程['对端宿']}-{程号}"
    con.execute(
        "INSERT INTO 认领席(席号,程号,对端卷号,态) VALUES (?,?,?,?)",
        (席号, 程号, 卷号, "起"),
    )
    帘号 = _next(con, "帘", "页差帘", "帘号")
    con.execute(
        "INSERT INTO 页差帘(帘号,程号,源页账,对端页账,差数) VALUES (?,?,?,?,?)",
        (帘号, 程号, 源页, 对端页, abs(源页 - 对端页)),
    )
    con.execute("UPDATE 迁程条 SET 态='成' WHERE 程号=?", (程号,))
    con.commit()
    核 = 迁成核(con)
    con.close()
    return {"ok": True, "席号": 席号, "对端卷号": 卷号, "帘号": 帘号, "迁成核": 核}


def 零一主链() -> dict:
    迁面卸净()
    纳入客机()
    a = 开迁程()
    if not a.get("ok"):
        return a
    b = 追赶一轮(a["程号"])
    while b.get("ok") and b.get("收敛") != "是":
        b = 追赶一轮(a["程号"])
    c = 开窗切轨(a["程号"])
    if not c.get("ok"):
        return c
    d = 对端认领起卷(a["程号"])
    return {"ok": True, "开迁": a, "追赶": b, "切轨": c, "认领": d, "迁成核": d.get("迁成核")}
