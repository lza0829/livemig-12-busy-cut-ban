"""兼容重导出：规范实现位于 backend/busy_cut_gate.py（裸模块）。

``from app.busy_cut_gate import ...`` 与 ``import busy_cut_gate`` 拿到同一组对象。
"""

from __future__ import annotations

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from busy_cut_gate import *  # noqa: E402,F401,F403
from busy_cut_gate import (  # noqa: E402,F401
    busy_cut_ok,
    busy_cut_torn,
    busy_cut_denied,
    busy_cut_no_cert,
    busy_cut_collision,
    忙拒错误,
    BusyRejectError,
    忙拒证,
    BusyRejectCert,
    拒证册,
    RejectCertBook,
    认领席册,
    ClaimSeatBook,
    切窗册,
    CutWindowBook,
    对拍结果,
    TruthCrossCheck,
    判词,
    Verdict,
    BusyCutGate,
    忙切闸门,
    守切轨,
    默认闸门,
)
