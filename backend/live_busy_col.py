"""读现档忙列 · live_busy_col

「客机档忙列」是客机名册里当前的忙点活值。本模块只读这一拍现档，
不做冻结（冻结归 :mod:`freeze_busy_mark`），也不做切轨裁决（归
:mod:`busy_cut_gate`）。

支持四种源：
1. ``None``            —— 延迟走 ``app.db.connect()`` 读 SQLite（需在 backend 路径下）；
2. ``dict``            —— ``{机号: 行dict}`` 或单行 dict（含机号键）；
3. ``list/tuple``      —— 行序列（dict / sqlite3.Row / 对象均可）；
4. ``sqlite3.Connection`` 或可调用 ``(机号) -> 行``。

行内列名兼容：``忙态 / 忙列 / 忙否 / 忙 / busy / is_busy / hot``，
探针码 ``探针码 / 探针 / probe_code``，世代 ``世代 / 忙点世代 / generation``。
"""

from __future__ import annotations

import sqlite3
from typing import Any, Callable

from freeze_busy_mark import 忙标, 归忙态, 取任意, 闲, 忙

__all__ = [
    "LiveBusyCol",
    "现档忙列",
    "读现档忙列",
    "read_live_busy_col",
    "忙列取标",
]

_机号键 = ("机号", "机器号", "机号?", "machine", "machine_id", "host", "host_id")
_探针键 = ("探针码", "探针", "探针编号", "probe_code", "probe", "probe_id")
_世代键 = ("世代", "忙点世代", "代次", "generation", "gen", "epoch")
_忙态键 = ("忙态", "忙列", "忙否", "是否忙", "忙", "busy", "is_busy", "busy_flag", "hot", "hot_flag")


def 行取机号(row: Any) -> str | None:
    v = 取任意(row, _机号键)
    return None if v is None else str(v)


def 行取忙标(row: Any, 机号: str | None = None) -> 忙标:
    """把一行客机档/忙点档记录抽成 :class:`忙标`（探针码与世代两栏都带走）。"""
    机 = 机号 or 行取机号(row) or ""
    探针 = 取任意(row, _探针键, default="")
    世代 = 取任意(row, _世代键, default=1)
    忙值 = 取任意(row, _忙态键, default=None)
    if 忙值 is None:
        # 兜底：有些旧档把忙/闲拧在「态」里（闲/迁中/已切）。
        态 = 取任意(row, ("态", "状态", "state"), default=None)
        if 态 is not None:
            s = str(态).strip()
            if s in ("忙", "发烫", "在用"):
                忙值 = 忙
            elif s in ("闲", "空闲"):
                忙值 = 闲
            # 迁中/已切 等切态不是忙点真值，保持 None → 归一默认闲由调用方按场景处理
    return 忙标(机号=str(机), 探针码=str(探针 or ""), 世代=int(世代 or 1), 忙态=归忙态(忙值, default=闲))


def 读现档忙列(源: Any, 机号: str) -> 忙标 | None:
    """函数式入口：从任意源读某机号当前忙标。"""
    return 现档忙列(源).读(机号)


read_live_busy_col = 读现档忙列


class 现档忙列:
    """现档忙列读取器（线程安全只读；内存源的写入由 :meth:`置忙` 提供）。"""

    def __init__(self, 源: Any = None) -> None:
        self._源 = 源
        self._内存: dict[str, dict[str, Any]] = {}
        self._调用: Callable[[str], Any] | None = None
        self._con: sqlite3.Connection | None = None
        if 源 is None:
            # 延迟导入 app.db，保证纯模块在没有 app 包时也能被测试导入
            try:
                from app.db import connect as _connect  # type: ignore

                self._连接工厂 = _connect
            except Exception:
                self._连接工厂 = None
        elif isinstance(源, sqlite3.Connection):
            self._con = 源
        elif callable(源):
            self._调用 = 源
        elif isinstance(源, dict):
            # {机号: 行} 映射；若 dict 本身是一行（含机号键），也收进内存
            if any(k in 源 for k in _机号键):
                机 = 行取机号(源)
                if 机:
                    self._内存[机] = dict(源)
            else:
                for k, v in 源.items():
                    if isinstance(v, dict):
                        self._内存[str(k)] = v
                    else:
                        # {机号: 忙态值} 这种简表
                        self._内存[str(k)] = {"机号": str(k), "忙态": v}
        elif isinstance(源, (list, tuple)):
            for row in 源:
                self.加行(row)
        else:
            # 未知源：尝试当作可迭代行序列
            try:
                for row in 源:  # type: ignore[union-attr]
                    self.加行(row)
            except TypeError:
                raise TypeError(f"无法识别的现档忙列源: {type(源)!r}")

    # -- 内存源维护 ---------------------------------------------------------
    def 加行(self, row: Any) -> str | None:
        机 = 行取机号(row)
        if 机 is None:
            return None
        if isinstance(row, dict):
            self._内存[机] = dict(row)
        else:
            # sqlite3.Row / 对象：转 dict
            try:
                self._内存[机] = dict(row)  # type: ignore[arg-type]
            except Exception:
                d = {k: getattr(row, k) for k in dir(row) if not k.startswith("_")}
                self._内存[机] = d
        return 机

    def 置忙(
        self,
        机号: str,
        忙: Any = True,
        *,
        探针码: str | None = None,
        世代: int | None = None,
    ) -> 忙标:
        """写内存现档忙列（演练/测试用；SQLite 源请走 app 服务）。

        不传探针码/世代时沿用旧行的两栏；新行给默认值。
        """
        row = dict(self._内存.get(机号, {}))
        row["机号"] = 机号
        row["忙态"] = 忙 if isinstance(忙, str) else (忙 if 忙 else 闲)
        if 探针码 is not None:
            row["探针码"] = 探针码
        elif "探针码" not in row:
            row["探针码"] = f"探针-{机号}"
        if 世代 is not None:
            row["世代"] = int(世代)
        elif "世代" not in row:
            row["世代"] = 1
        self._内存[机号] = row
        return 行取忙标(row, 机号)

    def 写闲(self, 机号: str, *, 探针码: str | None = None, 世代: int | None = None) -> 忙标:
        return self.置忙(机号, 闲, 探针码=探针码, 世代=世代)

    # -- 读取 ---------------------------------------------------------------
    def _从库读(self, 机号: str) -> 忙标 | None:
        con = self._con
        own = False
        if con is None and getattr(self, "_连接工厂", None) is not None:
            try:
                con = self._连接工厂()
                own = True
            except Exception:
                return None
        if con is None:
            return None
        try:
            # 优先专用忙点档（探针码/世代/忙态 两栏分明）
            try:
                r = con.execute(
                    "SELECT * FROM 忙点探针 WHERE 机号=? ORDER BY 世代 DESC LIMIT 1", (机号,)
                ).fetchone()
                if r is not None:
                    return 行取忙标(dict(r), 机号)
            except sqlite3.Error:
                pass
            # 回退：客机档的忙列（可能是 ALTER 补列后的 忙态/探针码/忙点世代）
            try:
                r = con.execute("SELECT * FROM 客机档 WHERE 机号=?", (机号,)).fetchone()
                if r is not None:
                    return 行取忙标(dict(r), 机号)
            except sqlite3.Error:
                return None
            return None
        finally:
            if own:
                con.close()

    def 读行(self, 机号: str) -> dict[str, Any] | None:
        if 机号 in self._内存:
            return dict(self._内存[机号])
        if self._调用 is not None:
            row = self._调用(机号)
            return dict(row) if isinstance(row, dict) else row
        if self._con is not None or getattr(self, "_连接工厂", None) is not None:
            m = self._从库读(机号)
            return m.to_dict() if m is not None else None
        return None

    def 读(self, 机号: str) -> 忙标 | None:
        if 机号 in self._内存:
            return 行取忙标(self._内存[机号], 机号)
        if self._调用 is not None:
            row = self._调用(机号)
            return 行取忙标(row, 机号) if row is not None else None
        if self._con is not None or getattr(self, "_连接工厂", None) is not None:
            return self._从库读(机号)
        return None

    def read(self, 机号: str) -> 忙标 | None:
        return self.读(机号)

    def 读全部(self) -> dict[str, 忙标]:
        out: dict[str, 忙标] = {}
        for 机, row in self._内存.items():
            out[机] = 行取忙标(row, 机)
        if self._con is not None or getattr(self, "_连接工厂", None) is not None:
            con = self._con
            own = False
            if con is None:
                try:
                    con = self._连接工厂()  # type: ignore[attr-defined]
                    own = True
                except Exception:
                    con = None
            if con is not None:
                try:
                    try:
                        rs = con.execute("SELECT * FROM 忙点探针").fetchall()
                        for r in rs:
                            m = 行取忙标(dict(r))
                            out[m.机号] = m
                    except sqlite3.Error:
                        rs = con.execute("SELECT * FROM 客机档").fetchall()
                        for r in rs:
                            m = 行取忙标(dict(r))
                            out[m.机号] = m
                finally:
                    if own:
                        con.close()
        if self._调用 is not None:
            # 调用式源无法枚举，跳过
            pass
        return out

    def 全部(self) -> list[忙标]:
        return list(self.读全部().values())

    def __contains__(self, 机号: object) -> bool:
        return self.读(str(机号)) is not None


# 英文别名
LiveBusyCol = 现档忙列
忙列取标 = 行取忙标
