# -*- coding: utf-8 -*-
"""test_忙切双窗对撞.py —— 真双线程对撞的 pytest 版（脚本版见 scripts/）。"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import busy_cut_gate as g  # noqa: E402


def test_双窗真线程同发_一绿一败闭():
    闸 = g.BusyCutGate()
    闸.播种忙点("机甲", "探针-机甲-01", 1, "忙")
    红 = 闸.请求切轨("机甲")
    assert 红["码"] == g.码_忙点未清
    闸.松忙("机甲")

    结果 = {}
    障碍 = threading.Barrier(2)

    def 打(边, 窗号):
        障碍.wait()
        结果[边] = 闸.请求切轨("机甲", 程号="程001", 窗号=窗号)

    t1 = threading.Thread(target=打, args=("A", "窗双A"), name="双窗A")
    t2 = threading.Thread(target=打, args=("B", "窗双B"), name="双窗B")
    t1.start(); t2.start(); t1.join(5); t2.join(5)
    assert not t1.is_alive() and not t2.is_alive()

    判 = [结果["A"], 结果["B"]]
    assert sum(1 for v in 判 if v["ok"]) == 1
    败 = [v for v in 判 if not v["ok"]][0]
    assert 败["码"] == g.码_双窗对撞
    assert 败["态"] == g.busy_cut_collision
    assert 闸.窗册.取(败["窗号"])["态"] == g.窗_闭
    assert 闸.体检() == []


def test_对撞演练二十轮含交错半写全通过():
    闸 = g.BusyCutGate()
    报 = 闸.双窗对撞演练("机甲", 轮数=20, 交错半写=True)
    assert 报["通过"] is True
    assert len(报["报告"]) == 20
    线程名 = {n for r in 报["报告"] for n in r["线程"]}
    assert {"对撞A-1", "对撞B-1"} <= 线程名  # 确为真实线程名
    # 胜负两边都可能赢（真实调度），但每轮恰一绿一闭
    for r in 报["报告"]:
        assert (r["A绿"], r["B绿"]) in [(True, False), (False, True)]
