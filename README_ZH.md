# PaperLens（中文说明 · v0.6.1 跨学科发现引擎开源版）

[![CI](https://github.com/YuanYuan613/paperlens/actions/workflows/ci.yml/badge.svg)](https://github.com/YuanYuan613/paperlens/actions/workflows/ci.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25868626.svg)](https://doi.org/10.5281/zenodo.25868626)
[![PyPI version](https://img.shields.io/pypi/v/paperlens.svg)](https://pypi.org/project/paperlens/)
[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/YuanYuan613/paperlens/blob/main/notebooks/PaperLens_Quickstart_Colab.ipynb)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Dependencies: Zero](https://img.shields.io/badge/dependencies-zero%20stdlib%20only-brightgreen.svg)](#快速上手与常用命令)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](./LICENSE)

**把你的 Zotero 文献库和本地 PDF，变成一个可检索、可分析、可追溯的私人科研数据库：核心零依赖纯本地运行，内置浏览器拖拽工作台（`paperlens serve`）、无截断 PDF 全文 FTS5 检索（中英文免分词库）、防污染 Zotero+PDF 智能合并、13 大学科画像与单文件离线 HTML 交互看板。**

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

## v0.6.1 科研级核心能力

- **🆕 v0.6.1 跨学科 L3 结构发现、5 级研究空白、证据链自检雷达与出版年份截断历史回溯（`paperlens discover` + 网页工作台直用）**：
  - **L3 数学/机制结构类比（零术语重叠跨学科发现）**：内建 12 类中英文跨学科抽象机制指纹（有限容量阻塞、优先级防饥饿公平、CVaR 极端尾风险、多阶段背压路由、多智能体机制设计、级联失效网络韧性等），支持自然口语化中文提问与跨学科自动路由，即使表面词汇完全不同也能跨学科打通高验证方法灵感。
  - **L4 诚实 5 级研究空白分级 + 极性感知假设冲突护栏（`F01–F08`）**：严格按语料密度分级并区分 `L0–L2` 线索与 `L3/L4` 实证先例，杜绝轻易宣称“全球首次”；护栏规则具备否定词感知与已核验约束一致标记，每张方法迁移灵感卡自动附带假设冲突警告、必要改造点与 4 步可证伪验证方案。
  - **非指责式证据链自检雷达 + 出版年份截断历史回溯（`--as-of-year 2020 --backtest` + 网页工作台按钮）**：区分全文与仅摘要语料输出人工复核线索；历史回溯严格限定 `year <= cutoff_year`，自动屏蔽引用数并回退至自动基线快照以排除后期人工覆盖，量化历史前瞻 `Precision@K` 与随机基线提升倍数（`Lift`）。
  - **几十万篇巨量库直连**：SQL 聚合下推 + 预计算 `discovery_motifs` 倒排 + 有界候选池召回，实测 20 万篇 SQLite 语料峰值内存仅约 **7.2 MB**、L3 方法迁移召回 **< 1 秒**。
  - **Windows 双击一键启动**：直接双击 `scripts/Launch_PaperLens_Studio.bat`（或把 `.sqlite` 拖到图标上）即可零命令行打开本地浏览器工作台。

1. **零依赖本地浏览器工作台（`paperlens serve`，小白也能鼠标拖拽用）**
   - 仅用 Python 内置 `http.server` 启动纯本地网页端（127.0.0.1，数据永不上传云端），支持**直接拖入 `.pdf` / Zotero `.ris` / `.bib` / `.csv`**、一键拉取 OpenAlex、一键执行多学科分析与全文索引、毫秒级关键词检索（高亮命中片段 + 弹窗查看 `--explain` 规则溯源），并一键打开或下载离线交互看板。
2. **真·通用多源文献导入 + Zotero/PDF 智能合并（`ingest.py`）**
   - **Zotero 题录 + 本地 PDF 自动合体**：先导入 `.ris`/`.bib` 再扫本地 `--pdf-dir`（或反过来），只要 DOI 或规范化标题匹配，自动将 `fulltext_path`、正文字数与缺失摘要/作者回填到同一条记录中（返回 `merged_existing` 计数），不再当作重复记录跳过；
   - **本地 PDF 离线元数据清洗**：自动过滤 ScienceDirect/Elsevier/Springer/arXiv 页眉、下载版权声明与 URL 等噪音行，不联网也能提取干净的标题与作者；可选 `--crossref-enrich` 联网补全期刊、年份与被引数；
   - 零依赖调用 **OpenAlex 开放学术 API** 与 **Crossref Works API**，原生解析 **BibTeX / RIS / CSV / JSON / JSONL**。
3. **真·PDF 正文 FTS5 全文检索（英文 `porter` + 零依赖中文 `trigram`）**
   - `papers_fts` 现已将剔除 References 后的 **PDF 正文内容（`fulltext_body`）** 直接编入 SQLite FTS5 索引（默认开启，也可加 `--no-fulltext-index` 缩小体积），正文独有方法词、数据集名或公式术语皆可毫秒命中并高亮片段；
   - 利用 SQLite 3.34+ 原生 `trigram` 分词器，**无需安装 jieba 或任何第三方 NLP 库**即可直接搜索中文子串（1–2 字短词自动回退 `LIKE`）。
4. **13 大主流学科画像 + 团队 CSV 多维评分协作（`examples/profiles/` & `export/import-dimensions`）**
   - 内置 5 大核心画像 + `examples/profiles/` 开箱即用 **8 套热门主流学科 JSON 模板**（生物医学、经济学因果推断、材料化学、心理学/教育学、管理/商科、机械/机器人/能源工程、环境/气候、法学/公共政策），共覆盖 **13 大学科门类**；
   - 支持 `export-dimensions-template` 导出 UTF-8 BOM 表格（Excel / 飞书 / Notion 打开不乱码，支持 `--blank` 盲审模式）以及 `import-dimensions` 批量写回人工核验分（自动标记 `source_layer='manual'`，永远覆盖自动分）。
5. **全中文 / 英文离线交互式看板 + 规则溯源与统计引擎（`dashboard` / `explain` / `report` / `evaluate`）**
   - 单文件、零 CDN、断网即用，含 5 张 KPI 卡、5 张矢量 SVG 图表（含 6 维雷达图）、实时检索筛选与一键导出 BibTeX/CSV；
   - `paperlens explain` 逐条展示命中正则、章节作用域、原文片段与置信度拆解，内置否定词保护；统计引擎覆盖 **Wilson 95% CI**、**h/g 指数**、**中位数/IQR**、**香农熵 $H'$ 与 Pielou 均匀度 $J'$**、**双比例 $z$ 检验 + 双侧精确 Fisher 检验** 与 **Cohen's $\kappa$ / 加权有序 $\kappa_w$**。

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
# 0. 最省心：直接启动零依赖本地网页端（浏览器拖拽导入 PDF / Zotero .ris / .bib，一键分析看看板）
paperlens serve --db my_papers.sqlite

# 1. Zotero 题录 + 本地 PDF 黄金组合：同 DOI/同标题自动合并补全全文，不会重复建档
paperlens ingest --db my_papers.sqlite --file my_zotero.ris --fts-tokenizer trigram
paperlens ingest --db my_papers.sqlite --pdf-dir ./my_pdfs/ --recursive --crossref-enrich --analyze

# 2. 中文 / 多语言真·全文检索（标题 + 摘要 + PDF 正文一键搜）
paperlens rebuild-fts --db my_papers.sqlite --fts-tokenizer trigram
paperlens search --db my_papers.sqlite "因果推断" --limit 10

# 3. 团队多维评分协作：导出 Excel/飞书表格 -> 人工打分 -> 批量写回（manual > auto）
paperlens export-dimensions-template --db my_papers.sqlite --framework paperlens_6d -o outputs/to_review.csv
paperlens import-dimensions --db my_papers.sqlite --file outputs/to_review.csv --framework paperlens_6d

# 4. 使用社区跨学科模板（13 大主流学科覆盖，examples/profiles/ 下含 8 套 JSON 模板）
paperlens analyze --db my_papers.sqlite --profiles-config examples/profiles/biomedicine_clinical.json

# 5. 生成全中文离线交互式可视化看板（含 5 张矢量图 + 多维雷达图）
paperlens dashboard --db data/sample_db.sqlite --lang zh -o outputs/observatory_zh.html

# 6. 规则溯源 & 统计报告（Wilson 95% CI, h/g 指数, z 检验 + Fisher 精确检验）
paperlens explain --db data/sample_db.sqlite "doi:10.1038/s41586-025-09422-z"
paperlens report --db data/sample_db.sqlite --out-dir outputs --prefix report
```

---

## 适用边界与方法学说明（FAQ 速查）

- **自动分类与 6 维评分的定位**：PaperLens 自动生成的验证等级（`L0–L4`）和 6 维分数是**可追溯的辅助筛查与待人工核验指标**，而不是替代同行评审的“客观打分”。每条结果均可通过 `paperlens explain` 查看命中的具体规则与原文片段，并支持团队 CSV 写回人工覆盖（`manual > auto`）。
- **先验标签 vs 零先验盲测边界**：内置 25 篇金标准样本（`data/gold_sample.jsonl`）仅用于功能回归测试与演示，且演示库中包含来源领域/期刊先验（因此领域路由达 96%）；面对完全无领域标签的新杂合文献库，零先验盲测准确率会低于带先验场景。用于正式文献计量或系统综述论文时，建议按目标领域另建人工验证集并跑 `paperlens evaluate`。
- **真·全文检索与体积控制**：默认将剔除 References 后的 PDF 正文编入 `papers_fts.fulltext_body`；如库内 PDF 数量极多且仅需按标题/摘要检索以控制数据库体积，可在 `analyze` / `rebuild-fts` 时传入 `--no-fulltext-index`。
- **中文 / 多语言检索**：默认 `porter` 分词器面向英文；搜索中文/日文/韩文文献时，在 `ingest`、`analyze` 或 `rebuild-fts` 中加上 `--fts-tokenizer trigram`（SQLite 3.34+ 原生零依赖支持，1–2 字短词自动回退 `LIKE`）。
- **自定义学科模板**：无需改动源码，可直接复用 `examples/profiles/` 下的 8 套主流学科 JSON 模板，或按 [`docs/CONTRIBUTING_PROFILES.md`](./docs/CONTRIBUTING_PROFILES.md) 编写并提交新学科 PR。

---

## 作者与开源协议

- **作者**：Yuan（[@YuanYuan613](https://github.com/YuanYuan613)）
- **仓库地址**：https://github.com/YuanYuan613/paperlens
- **协议**：[MIT License](./LICENSE)
