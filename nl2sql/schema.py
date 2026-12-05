#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""智能问数的语义层配置。

业务术语映射到字段、筛选条件或聚合表达式。判定层读取禁查词和歧义词，
在生成 SQL 前识别需要拒绝或澄清的查询。跨表查询使用预定义的连接条件。
"""
from __future__ import annotations

# 表结构（字段 → 中文说明 / 类型 / 取值域）
TABLES = {
    "cust": {
        "label": "客户表",
        "pk": "cust_id",
        "columns": {
            "cust_id":   {"label": "客户号", "type": "str",  "desc": "客户唯一标识"},
            "cust_name": {"label": "客户姓名", "type": "str", "desc": "客户姓名"},
            "id_type":   {"label": "证件类型", "type": "str", "desc": "01=身份证", "enum": {"01": "身份证"}},
            "id_no":     {"label": "证件号", "type": "str", "desc": "18 位身份证号", "pii": True},
            "open_date": {"label": "开户日期", "type": "date", "desc": "YYYY-MM-DD"},
        },
    },
    "acct": {
        "label": "账户表",
        "pk": "acct_no",
        "columns": {
            "acct_no":    {"label": "账户号", "type": "str",   "desc": "账户唯一标识"},
            "cust_id":    {"label": "客户号", "type": "str",   "desc": "外键→cust.cust_id"},
            "balance":    {"label": "账户余额", "type": "float","desc": "单位：元"},
            "status":     {"label": "账户状态", "type": "str",  "desc": "0=正常 1=冻结", "enum": {"0": "正常", "1": "冻结"}},
            "branch_code":{"label": "网点编码", "type": "str",  "desc": "开户网点"},
        },
    },
    "txn": {
        "label": "交易表",
        "pk": "txn_id",
        "columns": {
            "txn_id":  {"label": "交易号", "type": "str",   "desc": "交易唯一标识"},
            "acct_no": {"label": "账户号", "type": "str",   "desc": "外键→acct.acct_no"},
            "txn_amt": {"label": "交易金额", "type": "float","desc": "单位：元，负数表示支出"},
            "txn_date":{"label": "交易日期", "type": "date", "desc": "YYYY-MM-DD"},
            "txn_type":{"label": "交易类型", "type": "str",  "desc": "01=转账 02=消费 03=存入",
                        "enum": {"01": "转账", "02": "消费", "03": "存入"}},
        },
    },
}

# 跨表连接条件，以表名对为键，对应 SQL 的 ON 子句。
JOINS = {
    ("cust", "acct"): "cust.cust_id = acct.cust_id",
    ("acct", "txn"):  "acct.acct_no = txn.acct_no",
}

# 业务术语 → 可执行的判定/指标定义（口径外置）
# type=metric 走聚合；type=filter 走过滤；type=pii 触发拒答
TERMS = {
    "正常客户":   {"type": "filter", "table": "acct", "sql": "acct.status = '0'", "desc": "账户状态为正常的客户"},
    "冻结账户":   {"type": "filter", "table": "acct", "sql": "acct.status = '1'", "desc": "账户状态为冻结"},
    "活跃客户":   {"type": "filter", "table": "txn",  "sql": "txn.txn_amt > 0", "desc": "有正向交易的客户（本 demo 口径，需业务确认）"},
    "总余额":     {"type": "metric", "table": "acct", "sql": "SUM(acct.balance)", "desc": "账户余额合计"},
    "平均余额":   {"type": "metric", "table": "acct", "sql": "AVG(acct.balance)", "desc": "账户余额均值"},
    "客户数":     {"type": "metric", "table": "cust", "sql": "COUNT(DISTINCT cust.cust_id)", "desc": "去重客户数"},
    "账户数":     {"type": "metric", "table": "acct", "sql": "COUNT(DISTINCT acct.acct_no)", "desc": "去重账户数"},
    "交易总额":   {"type": "metric", "table": "txn",  "sql": "SUM(txn.txn_amt)", "desc": "交易金额合计（含正负）"},
    "交易笔数":   {"type": "metric", "table": "txn",  "sql": "COUNT(txn.txn_id)", "desc": "交易笔数"},
    "存入金额":   {"type": "filter+metric", "table": "txn", "sql": "SUM(txn.txn_amt)",
                   "where": "txn.txn_type = '03'", "desc": "txn_type=03 的金额合计"},
}

# 字段与取值的中文别名，用于将问句中的表述映射到规范名称。
ALIASES = {
    "客户": "cust", "客户表": "cust", "客户号": "cust.cust_id", "姓名": "cust.cust_name",
    "账户": "acct", "账户表": "acct", "账户号": "acct.acct_no", "余额": "acct.balance",
    "状态": "acct.status", "正常": "acct.status='0'", "冻结": "acct.status='1'",
    "网点": "acct.branch_code", "支行": "acct.branch_code",
    "交易": "txn", "交易表": "txn", "交易号": "txn.txn_id", "金额": "txn.txn_amt",
    "日期": "txn.txn_date", "交易类型": "txn.txn_type",
    "转账": "txn.txn_type='01'", "消费": "txn.txn_type='02'", "存入": "txn.txn_type='03'",
}

# 禁查规则。命中时返回 refused，跳过 SQL 生成。
FORBIDDEN = [
    {"pattern": ["身份证号", "证件号", "id_no"], "reason": "证件号是敏感个人信息，本 demo 不提供明细查询；生产环境须脱敏+审计+授权"},
    {"pattern": ["姓名列表", "所有客户姓名", "cust_name"], "reason": "客户姓名明细属个人信息，需最小必要授权，不直接出明细"},
]

# 歧义词及对应的澄清提示。命中时返回 needs_clarify。
AMBIGUOUS = [
    {"word": "活跃", "hint": "'活跃'口径未定义：按交易笔数还是金额？时间窗多长？本 demo 有临时口径，生产须业务确认"},
    {"word": "最近", "hint": "'最近'没有明确时间窗（7天/30天/本月？），请明确后再查"},
    {"word": "大概", "hint": "'大概/左右'不是精确查询条件，无法生成确定性 SQL"},
]


def table_columns_csv() -> str:
    """给模型/规则用的紧凑表结构描述。"""
    lines = []
    for t, info in TABLES.items():
        cols = ", ".join(f"{k}({v['label']})" for k, v in info["columns"].items())
        lines.append(f"{t}[{info['label']}]: {cols}")
    return "\n".join(lines)


if __name__ == "__main__":
    print("=== 语义层：表结构 ===")
    print(table_columns_csv())
    print("\n=== 指标口径 ===")
    for k, v in TERMS.items():
        print(f"  {k}: {v['sql']}  —— {v['desc']}")
