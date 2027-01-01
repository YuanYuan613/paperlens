# PaperLens（中文说明 · v0.3.1 科研工具版）

[![CI](https://github.com/YuanYuan613/paperlens/actions/workflows/ci.yml/badge.svg)](https://github.com/YuanYuan613/paperlens/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Dependencies: Zero](https://img.shields.io/badge/dependencies-zero%20stdlib%20only-brightgreen.svg)](#常用科研工作流命令)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](./LICENSE)

**零外部依赖的科研文献分析与实证对标工具包：支持 OpenAlex/BibTeX 一键建库、多学科方法学蒸馏、统计置信区间期刊基线、PRISMA 证据综合矩阵、金标准一致性评估（Cohen's κ）与单文件全中文离线交互式 HTML 科研看板。**

[English README](./README.md) · [**中文完整使用指南 (`docs/USER_GUIDE_ZH.md`)**](./docs/USER_GUIDE_ZH.md) · [方法学与统计公式规范](./docs/METHODOLOGY.md) · [引用信息 (`CITATION.cff`)](./CITATION.cff)

---

## 全中文离线交互式科研看板预览

一条命令（`paperlens dashboard --db data/sample_db.sqlite --lang zh -o observatory_zh.html`）即可生成单文件、零 CDN、断网可用的中英文双语交互式科研看板：

![PaperLens 中文科研文献可视化分析看板](./docs/assets/dashboard_zh.png)

<details>
<summary>查看英文看板预览（View English Observatory Preview）</summary>

![PaperLens English Research Observatory](./docs/assets/dashboard_en.png)

</details>

---

## v0.3.1 科研级核心能力

1. **零依赖文献导入与建库（`ingest.py` & `paperlens ingest`）**
   - 直接调用 **OpenAlex 开放学术 API**（支持关键词、期刊 ISSN、年份区间、仅开放获取筛选）或导入本地 **BibTeX (`.bib`) / CSV / JSON / JSONL**；
   - 自动按 DOI 与规范化标题去重，支持 `--analyze` 一条命令完成建库、分析与 FTS5 索引构建。
2. **全中文 / 英文离线交互式科研可视化看板（`dashboard --lang zh|en`）**
   - 单文件、零 CDN、断网即用，双击 `.html` 在浏览器中直接交互；
   - 内置 **5 张核心 KPI 卡**（文献量、全文覆盖率与置信度、h/g 指数、全文开源率 Wilson 95% CI、香农方法多样性 $H'$）与 **4 张高清矢量 SVG 图表**（五大领域分布、历年发文与开源演进、**各学科验证等级 L0–L4 堆叠占比**、高频研究方法家族 Top 8）；
   - 支持关键词实时检索、领域/等级/全文/代码筛选、按被引/年份/等级排序，以及网页内**一键复制 BibTeX** 与**一键导出 UTF-8 CSV**。
   - 仓库内已附带全中文示例看板：[`examples/sample_observatory_zh.html`](./examples/sample_observatory_zh.html)。
3. **科研统计推断引擎（`stats.py` & `report`）**
   - 所有期刊实证比例均附带 **Wilson 95% 置信区间**（小样本与 0%/100% 边界稳健）；
   - 计量指标覆盖 **h-index、g-index、中位数/四分位距（IQR）、标准化香农方法多样性 $H'$**；
   - 跨时期方法趋势变化（2023–2026 vs 2019–2022）自动给出**双比例 $z$ 检验与精确双侧 $p$ 值**。
4. **可插拔 5 学科验证阶梯 + Nature/IMRaD 章节感知解析（`profiles.py` & `sections.py`）**
   - 覆盖安全疏散与医院运营、AI/多智能体/系统、统计/数值分析/运筹控制、风险伦理与哲学、地球/城市/复杂系统 5 大画像；
   - 自动截断 `References`，兼容 IMRaD 与 *Nature* 风格（Results 在 Methods 之前）章节切片，并扩大局限性段落召回窗口，保留可追溯原文片段与置信度。
5. **金标准验证与一致性评测框架（`evaluate`）**
   - 针对人工标注集自动输出 **Accuracy、Macro-F1、Cohen's $\kappa$、有序加权 $\kappa_w$、MAE** 及逐条分歧诊断表；
   - 内置 25 篇多学科演示金标准集（`data/gold_sample.jsonl`）：领域路由 $\kappa=1.0$、开源仓库检测 $F_1=1.0$、纯摘要验证阶梯加权 $\kappa_w=0.651$（$\pm 1$ 级内准确率 80%）。
6. **一键学术写作与引用导出（`cite` & `benchmark`）**
   - 支持直接导出 **BibTeX (`.bib`)**、**RIS (`.ris`)**（Zotero/EndNote 直导）、**CSV** 与 **PRISMA 证据综合矩阵（`.md`）**；
   - 支持用目标顶刊的真实已发表样本对自己的手稿做方法学对标与投稿前自检。

---

## 常用科研工作流命令

> 详细中文教程、参数说明与 FAQ 请阅读 [**《PaperLens 中文完整使用指南》**](./docs/USER_GUIDE_ZH.md)。

```powershell
$env:PYTHONPATH = "src"

# 1. 从零建库：从 OpenAlex 或本地 .bib/.csv 自动去重导入并分析
python -m paperlens ingest --db my_papers.sqlite --openalex "hospital evacuation" --year-min 2020 --max-records 100 --analyze
python -m paperlens ingest --db my_papers.sqlite --file my_zotero.bib --analyze

# 2. 对自带 150 篇演示库做健康体检
python -m paperlens doctor --db data/sample_db.sqlite

# 3. 混合 BM25 + 分面检索
python -m paperlens search --db data/sample_db.sqlite "evacuation" --profile safety_evacuation --limit 5

# 4. 生成带 Wilson 95% CI、h/g 指数、z 检验 p 值的统计报告
python -m paperlens report --db data/sample_db.sqlite --out-dir outputs --prefix report

# 5. 生成全中文离线交互式可视化看板（双击 HTML 即可浏览器打开）
python -m paperlens dashboard --db data/sample_db.sqlite --lang zh -o outputs/observatory_zh.html

# 6. 跑金标准评测（Cohen's kappa / Weighted kappa / F1）
python -m paperlens evaluate --db data/sample_db.sqlite --gold data/gold_sample.jsonl

# 7. 一键导出 BibTeX / RIS / PRISMA 证据综合矩阵
python -m paperlens cite --db data/sample_db.sqlite --profile safety_evacuation --format matrix -o outputs/matrix.md
python -m paperlens cite --db data/sample_db.sqlite --profile safety_evacuation --format bib -o outputs/refs.bib
```

---

## 作者与开源协议

- **作者**：Yuan（[@YuanYuan613](https://github.com/YuanYuan613)）
- **仓库地址**：https://github.com/YuanYuan613/paperlens
- **协议**：[MIT License](./LICENSE)
