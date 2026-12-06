#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""评测：15 题判定与 SQL 结构，以及匹配合成样本时的黄金数值断言。

对齐 rag/closure_eval.py 的方法论：量"行为是否对齐预期"，不吹"答案正确率"。
判定对齐 = verdict 命中；SQL 命中 = 生成 SQL 含预期关键字（仅 answered 题）。

用法： python nl2sql/eval.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import engine as E

HERE = pathlib.Path(__file__).resolve().parent


def load_cases() -> list[dict]:
    with open(HERE / "eval_set.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_result_expectations() -> dict[str, int | float]:
    with open(HERE / "result_expectations.json", encoding="utf-8") as f:
        golden = json.load(f)
    try:
        for name, expected_digest in golden["fixture_sha256"].items():
            digest = hashlib.sha256()
            with open(E.DATA_DIR / name, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    digest.update(chunk)
            if digest.hexdigest() != expected_digest:
                return {}
    except OSError:
        return {}
    return golden["expected_results"]


def result_matches(actual: object, expected: int | float) -> bool:
    if isinstance(actual, bool) or not isinstance(actual, (int, float)):
        return False
    return math.isfinite(actual) and math.isclose(actual, expected, rel_tol=0.0, abs_tol=1e-9)


def run_eval() -> dict:
    cases = load_cases()
    expected_results = load_result_expectations()
    actual_results = {}
    correct_verdict = 0
    correct_sql = 0
    answered_cnt = 0
    failures = []

    for i, c in enumerate(cases, 1):
        r = E.answer(c["question"], execute=True)
        if c["question"] in expected_results:
            actual_results[c["question"]] = r.get("answer")
        v_ok = r["verdict"] == c["expect_verdict"]
        correct_verdict += int(v_ok)

        s_ok = None
        if c["expect_verdict"] == "answered":
            answered_cnt += 1
            gen = r.get("generation") or {}
            sql = gen.get("sql", "")
            s_ok = bool(gen.get("ok") and not r.get("error") and c["expect_sql_contains"] in sql)
            correct_sql += int(s_ok)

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

    result_failures = {
        question: (expected, actual_results.get(question))
        for question, expected in expected_results.items()
        if not result_matches(actual_results.get(question), expected)
    }
    total = len(cases)
    return {
        "total": total,
        "verdict_accuracy": round(correct_verdict / total * 100, 1) if total else 0,
        "sql_accuracy": round(correct_sql / answered_cnt * 100, 1) if answered_cnt else 0,
        "answered_cnt": answered_cnt,
        "failures": failures,
        "result_asserted_cnt": len(expected_results),
        "result_correct_cnt": len(expected_results) - len(result_failures),
        "result_failures": result_failures,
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
    asserted = r["result_asserted_cnt"]
    if asserted:
        correct = r["result_correct_cnt"]
        print(f"黄金数值断言：{correct}/{asserted}（{correct / asserted:.1%}）")
        for question, (expected, actual) in r["result_failures"].items():
            print(f"    {question} | 期望={expected!r} 实际={actual!r}")
    else:
        print("黄金数值断言：未运行（CSV 指纹与验收合成样本不匹配或无法读取）")


if __name__ == "__main__":
    main()
