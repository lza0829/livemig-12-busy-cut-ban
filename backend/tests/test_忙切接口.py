# -*- coding: utf-8 -*-
"""test_忙切接口.py —— FastAPI + SQLite 接线与五面可见的集成测试。

与四个题面点名测试互补：验证 /api/忙切/* 端点、/api/总览 的忙切面、
seed 的探针两栏落库，以及 TestClient 全链路红→绿→抽证红→清场。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

os.environ["预置目录"] = str(ROOT / "fixtures")

from app.main import app  # noqa: E402
from app.seed import 初始化库  # noqa: E402
from app import busy_cut_service as 忙切  # noqa: E402


@pytest.fixture()
def 客户端(tmp_path, monkeypatch):
    d = tmp_path / "data"
    monkeypatch.setenv("数据目录", str(d))
    monkeypatch.setenv("预置目录", str(ROOT / "fixtures"))
    初始化库()
    忙切.重置忙切()
    忙切.播种默认场景()  # 重置把功能三表清场，重新播「菜在锅里」初始局
    c = TestClient(app)
    yield c
    忙切.重置忙切()


def test_初始炒菜局_探针两栏与五面(客户端):
    r = 客户端.get("/api/忙切/态")
    assert r.status_code == 200
    snap = r.json()
    # 初始化播下的默认场景：机甲探针发烫第 7 代，探针码/世代两栏
    探针 = {x["机号"]: x for x in snap["库_忙点探针"]}
    assert 探针["机甲"]["探针码"] == "探针-机甲-01"
    assert 探针["机甲"]["世代"] == 7 and 探针["机甲"]["忙态"] == "忙"
    assert snap["忙拒灯"]["机甲"]["灯"] == "亮"
    for 面 in ("切轨窗", "客机档", "认领席", "迁程眉", "迁成核"):
        assert 面 in snap


def test_API全链_红_绿_抽证红_清半写(客户端):
    # 播种一颗明确的热探针
    r = 客户端.post("/api/忙切/播种忙点", json={"机号": "机甲", "探针码": "P甲-9", "世代": 9, "忙态": "忙"})
    assert r.status_code == 200 and r.json()["ok"] is True

    # 炒菜按切 → 红 + 忙拒证三列
    r = 客户端.post("/api/忙切/按切", json={"机号": "机甲", "程号": "程001"})
    b = r.json()
    assert b["ok"] is False and b["码"].startswith("忙拒")
    assert b["码"] == "忙拒忙点未清"
    assert b["探针码"] == "P甲-9" and b["忙点世代"] == 9
    证号 = b["拒切证号"]
    assert 证号

    # 开证：三列按 拒切证号、忙点世代、机号
    r = 客户端.post("/api/忙切/开证", json={"拒切证号": 证号})
    证 = r.json()["证"]
    assert [证["拒切证号"], 证["忙点世代"], 证["机号"]] == [证号, 9, "机甲"]
    assert 证["探针码"] == "P甲-9"

    # 留半写（直接经服务闸门）再清
    忙切.闸门.席册.写半写(机号="机甲", 拒切证号=证号)
    r = 客户端.post("/api/忙切/清半写")
    assert r.status_code == 200 and r.json()["干净"] is True

    # 松忙 → 再切绿
    assert 客户端.post("/api/忙切/松忙", json={"机号": "机甲"}).json()["ok"] is True
    r = 客户端.post("/api/忙切/按切", json={"机号": "机甲", "程号": "程001"})
    b = r.json()
    assert b["ok"] is True and b["态"] == "busy_cut_ok"
    assert b["席号"]

    # 抽证 → 强切红
    r = 客户端.post("/api/忙切/抽证", json={"拒切证号": 证号})
    assert r.json()["ok"] is True
    r = 客户端.post("/api/忙切/按切", json={"机号": "机甲", "程号": "程001", "强切": True})
    b = r.json()
    assert b["ok"] is False and b["码"] == "忙拒无证强切"

    # 总览也带忙切面
    ov = 客户端.get("/api/总览").json()
    assert "忙切" in ov and "忙拒灯" in ov["忙切"]


def test_API双窗对撞(客户端):
    客户端.post("/api/忙切/播种忙点", json={"机号": "撞机", "探针码": "P撞", "世代": 1, "忙态": "忙"})
    客户端.post("/api/忙切/按切", json={"机号": "撞机"})
    客户端.post("/api/忙切/松忙", json={"机号": "撞机"})
    r = 客户端.post("/api/忙切/双窗对撞", json={"机号": "撞机", "轮数": 3, "交错半写": True})
    assert r.status_code == 200
    b = r.json()
    assert b["通过"] is True and b["轮数"] == 3
