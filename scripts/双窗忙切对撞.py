#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scripts/双窗忙切对撞.py —— 两扇窗同时切轨的真双线程对撞演练（livemig 12）。

题面规矩：
  「两扇窗同时切，必须是真双线程对撞，收场失败闭。交错的半写仍不许占席。」

本脚本只依赖标准库与 backend/ 下的三只空桩模块：
  busy_cut_gate.py   守切轨
  freeze_busy_mark.py 冻忙标
  live_busy_col.py   读现档忙列

跑法（系统 python3 即可，无需 venv / 数据库）：
  python3 scripts/双窗忙切对撞.py                 # 单场明文对撞 + 8 轮演练（含交错半写）
  python3 scripts/双窗忙切对撞.py --轮数 20
  python3 scripts/双窗忙切对撞.py --无半写

收场口径（每一轮都必须成立）：
  1. 起两个真实 threading.Thread，用 threading.Barrier(2) 同刻放行；
  2. 恰有一扇窗 busy_cut_ok 放行（合窗 + 待接席挂有效忙拒证）；
  3. 另一扇窗判 忙拒双窗对撞 / busy_cut_collision，窗册落「失败闭」；
  4. 交错植入的半写证/半写席被收口清掉，体检零违规，半写不占认领席。

全部断言通过则打印 PASS 并以 0 退出；任一不成立打印 FAIL 并以 1 退出。
"""

from __future__ import annotations

import argparse
import sys
import threading
import traceback
from pathlib import Path

def _定位后端目录() -> Path:
    """脚本可放在仓库根 scripts/ 或 backend/scripts/：向上找三只空桩所在目录。"""
    这里 = Path(__file__).resolve()
    for 目录 in (这里.parent, *这里.parents):
        if (目录 / "busy_cut_gate.py").is_file():
            return 目录
        if (目录 / "backend" / "busy_cut_gate.py").is_file():
            return 目录 / "backend"
    return 这里.parents[1] / "backend"


BACKEND = _定位后端目录()
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import busy_cut_gate as 闸模  # noqa: E402


def 行(字: str = "") -> None:
    print(字, flush=True)


def 标题(字: str) -> None:
    行()
    行("=" * 72)
    行(f"  {字}")
    行("=" * 72)


def 断言(条件: bool, 话术: str, 失败表: list[str]) -> None:
    if 条件:
        print(f"  [PASS] {话术}", flush=True)
    else:
        print(f"  [FAIL] {话术}", flush=True)
        失败表.append(话术)


def 单场明文对撞(失败表: list[str]) -> None:
    """第一场：把一次真双线程对撞的全过程逐条打出来。"""
    标题("第一场 · 双窗同发（Barrier 真线程对撞）")
    闸 = 闸模.BusyCutGate()
    机号 = "机甲-脚本对撞"

    闸.播种忙点(机号, "探针-机甲-01", 7, "忙")
    行(f"  播种炒菜局：{机号} 探针码=探针-机甲-01 世代=7 忙态=忙（探针码/世代两栏）")

    红 = 闸.请求切轨(机号, 程号="程001", 窗号="窗红-脚本")
    断言(红["ok"] is False and 红["码"] == 闸模.码_忙点未清,
         f"锅里还响时按切 → 红 {红['码']}（{红['态']}），发证 {红['拒切证号']}", 失败表)
    证号 = 红["拒切证号"]

    对 = 闸.松忙(机号)
    断言(not 对.拧花 and 对.情形 == "一致闲",
         f"松忙后冻结拍/现档拍一致闲（情形={对.情形}），忙点熄灭", 失败表)

    结果: dict[str, dict] = {}
    障碍 = threading.Barrier(2)

    def 打窗(边: str, 窗号: str) -> None:
        障碍.wait()  # 两个线程在同一道屏障后同刻冲出
        结果[边] = 闸.请求切轨(机号, 程号="程001", 窗号=窗号)

    tA = threading.Thread(target=打窗, args=("A", "窗双A-脚本"), name="对撞A-脚本")
    tB = threading.Thread(target=打窗, args=("B", "窗双B-脚本"), name="对撞B-脚本")
    tA.start(); tB.start(); tA.join(10); tB.join(10)
    断言(not tA.is_alive() and not tB.is_alive(), "两个真实线程均已收场（无悬挂）", 失败表)
    行(f"  线程名：{tA.name} / {tB.name}（真实 threading.Thread）")

    a, b = 结果["A"], 结果["B"]
    行(f"  窗A {a['窗号']}：ok={a['ok']} 码={a['码']} 态={a['态']} 席={a.get('席号')}")
    行(f"  窗B {b['窗号']}：ok={b['ok']} 码={b['码']} 态={b['态']} 席={b.get('席号')}")

    绿判 = [v for v in (a, b) if v["ok"]]
    闭判 = [v for v in (a, b) if (not v["ok"] and v["码"] == 闸模.码_双窗对撞)]
    断言(len(绿判) == 1, f"恰有一扇窗切绿（busy_cut_ok）：{[v['窗号'] for v in 绿判]}", 失败表)
    断言(len(闭判) == 1, f"恰有一扇窗判双窗对撞并失败闭：{[v['窗号'] for v in 闭判]}", 失败表)

    if 闭判:
        败 = 闭判[0]
        窗档 = 闸.窗册.取(败["窗号"])
        断言(窗档["态"] == 闸模.窗_闭,
             f"输家窗 {败['窗号']} 在切轨窗册落「{闸模.窗_闭}」（收场失败闭）", 失败表)
    if 绿判:
        胜 = 绿判[0]
        席档 = 闸.席册.取(胜["席号"])
        断言(席档["态"] == 闸模.席_待接 and 席档["拒切证号"] == 证号,
             f"赢家 {胜['窗号']} 落合窗，待接席 {胜['席号']} 挂有效拒证 {证号}", 失败表)
        断言(闸.窗册.取(胜["窗号"])["态"] == 闸模.窗_已合, "赢家窗落「合」态", 失败表)

    断言(闸.体检() == [], f"对撞收场后体检零违规（{闸.体检()}）", 失败表)
    行(f"  三列账：{闸.证册.三列册()}  口径=（拒切证号, 忙点世代, 机号）")


def 多轮演练(轮数: int, 交错半写: bool, 失败表: list[str]) -> None:
    标题(f"第二场 · {轮数} 轮双窗对撞演练" + ("（每轮交错植入半写并收口）" if 交错半写 else "（无半写）"))
    闸 = 闸模.BusyCutGate()
    报 = 闸.双窗对撞演练("机甲", 轮数=轮数, 程号="程001", 交错半写=交错半写)

    行("  轮次 | 机号 | 线程A/B | A码 | B码 | 绿窗 | 失败闭窗 | 半写收口 | 体检")
    行("  " + "-" * 108)
    for r in 报["报告"]:
        清理 = r["清理"] or {}
        半写话 = "—"
        if 交错半写:
            半写话 = f"清证{len(清理.get('清证', []))}/清席{len(清理.get('清席', []))}/清待接{len(清理.get('清待接', []))}/残留{len(清理.get('残留违规', []))}"
        绿窗 = "A" if r["A绿"] else ("B" if r["B绿"] else "无")
        行(f"  {r['轮']:>3} | {r['机号']:<12} | {r['线程'][0]}/{r['线程'][1]} | "
           f"{r['A码']:<12} | {r['B码']:<12} | {绿窗} | {','.join(r['失败闭窗']) or '—'} | "
           f"{半写话:<28} | {len(r['体检违规'])} 违规")

    断言(报["通过"] is True, f"{轮数} 轮全部满足「一绿一闭 + 半写不占席 + 体检干净」", 失败表)
    断言(len(报["报告"]) == 轮数, f"报告轮数 = {轮数}", 失败表)
    线程名 = {n for r in 报["报告"] for n in r["线程"]}
    断言(any(n.startswith("对撞A-") for n in 线程名) and any(n.startswith("对撞B-") for n in 线程名),
         f"每轮都有真实线程名：{sorted(线程名)[:4]} …", 失败表)
    for r in 报["报告"]:
        断言((r["A绿"], r["B绿"]) in [(True, False), (False, True)],
             f"第 {r['轮']} 轮胜负唯一（A绿={r['A绿']}, B绿={r['B绿']}）", 失败表)
        断言(r["绿数"] == 1 and r["红数"] == 1 and len(r["失败闭窗"]) == 1,
             f"第 {r['轮']} 轮恰一绿一红一闭", 失败表)
        断言(r["体检违规"] == [], f"第 {r['轮']} 轮体检零违规", 失败表)
        if 交错半写:
            断言(bool(r["清理"]) and r["清理"]["残留违规"] == [],
                 f"第 {r['轮']} 轮交错半写收口无残留违规", 失败表)
    断言(闸.体检() == [], "演练结束闸门总体检零违规", 失败表)
    断言(all(x["态"] != 闸模.席_半写 for x in 闸.席册.列表()), "认领席无半写脏行占席", 失败表)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="双窗忙切真线程对撞演练（livemig 12）")
    parser.add_argument("--轮数", type=int, default=8, help="多轮对撞轮数（默认 8）")
    parser.add_argument("--无半写", action="store_true", help="不植入交错半写")
    args = parser.parse_args(argv)
    if args.轮数 < 1 or args.轮数 > 200:
        print("--轮数 需在 1..200 之间", file=sys.stderr)
        return 2

    失败表: list[str] = []
    try:
        行("*" * 72)
        行("*  livemig 12 · busy-cut-ban · scripts/双窗忙切对撞.py")
        行(f"*  python={sys.version.split()[0]}  backend={BACKEND}")
        行("*" * 72)
        单场明文对撞(失败表)
        多轮演练(args.轮数, 交错半写=not args.无半写, 失败表=失败表)
    except Exception:  # noqa: BLE001 - 脚本顶层兜底，打印完整收场
        行()
        行("[FAIL] 演练抛出异常：")
        traceback.print_exc()
        return 1

    标题("收场")
    if 失败表:
        行(f"  [FAIL] 共 {len(失败表)} 条断言未过：")
        for x in 失败表:
            行(f"    - {x}")
        行("  结论：双窗对撞收场失败 —— 车道可能同时打开 / 半写占席。")
        return 1
    行("  [PASS] 真双线程对撞：每轮恰一窗 busy_cut_ok、一窗忙拒双窗对撞失败闭；")
    行("         交错半写全部收口，待接席只挂有效拒证，体检零违规。")
    行("  结论：锅里还在响的时候，两扇车道不会同时打开；半写不许占认领席。")
    print("\n=== 双窗忙切对撞 PASS ===", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
