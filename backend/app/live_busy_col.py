"""兼容重导出：规范实现位于 backend/live_busy_col.py（裸模块）。"""

from __future__ import annotations

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from live_busy_col import *  # noqa: E402,F401,F403
from live_busy_col import (  # noqa: E402,F401
    LiveBusyCol,
    现档忙列,
    读现档忙列,
    read_live_busy_col,
    忙列取标,
    行取忙标,
)
