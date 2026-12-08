# 活迁 · livemig

预拷页入轨 → 脏页追赶 → 停机切轨 → 对端起卷认领 → 迁移账与页账对拍

- 前端 http://127.0.0.1:7950
- 接口 http://127.0.0.1:12950

---

## livemig 12 · 忙点停机拒切（busy-cut-ban）

人还在用就不能切轨；忙点未清禁止切轨。三只空桩分开挂，纯逻辑只依赖标准库：

- `backend/busy_cut_gate.py` — **守切轨**：`BusyCutGate` 主裁决、忙拒证册（三列按 `拒切证号、忙点世代、机号`，探针码与世代都带走）、认领席、切轨窗、两拍对拍、体检、真双线程对撞演练。
- `backend/freeze_busy_mark.py` — **冻忙标**：冻结拍携带探针码与忙点世代两栏。
- `backend/live_busy_col.py` — **读现档忙列**：内存 / SQLite / dict / 行列表多源读取。

规矩落点：错码一律 `忙拒` 前缀；`busy_cut_ok` 是忙已清；`busy_cut_torn` 是冻结判忙、现档写闲的拧花拍法（不能拿去切轨，迁成核忙位仍占、核不通过）；忙中按切发忙拒证并落拒窗、认领席不排待接；抽掉/硬删拒证后再切（含强切）→ `忙拒无证强切`；半写证与半写席由收口清退，无有效证挂链的待接席禁止占席；同机两窗真线程 `Barrier` 对撞恰一绿一 `忙拒双窗对撞` 失败闭；按机号隔离，邻机清忙抽证放不开本机的拒证。

**测试**（`cd backend && .venv/bin/python -m pytest`，全套 33 过；四个题面点名文件可单独跑）：

| 文件 | 管什么 |
| --- | --- |
| `backend/tests/test_忙点窗口拒切.py` | 炒菜按切窗口红、错码前缀、证三列、五面可见、拧花 `busy_cut_torn` |
| `backend/tests/test_忙清后可切轨.py` | 忙点熄灭两拍一致闲 → `busy_cut_ok` 绿链、灯灭忙位空 |
| `backend/tests/test_忙拒证半写清.py` | 半写证/半写席占席收口、黑待接清退、交错半写多轮对撞 |
| `backend/tests/test_抽忙拒证强切红.py` | 抽证/删证/半写残证后强切红、异常风格、邻机隔离、三列账 |
| `backend/tests/test_忙切双窗对撞.py`、`test_忙切接口.py` | 真线程对撞 pytest 版、FastAPI+SQLite 接线与全链 API |

**演练脚本**（系统 `python3` 即可，无需 venv/数据库；`scripts/` 与 `backend/scripts/` 各有一份，路径自适应）：

```bash
python3 scripts/忙拒证半写.py      # 走查：按切红→开证三列→留半写→收口→松忙绿→抽证强切红→拧花/邻机隔离（57 条断言）
python3 scripts/双窗忙切对撞.py --轮数 8   # Barrier 真双线程对撞，每轮一绿一闭、交错半写不占席
```

**HTTP 接口**（后端 12950，前缀 `/api/忙切/`）：`GET 态`；`POST 重置 / 播种场景 / 播种忙点 / 按切 / 松忙 / 开证 / 留半写 / 清半写 / 抽证 / 双窗对撞`；`GET /api/总览` 内的 `忙切` 字段即五面同框快照（切轨窗、客机档、认领席、迁程眉、迁成核 + 忙拒灯/忙拒证/体检/库内三表）。

**前端**：`frontend` 新增「忙点拒切」站点，五面卡片 + 忙拒灯 + 忙位核 + 三列证账 + 体检 + 对撞报告，按钮按验收剧本编排全链；`cd frontend && npm install && npm run build` 已验证通过（Docker 构建走 `frontend/Dockerfile`）。

