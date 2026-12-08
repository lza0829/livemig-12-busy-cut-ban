"""忙切功能的 SQLite 接线与应用服务（feature 12 · busy-cut-ban）。

纯裁决逻辑在仓库根的三个空桩模块里：
- ``busy_cut_gate.py``   守切轨（闸门 / 忙拒证 / 认领席 / 对撞）
- ``freeze_busy_mark.py`` 冻忙标
- ``live_busy_col.py``    读现档忙列

本模块把闸门的裁决结果落进现有 SQLite 表（客机档 / 切轨窗 / 认领席）
并新增 ``忙点探针``、``忙拒证``、``忙切事件`` 三表，供 /api/总览 与前端同框可见。
"""

from __future__ import annotations

import json
from typing import Any

from app.db import connect, rows

# 根目录三个纯模块：backend/ 在 sys.path（conftest / python -m pytest / uvicorn cwd 均保证）
from busy_cut_gate import (
    BusyCutGate,
    码_忙点未清,
    码_无证强切,
    码_双窗对撞,
    忙拒前缀,
)
from freeze_busy_mark import 忙, 闲

#: 进程级单例闸门（API 与脚本式调用共用；测试用 重置忙切() 清场）
闸门 = BusyCutGate()


def _补列(con, table: str, col: str, ddl: str) -> None:
    cols = [r["name"] for r in con.execute(f"PRAGMA table_info({table})").fetchall()]
    if col not in cols:
        con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def 确保忙切表(con=None) -> None:
    own = con is None
    if own:
        con = connect()
    try:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS 忙点探针(
              机号 TEXT NOT NULL,
              探针码 TEXT NOT NULL,
              世代 INTEGER NOT NULL DEFAULT 1,
              忙态 TEXT NOT NULL DEFAULT '闲',
              更新时刻 TEXT,
              PRIMARY KEY(机号, 探针码)
            );
            CREATE TABLE IF NOT EXISTS 忙拒证(
              拒切证号 TEXT PRIMARY KEY,
              机号 TEXT NOT NULL,
              探针码 TEXT,
              忙点世代 INTEGER,
              冻号 TEXT,
              态 TEXT NOT NULL DEFAULT '有效',
              原因 TEXT,
              时刻 TEXT
            );
            CREATE TABLE IF NOT EXISTS 忙切事件(
              事件号 INTEGER PRIMARY KEY AUTOINCREMENT,
              时刻 TEXT, 动作 TEXT, 机号 TEXT, 窗号 TEXT, 码 TEXT,
              拒切证号 TEXT, 细节 TEXT
            );
            """
        )
        # 旧库补列（新库 DDL 已在 seed.py 建表时带上）
        _补列(con, "客机档", "探针码", "TEXT")
        _补列(con, "客机档", "忙点世代", "INTEGER DEFAULT 0")
        _补列(con, "客机档", "忙态", "TEXT NOT NULL DEFAULT '闲'")
        _补列(con, "切轨窗", "机号", "TEXT")
        _补列(con, "切轨窗", "原因", "TEXT")
        _补列(con, "切轨窗", "码", "TEXT")
        _补列(con, "切轨窗", "拒切证号", "TEXT")
        _补列(con, "认领席", "机号", "TEXT")
        _补列(con, "认领席", "拒切证号", "TEXT")
        _补列(con, "认领席", "探针码", "TEXT")
        _补列(con, "认领席", "忙点世代", "INTEGER")
        con.commit()
    finally:
        if own:
            con.close()


def _记事件库(con, 动作: str, 机号: str, 判: dict[str, Any] | None = None, 细节: dict | None = None) -> None:
    con.execute(
        "INSERT INTO 忙切事件(时刻,动作,机号,窗号,码,拒切证号,细节) VALUES (datetime('now','localtime'),?,?,?,?,?,?)",
        (动作, 机号, (判 or {}).get("窗号"), (判 or {}).get("码"),
         (判 or {}).get("拒切证号"), json.dumps(细节 or {}, ensure_ascii=False)),
    )


def 播种默认场景() -> dict[str, Any]:
    """seed 口径：把探针码与世代分成两栏，播下「菜在锅里」的初始炒菜局。

    机甲：探针发烫（忙，第 7 代）；机乙：探针在闲（第 3 代）。
    幂等：重复调用不重复发证、不翻转已演进的状态（只补不存在的探针）。
    """
    确保忙切表()
    con = connect()
    try:
        seeds = [
            ("机甲", "探针-机甲-01", 7, 忙),
            ("机乙", "探针-机乙-01", 3, 闲),
        ]
        for 机, 码, 代, 态 in seeds:
            con.execute(
                "INSERT INTO 忙点探针(机号,探针码,世代,忙态,更新时刻) VALUES (?,?,?,?,datetime('now','localtime')) "
                "ON CONFLICT(机号,探针码) DO UPDATE SET 世代=excluded.世代",
                (机, 码, 代, 态),
            )
            con.execute(
                "UPDATE 客机档 SET 探针码=COALESCE(探针码,?), 忙点世代=COALESCE(忙点世代,?), "
                "忙态=COALESCE(忙态,?) WHERE 机号=?",
                (码, 代, 态, 机),
            )
        con.commit()
    finally:
        con.close()
    # 同步进进程闸门（内存拍），让 /api/忙切/态 立刻同框
    for 机, 码, 代, 态 in seeds:
        if 闸门.忙列.读(机) is None:
            闸门.播种忙点(机, 码, 代, 态)
    # 迁程眉：炒菜局的程头（幂等替换同程同机的旧眉）
    闸门.程眉[:] = [c for c in 闸门.程眉 if not (c.get("程号") == "程001" and c.get("机号") == "机甲")]
    闸门.挂程眉({
        "程号": "程001", "机号": "机甲", "环节": "忙点停机拒切",
        "状态": "炒菜中·探针发烫第7代", "探针码": "探针-机甲-01", "忙点世代": 7,
    })
    return {"ok": True, "播种": [{"机号": s[0], "探针码": s[1], "世代": s[2], "忙态": s[3]} for s in seeds]}


def 播种忙点(机号: str, 探针码: str | None = None, 世代: int | None = None, 忙态: str = 忙) -> dict[str, Any]:
    确保忙切表()
    探针码 = 探针码 or f"探针-{机号}-01"
    世代 = int(世代 or 1)
    态 = 归态(忙态)
    con = connect()
    try:
        con.execute(
            "INSERT INTO 忙点探针(机号,探针码,世代,忙态,更新时刻) VALUES (?,?,?,?,datetime('now','localtime')) "
            "ON CONFLICT(机号,探针码) DO UPDATE SET 世代=excluded.世代,忙态=excluded.忙态",
            (机号, 探针码, 世代, 态),
        )
        con.execute(
            "UPDATE 客机档 SET 探针码=?, 忙点世代=?, 忙态=? WHERE 机号=?",
            (探针码, 世代, 态, 机号),
        )
        if con.total_changes == 0:
            con.execute(
                "INSERT OR IGNORE INTO 客机档(机号,名文,内存页估,态,探针码,忙点世代,忙态) VALUES (?,?,?,?,?,?,?)",
                (机号, 机号, 1024, "闲", 探针码, 世代, 态),
            )
        con.commit()
        _记事件库(con, "播种忙点", 机号, 细节={"探针码": 探针码, "世代": 世代, "忙态": 态})
        con.commit()
    finally:
        con.close()
    m = 闸门.播种忙点(机号, 探针码, 世代, 态)
    return {"ok": True, "忙点": m.to_dict()}


def 归态(v: Any) -> str:
    from freeze_busy_mark import 归忙态
    return 归忙态(v, default=闲)


def _持久化判词(判: dict[str, Any]) -> None:
    确保忙切表()
    con = connect()
    try:
        证号 = 判.get("拒切证号")
        if 证号:
            证 = 闸门.证册.取(证号)
            if 证 is not None:
                d = 证.to_dict()
                con.execute(
                    "INSERT OR REPLACE INTO 忙拒证(拒切证号,机号,探针码,忙点世代,冻号,态,原因,时刻) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (d["拒切证号"], d["机号"], d["探针码"], d["忙点世代"], d.get("冻号", ""),
                     d["态"], d.get("原因", ""), d.get("时刻", "")),
                )
        窗号 = 判.get("窗号")
        if 窗号:
            w = 闸门.窗册.取(窗号) or {}
            con.execute(
                "INSERT OR REPLACE INTO 切轨窗(窗号,程号,停机毫秒,态,机号,原因,码,拒切证号) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (窗号, w.get("程号") or 判.get("程号") or "", 0 if not 判.get("ok") else 180,
                 w.get("态") or ("合" if 判.get("ok") else "拒"),
                 判.get("机号", ""), w.get("原因") or 判.get("原因", ""),
                 判.get("码", ""), 证号),
            )
        席号 = 判.get("席号")
        if 席号:
            s = 闸门.席册.取(席号) or {}
            con.execute(
                "INSERT OR REPLACE INTO 认领席(席号,程号,对端卷号,态,机号,拒切证号,探针码,忙点世代) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (席号, s.get("程号", ""), s.get("对端卷号", ""), s.get("态", "待接"),
                 判.get("机号", ""), s.get("拒切证号", 证号 or ""),
                 s.get("探针码", ""), s.get("忙点世代")),
            )
        _记事件库(con, "请求切轨", 判.get("机号", ""), 判)
        con.commit()
    finally:
        con.close()


def 按切(机号: str = "机甲", 程号: str | None = None, 窗号: str | None = None, 强切: bool = False) -> dict[str, Any]:
    确保忙切表()
    判 = 闸门.请求切轨(机号, 程号=程号, 窗号=窗号, 强切=强切)
    _持久化判词(dict(判))
    return dict(判)


def 松忙(机号: str = "机甲") -> dict[str, Any]:
    对 = 闸门.松忙(机号)
    确保忙切表()
    con = connect()
    try:
        con.execute("UPDATE 忙点探针 SET 忙态='闲', 更新时刻=datetime('now','localtime') WHERE 机号=?", (机号,))
        con.execute("UPDATE 客机档 SET 忙态='闲' WHERE 机号=?", (机号,))
        _记事件库(con, "松忙熄灭", 机号, 细节=对.to_dict())
        con.commit()
    finally:
        con.close()
    return {"ok": True, "对拍": 对.to_dict(), "忙拒灯": 闸门.忙拒灯(机号)}


def 抽证(证号: str) -> dict[str, Any]:
    d = 闸门.抽掉拒证(证号)
    确保忙切表()
    con = connect()
    try:
        con.execute("UPDATE 忙拒证 SET 态='抽销' WHERE 拒切证号=?", (证号,))
        _记事件库(con, "抽拒证", d.get("机号") if d else "", 细节={"证号": 证号})
        con.commit()
    finally:
        con.close()
    return {"ok": d is not None, "证": d}


def 打开拒证(证号: str) -> dict[str, Any]:
    return {"ok": True, "证": 闸门.打开拒证(证号)}


def 留半写(机号: str = "机甲") -> dict[str, Any]:
    """演练/前端用：模拟「灶还热着就把进程杀掉」。

    在闸门账上留一张半写拒证（缺探针码/世代残缺）和一张半写认领席
    （席号残缺、态=半写，仍占席），并返回清前体检违规，供界面演示
    「半写若还占认领席就算错」。半写脏行只活在闸门内存账，由 清半写 收口。
    """
    半证 = 闸门.证册.写半写(机号)
    真证 = 闸门.证册.有效证(机号)
    半席 = 闸门.席册.写半写(
        机号=机号, 程号="程001",
        拒切证号=真证.拒切证号 if 真证 else None,
    )
    确保忙切表()
    con = connect()
    try:
        _记事件库(con, "留半写(演练)", 机号,
                  细节={"半证": 半证.拒切证号, "半席态": 半席.get("态"), "占席键": 闸门.席册.占席号()[-1]})
        con.commit()
    finally:
        con.close()
    return {"ok": True, "半证": 半证.to_dict(), "半席": 半席, "体检": 闸门.体检()}


def 清半写() -> dict[str, Any]:
    报 = 闸门.清半写()
    确保忙切表()
    con = connect()
    try:
        # 清库内半写证与残缺证
        con.execute("DELETE FROM 忙拒证 WHERE 态='半写' OR 探针码 IS NULL OR 探针码='' OR 忙点世代=0")
        # 清库内半写席、无有效证挂链的待接席
        con.execute("DELETE FROM 认领席 WHERE 态='半写' OR 席号 LIKE '席半%' OR 席号 IS NULL OR 席号=''")
        con.execute(
            "DELETE FROM 认领席 WHERE 态='待接' AND ("
            "拒切证号 IS NULL OR 拒切证号='' OR "
            "拒切证号 NOT IN (SELECT 拒切证号 FROM 忙拒证 WHERE 态='有效'))"
        )
        _记事件库(con, "清半写收口", "", 细节=报)
        con.commit()
        left = rows(con, "SELECT * FROM 认领席 ORDER BY 席号")
    finally:
        con.close()
    return {**报, "库内认领席": left}


def 双窗对撞(机号: str = "机甲", 轮数: int = 5, 交错半写: bool = True) -> dict[str, Any]:
    报 = 闸门.双窗对撞演练(机号, 轮数=int(轮数), 交错半写=交错半写)
    确保忙切表()
    con = connect()
    try:
        _记事件库(con, "双窗对撞", 机号, 细节={"通过": 报["通过"], "轮数": 报["轮数"]})
        con.commit()
    finally:
        con.close()
    return 报


def 忙切快照() -> dict[str, Any]:
    """五面同框快照（闸门内存 + 库内余量）。"""
    确保忙切表()
    snap = 闸门.五面()
    con = connect()
    try:
        snap["库_忙点探针"] = rows(con, "SELECT * FROM 忙点探针 ORDER BY 机号")
        snap["库_忙拒证"] = rows(con, "SELECT * FROM 忙拒证 ORDER BY 拒切证号")
        snap["库_忙切事件"] = rows(con, "SELECT * FROM 忙切事件 ORDER BY 事件号 DESC LIMIT 50")
        con.close()
    finally:
        pass
    return snap


def 重置忙切() -> dict[str, Any]:
    """测试/演练前清场：闸门内存册 + 功能三表 + 补列的功能字段行不动主链表。"""
    闸门.证册.清空()
    闸门.冻册.清空()
    闸门.席册.清空()
    闸门.窗册.清空()
    闸门.事件.clear()
    闸门.程眉.clear()
    闸门._切权.clear()  # noqa: SLF001
    闸门._拒切过.clear()  # noqa: SLF001
    # 忙列内存清空（回落到 DB 读）
    闸门.忙列._内存.clear()  # noqa: SLF001
    确保忙切表()
    con = connect()
    try:
        for t in ("忙切事件", "忙拒证", "忙点探针"):
            con.execute(f"DELETE FROM {t}")
        # 功能写入过的切轨窗/认领席：只清带忙切码或功能链的行，保留主链数据
        con.execute("DELETE FROM 切轨窗 WHERE 码 IS NOT NULL OR 原因 LIKE '忙拒%' OR 窗号 LIKE '窗A%' OR 窗号 LIKE '窗B%' OR 窗号 LIKE '窗红%'")
        con.execute("DELETE FROM 认领席 WHERE 拒切证号 IS NOT NULL OR 态='半写' OR 席号 LIKE '席半%'")
        con.execute("UPDATE 客机档 SET 探针码=NULL, 忙点世代=0, 忙态='闲' WHERE 忙态='忙' OR 探针码 IS NOT NULL")
        con.commit()
        con.close()
    finally:
        pass
    return {"ok": True, "重置": "忙切面已清"}


def 忙拒错码前缀() -> str:
    return 忙拒前缀


def 错码表() -> dict[str, str]:
    return {
        "忙点未清": 码_忙点未清,
        "无证强切": 码_无证强切,
        "双窗对撞": 码_双窗对撞,
    }
