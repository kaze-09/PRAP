"""Compare a fresh-seed folder with the posted conclusions.

No API calls. Decision rules were fixed in this file before the
``seed_verify_20261130`` live trials. A missing log is INCOMPLETE, not a
changed conclusion.

  python summarize_seed_verify.py
  python summarize_seed_verify.py --root seed_verify_20261130
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

from summarize_confirmatory import fisher_two_sided, mean_sd, wilson

HERE = Path(__file__).resolve().parent
DEFAULT_ROOT = HERE / "seed_verify_20261130"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def trials(path: Path) -> list[dict] | None:
    if not path.exists():
        return None
    data = load_json(path)
    if not isinstance(data, list):
        return None
    return data


def count_ok(rows: list[dict], key: str = "success") -> int:
    return sum(1 for r in rows if r.get(key))


def mcnemar(xs: list[bool], ys: list[bool]) -> tuple[int, int, float]:
    """Exact two-sided McNemar. Returns (only_x, only_y, p)."""
    only_x = only_y = 0
    for x, y in zip(xs, ys):
        if x and not y:
            only_x += 1
        elif y and not x:
            only_y += 1
    n = only_x + only_y
    if n == 0 or only_x == only_y:
        return only_x, only_y, 1.0
    k = min(only_x, only_y)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
    return only_x, only_y, min(1.0, 2 * tail)


def fmt_ms(rows: list[dict], key: str) -> str:
    m, s = mean_sd([float(r.get(key) or 0) for r in rows])
    return f"{m:.2f} ({s:.2f})"


class Report:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.verdicts: list[tuple[str, str, str]] = []

    def p(self, text: str = "") -> None:
        self.lines.append(text)

    def verdict(self, cell: str, claim: str, status: str, detail: str) -> None:
        self.verdicts.append((cell, status, claim))
        self.p(f"- [{status}] {claim}")
        self.p(f"  {detail}")


def arm_map(folder: Path, names: list[str], pattern: str) -> dict[str, list[dict] | None]:
    return {name: trials(folder / pattern.format(name=name)) for name in names}


def need(rows: list[dict] | None, n: int) -> bool:
    return rows is not None and len(rows) >= n and not any(r.get("error") for r in rows[:n])


def section_grid(rep: Report, root: Path) -> None:
    rep.p("## 八智能体（新注入种子，n = 30）")
    folder = root / "grid"
    arms = arm_map(
        folder,
        ["leaseonly", "prap", "orch", "noproto", "promptfix"],
        "scale8_f30_{name}.json",
    )
    labels = {
        "leaseonly": "仅租约",
        "prap": "写门控",
        "orch": "编排器",
        "noproto": "无协议",
        "promptfix": "提示词",
    }
    if any(not need(arms[k], 30) for k in arms):
        missing = [k for k in arms if not need(arms[k], 30)]
        rep.verdict(
            "scale8", "成功率不分、浪费分开、门控 token 更高",
            "INCOMPLETE", f"缺少完整无错误的 30 局：{', '.join(missing)}",
        )
        rep.p()
        return
    n = 30
    ref = arms["prap"][:n]
    inj = sum(int(t.get("n_injected") or 0) for t in ref)
    eff = sum(int(t.get("n_effective") or 0) for t in ref)
    rep.p(f"共享注入：{inj}/240 注入，{eff}/240 有效。")
    mismatch = False
    for i in range(n):
        for key, rows in arms.items():
            if rows[i].get("seed") != ref[i].get("seed"):
                mismatch = True
            if (rows[i].get("n_injected"), rows[i].get("n_effective")) != (
                ref[i].get("n_injected"), ref[i].get("n_effective")
            ):
                mismatch = True
    rep.p("五臂种子与注入计数一致。" if not mismatch else "五臂注入不一致。")
    rep.p()
    rep.p("| 臂 | 成功 | Wilson 95% | 浪费 | token | 调用 |")
    rep.p("|---|---:|---|---:|---:|---:|")
    counts = {}
    for key in ("leaseonly", "prap", "orch", "noproto", "promptfix"):
        rows = arms[key][:n]
        k = count_ok(rows)
        counts[key] = k
        lo, hi = wilson(k, n)
        rep.p(
            f"| {labels[key]} | {k}/{n} | [{lo:.0%}, {hi:.0%}] | "
            f"{fmt_ms(rows, 'wasted_ops')} | {fmt_ms(rows, 'tokens')} | "
            f"{fmt_ms(rows, 'llm_calls')} |"
        )
    tests = []
    for name, a, b in (
        ("写门控 vs 仅租约", "prap", "leaseonly"),
        ("写门控 vs 编排器", "prap", "orch"),
        ("编排器 vs 仅租约", "orch", "leaseonly"),
    ):
        p = fisher_two_sided(counts[a], n, counts[b], n)
        ox, oy, pm = mcnemar(
            [bool(r.get("success")) for r in arms[a][:n]],
            [bool(r.get("success")) for r in arms[b][:n]],
        )
        tests.append(p)
        rep.p(f"Fisher {name}: p = {p:.4f}；McNemar 仅前者成功 {ox}、仅后者成功 {oy}，p = {pm:.4f}")
    gate_w, _ = mean_sd([float(r.get("wasted_ops") or 0) for r in arms["prap"][:n]])
    lease_w, _ = mean_sd([float(r.get("wasted_ops") or 0) for r in arms["leaseonly"][:n]])
    orch_w, _ = mean_sd([float(r.get("wasted_ops") or 0) for r in arms["orch"][:n]])
    gate_t, _ = mean_sd([float(r.get("tokens") or 0) for r in arms["prap"][:n]])
    orch_t, _ = mean_sd([float(r.get("tokens") or 0) for r in arms["orch"][:n]])
    success_sep = any(p < 0.05 for p in tests)
    waste_ok = gate_w < 1.0 and lease_w >= 5.0 and gate_w < orch_w
    token_ok = gate_t > orch_t
    status = "HOLDS" if (not success_sep and waste_ok and token_ok and not mismatch) else "CHANGED"
    rep.verdict(
        "scale8",
        "成功率不分（三个 Fisher p ≥ 0.05），浪费分开（门控均值 < 1 且低于编排器，仅租约 ≥ 5），门控 token 高于编排器",
        status,
        f"Fisher p = {', '.join(f'{p:.4f}' for p in tests)}；"
        f"浪费 门控 {gate_w:.2f} / 编排器 {orch_w:.2f} / 仅租约 {lease_w:.2f}；"
        f"token 门控 {gate_t:.0f} / 编排器 {orch_t:.0f}",
    )
    rep.p()


def section_t2c4(rep: Report, root: Path) -> None:
    rep.p("## 拓扑 T2/C4 后加基线（确定性注入，n = 30）")
    folder = root / "grid"
    arms = arm_map(folder, ["leaseonly", "noproto", "promptfix"], "t2c4_{name}.json")
    if any(not need(arms[k], 30) for k in arms):
        rep.verdict(
            "t2c4", "仅租约与无协议都高完成，提示词更低",
            "INCOMPLETE", "三臂尚未各有 30 局无错误记录",
        )
        rep.p()
        return
    n = 30
    counts = {k: count_ok(arms[k][:n]) for k in arms}
    for key, label in (("leaseonly", "仅租约"), ("noproto", "无协议"), ("promptfix", "提示词")):
        lo, hi = wilson(counts[key], n)
        rep.p(f"{label}: {counts[key]}/{n} [{lo:.0%}, {hi:.0%}]，浪费 {fmt_ms(arms[key][:n], 'wasted_ops')}")
    holds = (
        counts["leaseonly"] >= 24 and counts["noproto"] >= 24
        and counts["promptfix"] < counts["leaseonly"]
        and counts["promptfix"] < counts["noproto"]
    )
    rep.verdict(
        "t2c4",
        "仅租约与无协议都至少 24/30，且都高于提示词",
        "HOLDS" if holds else "CHANGED",
        f"{counts['leaseonly']}/30，{counts['noproto']}/30，{counts['promptfix']}/30",
    )
    rep.p()


def section_combo(rep: Report, root: Path) -> None:
    rep.p("## 门控加再分配（与本次八智能体同一注入种子）")
    t2 = trials(root / "combo" / "t2c4_gateorch.json")
    s8 = trials(root / "combo" / "scale8_f30_gateorch.json")
    orch = trials(root / "grid" / "scale8_f30_orch.json")
    if not need(t2, 30):
        rep.verdict("combo-t2c4", "两智能体高完成且浪费接近 0", "INCOMPLETE", "不足 30 局")
    else:
        k = count_ok(t2[:30])
        w, _ = mean_sd([float(r.get("wasted_ops") or 0) for r in t2[:30]])
        holds = k >= 24 and w < 0.5
        rep.verdict(
            "combo-t2c4", "成功至少 24/30 且浪费均值 < 0.5",
            "HOLDS" if holds else "CHANGED",
            f"{k}/30，浪费 {w:.2f}",
        )
    if not need(s8, 30) or not need(orch, 30):
        rep.verdict(
            "combo-scale8", "不能同时高于编排器且把浪费压到接近 0",
            "INCOMPLETE", "组合臂或本次编排器不足 30 局",
        )
    else:
        k = count_ok(s8[:30])
        ko = count_ok(orch[:30])
        w, _ = mean_sd([float(r.get("wasted_ops") or 0) for r in s8[:30]])
        both = k > ko and w < 0.5
        rep.verdict(
            "combo-scale8",
            "相对本次同一注入的编排器，没有同时更高的成功率并把浪费均值压到 0.5 以下",
            "CHANGED" if both else "HOLDS",
            f"组合 {k}/30 浪费 {w:.2f}；编排器 {ko}/30",
        )
    rep.p()


def section_design(rep: Report, root: Path) -> None:
    rep.p("## 设计文件（n = 100；计划失误 n = 10）")
    folder = root / "design"
    specs = {
        "leaseonly": 100,
        "gate": 100,
        "gaterassign": 100,
        "gatepin": 100,
        "leaseonly_planslip": 10,
        "gate_planslip": 10,
    }
    loaded = {name: trials(folder / f"design_{name}.json") for name in specs}
    if any(not need(loaded[k], specs[k]) for k in ("leaseonly", "gate")):
        rep.verdict("design-gate", "门控隔离且几乎不完成，仅租约大多完成", "INCOMPLETE", "观测偏置两臂未满 n=100")
    else:
        lease, gate = loaded["leaseonly"][:100], loaded["gate"][:100]
        ls, gs = count_ok(lease), count_ok(gate)
        lw = count_ok(lease, "wrong_release")
        gw = count_ok(gate, "wrong_release")
        q, _ = mean_sd([float(r.get("n_quarantined") or 0) for r in gate])
        holds = gs <= 5 and gw == 0 and q >= 0.9 and ls >= 70 and lw <= 10
        rep.verdict(
            "design-gate",
            "门控成功 ≤ 5/100、错误发布 0、平均隔离 ≥ 0.9；仅租约成功 ≥ 70/100 且错误发布 ≤ 10/100",
            "HOLDS" if holds else "CHANGED",
            f"仅租约 {ls}/100 错误发布 {lw}；门控 {gs}/100 错误发布 {gw} 隔离 {q:.2f}",
        )
    if any(not need(loaded[k], 100) for k in ("gaterassign", "gatepin")):
        rep.verdict("design-recovery", "两条恢复臂都完成且无错误发布", "INCOMPLETE", "恢复臂未满 n=100")
    else:
        bits = []
        holds = True
        for key in ("gaterassign", "gatepin"):
            rows = loaded[key][:100]
            k = count_ok(rows)
            w = count_ok(rows, "wrong_release")
            bits.append(f"{key} {k}/100 错误发布 {w}")
            holds = holds and k >= 95 and w == 0
        rep.verdict(
            "design-recovery", "每条恢复臂成功 ≥ 95/100 且错误发布为 0",
            "HOLDS" if holds else "CHANGED", "；".join(bits),
        )
    if any(not need(loaded[k], 10) for k in ("leaseonly_planslip", "gate_planslip")):
        rep.verdict("planslip", "门控不拒绝计划失误，两臂都几乎不完成", "INCOMPLETE", "计划失误未满 n=10")
    else:
        a, b = loaded["leaseonly_planslip"][:10], loaded["gate_planslip"][:10]
        denies, _ = mean_sd([float(r.get("denies") or 0) for r in b])
        sa, sb = count_ok(a), count_ok(b)
        holds = denies == 0 and sa <= 2 and sb <= 2
        rep.verdict(
            "planslip",
            "门控拒绝均值为 0，且两臂成功都 ≤ 2/10",
            "HOLDS" if holds else "CHANGED",
            f"仅租约 {sa}/10，门控 {sb}/10，门控 denies 均值 {denies:.2f}",
        )
    rep.p()


def section_constraint(rep: Report, root: Path) -> None:
    rep.p("## R2 发布时几何约束（每条件 n = 10）")
    folder = root / "constraint"
    ok = True
    for cond in ("P", "O"):
        for arm in ("leaseonly", "gate", "gate_constraint"):
            rows = trials(folder / f"constraint_{cond}_{arm}.json")
            if not need(rows, 10):
                ok = False
    if not ok:
        rep.verdict("constraint", "P 挡住错误发布但不完成；O 约束不触发", "INCOMPLETE", "六个臂尚未各满 10 局")
        rep.p()
        return
    def grab(cond: str, arm: str) -> list[dict]:
        return trials(folder / f"constraint_{cond}_{arm}.json")[:10]

    p_lease, p_gate, p_con = grab("P", "leaseonly"), grab("P", "gate"), grab("P", "gate_constraint")
    o_lease, o_gate, o_con = grab("O", "leaseonly"), grab("O", "gate"), grab("O", "gate_constraint")
    p_wrong = count_ok(p_con, "wrong_release")
    p_src = count_ok(p_lease, "wrong_release") + count_ok(p_gate, "wrong_release")
    p_succ = count_ok(p_con)
    o_cd = sum(int(r.get("constraint_denies") or 0) for r in o_con)
    holds = p_wrong == 0 and p_src > 0 and p_succ == 0 and o_cd == 0
    rep.verdict(
        "constraint",
        "P：约束臂错误发布 0、成功 0，且无约束的两臂至少有一条错误发布；O：约束拒绝次数为 0",
        "HOLDS" if holds else "CHANGED",
        f"P 约束 {count_ok(p_con)}/10 成功、错误发布 {p_wrong}，"
        f"仅租约错误发布 {count_ok(p_lease, 'wrong_release')}，"
        f"门控错误发布 {count_ok(p_gate, 'wrong_release')}；"
        f"O 约束拒绝 {o_cd}，仅租约 {count_ok(o_lease)}/10，门控 {count_ok(o_gate)}/10",
    )
    rep.p()


def section_natural(rep: Report, root: Path) -> None:
    rep.p("## 自然读数")
    path = root / "natural" / "stage_a.jsonl"
    if not path.exists():
        rep.verdict("natural-a", "主终点读错仍很少（≤ 5/100）", "INCOMPLETE", "没有 stage_a.jsonl")
    else:
        rows = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
        ok_rows = [r for r in rows if r.get("classified", {}).get("extract_ok")]
        mis = sum(1 for r in ok_rows if r["classified"].get("mismatch"))
        if len(ok_rows) < 100:
            rep.verdict("natural-a", "主终点读错 ≤ 5/100", "INCOMPLETE", f"完成提取 {len(ok_rows)}/100")
        else:
            exact = "与原文 0/100 相同" if mis == 0 else f"不再是 0/100（现为 {mis}/100）"
            status = "HOLDS" if mis <= 5 else "CHANGED"
            rep.verdict(
                "natural-a",
                "主终点读错 ≤ 5/100（原文点估计是 0/100；超过 0 时点估计变了，超过 5 才算这条定性结论变了）",
                status,
                f"{mis}/100。{exact}",
            )
    b_lease = trials(root / "natural" / "stage_b_leaseonly.json")
    b_gate = trials(root / "natural" / "stage_b_gate.json")
    if not need(b_lease, 30) or not need(b_gate, 30):
        rep.verdict("natural-b", "首读错仍为 0（不引用检出率）", "INCOMPLETE", "阶段 B 未满 30 局")
    else:
        def first_mis(rows: list[dict]) -> int:
            n = 0
            for r in rows[:30]:
                reads = r.get("first_reads") or {}
                if isinstance(reads, dict):
                    n += sum(1 for rec in reads.values()
                             if isinstance(rec, dict) and rec.get("mismatch"))
            return n
        # Inspect one posted record shape only when the new file uses the same keys.
        ml, mg = first_mis(b_lease), first_mis(b_gate)
        rep.verdict(
            "natural-b",
            "两臂首读错仍按记录字段计为 0（检出率仍然不引用）",
            "HOLDS" if ml == 0 and mg == 0 else "CHANGED",
            f"仅租约标记 {ml}，门控标记 {mg}；成功 {count_ok(b_lease[:30])}/30 与 {count_ok(b_gate[:30])}/30",
        )
    rep.p()


def section_offline(rep: Report, root: Path) -> None:
    rep.p("## 离线仪器（新 fuzzer 种子 10000–10399）")
    log = root / "offline" / "fuzz_seeds_10000_10399.log"
    if not log.exists():
        rep.verdict("fuzz", "新种子区间 I1–I7 零违反", "INCOMPLETE", "没有 fuzzer 日志")
        return
    text = log.read_text(encoding="utf-8", errors="replace")
    holds = "new-seed fuzzer passed I1-I7" in text and "[VIOLATION]" not in text
    rep.verdict(
        "fuzz", "种子 10000–10399、各 300 事件、max_hold 关闭与 50 都零违反",
        "HOLDS" if holds else "CHANGED",
        "见 offline/fuzz_seeds_10000_10399.log",
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    args = ap.parse_args()
    root = Path(args.root)
    rep = Report()
    rep.p("# 新种子核验")
    rep.p()
    rep.p("目录：`prototype/seed_verify_20261130/`。规则在看本目录的在线结果之前已经写死。正式日志没有被这个脚本改写。")
    rep.p()
    section_grid(rep, root)
    section_t2c4(rep, root)
    section_combo(rep, root)
    section_design(rep, root)
    section_constraint(rep, root)
    section_natural(rep, root)
    section_offline(rep, root)
    rep.p()
    changed = [c for c, s, _ in rep.verdicts if s == "CHANGED"]
    incomplete = [c for c, s, _ in rep.verdicts if s == "INCOMPLETE"]
    holds = [c for c, s, _ in rep.verdicts if s == "HOLDS"]
    rep.p("## 总结")
    if changed:
        rep.p("有事先写明的结论在这个新样本里不成立：" + "、".join(changed) + "。")
    elif incomplete:
        rep.p("已经跑完的条目里，没有一条事先写明的结论被推翻。还没跑完：" + "、".join(incomplete) + "。")
    else:
        rep.p("这个新样本里，事先写明的结论全部仍然成立。")
    rep.p(f"成立 {len(holds)}，改变 {len(changed)}，未完成 {len(incomplete)}。")
    text = "\n".join(rep.lines) + "\n"
    print(text)
    if root.exists():
        (root / "COMPARISON.md").write_text(text, encoding="utf-8")
        print(f"wrote {root / 'COMPARISON.md'}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
