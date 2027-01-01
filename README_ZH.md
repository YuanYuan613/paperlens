# PaperLens（中文说明 · v0.3.0 科研工具版）

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](./LICENSE)

**零外部依赖的科研文献分析与实证对标工具包：支持多学科方法学蒸馏、统计置信区间期刊基线、PRISMA 证据综合矩阵、金标准一致性评估（Cohen's κ）与单文件离线交互式 HTML 科研看板。**

[English README](./README.md) · [方法学与统计公式规范](./docs/METHODOLOGY.md) · [引用信息 (`CITATION.cff`)](./CITATION.cff)

---

## v0.3.0 科研级核心能力

1. **科研统计推断引擎（`stats.py` & `report`）**
   - 所有期刊实证比例均附带 **Wilson 95% 置信区间**（小样本与 0%/100% 边界稳健）；
   - 计量指标覆盖 **h-index、g-index、中位数/四分位距（IQR）、标准化香农方法多样性 $H'$**；
   - 跨时期方法趋势变化（2023–2026 vs 2019–2022）自动给出**双比例 $z$ 检验与精确双侧 $p$ 值**。
2. **可插拔 5 学科验证阶梯 + 章节感知解析（`profiles.py` & `sections.py`）**
   - 覆盖安全疏散与医院运营、AI/多智能体/系统、统计/数值分析/运筹控制、风险伦理与哲学、地球/城市/复杂系统 5 大画像；
   - 自动截断 `References`，切分 `Methods / Results / Limitations / Availability`，保存可追溯原文片段与置信度。
3. **金标准验证与一致性评测框架（`evaluate`）**
   - 针对人工标注集自动输出 **Accuracy、Macro-F1、Cohen's $\kappa$、有序加权 $\kappa_w$、MAE** 及逐条分歧诊断表，方便科研人员像训练/校准量表一样迭代规则。
   - 内置 25 篇多学科演示金标准集（`data/gold_sample.jsonl`）：领域路由 $\kappa=1.0$、开源仓库检测 $F_1=1.0$、纯摘要验证阶梯加权 $\kappa_w=0.651$（$\pm 1$ 级内准确率 80%）。
4. **一键学术写作与引用导出（`cite`）**
   - 支持将任意检索/筛选子集直接导出为 **BibTeX (`.bib`)**、**RIS (`.ris`)**（Zotero/EndNote 直导）、**CSV**，以及可直接贴进综述论文的 **PRISMA 证据综合矩阵（`.md`）**。
5. **单文件离线交互式科研看板（`dashboard`）**
   - 零 CDN、零外部脚本、断网可用：内置内联 SVG 分布图与趋势图、期刊实证基线表、实时多维筛选检索表，以及网页内一键复制筛选结果 BibTeX。
6. **科研软件工程规范**
   - 附带标准 `CITATION.cff`（GitHub 主页自动显示 *Cite this repository* 按钮）、`docs/METHODOLOGY.md` 统计公式规范、以及 GitHub Actions 跨平台自动测试流水线（Linux + Windows，Python 3.10–3.12）。

---

## 常用科研工作流命令

```powershell
$env:PYTHONPATH = "src"

# 1. 对数据库做健康体检
python -m paperlens doctor --db data/sample_db.sqlite

# 2. 混合 BM25 + 分面检索
python -m paperlens search --db data/sample_db.sqlite "evacuation" --profile safety_evacuation --limit 5

# 3. 生成带 Wilson 95% CI、h-index、z 检验 p 值的统计报告
python -m paperlens report --db data/sample_db.sqlite --out-dir outputs --prefix report

# 4. 跑金标准评测（Cohen's kappa / Weighted kappa / F1）
python -m paperlens evaluate --db data/sample_db.sqlite --gold data/gold_sample.jsonl

# 5. 一键导出 BibTeX / RIS / PRISMA 证据综合矩阵
python -m paperlens cite --db data/sample_db.sqlite --profile safety_evacuation --format matrix -o outputs/matrix.md
python -m paperlens cite --db data/sample_db.sqlite --profile safety_evacuation --format bib -o outputs/refs.bib

# 6. 一键生成离线交互式 HTML 科研看板（双击浏览器打开）
python -m paperlens dashboard --db data/sample_db.sqlite -o outputs/observatory.html
```

---

## 作者与开源协议

- **作者**：Yuan（[@YuanYuan613](https://github.com/YuanYuan613)）
- **仓库地址**：https://github.com/YuanYuan613/paperlens
- **协议**：[MIT License](./LICENSE)
