# PaperLens（中文说明 · v0.4.0 完整科研版）

[![CI](https://github.com/YuanYuan613/paperlens/actions/workflows/ci.yml/badge.svg)](https://github.com/YuanYuan613/paperlens/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Dependencies: Zero](https://img.shields.io/badge/dependencies-zero%20stdlib%20only-brightgreen.svg)](#快速上手与常用命令)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](./LICENSE)

**零外部依赖的科研文献分析与实证对标工具包：支持 OpenAlex/Crossref/BibTeX/RIS 一键建库、多学科方法学蒸馏与 `--explain` 规则溯源、统计置信区间与 Fisher 精确检验、通用多维评分雷达图、金标准一致性评估（Cohen's κ）与单文件全中文离线交互式 HTML 科研看板。**

[English README](./README.md) · [**中文完整使用指南 (`docs/USER_GUIDE_ZH.md`)**](./docs/USER_GUIDE_ZH.md) · [方法学与统计公式规范](./docs/METHODOLOGY.md) · [引用信息 (`CITATION.cff`)](./CITATION.cff)

---

## 全中文离线交互式科研看板与多维雷达图预览

一条命令（`paperlens dashboard --db data/sample_db.sqlite --lang zh -o observatory_zh.html`）即可生成单文件、零 CDN、断网可用的中英文双语交互式科研看板：

![PaperLens 中文科研文献可视化分析看板](./docs/assets/dashboard_zh.png)

![PaperLens 多维科研质量与稳健性雷达图](./docs/assets/radar_zh.png)

<details>
<summary>查看英文看板与雷达图预览（View English Observatory & Radar Preview）</summary>

![PaperLens English Research Observatory](./docs/assets/dashboard_en.png)

![PaperLens English Multi-Dimension Radar Chart](./docs/assets/radar_en.png)

</details>

---

## v0.4.0 科研级核心能力

1. **零依赖多源文献导入与建库（`ingest.py` & `paperlens ingest`）**
   - 直接调用 **OpenAlex 开放学术 API** 与 **Crossref Works API**（支持关键词、期刊 ISSN、年份区间、仅开放获取筛选）；
   - 原生解析本地 **BibTeX (`.bib`) / RIS (`.ris`) / CSV / JSON / JSONL**（无缝衔接 Zotero、EndNote、Web of Science、Scopus）；
   - 自动按 DOI 与规范化标题去重，支持 `--analyze` 一条命令完成建库、分析、6 维评分与 FTS5 索引构建。
2. **全中文 / 英文离线交互式科研可视化看板（`dashboard --lang zh|en`）**
   - 单文件、零 CDN、断网即用，双击 `.html` 在浏览器中直接交互；
   - 内置 **5 张核心 KPI 卡**（文献量、全文覆盖率与置信度、h/g 指数、全文开源率 Wilson 95% CI、**Pielou 均匀度 $J'$ 与香农熵 $H'$**）与 **5 张高清矢量 SVG 图表**（五大领域分布、历年发文与开源演进、各学科验证等级 L0–L4 堆叠占比、高频研究方法家族 Top 8、以及**基于 `paper_dimensions` 的多维科研质量雷达图**）；
   - 支持关键词实时检索、多维筛选与排序，以及网页内**一键复制 BibTeX** 与**一键导出 UTF-8 CSV**。
   - 仓库内已附带全中文示例看板：[`examples/sample_observatory_zh.html`](./examples/sample_observatory_zh.html)。
3. **通用多维评分表与自定义框架（`paper_dimensions` & `score-dimension`）**
   - `analyze` 自动为每篇文献生成 6 维标准评分（`paperlens_6d`：实证验证强度、开源可复现性、敏感性与稳健性、理论框架锚定、因果/研究设计、透明度与局限披露）；
   - 支持通过 `paperlens score-dimension` 写入任意自定义多维评审框架（如 12 维顶刊评审体系），手工评分（`source_layer='manual'`）在重跑分析时永远保留。
4. **`--explain` 规则溯源与否定词保护（`paperlens explain`）**
   - 逐条透明展示任意一篇论文命中的具体正则规则、命中章节、频次、原文上下文片段以及置信度加权拆解，方便人工核验与审稿回复；
   - 验证等级提取内置否定词保护，避免将 *"lack of field evacuation drill validation"* 误判为高等级实证验证。
5. **科研统计推断引擎（`stats.py` & `report`）**
   - 所有期刊实证比例均附带 **Wilson 95% 置信区间**；
   - 计量指标覆盖 **h-index、g-index、中位数/四分位距（IQR）、原始香农熵 $H'$ 与 Pielou 归一化均匀度 $J'$**；
   - 跨时期方法趋势变化同时输出 **双比例 $z$ 检验** 与 **双侧精确 Fisher 检验（`fisher_exact_2x2`）**，并在小样本场景自动预警并推荐 Fisher 精确 $p$ 值。
6. **金标准验证与一键学术写作导出（`evaluate`、`cite`、`benchmark`）**
   - 支持 **Accuracy、Macro-F1、Cohen's $\kappa$、线性/二次加权有序 $\kappa_w$、MAE** 及逐条分歧诊断表；
   - 内置 25 篇多学科演示金标准集（`data/gold_sample.jsonl`，$n=25$，每学科 5 篇）：领域路由准确率 96%（$\kappa=0.950$）、开源仓库检测 $F_1=1.0$、纯摘要验证阶梯加权 $\kappa_w=0.651$（$\pm 1$ 级内准确率 80%）。
   - *统计边界说明*：内置 25 篇样本仅用于功能回归测试与方法演示，样本量有限，不代表各学科总体泛化精度；用于正式文献计量或综述论文时建议按目标领域另建人工验证集。
7. **可复现归档就绪（`CITATION.cff` & `.zenodo.json`）**
   - 已内置标准 GitHub 引文元数据 `CITATION.cff` 与 Zenodo 归档元数据 `.zenodo.json`，在 Zenodo 关联本仓库后每次 Release 可自动铸造永久 DOI。

---

## 快速上手与常用命令

> 详细中文教程、参数说明与 FAQ 请阅读 [**《PaperLens 中文完整使用指南》**](./docs/USER_GUIDE_ZH.md)。

### 1. 安装（推荐，跨平台通用，零第三方依赖）

```bash
git clone https://github.com/YuanYuan613/paperlens.git
cd paperlens
pip install -e .
```

> 如需免安装直接运行：macOS / Linux 可用 `PYTHONPATH=src python3 -m paperlens --help`；Windows PowerShell 可用 `$env:PYTHONPATH="src"; python -m paperlens --help`。

### 2. 常用科研工作流

```bash
# 1. 对自带 150 篇演示库做健康体检（含 paper_dimensions 覆盖检查）
paperlens doctor --db data/sample_db.sqlite

# 2. 混合 BM25 + 分面检索
paperlens search --db data/sample_db.sqlite "evacuation" --profile safety_evacuation --limit 5

# 3. 规则溯源：查看某篇论文命中的所有正则、章节与置信度拆解
paperlens explain --db data/sample_db.sqlite "doi:10.1016/j.ssci.2019.01.008"

# 4. 生成带 Wilson 95% CI、h/g 指数、z 检验与 Fisher 精确检验 p 值的统计报告
paperlens report --db data/sample_db.sqlite --out-dir outputs --prefix report

# 5. 生成全中文离线交互式可视化看板（含 5 张矢量图 + 多维雷达图）
paperlens dashboard --db data/sample_db.sqlite --lang zh -o outputs/observatory_zh.html

# 6. 写入自定义多维评审分（手工分永远优先于自动分）
paperlens score-dimension --db data/sample_db.sqlite --paper-id "doi:10.1016/j.ssci.2019.01.008" --framework paperlens_6d --dim-key empirical_validation --score 4.5 --rationale "人工核验原文"

# 7. 从零建库：支持 OpenAlex、Crossref API 以及本地 .bib / .ris / .csv / .json
paperlens ingest --db my_papers.sqlite --openalex "hospital evacuation" --year-min 2020 --max-records 100 --analyze
paperlens ingest --db my_papers.sqlite --crossref "hospital evacuation" --year-min 2020 --max-records 50 --analyze
paperlens ingest --db my_papers.sqlite --file my_zotero.ris --analyze
```

---

## 适用边界与语言说明（FAQ 速查）

- **检索语言边界**：SQLite FTS5 默认使用 `porter unicode61` 分词器，专门面向英文及空格分词语言，**不会对连续中文自动分词**。若管理中文文献库，建议保留英文标题/摘要以便全文检出，或通过外部脚本扩展 trigram / 中文分词器。
- **自定义学科分组**：如需适配实验室或课题组的私有 `domain_tag` / `journal_group`，无需改动源码，通过 `paperlens analyze --db ... --profiles-config custom_profiles.json` 即可无侵入扩展。

---

## 作者与开源协议

- **作者**：Yuan（[@YuanYuan613](https://github.com/YuanYuan613)）
- **仓库地址**：https://github.com/YuanYuan613/paperlens
- **协议**：[MIT License](./LICENSE)
