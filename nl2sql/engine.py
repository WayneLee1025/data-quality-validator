#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""智能问数引擎：自然语言 → 判定 → SQL → 执行 → 结果校验。

核心不是"能生成 SQL"（那满大街都是），而是把 rag/pipeline.py 的判定闭环
思想迁移过来——生成前拦得住（禁查/歧义）、生成后可追溯（口径/引用）、
结果信得过（质量校验 + 人工兜底）。

判定分五类（对齐 RAG 的四类 + Text2SQL 特有的 refused）：
  answered     —— 规则/模板确定性命中，给 SQL + 结果
  no_match     —— 没匹配上任何口径，不硬编 SQL（对齐 RAG 的 no_answer 拒答）
  refused      —— 命中禁查规则（PII/越权），拒绝
  needs_clarify—— 命中歧义词，反问不猜（对齐 RAG 的 low_confidence）
  needs_human  —— 多口径冲突，转人工（对齐 RAG 的 conflict）

设计原则：判定逻辑单一真相源 decide()，CLI / API / Gradio 三处共用。
"""
from __future__ import annotations

import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import schema as S

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

# 聚合词 → SQL 函数，用于识别"总/平均/多少/笔数"等
AGG_WORDS = ["总", "合计", "平均", "多少", "笔数", "数量", "个数", "总额", "均值"]


# ---------- 判定层（单一真相源） ----------

def decide(question: str) -> tuple[str, str]:
    """纯判定，不生成 SQL。返回 (verdict, reason)。"""
    q = question.strip()

    # 1. 禁查 → refused
    for rule in S.FORBIDDEN:
        if any(p in q for p in rule["pattern"]):
            return "refused", rule["reason"]

    # 2. 歧义 → needs_clarify
    for rule in S.AMBIGUOUS:
        if rule["word"] in q:
            return "needs_clarify", rule["hint"]

    # 3. 命中术语口径 → 可答
    if any(term in q for term in S.TERMS):
        return "answered", "命中语义层已定义口径，确定性生成"

    # 4. 命中表/字段别名但无口径 → 低置信，转人工确认
    if any(alias in q for alias in S.ALIASES):
        return "needs_human", "识别到表/字段但没有匹配到已定义口径，转人工确认口径后再查"

    # 5. 啥都没匹配 → no_match 拒答
    return "no_match", "未匹配到任何已知表/字段/口径；不猜测表结构，不硬编 SQL"


# ---------- SQL 生成层（规则兜底，零依赖） ----------

def _pick_metric(q: str) -> tuple[str, dict] | None:
    """从可执行的聚合口径中选择指标。返回 (term, definition)。"""
    hits = [
        term for term, definition in S.TERMS.items()
        if term in q and definition["type"] in ("metric", "filter+metric") and definition.get("sql")
    ]
    if not hits:
        return None
    # 长词优先（"存入金额" 优于 "金额"），避免短词抢先
    hits.sort(key=len, reverse=True)
    return hits[0], S.TERMS[hits[0]]


def _pick_filter(q: str) -> str | None:
    """挑过滤条件。返回 SQL where 片段。"""
    parts = []
    for term, d in S.TERMS.items():
        if d["type"] in ("filter", "filter+metric") and term in q and d.get("sql"):
            if d["type"] == "filter":
                parts.append(d["sql"])
            elif d.get("where"):
                parts.append(d["where"])
    # 中文别名直接映射的状态过滤
    for word, mapped in S.ALIASES.items():
        if "=" in mapped and word in q and word in ("正常", "冻结", "转账", "消费", "存入"):
            parts.append(mapped)
    # 归一化后去重：'=' 两边空格不同会导致同一条件重复三次
    norm = {}
    for p in parts:
        key = re.sub(r"\s*=\s*", "=", p.strip())
        norm.setdefault(key, p.strip())
    return " AND ".join(norm.values()) if norm else None


def _pick_group(q: str) -> str | None:
    """识别分组维度。"""
    if "网点" in q or "支行" in q or "每个网点" in q or "各网点" in q:
        return "acct.branch_code"
    if "按类型" in q or "各类型" in q or "每种类型" in q or "交易类型" in q and "分组" in q:
        return "txn.txn_type"
    if "按月" in q or "每月" in q:
        return "substr(txn.txn_date, 1, 7)"
    return None


def _tables_needed(metric: dict, where: str | None, group: str | None) -> set[str]:
    """根据用到的字段反推需要哪些表（SQL 里出现的表前缀）。"""
    text = " ".join(x for x in [metric.get("sql", ""), metric.get("where", ""), where or "", group or ""] if x)
    return {t for t in S.TABLES if re.search(rf"\b{t}\.", text)}


def _build_join(tables: set[str]) -> str:
    """按语义层的显式 join 路径拼 FROM/WHERE。不让模型猜外键。"""
    if len(tables) == 1:
        return f"FROM {next(iter(tables))}"
    # 两个表的情况
    pair = None
    for (a, b), cond in S.JOINS.items():
        if a in tables and b in tables:
            pair = (a, b, cond)
            break
    if pair:
        a, b, cond = pair
        return f"FROM {a} JOIN {b} ON {cond}"
    # 三表
    return "FROM cust JOIN acct ON cust.cust_id = acct.cust_id JOIN txn ON acct.acct_no = txn.acct_no"


def generate_sql(question: str) -> dict:
    """生成 SQL + 口径溯源。只在 verdict=answered 时调用。"""
    picked = _pick_metric(question)
    if not picked:
        return {"ok": False, "error": "无可用指标口径"}
    term, metric = picked

    where = _pick_filter(question)
    group = _pick_group(question)
    tables = _tables_needed(metric, where, group)

    select_parts = []
    if group:
        select_parts.append(group)
    select_parts.append(f"{metric['sql']} AS result")
    select = ", ".join(select_parts)

    # metric 自带 where 与术语过滤合并后按归一化去重（写法空格不同不能重复出条件）
    clauses = []
    for c in [metric.get("where"), where]:
        if c:
            for sub in c.split(" AND "):
                clauses.append(sub.strip())
    dedup = {}
    for c in clauses:
        key = re.sub(r"\s*=\s*", "=", c)
        dedup.setdefault(key, c)

    sql = f"SELECT {select}\n{_build_join(tables)}"
    if dedup:
        sql += "\nWHERE " + " AND ".join(dedup.values())
    if group:
        sql += f"\nGROUP BY {group}"

    return {
        "ok": True,
        "sql": sql,
        "term": term,
        "metric_desc": metric["desc"],
        "where": where,
        "group": group,
        "tables": sorted(tables),
    }


# ---------- 执行 + 结果质量校验 ----------

def execute_sql(sql: str) -> list[dict]:
    """用 sqlite3 内存库从 CSV 加载三张表执行。零依赖、离线可跑。"""
    import csv
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    for t in S.TABLES:
        with open(DATA_DIR / f"{t}.csv", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        if not rows:
            continue
        cols = list(rows[0].keys())
        con.execute(f"CREATE TABLE {t} ({', '.join(cols)})")
        con.executemany(
            f"INSERT INTO {t} VALUES ({','.join('?' * len(cols))})",
            [tuple(r[c] for c in cols) for r in rows],
        )
    cur = con.execute(sql)
    out = [dict(r) for r in cur.fetchall()]
    con.close()
    return out


def _is_monetary(term: str) -> bool:
    """金额类指标允许负数（余额/交易可能为负）；计数/均值类不允许。"""
    return any(k in term for k in ("金额", "余额", "总额"))


def validate_result(rows: list[dict], gen: dict) -> dict:
    """结果质量校验——复用 week3_validation.py 的质量意识。

    查三类问题：空结果、NULL、异常值。这不是模型评分，是确定性规则。
    """
    issues = []
    if not rows:
        issues.append("查询结果为空：可能是过滤条件过严或数据未覆盖，不应当作 0 直接下结论")
    for r in rows:
        if r.get("result") is None:
            issues.append("聚合结果为 NULL：检查参与计算字段是否有空值")
        elif isinstance(r["result"], (int, float)) and r["result"] < 0 and not _is_monetary(gen.get("term", "")):
            issues.append("聚合结果为负数但指标非金额类：检查口径是否误用了含负数的字段")
    return {"pass": len(issues) == 0, "issues": issues, "row_count": len(rows)}


# ---------- 总入口 ----------

LABEL = {
    "answered": "可答",
    "no_match": "无法匹配(拒答)",
    "refused": "拒绝(敏感/越权)",
    "needs_clarify": "需澄清(歧义)",
    "needs_human": "转人工(口径待确认)",
}


def answer(question: str, execute: bool = True) -> dict:
    verdict, reason = decide(question)
    result = {"question": question, "verdict": verdict, "label": LABEL[verdict],
              "reason": reason, "needs_human": verdict in ("needs_clarify", "needs_human", "refused")}
    if verdict != "answered":
        result["answer"] = None
        return result

    gen = generate_sql(question)
    result["generation"] = gen
    if not gen["ok"]:
        result["verdict"] = "no_match"
        result["answer"] = None
        return result

    if execute:
        try:
            rows = execute_sql(gen["sql"])
            qc = validate_result(rows, gen)
            result["rows"] = rows
            result["quality_check"] = qc
            result["answer"] = rows[0].get("result") if len(rows) == 1 and "result" in rows[0] else rows
        except Exception as e:  # SQL 语法/执行错误一律暴露，不吞
            result["error"] = f"{type(e).__name__}: {e}"
            result["answer"] = None
    return result


def pretty(r: dict) -> str:
    lines = [f"问题：{r['question']}", f"判定：{r['label']}  (needs_human={r['needs_human']})",
             f"依据：{r['reason']}"]
    g = r.get("generation")
    if g and g.get("ok"):
        lines += ["", "生成的 SQL：", g["sql"], "",
                  f"口径溯源：{g['term']} = {g['metric_desc']}",
                  f"涉及表：{', '.join(g['tables'])}"]
    if "rows" in r:
        lines.append(f"查询结果（{len(r['rows'])} 行）：{r['rows']}")
    if "quality_check" in r:
        qc = r["quality_check"]
        lines.append(f"结果质检：{'通过' if qc['pass'] else '发现问题 → ' + '; '.join(qc['issues'])}")
    if r.get("error"):
        lines.append(f"执行错误：{r['error']}")
    if r.get("answer") is not None and not isinstance(r["answer"], list):
        lines.append(f"→ 答案：{r['answer']}")
    return "\n".join(lines)


# 内置四类演示 + 两个正常问数
DEMO = [
    "北京各网点的总余额是多少",              # answered + group by
    "客户数有多少",                          # answered 简单聚合
    "身份证号是多少",                        # refused PII
    "最近交易金额多少",                      # needs_clarify 歧义
    "帮我查一下天气",                        # no_match 拒答
    "平均余额是多少",                        # answered
]


def main() -> None:
    import argparse
    import json
    ap = argparse.ArgumentParser(description="智能问数引擎（判定闭环 + 规则兜底）")
    ap.add_argument("--ask", help="单条问题")
    ap.add_argument("--demo", action="store_true", help="跑内置演示")
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    ap.add_argument("--no-exec", action="store_true", help="只生成 SQL 不执行")
    args = ap.parse_args()

    qs = DEMO if args.demo else ([args.ask] if args.ask else [])
    if not qs:
        ap.error("给 --ask 或 --demo")
    results = [answer(q, execute=not args.no_exec) for q in qs]
    if args.json:
        print(json.dumps(results if args.demo else results[0], ensure_ascii=False, indent=2, default=str))
    else:
        for i, r in enumerate(results):
            if i:
                print("\n" + "=" * 64)
            print(pretty(r))


if __name__ == "__main__":
    main()
