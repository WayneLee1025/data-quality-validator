#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""评测：15 题标注集 → 判定对齐率 + SQL 命中率 + 逐条归因。

对齐 rag/closure_eval.py 的方法论：量"行为是否对齐预期"，不吹"答案正确率"。
判定对齐 = verdict 命中；SQL 命中 = 生成 SQL 含预期关键字（仅 answered 题）。

用法： python nl2sql/eval.py
"""
from __future__ import annotations

import csv
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import engine as E

HERE = pathlib.Path(__file__).resolve().parent


def load_cases() -> list[dict]:
    with open(HERE / "eval_set.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def run_eval() -> dict:
    cases = load_cases()
    correct_verdict = 0
    correct_sql = 0
    answered_cnt = 0
    failures = []

    for i, c in enumerate(cases, 1):
        r = E.answer(c["question"], execute=True)
        v_ok = r["verdict"] == c["expect_verdict"]
        correct_verdict += int(v_ok)

        s_ok = None
        if c["expect_verdict"] == "answered":
            answered_cnt += 1
            gen = r.get("generation") or {}
            sql = gen.get("sql", "")
            s_ok = c["expect_sql_contains"] in sql if c["expect_sql_contains"] else True
            correct_sql += int(s_ok)
            # 执行错误也算失败
            if r.get("error"):
                s_ok = False
                correct_sql -= 1

        if not v_ok or s_ok is False:
            failures.append({
                "id": i,
                "question": c["question"],
                "expect": c["expect_verdict"],
                "got": r["verdict"],
                "expect_sql": c["expect_sql_contains"],
                "got_sql": (r.get("generation") or {}).get("sql", ""),
                "reason": r["reason"],
            })

    total = len(cases)
    return {
        "total": total,
        "verdict_accuracy": round(correct_verdict / total * 100, 1),
        "sql_accuracy": round(correct_sql / answered_cnt * 100, 1) if answered_cnt else 0,
        "answered_cnt": answered_cnt,
        "failures": failures,
    }


def main() -> None:
    r = run_eval()
    print("=" * 64)
    print("智能问数评测报告")
    print("=" * 64)
    print(f"标注集：{r['total']} 题（可答 {r['answered_cnt']} / 拒答类 {r['total']-r['answered_cnt']}）")
    print(f"判定对齐率：{r['verdict_accuracy']}%  （verdict 命中预期）")
    print(f"SQL 命中率：{r['sql_accuracy']}%   （可答题生成 SQL 含预期关键字且执行无误）")
    print(f"失败：{len(r['failures'])} 题")
    if r["failures"]:
        print("\n--- 失败案例逐条归因 ---")
        for f in r["failures"]:
            print(f"\n[{f['id']}] {f['question']}")
            print(f"    期望判定={f['expect']}  实际={f['got']}")
            if f["expect_sql"]:
                print(f"    SQL期望含={f['expect_sql']!r}  实际SQL={f['got_sql']!r}")
            print(f"    原因={f['reason']}")
    print("\n边界：这是'判定行为+SQL结构'对齐率，不是答案正确率；样本小、换业务口径须重标。")


if __name__ == "__main__":
    main()
