"""pytest 引导：把 backend/ 放进 sys.path。

任务的三只空桩以裸模块名挂在 backend/ 根
（busy_cut_gate.py / freeze_busy_mark.py / live_busy_col.py），
测试与脚本按 ``import busy_cut_gate`` 取用；同时 ``app`` 包也在该目录下。
无论 pytest 从 backend/ 还是仓库根启动、无论用控制台脚本还是 ``python -m pytest``，
本 conftest 都会在测试模块导入前完成路径引导。
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
