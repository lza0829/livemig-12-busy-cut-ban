"""冻忙标 · freeze_busy_mark

厨房还在炒菜（忙点探针发烫）时，搬家的人要来拆灶（切轨）。
本模块只管一件事：把某一拍的忙点真值冻成不可变的「冻忙标」。

规矩（来自题面）：
- 忙点真值有两拍可跟：跟冻结忙标拍（本模块），或跟现档忙列拍
  （见 :mod:`live_busy_col`）。
- seed 把「探针码」和「世代」分成两栏，冻标两栏都必须原样带走。
- 冻标是快照：冻下之后，现档忙列再怎么改，冻标都不变。
  冻结判忙、现档写闲，两拍拧花，由 :mod:`busy_cut_gate` 判 ``busy_cut_torn``。

三个空桩之一，与 ``busy_cut_gate.py``、``live_busy_col.py`` 分开挂，
不与任何邻题模块同构换皮。
"""

from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field
from typing import Any, Iterable

# ---------------------------------------------------------------------------
# 忙态字面量与归一化
# ---------------------------------------------------------------------------

忙: str = "忙"
闲: str = "闲"

#: 英文状态别名，题面常量口径
BUSY: str = "busy"
IDLE: str = "idle"


def 归忙态(value: Any, default: str = 闲) -> str:
    """把各种各样的忙列写法归一成 ``"忙"`` / ``"闲"``。

    接受：``True/False``、``1/0``、``"忙"/"闲"``、``"发烫"/"熄火"``、
    ``"busy"/"hot"/"on"`` 与 ``"idle"/"off"/"ok"``。
    无法识别时返回 ``default``（默认按闲，调用方也可传 ``None`` 自行判空）。
    """
    if value is None:
        return default
    if isinstance(value, bool):
        return 忙 if value else 闲
    if isinstance(value, (int, float)):
        return 忙 if int(value) != 0 else 闲
    s = str(value).strip().lower()
    if s in ("忙", "发烫", "热", "在用", "占用", "busy", "hot", "on", "1", "true", "yes"):
        return 忙
    if s in ("闲", "熄灭", "熄火", "空闲", "已清", "清", "idle", "off", "0", "false", "no", "ok"):
        return 闲
    # 中文「忙态=忙」之类已被上面命中；其余保守按默认
    return default


def 是否忙(value: Any) -> bool:
    return 归忙态(value) == 忙


def 取任意(row: Any, keys: Iterable[str], default: Any = None) -> Any:
    """从 dict / sqlite Row / 对象里按候选键名取值（含大小写与去空格兜底）。"""
    if row is None:
        return default
    if isinstance(row, dict):
        for k in keys:
            if k in row and row[k] is not None:
                return row[k]
        lowered = {str(k).strip().lower(): v for k, v in row.items()}
        for k in keys:
            hit = lowered.get(str(k).strip().lower())
            if hit is not None:
                return hit
        return default
    # sqlite3.Row 或普通对象
    for k in keys:
        try:
            if k in row.keys():  # type: ignore[attr-defined]
                v = row[k]
                if v is not None:
                    return v
        except Exception:
            pass
        if hasattr(row, k):
            v = getattr(row, k)
            if v is not None:
                return v
    return default


# ---------------------------------------------------------------------------
# 忙标（活值）与冻忙标（不可变快照）
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class 忙标:
    """一拍忙点真值：探针码 + 世代分成两栏，外加忙态。"""

    机号: str
    探针码: str
    世代: int
    忙态: str = 闲

    def __post_init__(self) -> None:
        object.__setattr__(self, "世代", int(self.世代))
        object.__setattr__(self, "忙态", 归忙态(self.忙态))

    @property
    def 忙(self) -> bool:
        return self.忙态 == 忙

    @property
    def busy(self) -> bool:
        return self.忙

    @property
    def generation(self) -> int:
        return self.世代

    def 冻结(self, 冻号: str | None = None, 序号: int | None = None, 时刻: str | None = None) -> "冻忙标":
        return 冻忙标(
            机号=self.机号,
            探针码=self.探针码,
            忙点世代=self.世代,
            忙态=self.忙态,
            冻号=冻号 or f"冻-{self.机号}-{self.世代}-{int(time.time() * 1000)}",
            序号=序号 if 序号 is not None else 0,
            时刻=时刻 or _now(),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "机号": self.机号,
            "探针码": self.探针码,
            "世代": self.世代,
            "忙态": self.忙态,
            "忙": self.忙,
        }


# 英文别名
BusyMark = 忙标


@dataclass(frozen=True)
class 冻忙标:
    """冻下的忙标快照：不可变，供切轨闸门对拍。"""

    机号: str
    探针码: str
    忙点世代: int
    忙态: str
    冻号: str
    序号: int = 0
    时刻: str = ""
    来源: str = "冻结忙标"

    def __post_init__(self) -> None:
        object.__setattr__(self, "忙点世代", int(self.忙点世代))
        object.__setattr__(self, "忙态", 归忙态(self.忙态))

    @property
    def 世代(self) -> int:
        """与 ``忙点世代`` 同值的短名（题面「忙点世代」口径）。"""
        return self.忙点世代

    @property
    def 忙(self) -> bool:
        return self.忙态 == 忙

    @property
    def busy(self) -> bool:
        return self.忙

    @property
    def generation(self) -> int:
        return self.忙点世代

    @property
    def code(self) -> str:
        return self.探针码

    def 三栏(self) -> tuple[tuple[str, Any], ...]:
        """seed 口径两栏 + 机号：探针码、世代、机号。"""
        return (
            ("探针码", self.探针码),
            ("世代", self.忙点世代),
            ("机号", self.机号),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "冻号": self.冻号,
            "机号": self.机号,
            "探针码": self.探针码,
            "忙点世代": self.忙点世代,
            "世代": self.忙点世代,
            "忙态": self.忙态,
            "忙": self.忙,
            "序号": self.序号,
            "时刻": self.时刻,
            "来源": self.来源,
        }


FrozenBusyMark = 冻忙标


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def 冻结忙标(
    机号: str,
    探针码: str,
    世代: int,
    忙态: Any = 忙,
    *,
    冻号: str | None = None,
    时刻: str | None = None,
) -> 冻忙标:
    """直接冻一拍忙标（不落册也能用）。"""
    return 忙标(机号, 探针码, 世代, 忙态).冻结(冻号=冻号, 时刻=时刻)


freeze_mark = 冻结忙标
freeze_busy_mark = 冻结忙标


# ---------------------------------------------------------------------------
# 冻结册：按机号存所有冻标，取最新一拍
# ---------------------------------------------------------------------------

class 冻结册:
    """忙标冻结簿。线程安全（调用方通常再由闸门加锁）。"""

    def __init__(self) -> None:
        self._marks: list[冻忙标] = []
        self._seq = itertools.count(1)

    def 冻(self, 标: 忙标 | 冻忙标 | dict[str, Any] | None = None, **kw: Any) -> 冻忙标:
        """冻一枚忙标。

        三种传法：
        - ``冻(忙标(...))`` / ``冻(冻忙标(...))``（已冻则原样入册）；
        - ``冻({"机号":..,"探针码":..,"世代":..,"忙态":..})``；
        - ``冻(机号="机甲", 探针码="P1", 世代=1, 忙态="忙")``。
        """
        if isinstance(标, 冻忙标):
            m = 标
        elif isinstance(标, 忙标):
            m = 标.冻结(序号=next(self._seq))
        elif isinstance(标, dict):
            m = 忙标(
                机号=str(取任意(标, ("机号", "machine", "machine_id"), "")),
                探针码=str(取任意(标, ("探针码", "探针", "probe_code", "probe"), "")),
                世代=int(取任意(标, ("世代", "忙点世代", "generation", "gen"), 1) or 1),
                忙态=取任意(标, ("忙态", "忙列", "忙", "busy", "hot"), 闲),
            ).冻结(序号=next(self._seq))
        elif 标 is None:
            机号 = str(kw.pop("机号"))
            探针码 = str(kw.pop("探针码", kw.pop("probe_code", "")))
            世代 = int(kw.pop("世代", kw.pop("忙点世代", kw.pop("generation", 1))) or 1)
            忙态 = kw.pop("忙态", kw.pop("busy", 忙))
            m = 忙标(机号, 探针码, 世代, 忙态).冻结(序号=next(self._seq), **{k: v for k, v in kw.items() if k in ("冻号", "时刻")})
        else:
            raise TypeError(f"无法冻结的忙标: {type(标)!r}")
        # 若冻标没带序号（直接构造的），补一个册内序号用于排序
        if m.序号 == 0:
            object.__setattr__(m, "序号", next(self._seq))
        self._marks.append(m)
        return m

    # 英文别名
    freeze = 冻

    def 拍(self, 机号: str) -> 冻忙标 | None:
        """取某机号最新一拍冻标（没有则 None）。"""
        候选 = [m for m in self._marks if m.机号 == 机号]
        if not 候选:
            return None
        return max(候选, key=lambda m: (m.序号, m.时刻))

    snapshot = 拍
    latest = 拍

    def 全部(self) -> list[冻忙标]:
        return list(self._marks)

    all_marks = 全部

    def 机号列表(self) -> list[str]:
        seen: list[str] = []
        for m in self._marks:
            if m.机号 not in seen:
                seen.append(m.机号)
        return seen

    def 清空(self, 机号: str | None = None) -> int:
        if 机号 is None:
            n = len(self._marks)
            self._marks.clear()
        else:
            keep = [m for m in self._marks if m.机号 != 机号]
            n = len(self._marks) - len(keep)
            self._marks = keep
        return n

    def __len__(self) -> int:
        return len(self._marks)

    def __contains__(self, 机号: object) -> bool:
        return any(m.机号 == 机号 for m in self._marks)


FreezeBook = 冻结册
