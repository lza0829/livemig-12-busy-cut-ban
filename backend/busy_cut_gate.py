"""忙切闸门 · busy_cut_gate  —— 守切轨（feature 12 · busy-cut-ban）

厨房还在炒菜，搬家的人来拆灶。本模块是切轨前的唯一闸门，把题面的死规矩
落成可执行的裁决：

1. 人还在用就不能切轨；**忙点未清禁止切轨**。忙点真值两拍可跟：
   冻结忙标（``freeze_busy_mark``）或现档忙列（``live_busy_col``）；
   两拍拧花（冻结判忙、现档写闲）即 ``busy_cut_torn``，整笔拦死。
2. 忙点仍烫时按切 → 红，并发一张**忙拒证**，三列按
   ``拒切证号、忙点世代、机号`` 落齐，探针码与世代都带走；
   错码一律 ``忙拒`` 前缀（如 ``忙拒忙点未清``）。
3. 无证却切出，整笔错：该机已有忙拒记录而有效证被抽掉/抽不净，
   再切（哪怕带 ``强切``）→ ``忙拒无证强切`` 红。
4. 无拒证时认领席禁排 ``待接``；忙拒未解除，``待接`` 禁止出现；
   半写行若还占认领席即错，``清半写/收口`` 必须把它们清干净。
5. 两扇窗同时切必须是真双线程对撞：同一机号同一拍只放一笔，
   输家收场失败、窗态闭；交错的半写不许占席。
6. 忙点熄灭（两拍一致闲）且拒证在位 → ``busy_cut_ok`` 绿。
   抽掉拒证再切 → 红。
7. 一切按机号隔离：邻机清了自己的忙，放不开本机还抽不净的拒证。

本模块只用标准库，内存册线程安全；SQLite 接线在 ``app/busy_cut_service.py``。
"""

from __future__ import annotations

import itertools
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from freeze_busy_mark import 忙标, 冻忙标, 冻结册, 归忙态, 取任意, 忙, 闲
from live_busy_col import 现档忙列, 行取忙标

__all__ = [
    "busy_cut_ok",
    "busy_cut_torn",
    "busy_cut_denied",
    "busy_cut_no_cert",
    "busy_cut_collision",
    "忙拒错误",
    "BusyRejectError",
    "忙拒证",
    "BusyRejectCert",
    "拒证册",
    "RejectCertBook",
    "认领席册",
    "ClaimSeatBook",
    "切窗册",
    "CutWindowBook",
    "对拍结果",
    "TruthCrossCheck",
    "判词",
    "Verdict",
    "BusyCutGate",
    "忙切闸门",
    "守切轨",
    "默认闸门",
]

# ---------------------------------------------------------------------------
# 题面点名的两个状态常量（测试按字面量断言）
# ---------------------------------------------------------------------------

#: 忙已清，切轨放行（绿）
busy_cut_ok: str = "busy_cut_ok"
#: 探针发烫却仍可切 / 冻结与现档拧花（错态，必须拦）
busy_cut_torn: str = "busy_cut_torn"
#: 忙点未清拒切（红，常规窗口红）
busy_cut_denied: str = "busy_cut_denied"
#: 抽掉拒证后强切（红，无证）
busy_cut_no_cert: str = "busy_cut_no_cert"
#: 双窗对撞输家收场（红，失败闭）
busy_cut_collision: str = "busy_cut_collision"

#: 错码前缀
忙拒前缀 = "忙拒"

# 具体错码（全部「忙拒」前缀）
码_忙点未清 = "忙拒忙点未清"
码_忙标拧花 = "忙拒忙标拧花"
码_无证强切 = "忙拒无证强切"
码_双窗对撞 = "忙拒双窗对撞"
码_半写占席 = "忙拒半写占席"
码_证不全 = "忙拒证不全"
码_机号不符 = "忙拒机号不符"
码_世代不符 = "忙拒世代不符"
码_席无见证 = "忙拒席无拒证"

# 窗态
窗_放出 = "可切"   # 窗已放出可切（炒菜时出现即拧花事故）
窗_已合 = "合"     # 切轨已合（绿）
窗_拒 = "拒"       # 忙点拒切
窗_闭 = "闭"       # 收场失败闭

# 席态
席_待接 = "待接"
席_起 = "起"
席_半写 = "半写"

# 证态
证_有效 = "有效"
证_抽销 = "抽销"
证_半写 = "半写"


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------------------
# 判词：既是 dict（r["码"]）又能属性访问（r.码），还带 ok/红/绿
# ---------------------------------------------------------------------------

class 判词(dict):
    """闸门裁决。键名中英双栏，方便不同写法的测试与界面取用。"""

    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError as exc:  # pragma: no cover - 只是友好报错
            raise AttributeError(name) from exc

    def __setattr__(self, name: str, value: Any) -> None:
        self[name] = value

    @property
    def 绿(self) -> bool:
        return bool(self.get("ok"))

    @property
    def 红(self) -> bool:
        return not bool(self.get("ok"))


Verdict = 判词


class 忙拒错误(Exception):
    """闸门拒切异常（需要异常风格调用时使用 ``raise_on_deny=True``）。"""

    def __init__(self, 码: str, 判: "判词 | None" = None, 信息: str = ""):
        self.码 = 码
        self.判词 = 判
        if 信息:
            msg = 信息
        elif isinstance(判, dict):
            msg = f"{码}：{判.get('原因', '')}"
        else:
            msg = 码
        super().__init__(msg)


BusyRejectError = 忙拒错误


# ---------------------------------------------------------------------------
# 忙拒证：三列按 拒切证号、忙点世代、机号；探针码随带
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class 忙拒证:
    拒切证号: str
    机号: str
    忙点世代: int
    探针码: str = ""
    冻号: str = ""
    态: str = 证_有效
    时刻: str = field(default_factory=_now)
    原因: str = 码_忙点未清

    #: 题面规定的三列顺序
    三列序: tuple[str, ...] = ("拒切证号", "忙点世代", "机号")

    def 三列(self) -> list[tuple[str, Any]]:
        """按 ``拒切证号、忙点世代、机号`` 顺序返回三列。"""
        return [
            ("拒切证号", self.拒切证号),
            ("忙点世代", int(self.忙点世代)),
            ("机号", self.机号),
        ]

    def 三列行(self) -> dict[str, Any]:
        return {k: v for k, v in self.三列()}

    def 完整(self) -> bool:
        return bool(self.拒切证号 and self.机号 and self.探针码 and int(self.忙点世代) >= 0)

    def to_dict(self) -> dict[str, Any]:
        d = self.三列行()
        d.update({
            "探针码": self.探针码,
            "世代": self.忙点世代,
            "冻号": self.冻号,
            "态": self.态,
            "时刻": self.时刻,
            "原因": self.原因,
        })
        return d


BusyRejectCert = 忙拒证


class 拒证册:
    """忙拒证账簿（按机号隔离；线程安全）。"""

    def __init__(self, 前缀: str = "忙拒证") -> None:
        self._证: dict[str, 忙拒证] = {}
        self._序 = itertools.count(1)
        self._锁 = threading.RLock()
        self.前缀 = 前缀

    def 新证号(self) -> str:
        with self._锁:
            return f"{self.前缀}{next(self._序):03d}"

    def 发(
        self,
        机号: str,
        忙点世代: int,
        探针码: str = "",
        *,
        证号: str | None = None,
        冻号: str = "",
        原因: str = 码_忙点未清,
        态: str = 证_有效,
    ) -> 忙拒证:
        with self._锁:
            号 = 证号 or self.新证号()
            证 = 忙拒证(
                拒切证号=号,
                机号=str(机号),
                忙点世代=int(忙点世代),
                探针码=str(探针码 or ""),
                冻号=冻号 or "",
                态=态,
                原因=原因,
            )
            self._证[号] = 证
            return 证

    def 确保发(self, 机号: str, 忙点世代: int, 探针码: str = "", **kw: Any) -> 忙拒证:
        """同一机号同一代已有有效证则复用（拒切幂等，不重复发证）。"""
        with self._锁:
            旧 = self.有效证(机号, 忙点世代)
            if 旧 is not None and 旧.探针码 == (探针码 or 旧.探针码):
                return 旧
            return self.发(机号, 忙点世代, 探针码, **kw)

    def 取(self, 证号: str) -> 忙拒证 | None:
        with self._锁:
            return self._证.get(证号)

    def 打开(self, 证号: str) -> dict[str, Any] | None:
        证 = self.取(证号)
        return 证.to_dict() if 证 else None

    open_cert = 打开

    def 按机(self, 机号: str) -> list[忙拒证]:
        with self._锁:
            return [c for c in self._证.values() if c.机号 == 机号]

    def 全部(self) -> list[忙拒证]:
        with self._锁:
            return list(self._证.values())

    def 有效证(self, 机号: str, 世代: int | None = None) -> 忙拒证 | None:
        """取该机号最新一张有效证；``世代`` 给定时要求同代。"""
        with self._锁:
            候选 = [
                c for c in self._证.values()
                if c.机号 == 机号 and c.态 == 证_有效
                and (世代 is None or int(c.忙点世代) == int(世代))
            ]
            if not 候选:
                return None
            return max(候选, key=lambda c: c.拒切证号)

    active_cert = 有效证

    def 有记录(self, 机号: str) -> bool:
        with self._锁:
            return any(c.机号 == 机号 for c in self._证.values())

    def 抽(self, 证号: str) -> 忙拒证 | None:
        """抽掉拒证：标记 ``抽销``（留痕但不再有效）。"""
        with self._锁:
            证 = self._证.get(证号)
            if 证 is None:
                return None
            新 = 忙拒证(
                拒切证号=证.拒切证号, 机号=证.机号, 忙点世代=证.忙点世代,
                探针码=证.探针码, 冻号=证.冻号, 态=证_抽销, 时刻=证.时刻, 原因=证.原因,
            )
            self._证[证号] = 新
            return 新

    pull = 抽

    def 删(self, 证号: str) -> bool:
        with self._锁:
            return self._证.pop(证号, None) is not None

    def 写半写证(self, 机号: str = "机甲", 证号: str | None = None) -> 忙拒证:
        """模拟崩溃留下的半写拒证（三栏缺探针码/世代残缺）。"""
        with self._锁:
            号 = 证号 or f"{self.前缀}半{next(self._序):03d}"
            证 = 忙拒证(
                拒切证号=号, 机号=str(机号), 忙点世代=0, 探针码="",
                态=证_半写, 原因=码_证不全,
            )
            self._证[号] = 证
            return 证

    写半写 = 写半写证  # 题面/测试惯用短名

    def 清半写(self) -> list[str]:
        """清掉半写/残缺拒证，返回被清证号。"""
        with self._锁:
            清 = [
                号 for 号, c in self._证.items()
                if c.态 == 证_半写 or not c.完整()
            ]
            for 号 in 清:
                self._证.pop(号, None)
            return 清

    def 列表(self, 机号: str | None = None) -> list[dict[str, Any]]:
        with self._锁:
            cs = [c for c in self._证.values() if 机号 is None or c.机号 == 机号]
            # 三列口径排序：拒切证号、忙点世代、机号
            cs.sort(key=lambda c: (c.拒切证号, c.忙点世代, c.机号))
            return [c.to_dict() for c in cs]

    def 三列册(self, 机号: str | None = None) -> list[tuple[str, int, str]]:
        """题面口径：每行 ``(拒切证号, 忙点世代, 机号)``。"""
        return [(d["拒切证号"], d["忙点世代"], d["机号"]) for d in self.列表(机号)]

    def 清空(self, 机号: str | None = None) -> int:
        with self._锁:
            if 机号 is None:
                n = len(self._证)
                self._证.clear()
                return n
            号 = [k for k, c in self._证.items() if c.机号 == 机号]
            for k in 号:
                self._证.pop(k, None)
            return len(号)

    def __len__(self) -> int:
        with self._锁:
            return len(self._证)


RejectCertBook = 拒证册


# ---------------------------------------------------------------------------
# 认领席：待接排队与半写清理
# ---------------------------------------------------------------------------

class 认领席册:
    """认领席内存账。``待接`` 必须挂有效拒证号；半写行不得占席。"""

    def __init__(self) -> None:
        self._席: dict[str, dict[str, Any]] = {}
        self._序 = itertools.count(1)
        self._锁 = threading.RLock()

    def 新席号(self) -> str:
        with self._锁:
            return f"席{next(self._序):03d}"

    def 排待接(
        self,
        *,
        机号: str,
        拒切证号: str,
        程号: str | None = None,
        席号: str | None = None,
        探针码: str = "",
        忙点世代: int | None = None,
    ) -> dict[str, Any]:
        """排一张 ``待接`` 席。调用方（闸门）已保证拒证有效；这里仍落链。"""
        with self._锁:
            号 = 席号 or self.新席号()
            行 = {
                "席号": 号,
                "程号": 程号 or "",
                "机号": str(机号),
                "对端卷号": "",
                "态": 席_待接,
                "拒切证号": str(拒切证号),
                "探针码": 探针码,
                "忙点世代": 忙点世代,
                "时刻": _now(),
            }
            self._席[号] = 行
            return dict(行)

    def 写半写(
        self,
        *,
        机号: str = "机甲",
        程号: str | None = None,
        席号: str | None = None,
        拒切证号: str | None = None,
        残缺: bool = True,
    ) -> dict[str, Any]:
        """模拟进程被杀时留下的交错半写行（仍占着认领席的脏行）。"""
        with self._锁:
            号 = 席号 or f"席半{next(self._序):03d}"
            行: dict[str, Any] = {
                "席号": 号 if not 残缺 else "",  # 半写：席号可能没落全
                "程号": 程号 or "",
                "机号": str(机号),
                "对端卷号": "",
                "态": 席_半写,
                "拒切证号": 拒切证号 or f"忙拒证半{next(self._序):03d}",
                "探针码": "",
                "忙点世代": None,
                "时刻": _now(),
                "半写": True,
            }
            # 用临时键保存，保证「还占认领席」——列表时能看见这张脏行
            self._席[号] = 行
            return dict(行)

    def 取(self, 席号: str) -> dict[str, Any] | None:
        with self._锁:
            r = self._席.get(席号)
            return dict(r) if r else None

    def 列表(self, 机号: str | None = None) -> list[dict[str, Any]]:
        with self._锁:
            return [
                dict(r) for r in self._席.values()
                if 机号 is None or r.get("机号") == 机号
            ]

    def 待接(self, 机号: str | None = None) -> list[dict[str, Any]]:
        return [r for r in self.列表(机号) if r.get("态") == 席_待接]

    def 占席号(self) -> list[str]:
        """当前仍占着认领席的所有键（含半写脏键）。"""
        with self._锁:
            return list(self._席.keys())

    def 回滚(self, 席号: str) -> bool:
        with self._锁:
            return self._席.pop(席号, None) is not None

    def 清半写(self, 证册: "拒证册 | None" = None) -> dict[str, Any]:
        """收口：清掉半写行，以及没有有效拒证挂链的 ``待接`` 行。

        返回 ``{"清席": [...], "清待接": [...], "残留违规": [...]}``。
        """
        清席: list[str] = []
        清待接: list[str] = []
        残留: list[dict[str, Any]] = []
        with self._锁:
            for 键, r in list(self._席.items()):
                态 = r.get("态")
                证号 = r.get("拒切证号")
                证有效 = True
                if 证册 is not None and 证号:
                    c = 证册.取(证号)
                    证有效 = c is not None and c.态 == 证_有效
                if 态 == 席_半写 or r.get("半写") or not r.get("席号"):
                    self._席.pop(键, None)
                    清席.append(r.get("席号") or 键)
                elif 态 == 席_待接 and not 证有效:
                    self._席.pop(键, None)
                    清待接.append(r.get("席号") or 键)
            for r in self._席.values():
                if r.get("态") == 席_半写:
                    残留.append(dict(r))
                elif r.get("态") == 席_待接:
                    证号 = r.get("拒切证号")
                    if 证册 is not None:
                        c = 证册.取(证号)
                        if c is None or c.态 != 证_有效:
                            残留.append(dict(r))
        return {"清席": 清席, "清待接": 清待接, "残留违规": 残留}

    def 体检(self, 证册: "拒证册 | None" = None) -> list[dict[str, Any]]:
        """返回认领席上的全部违规（空列表 = 干净）。"""
        违规: list[dict[str, Any]] = []
        with self._锁:
            for r in self._席.values():
                if r.get("态") == 席_半写 or r.get("半写") or not r.get("席号"):
                    违规.append({"类型": 码_半写占席, "席": dict(r)})
                    continue
                if r.get("态") == 席_待接:
                    证号 = r.get("拒切证号")
                    if not 证号:
                        违规.append({"类型": 码_席无见证, "席": dict(r)})
                    elif 证册 is not None:
                        c = 证册.取(证号)
                        if c is None or c.态 != 证_有效:
                            违规.append({"类型": 码_席无见证, "席": dict(r)})
        return 违规

    def 清空(self) -> int:
        with self._锁:
            n = len(self._席)
            self._席.clear()
            return n


ClaimSeatBook = 认领席册


# ---------------------------------------------------------------------------
# 切窗册
# ---------------------------------------------------------------------------

class 切窗册:
    def __init__(self) -> None:
        self._窗: dict[str, dict[str, Any]] = {}
        self._序 = itertools.count(1)
        self._锁 = threading.RLock()

    def 新窗号(self) -> str:
        with self._锁:
            return f"窗{next(self._序):03d}"

    def 记(
        self,
        窗号: str | None = None,
        *,
        机号: str = "",
        程号: str | None = None,
        态: str = 窗_放出,
        原因: str = "",
        **extra: Any,
    ) -> dict[str, Any]:
        with self._锁:
            号 = 窗号 or self.新窗号()
            行 = {"窗号": 号, "程号": 程号 or "", "机号": 机号, "态": 态, "原因": 原因, "时刻": _now()}
            行.update(extra)
            self._窗[号] = 行
            return dict(行)

    def 改态(self, 窗号: str, 态: str, 原因: str = "") -> dict[str, Any] | None:
        with self._锁:
            r = self._窗.get(窗号)
            if r is None:
                return None
            r["态"] = 态
            if 原因:
                r["原因"] = 原因
            return dict(r)

    def 取(self, 窗号: str) -> dict[str, Any] | None:
        with self._锁:
            r = self._窗.get(窗号)
            return dict(r) if r else None

    def 列表(self, 机号: str | None = None) -> list[dict[str, Any]]:
        with self._锁:
            return [dict(r) for r in self._窗.values() if 机号 is None or r.get("机号") == 机号]

    def 清空(self) -> int:
        with self._锁:
            n = len(self._窗)
            self._窗.clear()
            return n


CutWindowBook = 切窗册


# ---------------------------------------------------------------------------
# 真值对拍
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class 对拍结果:
    机号: str
    忙真: bool | None          # 综合忙否；无任何真值时 None
    拧花: bool                # 冻结忙 / 现档闲（或反向）且两拍都在
    情形: str
    冻: 冻忙标 | None = None
    活: 忙标 | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "机号": self.机号,
            "忙真": self.忙真,
            "拧花": self.拧花,
            "情形": self.情形,
            "冻": self.冻.to_dict() if self.冻 else None,
            "活": self.活.to_dict() if self.活 else None,
        }


TruthCrossCheck = 对拍结果


def 对拍忙标(机号: str, 冻: 冻忙标 | None, 活: 忙标 | None) -> 对拍结果:
    """冻结拍与现档拍对拍。

    - 两拍都在且忙否不一致 → 拧花。题面点名的危险方向是「冻结判忙、现档写闲」。
    - 只有一拍 → 跟那一拍（「跟冻结忙标拍，或跟现档忙列拍」）。
    """
    if 冻 is not None and 活 is not None:
        if 冻.忙 != 活.忙:
            方向 = "冻忙活闲" if (冻.忙 and not 活.忙) else "冻闲活忙"
            return 对拍结果(机号, 忙真=冻.忙 or 活.忙, 拧花=True, 情形=方向, 冻=冻, 活=活)
        return 对拍结果(机号, 忙真=冻.忙, 拧花=False, 情形="一致忙" if 冻.忙 else "一致闲", 冻=冻, 活=活)
    if 冻 is not None:
        return 对拍结果(机号, 忙真=冻.忙, 拧花=False, 情形="仅冻拍" + ("判忙" if 冻.忙 else "判闲"), 冻=冻)
    if 活 is not None:
        return 对拍结果(机号, 忙真=活.忙, 拧花=False, 情形="仅现档拍" + ("写忙" if 活.忙 else "写闲"), 活=活)
    return 对拍结果(机号, 忙真=None, 拧花=False, 情形="无忙点真值")


# ---------------------------------------------------------------------------
# 闸门
# ---------------------------------------------------------------------------

class BusyCutGate:
    """忙切闸门。组合冻册 / 忙列 / 证册 / 席册 / 窗册，全部按机号隔离。"""

    def __init__(
        self,
        *,
        证册: 拒证册 | None = None,
        冻册: 冻结册 | None = None,
        忙列: 现档忙列 | None = None,
        席册: 认领席册 | None = None,
        窗册: 切窗册 | None = None,
        程眉: list[dict[str, Any]] | None = None,
    ) -> None:
        self.证册 = 证册 or 拒证册()
        self.冻册 = 冻册 or 冻结册()
        self.忙列 = 忙列 or 现档忙列({})
        self.席册 = 席册 or 认领席册()
        self.窗册 = 窗册 or 切窗册()
        self.程眉: list[dict[str, Any]] = 程眉 or []
        self._切权: dict[str, dict[str, Any]] = {}
        # 本机这一进程闸门里是否经历过忙拒（即使证被硬删/抽销/半写清掉也记住）
        self._拒切过: dict[str, str] = {}
        self._锁 = threading.RLock()
        self.事件: list[dict[str, Any]] = []

    def 曾拒(self, 机号: str) -> bool:
        return str(机号) in self._拒切过

    # -- 播种与忙态操作 -----------------------------------------------------
    def 播种忙点(
        self,
        机号: str,
        探针码: str,
        世代: int,
        忙态: Any = 忙,
        *,
        同时冻: bool = True,
    ) -> 忙标:
        """seed 口径：探针码、世代分成两栏写入现档忙列；默认同时冻一拍。"""
        m = self.忙列.置忙(机号, 忙态, 探针码=探针码, 世代=世代)
        if 同时冻:
            self.冻册.冻(m)
        self._记事件("播种忙点", 机号, {"探针码": 探针码, "世代": 世代, "忙态": m.忙态})
        return m

    seed_probe = 播种忙点

    def 置忙(
        self,
        机号: str,
        忙态: Any = 忙,
        *,
        探针码: str | None = None,
        世代: int | None = None,
        同时冻: bool = False,
    ) -> 忙标:
        m = self.忙列.置忙(机号, 忙态, 探针码=探针码, 世代=世代)
        if 同时冻:
            self.冻册.冻(m)
        return m

    def 冻当前(self, 机号: str) -> 冻忙标 | None:
        m = self.忙列.读(机号)
        if m is None:
            return None
        return self.冻册.冻(m)

    freeze_current = 冻当前

    def 松忙(self, 机号: str, *, 探针码: str | None = None, 世代: int | None = None) -> 对拍结果:
        """松忙：现档写闲，并补冻一拍闲标，让两拍重新一致（忙点熄灭）。"""
        m = self.忙列.写闲(机号, 探针码=探针码, 世代=世代)
        self.冻册.冻(m)
        self._记事件("松忙熄灭", 机号, {"探针码": m.探针码, "世代": m.世代})
        return self.对拍(机号)

    release_busy = 松忙

    def 对拍(self, 机号: str, 冻: 冻忙标 | None = None, 活: 忙标 | None = None) -> 对拍结果:
        if 冻 is None:
            冻 = self.冻册.拍(机号)
        if 活 is None:
            活 = self.忙列.读(机号)
        return 对拍忙标(机号, 冻, 活)

    cross_check = 对拍

    # -- 程眉（迁程眉） -----------------------------------------------------
    def 挂程眉(self, 程: dict[str, Any]) -> None:
        self.程眉.append(dict(程))

    # -- 主入口：请求切轨 ---------------------------------------------------
    def 请求切轨(
        self,
        机号: str,
        *,
        程号: str | None = None,
        窗号: str | None = None,
        强切: bool = False,
        冻: 冻忙标 | None = None,
        活: 忙标 | None = None,
        排席: bool = True,
        raise_on_deny: bool = False,
        备注: str = "",
    ) -> 判词:
        """切轨闸门主裁决。返回 :class:`判词`；``raise_on_deny`` 时红判抛异常。"""
        with self._锁:
            判 = self._裁决(
                str(机号), 程号=程号, 窗号=窗号, 强切=强切, 冻=冻, 活=活,
                排席=排席, 备注=备注,
            )
            self.事件.append({"时刻": _now(), "动作": "请求切轨", "机号": 机号,
                              "窗号": 判.get("窗号"), "码": 判.get("码"), "ok": 判.get("ok"),
                              "强切": 强切})
            if raise_on_deny and not 判["ok"]:
                raise 忙拒错误(判["码"], 判, 判.get("原因", ""))
            return 判

    按切 = 请求切轨
    切轨 = 请求切轨
    cut = 请求切轨

    def _红(
        self, 码: str, 态: str, 机号: str, 原因: str, *,
        窗号: str | None = None, 证: 忙拒证 | None = None,
        对: 对拍结果 | None = None, 强切: bool = False, extra: dict[str, Any] | None = None,
    ) -> 判词:
        判 = 判词()
        判.update({
            "ok": False, "绿": False, "红": True,
            "态": 态, "码": 码, "err": 原因, "原因": 原因,
            "机号": 机号, "强切": 强切, "时刻": _now(),
            "拒切证号": 证.拒切证号 if 证 else None,
            "探针码": 证.探针码 if 证 else (对.活.探针码 if 对 and 对.活 else (对.冻.探针码 if 对 and 对.冻 else "")),
            "忙点世代": 证.忙点世代 if 证 else (对.活.世代 if 对 and 对.活 else (对.冻.忙点世代 if 对 and 对.冻 else None)),
            "拧花": bool(对 and 对.拧花),
            "对拍": 对.to_dict() if 对 else None,
            "窗号": 窗号,
            "席号": None,
        })
        if extra:
            判.update(extra)
        # 红判也落一张窗记录（拒/闭），让切轨窗表面看得见
        w态 = 窗_闭 if 码 in (码_双窗对撞, 码_无证强切) else 窗_拒
        w = self.窗册.记(窗号, 机号=机号, 程号=None, 态=w态, 原因=码 + "·" + 原因,
                         码=码, 拒切证号=判["拒切证号"])
        判["窗号"] = w["窗号"]
        self._记事件("拒切", 机号, {"码": 码, "证": 判["拒切证号"], "窗": 判["窗号"], "原因": 原因})
        return 判

    def _绿(
        self, 机号: str, 原因: str, *, 窗: dict[str, Any], 席: dict[str, Any] | None,
        证: 忙拒证 | None, 对: 对拍结果,
    ) -> 判词:
        判 = 判词()
        判.update({
            "ok": True, "绿": True, "红": False,
            "态": busy_cut_ok, "码": busy_cut_ok, "err": "", "原因": 原因,
            "机号": 机号, "强切": False, "时刻": _now(),
            "拒切证号": 证.拒切证号 if 证 else None,
            "探针码": (证.探针码 if 证 else (对.活.探针码 if 对.活 else (对.冻.探针码 if 对.冻 else ""))),
            "忙点世代": (证.忙点世代 if 证 else (对.活.世代 if 对.活 else (对.冻.忙点世代 if 对.冻 else None))),
            "拧花": False, "对拍": 对.to_dict(),
            "窗号": 窗["窗号"], "窗态": 窗["态"],
            "席号": 席["席号"] if 席 else None, "席态": 席["态"] if 席 else None,
        })
        self._记事件("放行切轨", 机号, {"窗": 判["窗号"], "席": 判["席号"], "证": 判["拒切证号"]})
        return 判

    def _裁决(
        self, 机号: str, *, 程号: str | None, 窗号: str | None, 强切: bool,
        冻: 冻忙标 | None, 活: 忙标 | None, 排席: bool, 备注: str,
    ) -> 判词:
        对 = self.对拍(机号, 冻=冻, 活=活)

        # 1) 两拍拧花 → busy_cut_torn，整笔拦死（这种拍法不能拿去切轨）
        if 对.拧花:
            return self._红(
                码_忙标拧花, busy_cut_torn, 机号,
                f"冻结忙标与现档忙列拧花（{对.情形}）：冻结={对.冻.忙态 if 对.冻 else '?'}"
                f"/现档={对.活.忙态 if 对.活 else '?'}，切态与证栏不得据此切轨",
                窗号=窗号, 对=对, 强切=强切,
            )

        # 2) 忙点仍烫 → 拒切并发忙拒证（三列齐全，探针码与世代带走）
        if 对.忙真:
            探针码 = (对.活.探针码 if 对.活 and 对.活.探针码 else
                      (对.冻.探针码 if 对.冻 else f"探针-{机号}"))
            世代 = (对.活.世代 if 对.活 else (对.冻.忙点世代 if 对.冻 else 1))
            冻号 = 对.冻.冻号 if 对.冻 else ""
            证 = self.证册.确保发(机号, 世代, 探针码, 冻号=冻号)
            self._拒切过[机号] = 证.拒切证号
            return self._红(
                码_忙点未清, busy_cut_denied, 机号,
                f"忙点未清（{对.情形}，探针 {探针码} 第 {世代} 代发烫），禁止切轨；已发忙拒证 {证.拒切证号}",
                窗号=窗号, 证=证, 对=对, 强切=强切,
            )

        # 3) 真值已闲。若本机经历过忙拒，就必须有一张在位有效证；
        #    抽掉拒证（或硬删/抽不净）后强切 → 无证整笔错。
        证 = self.证册.有效证(机号)
        if self.曾拒(机号) and 证 is None:
            return self._红(
                码_无证强切, busy_cut_no_cert, 机号,
                f"本机忙拒证已被抽掉/抽不净，无有效拒证却切出，整笔错"
                f"{'（强切）' if 强切 else ''}；邻机清忙不能顶替本机拒证",
                窗号=窗号, 对=对, 强切=强切,
            )

        # 4) 双窗对撞：同一机号同一拍已有一笔放行切权 → 输家失败闭
        权 = self._切权.get(机号)
        if 权 is not None:
            w = self.窗册.记(
                窗号, 机号=机号, 程号=程号, 态=窗_闭,
                原因=f"{码_双窗对撞}：本机切权已由 {权.get('窗号')} 取得，本窗收场失败闭",
                码=码_双窗对撞, 前窗=权.get("窗号"),
            )
            return 判词(ok=False, 绿=False, 红=True, 态=busy_cut_collision, 码=码_双窗对撞,
                        err=w["原因"], 原因=w["原因"], 机号=机号, 强切=强切, 时刻=_now(),
                        拒切证号=证.拒切证号 if 证 else None,
                        探针码=证.探针码 if 证 else "", 忙点世代=证.忙点世代 if 证 else None,
                        拧花=False, 对拍=对.to_dict(), 窗号=w["窗号"], 席号=None)

        # 5) 放行：落合窗 + （可选）排待接席，席挂有效拒证链
        w = self.窗册.记(
            窗号, 机号=机号, 程号=程号, 态=窗_已合,
            原因="忙点已清且拒证在位，闸门放行", 码=busy_cut_ok,
            拒切证号=证.拒切证号 if 证 else None,
        )
        席 = None
        if 排席:
            席 = self.席册.排待接(
                机号=机号, 程号=程号, 拒切证号=证.拒切证号 if 证 else "",
                探针码=证.探针码 if 证 else (对.活.探针码 if 对.活 else ""),
                忙点世代=证.忙点世代 if 证 else (对.活.世代 if 对.活 else None),
            )
        self._切权[机号] = {"窗号": w["窗号"], "席号": 席["席号"] if 席 else None,
                             "证号": 证.拒切证号 if 证 else None, "时刻": _now()}
        return self._绿(机号, "忙点熄灭（两拍一致闲），busy_cut_ok", 窗=w, 席=席, 证=证, 对=对)

    # -- 拒证操作的便捷封装 -------------------------------------------------
    def 打开拒证(self, 证号: str) -> dict[str, Any] | None:
        return self.证册.打开(证号)

    open_reject_cert = 打开拒证

    def 抽掉拒证(self, 证号: str) -> dict[str, Any] | None:
        证 = self.证册.抽(证号)
        self._记事件("抽拒证", 证.机号 if 证 else "", {"证": 证号})
        return 证.to_dict() if 证 else None

    pull_cert = 抽掉拒证

    # -- 半写收口与体检 -----------------------------------------------------
    def 清半写(self) -> dict[str, Any]:
        清证 = self.证册.清半写()
        席报 = self.席册.清半写(self.证册)
        self._记事件("清半写收口", "", {"清证": 清证, "席": 席报})
        return {"清证": 清证, **席报, "干净": self.体检() == []}

    收口半写 = 清半写
    recover_half_writes = 清半写
    cleanup_half_writes = 清半写

    def 体检(self) -> list[dict[str, Any]]:
        违规: list[dict[str, Any]] = []
        # 认领席半写/黑待接
        违规.extend(self.席册.体检(self.证册))
        # 证册残缺
        for d in self.证册.列表():
            if d["态"] == 证_半写 or not (d["拒切证号"] and d["机号"] and d["探针码"]):
                违规.append({"类型": 码_证不全, "证": d})
        # 炒菜时（忙真）出现已放出可切的窗 → 拧花事故
        for w in self.窗册.列表():
            对 = self.对拍(w.get("机号", ""))
            if w.get("态") == 窗_放出 and 对.忙真:
                违规.append({"类型": 码_忙标拧花, "窗": w, "对拍": 对.to_dict()})
        return 违规

    invariant_check = 体检

    # -- 五面可见快照 -------------------------------------------------------
    def 忙拒灯全(self) -> dict[str, dict[str, Any]]:
        """所有机号的忙拒灯（机号 -> 灯档）。五面/总览用这张全图。"""
        机们 = sorted({
            *[m.机号 for m in self.忙列.读全部().values()],
            *[c.机号 for c in self.证册.全部()],
            *self._拒切过.keys(),
        })
        out: dict[str, Any] = {}
        for 机 in 机们:
            对 = self.对拍(机)
            有效 = self.证册.有效证(机)
            已放行 = 机 in self._切权
            亮 = bool(对.拧花 or 对.忙真 or (有效 is not None and not 已放行))
            out[机] = {
                "灯": "亮" if 亮 else "灭",
                "未解除": 亮,
                "真值": 对.情形,
                "拧花": 对.拧花,
                "真忙": bool(对.忙真),
                "已放行": 已放行,
                "曾拒": self.曾拒(机),
                "有效证号": 有效.拒切证号 if 有效 else None,
                "热探针": (对.活.探针码 if 对.活 and 对.活.忙 else
                          (对.冻.探针码 if 对.冻 and 对.冻.忙 else "")),
                "忙点世代": (对.活.世代 if 对.活 else (对.冻.忙点世代 if 对.冻 else None)),
            }
        return out

    def 忙拒灯(self, 机号: str | None = None) -> dict[str, Any]:
        """迁程眉上的忙拒灯。

        不传机号 → 返回 ``{机号: 灯档}`` 全图（五面快照口径）；
        传机号 → 直接返回该机的灯档 dict（``灯["灯"]`` 口径）。

        亮的条件（任一）：当前真值仍忙/两拍拧花；或有在位有效证且本机这一拍
        还没有放行切权（拒切局尚未走到绿）。绿切落权后灯灭，证留痕。
        """
        全图 = self.忙拒灯全()
        if 机号 is None:
            return 全图
        return 全图.get(str(机号), {
            "灯": "灭", "未解除": False, "真值": "无档", "拧花": False,
            "真忙": False, "已放行": False, "曾拒": self.曾拒(str(机号)),
            "有效证号": None, "热探针": "", "忙点世代": None,
        })

    def 迁成核忙位(self, 机号: str | None = None) -> dict[str, Any]:
        """迁成核的忙位：灶火没关时忙位必须占着，不许空着装已经闲了。

        忙位只认真值对拍（冻结拍/现档拍）：忙或拧花 → 占；两拍一致闲 → 空。
        拧花拍法下核不通过。
        """
        灯全 = self.忙拒灯全()
        if 机号:
            机列表 = [str(机号)]
        else:
            机列表 = list(灯全.keys())
        忙位: dict[str, Any] = {}
        全通过 = True
        for 机 in 机列表:
            l = 灯全.get(机, {})
            对 = self.对拍(机)
            拧花 = bool(对.拧花)
            占 = bool(拧花 or 对.忙真)
            忙位[机] = {
                "忙位": "占" if 占 else "空",
                "真忙": 占,
                "拧花": 拧花,
                "通过": not 拧花,  # 拧花拍法不能拿去切轨，核不通过
                "原因": "" if not 拧花 else "冻结判忙/现档写闲拧花，忙位不得空装已闲",
            }
            if 拧花:
                全通过 = False
        return {"忙位": 忙位, "通过": 全通过, "总忙位": "占" if any(v["忙位"] == "占" for v in 忙位.values()) else "空"}

    def 五面(self, 程号: str | None = None) -> dict[str, Any]:
        """切轨窗、客机档、认领席、迁程眉、迁成核 五面同框可见。"""
        客机 = [m.to_dict() for m in self.忙列.读全部().values()]
        if not 客机:
            客机 = [r for r in self.忙列._内存.values()]  # noqa: SLF001
        return {
            "切轨窗": self.窗册.列表(),
            "客机档": 客机,
            "认领席": self.席册.列表(),
            "迁程眉": self.程眉,
            "迁成核": self.迁成核忙位(),
            "忙拒证": self.证册.列表(),
            "忙拒灯": self.忙拒灯(),
            "体检": self.体检(),
        }

    def 总览(self, 程号: str | None = None) -> dict[str, Any]:
        return self.五面(程号)

    # -- 真双线程对撞演练（供脚本/测试复用） --------------------------------
    def 双窗对撞演练(
        self,
        机号: str = "机甲",
        *,
        轮数: int = 1,
        程号: str = "程001",
        交错半写: bool = False,
    ) -> dict[str, Any]:
        """起真实线程对同一机号两扇窗同时切，验证一绿一闭、席不占脏。

        每轮前置：播种热探针 → 按切红（得证）→ 松忙 → 双线程 barrier 同发。
        """
        报告: list[dict[str, Any]] = []
        for r in range(轮数):
            # 每轮用独立机号，避免切权累积
            机 = f"{机号}-撞{r + 1}" if 轮数 > 1 else 机号
            self.播种忙点(机, f"探针-{机}-01", 1, 忙)
            红 = self.请求切轨(机, 程号=程号, 窗号=f"窗红{r + 1:03d}")
            assert 红["码"] == 码_忙点未清, 红
            证号 = 红["拒切证号"]
            self.松忙(机)

            结果: dict[str, 判词 | None] = {"A": None, "B": None}
            障碍 = threading.Barrier(2)

            def 打窗(边: str, 窗号: str) -> None:
                障碍.wait()  # 真·同时放行
                结果[边] = self.请求切轨(机, 程号=程号, 窗号=窗号)

            tA = threading.Thread(target=打窗, args=("A", f"窗A{r + 1:03d}"), name=f"对撞A-{r}")
            tB = threading.Thread(target=打窗, args=("B", f"窗B{r + 1:03d}"), name=f"对撞B-{r}")
            tA.start(); tB.start(); tA.join(); tB.join()

            a, b = 结果["A"], 结果["B"]
            绿数 = sum(1 for v in (a, b) if v and v["ok"])
            红数 = sum(1 for v in (a, b) if v and not v["ok"])
            闭窗 = [v["窗号"] for v in (a, b) if v and v["态"] == busy_cut_collision]

            半写植入 = None
            清理 = None
            if 交错半写:
                # 交错中留下半写席（模拟被杀进程的交错半写）
                半 = self.席册.写半写(机号=机, 程号=程号, 拒切证号=证号)
                半写植入 = 半["席号"] or list(self.席册.占席号())[-1]
                清理 = self.清半写()

            违规 = self.体检()
            轮报 = {
                "轮": r + 1, "机号": 机, "证号": 证号,
                "线程": [tA.name, tB.name],
                "A码": a["码"] if a else None, "B码": b["码"] if b else None,
                "A绿": bool(a and a["ok"]), "B绿": bool(b and b["ok"]),
                "绿数": 绿数, "红数": 红数, "失败闭窗": 闭窗,
                "半写植入": 半写植入, "清理": 清理,
                "体检违规": 违规,
            }
            报告.append(轮报)

        通过 = all(
            r["绿数"] == 1 and r["红数"] == 1 and len(r["失败闭窗"]) == 1
            and not r["体检违规"]
            and (not 交错半写 or (r["清理"] and not r["清理"]["残留违规"]))
            for r in 报告
        )
        return {"通过": 通过, "轮数": 轮数, "报告": 报告, "体检": self.体检()}

    collision_drill = 双窗对撞演练

    # -- 事件 ---------------------------------------------------------------
    def _记事件(self, 动作: str, 机号: str, 细节: dict[str, Any] | None = None) -> None:
        self.事件.append({"时刻": _now(), "动作": 动作, "机号": 机号, "细节": 细节 or {}})


# 模块级默认闸门与函数式入口
默认闸门 = BusyCutGate()


def 守切轨(机号: str, *args: Any, **kwargs: Any) -> 判词:
    return 默认闸门.请求切轨(机号, *args, **kwargs)


def 切轨(机号: str, *args: Any, **kwargs: Any) -> 判词:
    return 默认闸门.请求切轨(机号, *args, **kwargs)
