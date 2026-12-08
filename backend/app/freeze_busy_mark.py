"""兼容重导出：规范实现位于 backend/freeze_busy_mark.py（裸模块）。"""

from __future__ import annotations

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from freeze_busy_mark import *  # noqa: E402,F401,F403
from freeze_busy_mark import (  # noqa: E402,F401
    忙,
    闲,
    归忙态,
    忙标,
    BusyMark,
    冻忙标,
    FrozenBusyMark,
    冻结册,
    FreezeBook,
    冻结忙标,
    freeze_mark,
    freeze_busy_mark,
)
