# PaperLens 中文完整使用指南（v0.5.0）

这份指南面向科研人员、研究生与高校竞赛团队，完整演示如何用 **PaperLens** 从本地 PDF 文件夹或公开学术 API 构建本地论文库、开启零依赖中文 `trigram` 检索、运行多学科方法学分析与团队多维评分协作、生成**全中文离线交互式可视化看板**、导出 BibTeX / PRISMA 证据矩阵，并用真实已发表顶刊基线对自己的论文手稿做客观体检。

> **核心全程零外部依赖**：只需安装 Python 3.10+，无需配置 PyTorch、Pandas、GPU 或付费大模型 API；仅在需要解析本地 PDF 时按需安装可选组件 `pypdf>=4.0`。

---

## 一、安装与环境检查

```bash
pip install paperlens          # 零依赖核心版
pip install "paperlens[pdf]"   # 可选：增加本地 PDF 文件夹批量导入
```

如需从源码安装并体验自带的 150 篇多学科演示库：

```bash
git clone https://github.com/YuanYuan613/paperlens.git
cd paperlens
pip install -e .
```

如果不方便 `pip install`，也可以直接免安装运行：

```powershell
# Windows PowerShell
$env:PYTHONPATH = "src"
python -m paperlens --help
```

```bash
# macOS / Linux
PYTHONPATH=src python3 -m paperlens --help
```

---

## 二、30 秒上手：用自带的 150 篇多学科演示库跑通全流程

仓库自带 `data/sample_db.sqlite`（150 篇公开题录元数据，横跨 5 大研究领域）：

```bash
# 1. 数据库完整性与健康体检
paperlens doctor --db data/sample_db.sqlite

# 2. 查看内置的 5 大领域分析画像
paperlens profiles

# 3. 混合检索（SQLite FTS5 BM25 排序 + 多维筛选）
paperlens search --db data/sample_db.sqlite "hospital evacuation" --profile safety_evacuation --limit 5

# 4. 生成带 Wilson 95% 置信区间、h/g 指数、z 检验 p 值的统计报告
paperlens report --db data/sample_db.sqlite --out-dir outputs --prefix demo_report

# 5. 生成全中文离线交互式可视化科研看板（双击 HTML 即可在浏览器使用）
paperlens dashboard --db data/sample_db.sqlite --lang zh -o outputs/observatory_zh.html

# 6. 用内置 25 篇金标准集评测自动标签准确率与 Cohen's κ
paperlens evaluate --db data/sample_db.sqlite --gold data/gold_sample.jsonl
```

---

## 三、从零构建你自己的本地论文库（`paperlens ingest`）

PaperLens 内置了零依赖导入器，支持直接从 **OpenAlex API**、**Crossref Works API** 或本地 **BibTeX (`.bib`) / RIS (`.ris`) / CSV / JSON / JSONL** 文件自动去重入库。

### 方式 1：直接从 OpenAlex 或 Crossref 按主题/期刊 ISSN 批量导入

```bash
# 示例 A：按关键词抓 Safety Science（ISSN 0925-7535）近 6 年文献并自动分析建索引
paperlens ingest --db my_papers.sqlite \
  --openalex "hospital evacuation" \
  --issn 0925-7535 \
  --year-min 2020 --year-max 2026 \
  --max-records 100 \
  --domain evacuation_safety \
  --analyze

# 示例 B：从 Crossref Works API 按关键词抓取高被引论文
paperlens ingest --db my_papers.sqlite \
  --crossref "pedestrian evacuation simulation" \
  --year-min 2020 --max-records 50 \
  --domain evacuation_safety \
  --analyze

# 示例 C：抓取开放获取（OA）的多智能体推理文献
paperlens ingest --db my_papers.sqlite \
  --openalex "multi-agent reasoning" \
  --year-min 2023 \
  --oa-only --max-records 80 \
  --domain ai_agents \
  --analyze
```

### 方式 2：导入从 Zotero / EndNote / Web of Science / Scopus 导出的 `.bib`、`.ris` 或 `.csv`

```bash
paperlens ingest --db my_papers.sqlite \
  --file my_zotero_export.ris \
  --domain safety_evacuation \
  --journal-group "My Reading List" \
  --analyze
```

### 方式 3：直接批量导入本地 PDF 文件夹（需 `pip install "paperlens[pdf]"`）

```bash
# 扫描本地 PDF 文件夹（--recursive 递归子目录，--crossref-enrich 按 DOI 自动补全作者/期刊/年份/被引数）
paperlens ingest --db my_papers.sqlite \
  --pdf-dir ./my_pdfs/ \
  --recursive \
  --crossref-enrich \
  --analyze
```

### 方式 4：中文 / 多语言文献库启用零依赖 `trigram` 检索

```bash
# 建库或分析时指定 --fts-tokenizer trigram（SQLite 3.34+ 原生零依赖支持中文子串检索）
paperlens ingest --db cn_papers.sqlite --file cn_refs.ris --fts-tokenizer trigram --analyze

# 已有旧库也可随时一键重建索引，无需重跑分析
paperlens rebuild-fts --db cn_papers.sqlite --fts-tokenizer trigram
paperlens search --db cn_papers.sqlite "医院疏散" --limit 10
```

> 重复运行 `ingest` 会自动按 `DOI` 和规范化标题/哈希去重，不会产生脏数据。

---

## 四、全中文分析可视化看板（`paperlens dashboard --lang zh`）

运行下面一条命令即可生成**单文件、纯离线、零 CDN** 的全中文科研分析看板：

```bash
paperlens dashboard --db my_papers.sqlite --lang zh -o outputs/科研文献看板.html
```

双击生成的 `.html` 文件，即可在浏览器中离线使用以下功能：
1. **顶部 5 张核心 KPI 卡**：文献总数与年份跨度、全文覆盖率与置信度、库内 **h-index / g-index** 与被引中位数/IQR、全文开源代码率（附 **Wilson 95% 置信区间**）、**Pielou 均匀度 $J'$（附原始香农熵 $H'$）**。
2. **5 张高清矢量 SVG 科研图表**：
   - 五大研究领域分布柱状图；
   - 历年发文量与开源代码演进双层趋势图；
   - **各学科验证等级（L0–L4）堆叠占比图**（悬停显示精确篇数与比例）；
   - 高频核心研究方法家族 Top 8 分布图；
   - **多维科研质量与稳健性雷达图**（基于 `paper_dimensions`，同时对比全库均值与 Top 3 学科分布）。
3. **重点顶刊实证基线表**：对比各顶刊的 `L0–L2` 占比、`L3–L4` 占比与全文开源率（全部带 Wilson 95% 置信区间）。
4. **交互式文献检索与多维筛选台**：
   - 支持空格分隔多关键词实时检索（覆盖标题、期刊、方法、指标、作者与中文领域名）；
   - 按领域画像、验证等级（L0–L4）、仅看全文、仅看含代码仓库、按被引/年份/验证等级排序；
   - **一键复制当前筛选结果的 BibTeX** 或 **一键下载 UTF-8 CSV 表格**。

---

## 五、科研核心进阶工作流

### 1. 非破坏式多学科分析、规则溯源（`--explain`）与多维评分

如果你想核查某篇论文为什么被判定为某个验证等级或方法家族，直接运行规则溯源：

```bash
# 查看命中的具体正则、章节作用域、原文片段与置信度拆解（也支持 --json）
paperlens explain --db my_papers.sqlite "doi:10.1016/j.ssci.2019.01.008"
# 等价写法：
paperlens analyze --db my_papers.sqlite --explain "doi:10.1016/j.ssci.2019.01.008"
```

如果你希望在课题组或竞赛团队中用 Excel / 飞书表格 / Notion 协作完成批量人工多维打分，可使用导入/导出工作流：

```bash
# 1. 导出 UTF-8 BOM 评分表（加 --blank 可导出空白盲审模板）
paperlens export-dimensions-template --db my_papers.sqlite \
  --framework paperlens_6d -o outputs/to_review.csv

# 2. 团队填写 score / rationale / reviewer 后批量写回（自动标记 source_layer='manual'，永久覆盖自动分）
paperlens import-dimensions --db my_papers.sqlite \
  --file outputs/to_review.csv --framework paperlens_6d
```

如果你只想对单篇论文写入人工核定的多维评审分（如 6 维或自定义 12 维框架，并同步体现在看板雷达图中）：

```bash
paperlens score-dimension --db my_papers.sqlite \
  --paper-id "doi:10.1016/j.ssci.2019.01.008" \
  --framework paperlens_6d \
  --dim-key empirical_validation --dim-label "Empirical Validation" \
  --score 4.5 --rationale "人工复核原文实证数据"
```

当你人工精读完某篇核心论文、希望锁定它的验证等级或方法分类时，使用 `override` 命令：

```bash
paperlens override --db my_papers.sqlite \
  --paper-id "doi:10.1016/j.jobe.2025.113780" \
  --field validation_tier --value 1 \
  --note "核对原文：高层住院楼 ABM 仿真，文献参数锚定，无现场演练"
```

此后无论再运行多少次 `paperlens analyze`，人工核对的标签永远优先于自动标签，且不会改动任何历史兼容表。

### 2. 用目标顶刊的真实已发表样本评审你的手稿（`benchmark`）

```bash
paperlens benchmark --db my_papers.sqlite \
  path/to/my_manuscript.md \
  --journal "Safety Science" \
  --supplement path/to/supplementary.md \
  -o outputs/manuscript_benchmark.md
```

输出内容包括：
- 稿件的方法学指纹、验证等级与主张克制程度；
- **投稿前硬伤自动自检**：是否残留 `upon reasonable request`、是否有公开仓库链接、是否含 AI 使用声明、盲审材料是否残留中文字符或本机绝对路径；
- **目标期刊真实实证容忍区**：展示该期刊已发表论文中 $L \le 2$ 占比、开源代码率与最常主动承认的局限；
- **TF-IDF 余弦相似度最高的同刊 Top 10 对标范文**与**跨刊 Top 10 对标范文**。

### 3. 一键导出论文综述素材（`cite`）

```bash
# 导出可直接粘进论文的 PRISMA 证据综合矩阵（Markdown 表格）
paperlens cite --db my_papers.sqlite "hospital evacuation" --format matrix --limit 25 -o outputs/evidence_matrix.md

# 导出 BibTeX 引文库（LaTeX / Overleaf 直接使用）
paperlens cite --db my_papers.sqlite "hospital evacuation" --format bib --limit 25 -o outputs/refs.bib

# 导出 RIS 引文库（Zotero / EndNote 一键导入）
paperlens cite --db my_papers.sqlite "hospital evacuation" --format ris --limit 25 -o outputs/refs.ris
```

### 4. 金标准量表验证与误差审计（`evaluate`）

如果你把 PaperLens 用于正式文献计量论文或系统综述，建议人工抽检 30–100 篇文献写成 JSONL（参考 `data/gold_sample.jsonl`），然后运行：

```bash
paperlens evaluate --db my_papers.sqlite --gold my_gold.jsonl -o outputs/gold_eval.md
```

系统会自动报告 **Accuracy、Macro-F1、Cohen's $\kappa$、有序加权 $\kappa_w$、MAE**，并列出全部不一致条目方便你在论文的 *Methods / Validation* 章节如实报告信度指标。

---

## 六、常见问题（FAQ）

1. **为什么有些纯摘要论文被标成 `L0`？**  
   PaperLens 采用**保守证据原则**：摘要通常不写具体网格收敛或完整局限，未在摘要中检出不代表原文没有。将本地纯文本接入后，全文置信度与召回率会显著提升。
2. **如何安全分享自己的数据库给合作者或开源社区？**  
   永远不要直接共享含付费全文的数据库，用 `paperlens make-sample --source-db my_papers.sqlite --target-db share_sample.sqlite --per-profile 30` 一键生成脱敏公开题录样本库。
3. **支持中文全文检索吗？**  
   **支持！** 在 `ingest`、`analyze` 或 `rebuild-fts` 时加上 `--fts-tokenizer trigram`，PaperLens 会启用 SQLite 3.34+ 原生 `trigram` 分词器（**零第三方依赖**），直接搜索任意 3 字及以上中文连续子串，且对 1–2 字短词自动回退 `LIKE` 匹配。
4. **如何接入生物医学、经济学、材料化学或自己课题组的学科规则，而不改动源码？**  
   直接引用 `examples/profiles/` 下预置的 3 个跨学科 JSON 模板（`biomedicine_clinical.json`、`economics_causal.json`、`materials_chemistry.json`），或按 [`docs/CONTRIBUTING_PROFILES.md`](./CONTRIBUTING_PROFILES.md) 编写自定义 JSON 后运行 `paperlens analyze --db my_papers.sqlite --profiles-config my_profiles.json`。
5. **如何了解每个统计公式的精确定义？**  
   请参阅 [`docs/METHODOLOGY.md`](./METHODOLOGY.md)（含 Wilson 95% 置信区间、双比例 $z$ 检验与小样本预警、h/g 指数、原始香农熵 $H'$ 与 Pielou 均匀度 $J'$、线性/二次加权 $\kappa_w$ 完整公式）。
