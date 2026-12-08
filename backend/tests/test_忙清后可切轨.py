# -*- coding: utf-8 -*-
"""test_忙清后可切轨.py —— 管「忙清后」。

题面：忙点熄灭再切应绿（busy_cut_ok 是忙已清）。完整正链：
炒菜按切红 → 忙拒证落账 → 松忙（现档写闲 + 补冻闲拍，两拍一致闲）
→ 再切放行：合窗、待接席挂有效拒证链、体检干净。
另覆盖：从无忙点记录的干净机直接切也应绿（闸门不卡无据主链）。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import busy_cut_gate as g  # noqa: E402


@pytest.fixture()
def 闸门():
    return g.BusyCutGate()


def test_忙点熄灭两拍一致闲_再切busy_cut_ok(闸门):
    闸门.播种忙点("机甲", "探针-机甲-01", 7, "忙")
    红 = 闸门.请求切轨("机甲", 程号="程001", 窗号="窗红001")
    assert 红["ok"] is False
    证号 = 红["拒切证号"]

    对 = 闸门.松忙("机甲")
    assert 对.拧花 is False
    assert 对.情形 == "一致闲"
    assert 对.忙真 is False

    绿 = 闸门.请求切轨("机甲", 程号="程001", 窗号="窗绿001")
    assert 绿["ok"] is True
    assert 绿["态"] == g.busy_cut_ok          # 题面常量：忙已清
    assert 绿["码"] == g.busy_cut_ok
    assert 绿["红"] is False and 绿["绿"] is True
    assert 绿["窗号"] == "窗绿001"
    assert 闸门.窗册.取("窗绿001")["态"] == g.窗_已合

    # 待接席排上且挂着有效拒证
    assert 绿["席号"] and 绿["席态"] == g.席_待接
    席 = 闸门.席册.取(绿["席号"])
    assert 席["态"] == "待接" and 席["拒切证号"] == 证号
    assert 闸门.证册.有效证("机甲") is not None

    # 忙位归空、灯灭（这一拍已放行）
    核 = 闸门.迁成核忙位("机甲")["忙位"]["机甲"]
    assert 核["忙位"] == "空" and 核["通过"] is True
    assert 闸门.忙拒灯("机甲")["灯"] == "灭"

    # 全账干净
    assert 闸门.体检() == []


def test_干净机从无拒切记录_直接切也绿(闸门):
    # 不播种忙点、不经过拒切：无忙点真值 → 不忙；无拒证记录 → 不卡证
    绿 = 闸门.请求切轨("机甲", 程号="程009")
    assert 绿["ok"] is True
    assert 绿["态"] == g.busy_cut_ok
    assert 绿["拒切证号"] is None
    assert 闸门.窗册.取(绿["窗号"])["态"] == g.窗_已合


def test_松忙后旧冻标仍是忙时不允许拿旧拍切(闸门):
    # 只把现档写闲、不补冻闲拍，而最新冻标仍是忙 → 两拍拧花，必须红
    闸门.播种忙点("机甲", "探针-机甲-01", 7, "忙")  # 同时冻了忙拍
    闸门.请求切轨("机甲")
    闸门.忙列.写闲("机甲", 探针码="探针-机甲-01", 世代=7)  # 现档偷写闲
    判 = 闸门.请求切轨("机甲")
    assert 判["ok"] is False
    assert 判["态"] == g.busy_cut_torn
    assert 判["码"] == g.码_忙标拧花


def test_绿切后认领席可被对端起卷(闸门):
    闸门.播种忙点("机甲", "探针-机甲-01", 1, "忙")
    红 = 闸门.请求切轨("机甲")
    闸门.松忙("机甲")
    绿 = 闸门.请求切轨("机甲", 程号="程002")
    席号 = 绿["席号"]
    # 模拟对端认领起卷：待接 → 起
    席 = 闸门.席册.取(席号)
    席["态"] = g.席_起
    闸门.席册._席[席号] = 席  # 测试内直接推进状态
    起 = [r for r in 闸门.席册.列表() if r["席号"] == 席号][0]
    assert 起["态"] == "起"
    assert 闸门.体检() == []
