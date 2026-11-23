# 在线 demo 部署指南（拿到一个能点能问的公开链接）

> 目标：得到一个 `https://xxx.hf.space` 这样的公开链接，放进简历、脉脉自我介绍帖、BOSS 话术。
> 全程免费、git push 部署、不休眠。**需要你有一个 Hugging Face 账号**（免费注册，邮箱即可）。

---

## 方案说明（为什么选它）

| 方案 | 优点 | 致命缺点 | 结论 |
|---|---|---|---|
| **Hugging Face Spaces + Gradio** | git push 部署、免费、**不休眠**、ML demo 原生 | 国内访问偶尔不稳 | **主力** |
| Streamlit Cloud | 简单 | 需 GitHub 登录、7天不访问休眠、最多3个app | 备选 |
| GitHub Pages | 国内能打开 | 只能静态，跑不了 Python 后端 | 兜底展示页 |

代码已经按 Gradio 写好（`app.py`），本地已验证 HTTP 200 可访问。你只需部署。

---

## 部署步骤（Hugging Face Spaces，约 15 分钟）

### 第 0 步：确认代码在本地是好的（已帮你做完）
```bash
PY app.py        # 打开 http://127.0.0.1:7860 能看到界面
PY nl2sql/eval.py   # 15 题评测 100%
```

### 第 1 步：注册 Hugging Face + 创建 Space
1. 打开 https://huggingface.co → Sign Up（邮箱注册，免费）
2. 头像 → New → **Space**
3. 填写：
   - Space name：`data-agent-demo`（或任意，会变成链接的一部分）
   - SDK：**Gradio**
   - Hardware：**CPU basic**（免费）
   - Visibility：**Public**（公开才能放简历）
4. Create Space

### 第 2 步：把代码推上去
创建后 Space 页会给你 git 地址，形如 `https://huggingface.co/spaces/<你的用户名>/data-agent-demo`。

```bash
# 在本地仓库 python-journey 里执行
git remote add hf https://huggingface.co/spaces/<你的用户名>/data-agent-demo
# 推指定分支（HF 用 main）
git push hf master:main
```

> 会弹登录：用户名 = HF 账号，密码 = HF 的 Access Token（不是登录密码）。
> 去 https://huggingface.co/settings/tokens → New token（read 权限够，选 write 更省事）生成。

### 第 3 步：等构建 + 验证
- Space 页会显示 Building → Running，约 2-5 分钟
- 跑起来后页面就是可交互的 demo，链接 = `https://huggingface.co/spaces/<用户名>/data-agent-demo`
- 自己点几个示例问题验证：正常问数 / 身份证号(拒答) / 最近(歧义)

### 第 4 步：放进求职材料
- **FDE 版简历**：项目经历里"AI 应用作品集"那条，加这个在线链接
- **脉脉自我介绍帖**：按手册 J~M 里的 L 条，附 demo 链接 + GitHub 链接
- **BOSS 话术**：对方问"有没有可演示的 AI 项目"时发这个链接（模板 B，只首轮发一次）

---

## 合规检查（推之前必须确认）

- [x] 三张表数据是脱敏合成的（`data/` 教学样例），不含任何真实客户信息
- [x] 代码里没有光大/银行项目代号、内网地址、真实表结构
- [x] README / 演示脚本没提甲方名称
- [ ] 你自己的 HF 用户名不含敏感信息（用 `zhixingailab` 这类即可）

---

## 如果 HF 国内打不开（兜底方案）

1. **GitHub Pages 静态展示页**：在仓库开 Settings → Pages，放一个 `docs/index.html`，
   内容是截图 + 功能说明 + "完整交互 demo 见 HF 链接"。国内 HR 至少能打开这页。
2. 或者本地录一段 60 秒操作视频（OBS/剪映），导出 GIF/MP4 放 README，不依赖任何部署。

---

## 常见坑

| 坑 | 解法 |
|---|---|
| push 报 403 | 用 Access Token 当密码，不是 HF 登录密码 |
| Space 一直 Building | 看 Space 的 Logs 页，多半是 requirements 装依赖失败 |
| 界面能开但点查询报错 | 看 Logs，通常是路径问题——本代码用相对路径读 `data/`，Spaces 从仓库根目录启动，已适配 |
| 国内访问慢 | 正常，HF 服务器在海外；兜底用 GitHub Pages 静态页或录屏 |
