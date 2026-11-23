#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Gradio Web Demo —— 可在线演示的智能问数（带判定闭环）。

部署到 Hugging Face Spaces：把本仓库推上去，Space 选 Gradio SDK，
入口文件填 app.py 即可，git push 自动部署、免费、不休眠。

本地跑： pip install gradio && python app.py
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "nl2sql"))
import engine as E  # noqa: E402

import gradio as gr  # noqa: E402

EXAMPLES = [
    "北京各网点的总余额是多少",
    "正常客户的账户数",
    "存入金额合计",
    "身份证号是多少",
    "最近交易金额多少",
]


def ask(question: str) -> str:
    if not question or not question.strip():
        return "请输入问题。"
    r = E.answer(question.strip(), execute=True)
    out = [f"**判定：{r['label']}**", "", f"> {r['reason']}", ""]

    g = r.get("generation")
    if g and g.get("ok"):
        out += ["**生成的 SQL**", "```sql", g["sql"], "```", "",
                f"口径：{g['term']} = {g['metric_desc']}", ""]

    if "rows" in r:
        rows = r["rows"]
        out.append(f"**结果（{len(rows)} 行）**")
        for row in rows[:20]:
            out.append("  - " + ", ".join(f"{k}={v}" for k, v in row.items()))
        out.append("")

    if "quality_check" in r:
        qc = r["quality_check"]
        if qc["pass"]:
            out.append("**结果质检：通过**")
        else:
            out += ["**结果质检：发现问题**"] + [f"  - {x}" for x in qc["issues"]]
        out.append("")

    if r.get("answer") is not None and not isinstance(r["answer"], list):
        out += [f"### → {r['answer']}"]

    if r.get("error"):
        out += ["", f"⚠ 执行错误：{r['error']}"]
    return "\n".join(out)


with gr.Blocks(title="智能问数 · 带判定闭环") as demo:
    gr.Markdown(
        "# 智能问数：生成前拦得住，生成后信得过\n"
        "不是又一个'自然语言转 SQL'玩具——先判定该不该答、有没有歧义，再生成 SQL，"
        "最后做结果质检。规则兜底、离线可跑、零成本。\n\n"
        "**试试这些**：正常问数 / 敏感信息拒答 / 歧义反问 / 域外拒答"
    )
    with gr.Row():
        inp = gr.Textbox(label="输入你的问题", placeholder="例如：北京各网点的总余额是多少", scale=4)
        btn = gr.Button("查询", variant="primary", scale=1)
    out = gr.Markdown(label="结果")
    btn.click(ask, inputs=inp, outputs=out)
    inp.submit(ask, inputs=inp, outputs=out)
    gr.Examples(examples=EXAMPLES, inputs=inp)

    gr.Markdown(
        "---\n"
        "**五类判定**：可答 / 无法匹配(拒答) / 拒绝(敏感越权) / 需澄清(歧义) / 转人工(口径待确认)\n\n"
        "数据源为脱敏合成的三张金融表（客户/账户/交易），不含任何真实客户信息。"
    )


if __name__ == "__main__":
    demo.launch(server_name="0.0.0.0", server_port=7860)
