"""忙点停机拒切（feature 12 · busy-cut-ban）。

厨房还在炒菜（忙点探针发烫）时禁止拆灶切轨。三只桩分开挂：

- ``busy_cut_gate``   守切轨：窗口红/绿裁决、忙拒证、认领席禁待接、双窗对撞；
- ``freeze_busy_mark`` 冻忙标：把探针码 + 世代两栏冻成不可变快照；
- ``live_busy_col``    读现档忙列：读客机档当前忙列活值。

根级裸模块 ``backend/busy_cut_gate.py`` 等是规范实现；本包内同名模块与
``app/`` 下同名模块都是重导出挂桩，保证 ``import busy_cut_gate``、
``from app.busy_cut_gate import ...``、``from app.modules.忙点停机拒切.busy_cut_gate import ...``
三种写法拿到同一组对象。应用接线见 ``app.busy_cut_service``。

规矩：人还在用就不能切轨；忙点未清禁止切轨；忙拒证记机号、忙点世代、
拒切证号（三列按此序），探针码与世代都带走；无证却切出整笔错；
冻结判忙/现档写闲拧花即 ``busy_cut_torn``；半写不许占认领席；
双窗真线程对撞、输家失败闭；忙点熄灭再切 ``busy_cut_ok``，抽证强切红。
"""

from __future__ import annotations

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[3]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from busy_cut_gate import (  # noqa: E402,F401
    busy_cut_ok,
    busy_cut_torn,
    busy_cut_denied,
    busy_cut_no_cert,
    busy_cut_collision,
    BusyCutGate,
    忙切闸门,
    判词,
    忙拒错误,
    忙拒证,
    拒证册,
    认领席册,
    切窗册,
    守切轨,
    默认闸门,
)
from freeze_busy_mark import 忙标, 冻忙标, 冻结册, 冻结忙标  # noqa: E402,F401
from live_busy_col import 现档忙列, LiveBusyCol, 读现档忙列  # noqa: E402,F401

__all__ = [
    "busy_cut_ok",
    "busy_cut_torn",
    "busy_cut_denied",
    "busy_cut_no_cert",
    "busy_cut_collision",
    "BusyCutGate",
    "忙切闸门",
    "判词",
    "忙拒错误",
    "忙拒证",
    "拒证册",
    "认领席册",
    "切窗册",
    "守切轨",
    "默认闸门",
    "忙标",
    "冻忙标",
    "冻结册",
    "冻结忙标",
    "现档忙列",
    "LiveBusyCol",
    "读现档忙列",
]
