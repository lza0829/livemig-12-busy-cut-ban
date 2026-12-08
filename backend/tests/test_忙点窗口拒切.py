# -*- coding: utf-8 -*-
"""test_忙点窗口拒切.py —— 管「窗口红」。

场景（题面）：厨房还在炒菜，客机忙点探针发烫，切轨窗已被放成可切、
认领席排上待接、迁程眉忙拒灯灭、迁成核忙位空、客机档忙列与切态拧在一起。
正确闸门必须：忙点未清一律红（错码「忙拒」前缀），发忙拒证（三列按
拒切证号、忙点世代、机号，探针码与世代都带走），切轨窗落拒，认领席
不许出现待接，五面同框可见；冻结忙/现档闲拧花判 busy_cut_torn。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import busy_cut_gate as g  # noqa: E402
from freeze_busy_mark import 忙标, 冻忙标  # noqa: E402


@pytest.fixture()
def 闸门():
    return g.BusyCutGate()


def 播炒菜局(闸门: g.BusyCutGate, 机号: str = "机甲", 探针码: str = "探针-机甲-01", 世代: int = 7):
    """seed 口径：探针码与世代分成两栏；现档写忙并冻同一拍（两拍一致忙）。"""
    return 闸门.播种忙点(机号, 探针码, 世代, "忙")


def test_炒菜时按切窗口红_错码忙拒前缀(闸门):
    播炒菜局(闸门)
    判 = 闸门.请求切轨("机甲", 程号="程001")

    assert 判["ok"] is False
    assert 判["红"] is True and 判["绿"] is False
    assert 判["码"] == g.码_忙点未清
    assert 判["码"].startswith("忙拒")          # 错码前缀忙拒
    assert 判["态"] == g.busy_cut_denied
    assert 判["拒切证号"] and str(判["拒切证号"]).startswith("忙拒")
    # 探针码与世代都带走
    assert 判["探针码"] == "探针-机甲-01"
    assert 判["忙点世代"] == 7


def test_忙拒证三列顺序_拒切证号忙点世代机号(闸门):
    播炒菜局(闸门)
    判 = 闸门.请求切轨("机甲")
    证 = 闸门.证册.取(判["拒切证号"])

    assert isinstance(证, g.忙拒证)
    列名 = [k for k, _ in 证.三列()]
    assert 列名 == ["拒切证号", "忙点世代", "机号"]          # 三列按此序
    assert 证.三列() == [
        ("拒切证号", 证.拒切证号),
        ("忙点世代", 7),
        ("机号", "机甲"),
    ]
    assert 证.探针码 == "探针-机甲-01"                        # 探针码随带
    assert 证.态 == g.证_有效
    # 账簿三列册同序
    assert 闸门.证册.三列册() == [(证.拒切证号, 7, "机甲")]


def test_红判落拒窗_且认领席无待接(闸门):
    播炒菜局(闸门)
    判 = 闸门.请求切轨("机甲", 程号="程001", 窗号="窗红001")

    窗 = 闸门.窗册.取(判["窗号"])
    assert 窗["态"] == g.窗_拒
    assert 窗["码"] == g.码_忙点未清
    # 炒菜时车道不得打开：没有任何合窗/可切被放行
    assert all(w["态"] != g.窗_已合 for w in 闸门.窗册.列表())
    # 待接也不该排上认领席
    assert 闸门.席册.待接() == []
    assert 闸门.席册.列表() == []
    snap = 闸门.五面()
    assert any(w["窗号"] == "窗红001" for w in snap["切轨窗"])
    assert snap["认领席"] == []


def test_五面炒菜时同框可见_灯亮忙位占(闸门):
    播炒菜局(闸门)
    闸门.挂程眉({"程号": "程001", "机号": "机甲", "态": "预拷", "世代": 1})
    判 = 闸门.请求切轨("机甲", 程号="程001")

    snap = 闸门.五面()
    # 题面点名的五个面
    for 面 in ("切轨窗", "客机档", "认领席", "迁程眉", "迁成核"):
        assert 面 in snap and snap[面] is not None
    # 客机档忙列两栏分明且写忙
    档 = [r for r in snap["客机档"] if r["机号"] == "机甲"][0]
    assert 档["探针码"] == "探针-机甲-01"
    assert 档["世代"] == 7 and 档["忙态"] == "忙" and 档["忙"] is True
    # 迁程眉在列，忙拒灯亮并挂证号
    assert snap["迁程眉"][0]["程号"] == "程001"
    灯 = snap["忙拒灯"]["机甲"]
    assert 灯["灯"] == "亮" and 灯["未解除"] is True
    assert 灯["有效证号"] == 判["拒切证号"]
    # 迁成核忙位占着，不许空着装已闲
    核 = snap["迁成核"]["忙位"]["机甲"]
    assert 核["忙位"] == "占" and 核["真忙"] is True
    assert snap["迁成核"]["总忙位"] == "占"


def test_冻结忙现档闲拧花判busy_cut_torn(闸门):
    # 灶火没关（冻标判忙），客机档忙列却被写成闲 —— 这种拍法不能切轨
    闸门.忙列.置忙("机甲", "闲", 探针码="探针-机甲-09", 世代=9)
    闸门.冻册.冻(冻忙标("机甲", "探针-机甲-09", 9, "忙", 冻号="冻-拧花-1"))

    判 = 闸门.请求切轨("机甲")

    assert 判["ok"] is False
    assert 判["态"] == g.busy_cut_torn                    # 题面点名常量
    assert 判["码"] == g.码_忙标拧花
    assert 判["码"].startswith("忙拒")
    assert 判["拧花"] is True
    assert 判["对拍"]["情形"] == "冻忙活闲"
    # 拧花局不得切出合窗
    assert all(w["态"] != g.窗_已合 for w in 闸门.窗册.列表())
    # 迁成核忙位仍占且核不通过
    核 = 闸门.迁成核忙位("机甲")["忙位"]["机甲"]
    assert 核["忙位"] == "占" and 核["拧花"] is True and 核["通过"] is False


def test_只跟冻结拍判忙同样拒切(闸门):
    # 现档无源（空），只有冻结忙标 —— 真值跟冻结忙标拍
    闸门.冻册.冻(忙标("机甲", "探针-冻-2", 2, "忙").冻结(冻号="冻-only"))
    判 = 闸门.请求切轨("机甲")
    assert 判["ok"] is False
    assert 判["码"] == g.码_忙点未清
    assert 判["探针码"] == "探针-冻-2" and 判["忙点世代"] == 2


def test_拒切异常风格抛忙拒错误(闸门):
    播炒菜局(闸门)
    with pytest.raises(g.忙拒错误) as ei:
        闸门.请求切轨("机甲", raise_on_deny=True)
    assert ei.value.码 == g.码_忙点未清
    assert ei.value.码.startswith("忙拒")


def test_忙拒错误码表全部带前缀():
    for 码 in (g.码_忙点未清, g.码_忙标拧花, g.码_无证强切, g.码_双窗对撞,
               g.码_半写占席, g.码_证不全, g.码_席无见证):
        assert 码.startswith("忙拒")
