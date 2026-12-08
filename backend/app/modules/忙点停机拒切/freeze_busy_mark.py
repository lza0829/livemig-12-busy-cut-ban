"""忙点停机拒切 · 模块内挂桩（重导出根级规范实现 freeze_busy_mark.py）。"""

from __future__ import annotations

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[3]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from freeze_busy_mark import *  # noqa: E402,F401,F403
from freeze_busy_mark import (  # noqa: E402,F401
    忙标,
    冻忙标,
    冻结册,
    冻结忙标,
    归忙态,
)
