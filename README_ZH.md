# PaperLens（中文说明 · v0.5.0 普适科研开源版）

[![CI](https://github.com/YuanYuan613/paperlens/actions/workflows/ci.yml/badge.svg)](https://github.com/YuanYuan613/paperlens/actions/workflows/ci.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25868626.svg)](https://doi.org/10.5281/zenodo.25868626)
[![PyPI version](https://img.shields.io/pypi/v/paperlens.svg)](https://pypi.org/project/paperlens/)
[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/YuanYuan613/paperlens/blob/main/notebooks/PaperLens_Quickstart_Colab.ipynb)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Dependencies: Zero](https://img.shields.io/badge/dependencies-zero%20stdlib%20only-brightgreen.svg)](#快速上手与常用命令)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](./LICENSE)

**零依赖本地科研文献库、系统综述与文献计量工具包：直接导入本地 PDF 文件夹、Zotero / EndNote（`.ris`/`.bib`）与 OpenAlex / Crossref，原生支持中文全文检索、PRISMA 证据矩阵导出、团队 Excel/飞书多维评分协作，以及一键生成全中文离线交互式 HTML 科研分析看板（不会命令行也可直接点上方 Colab 一键运行）。**

[English README](./README.md) · [**在线体验中文交互看板 (Live Demo)**](https://yuanyuan613.github.io/paperlens/sample_observatory_zh.html) · [**零命令行 Colab 在线体验**](https://colab.research.google.com/github/YuanYuan613/paperlens/blob/main/notebooks/PaperLens_Quickstart_Colab.ipynb) · [Live Demo (EN)](https://yuanyuan613.github.io/paperlens/sample_observatory.html) · [**中文完整使用指南 (`docs/USER_GUIDE_ZH.md`)**](./docs/USER_GUIDE_ZH.md) · [方法学与统计公式规范](./docs/METHODOLOGY.md) · [社区学科模板指南](./docs/CONTRIBUTING_PROFILES.md) · [更新日志](./CHANGELOG.md)

---

## 在线体验 & 全中文离线交互式科研看板预览

> **无需安装，浏览器直接体验交互效果：**  
> **[打开全中文科研文献交互看板 Live Demo](https://yuanyuan613.github.io/paperlens/sample_observatory_zh.html)** ｜ **[Open English Observatory Live Demo](https://yuanyuan613.github.io/paperlens/sample_observatory.html)**

一条命令（`paperlens dashboard --db data/sample_db.sqlite --lang zh -o observatory_zh.html`）即可生成单文件、零 CDN、断网可用的中英文双语交互式科研看板：

![PaperLens 中文科研文献可视化分析看板](./docs/assets/dashboard_zh.png)

![PaperLens 多维科研质量与稳健性雷达图](./docs/assets/radar_zh.png)

<details>
<summary>查看英文看板与雷达图预览（View English Observatory & Radar Preview）</summary>

![PaperLens English Research Observatory](./docs/assets/dashboard_en.png)

![PaperLens English Multi-Dimension Radar Chart](./docs/assets/radar_en.png)

</details>

---

## v0.5.0 科研级核心能力

1. **真·通用多源文献导入（本地 PDF 文件夹 + API + 题录文件，`ingest.py`）**
   - **本地 PDF 文件夹批量导入（`--pdf-dir`）**：安装可选组件 `pip install "paperlens[pdf]"` 后，直接扫描本地 `*.pdf`（支持 `--recursive`），自动提取全文并缓存到章节切片流水线、正则识别首页 DOI，可选 `--crossref-enrich` 联网自动补全作者/期刊/年份/被引数；
   - 零依赖调用 **OpenAlex 开放学术 API** 与 **Crossref Works API**，原生解析本地 **BibTeX (`.bib`) / RIS (`.ris`) / CSV / JSON / JSONL**（无缝衔接 Zotero、EndNote、WoS、Scopus）；
   - 自动按 DOI 与规范化标题/哈希幂等去重，支持 `--analyze` 一条命令完成建库、分析、6 维评分与 FTS5 索引构建。
2. **零依赖中文 / 多语言全文检索（`--fts-tokenizer trigram` & `rebuild-fts`）**
   - 利用 SQLite 3.34+ 原生 `trigram` 分词器，**无需安装 jieba 或任何第三方 NLP 库**，直接支持连续中文子串检出，并对 1–2 字短词自动降级到 `LIKE` 精确匹配；
   - 老库随时可通过 `paperlens rebuild-fts --db my_papers.sqlite --fts-tokenizer trigram` 无损切换分词器。
3. **跨学科社区模板库 + 团队 CSV 多维评分协作（`examples/profiles/` & `export/import-dimensions`）**
   - 除内置 5 大领域画像外，仓库 `examples/profiles/` 开箱即用提供 **8 套热门主流学科 JSON 模板**：**生物医学与临床试验**（`biomedicine_clinical.json`）、**经济学与因果推断**（`economics_causal.json`）、**材料与化学储能**（`materials_chemistry.json`）、**心理学与教育学**（`psychology_education.json`）、**管理学与商科/信息系统**（`management_business.json`）、**机械/机器人/电气与能源工程**（`engineering_energy_robotics.json`）、**环境科学/气候与遥感**（`environmental_climate.json`）、**法学/政治学与公共政策**（`law_public_policy.json`），共覆盖 **13 大学科门类**；
   - 支持 `export-dimensions-template` 导出 UTF-8 BOM 表格（Excel / 飞书 / Notion 打开不乱码，支持 `--blank` 盲审模式）以及 `import-dimensions` 批量写回人工核验分（自动标记 `source_layer='manual'`，永远覆盖自动分）。
4. **全中文 / 英文离线交互式科研可视化看板（`dashboard --lang zh|en`）**
   - 单文件、零 CDN、断网即用，双击 `.html` 在浏览器中直接交互；
   - 内置 **5 张核心 KPI 卡**（文献量、全文覆盖率与置信度、h/g 指数、全文开源率 Wilson 95% CI、**Pielou 均匀度 $J'$ 与香农熵 $H'$**）与 **5 张高清矢量 SVG 图表**（五大领域分布、历年发文与开源演进、各学科验证等级 L0–L4 堆叠占比、高频研究方法家族 Top 8、以及**基于 `paper_dimensions` 的多维科研质量雷达图**）；
   - 支持关键词实时检索、多维筛选与排序，以及网页内**一键复制 BibTeX** 与**一键导出 UTF-8 CSV**。
5. **`--explain` 规则溯源、统计推断引擎与金标准验证（`explain` / `report` / `evaluate` / `benchmark`）**
   - `paperlens explain` 逐条展示命中正则、章节作用域、原文片段与置信度拆解，且验证等级提取内置否定词保护；
   - 统计引擎覆盖 **Wilson 95% CI**、**h/g 指数**、**中位数/IQR**、**香农熵 $H'$ 与 Pielou 均匀度 $J'$**、**双比例 $z$ 检验 + 双侧精确 Fisher 检验**（小样本自动预警）；
   - `evaluate` 支持 **Accuracy、Macro-F1、Cohen's $\kappa$、线性/二次加权有序 $\kappa_w$、MAE**，内置 25 篇多学科演示金标准集（领域路由准确率 96%，开源仓库检测 $F_1=1.0$，纯摘要验证阶梯 $\kappa_w=0.651$）。

---

## 快速上手与常用命令

> 详细中文教程、参数说明与 FAQ 请阅读 [**《PaperLens 中文完整使用指南》**](./docs/USER_GUIDE_ZH.md)。

### 1. 安装（推荐，跨平台通用）

```bash
pip install paperlens          # 零依赖核心版（仅需 Python 3.10+ 标准库）
pip install "paperlens[pdf]"   # 可选：增加本地 PDF 文件夹批量导入（pypdf>=4.0）
```

如需源码安装并直接使用内置的 150 篇多学科演示库（`data/sample_db.sqlite`）：

```bash
git clone https://github.com/YuanYuan613/paperlens.git
cd paperlens
pip install -e .
```

### 2. 常用科研工作流

```bash
# 1. 从本地 PDF 文件夹一键导入并自动提取 DOI + 章节切片 + 分析
paperlens ingest --db my_papers.sqlite --pdf-dir ./my_pdfs/ --recursive --crossref-enrich --analyze

# 2. 中文 / 多语言文献库：启用零依赖 trigram 分词器（随时也可对老库 rebuild-fts）
paperlens ingest --db cn_papers.sqlite --file my_zotero.ris --fts-tokenizer trigram --analyze
paperlens rebuild-fts --db cn_papers.sqlite --fts-tokenizer trigram
paperlens search --db cn_papers.sqlite "医院疏散" --limit 10

# 3. 团队多维评分协作：导出 Excel/飞书表格 -> 人工打分 -> 批量写回（manual > auto）
paperlens export-dimensions-template --db my_papers.sqlite --framework paperlens_6d -o outputs/to_review.csv
paperlens import-dimensions --db my_papers.sqlite --file outputs/to_review.csv --framework paperlens_6d

# 4. 使用社区跨学科模板（生物医学 / 经济学因果推断 / 材料化学）
paperlens analyze --db my_papers.sqlite --profiles-config examples/profiles/biomedicine_clinical.json

# 5. 生成全中文离线交互式可视化看板（含 5 张矢量图 + 多维雷达图）
paperlens dashboard --db data/sample_db.sqlite --lang zh -o outputs/observatory_zh.html

# 6. 规则溯源 & 统计报告（Wilson 95% CI, h/g 指数, z 检验 + Fisher 精确检验）
paperlens explain --db data/sample_db.sqlite "doi:10.1016/j.ssci.2019.01.008"
paperlens report --db data/sample_db.sqlite --out-dir outputs --prefix report
```

---

## 适用边界与语言说明（FAQ 速查）

- **中文 / 多语言检索**：默认 `porter` 分词器面向英文及空格分词语言；如需直接搜索中文/日文/韩文文献，只需在 `ingest`、`analyze` 或 `rebuild-fts` 时加上 `--fts-tokenizer trigram`（SQLite 3.34+ 原生零依赖支持，1–2 字短词自动回退 `LIKE`）。
- **自定义学科模板**：无需改动源码，可直接复用 `examples/profiles/` 下的 JSON 模板，或按 [`docs/CONTRIBUTING_PROFILES.md`](./docs/CONTRIBUTING_PROFILES.md) 编写并提交新学科 PR。
- **统计边界说明**：内置 25 篇金标准样本（`data/gold_sample.jsonl`）仅用于功能回归测试与方法演示，不代表各学科总体泛化精度；用于正式文献计量或综述论文时建议按目标领域另建人工验证集。

---

## 作者与开源协议

- **作者**：Yuan（[@YuanYuan613](https://github.com/YuanYuan613)）
- **仓库地址**：https://github.com/YuanYuan613/paperlens
- **协议**：[MIT License](./LICENSE)
