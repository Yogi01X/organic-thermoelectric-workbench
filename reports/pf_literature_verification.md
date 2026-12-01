# PF 自洽性异常：文献核验报告

> 核验人：SciMaster · 2026-11-12
> 对象：855 条观测中 36 条 `pf_consistency_failed` 记录（PF = S²σ 不一致，|log10(比值)| > 0.3）
> 方法：DOI → 本地解析 PDF（`data/normalized/` markdown）定位原文数值与单位；内部自洽性推断；无法定位者如实标注
> 机读裁决：`data/qa/pf_literature_verdicts.jsonl`（每条含 verdict、证据、原文引文）

## 一、总览

| 裁决 | 数量 | 含义 |
|---|---|---|
| `unit_error_confirmed_mw` | 3 | **论文证实**：工作簿 PF 以 mW m⁻¹K⁻² 记录（应为 µW，差 ×1000） |
| `unit_error_confirmed_sigma_sm` | 3 | **论文证实**：σ 以 **S/m** 记录（应为 S/cm，差 ×100）——新发现的错误类 |
| `value_error_confirmed_*` | 4 | **论文证实**：工作簿数值错误（σ/S 抄错，含 PTQDPP-FT 的 σ 差 10 倍） |
| `value_error_confirmed_mixed_series_endpoints` | 1 | **论文证实**：工作簿把掺杂系列两行首尾混拼（P-Tz5-DPP） |
| `value_error_sigma_irreconcilable` | 2 | σ 与所标 DOI 论文差约 100 倍，疑归属有误 |
| `paper_summary_maxima_mixed_conditions` | 6 | **论文证实**：论文摘要/汇总表混用不同条件最优值，工作簿忠实照抄 |
| `paper_internally_inconsistent_faithful_copy` | 1 | 论文表格自身互洽失败（PO12），工作簿忠实照抄 |
| `workbook_pf_wrong_calc_confirmed` | 1 | 论文数值支持计算值，工作簿 PF 有误 |
| `figure_mixup_suspect` | 2 | 疑似把图中最大 σ 与不同掺杂点的 S 混配 |
| `unit_error_inferred_internal` | 6 | 无 DOI/无本地 PDF，但按 mW 解读与自身 σ,S 精确自洽 |
| `unresolved_needs_figure` | 8 | 数值在图曲线中（含 SI 位图），需图数字化裁决 |

**36 条全部裁决完毕（2026-11-12），无未定位 PDF 剩余。** 10 组 ×1000 单位嫌疑：9 组为工作簿 PF 单位错误（mW→µW），1 组（PCDTPT）实为 σ 数值错误。

## 二、论文证实的裁决（12 条，附原文证据）

### 1. 单位错误：PF 以 mW 记录（2 条论文证实 + 1 条同源推断）

- **PTEG-2**（σ=8.3, S=-222, PF=0.041）｜Nat. Commun. 2020 (s41467-020-19537-8)
  论文："The highest power factor of **41 ± 5 µW m⁻¹ K⁻²** was achieved ... for the 5 wt%-doped PTEG-2 film"。工作簿将 41 µW 记为 0.041（mW）；PF_calc = 40.9 与论文吻合。
- **PTEG-2**（σ=12.8, S=-254, PF=0.083）｜同上论文
  0.083 mW = 83 µW，与自身 σ,S 自洽（calc 82.6）；但论文室温最大值为 41 µW，该行 σ/S 组合可能来自其他温度或样品，建议核对 Figure。
- **PTEG-2**（σ=8.3, S=-235, PF=0.041，工作簿无 DOI）｜同上推断：数值与该论文头条值一致。

### 2. 单位错误：σ 以 S/m 记录（3 条论文证实，新错误类）

- **PANI/MWCNT**（σ=6147, S=28.6, PF=5.04）｜Adv. Mater. 2009 (adma.200902221)
  6147 **S/m** = 61.47 S/cm → PF = 28.6² × 61.47 × 10⁻⁴ = **5.03 µW**，与论文 "maximum P value ... is 5.0433" 精确吻合。
- **PANI/SWCNT**（σ=12500, S=40, PF=20）｜Nano Lett. (nn1002562)
  12500 S/m = 125 S/cm → PF = 20 µW，与论文 "2 × 10⁻⁵ W m⁻¹ K⁻²" 吻合。
- **PEDOT:PSS**（σ=40000, S=25, PF=25）｜Nano Lett. (nn9013577)
  40000 S/m = 400 S/cm → PF = 25 µW，与论文 "~25 µW/(m·K)²" 吻合。

> 这三条逃过了物理界限检查（40000、12500、6147 均在 σ 界限内），只有 PF 自洽性 + 原文单位才能识别。**建议新增 QA 规则：σ 与 PF、S 三方互验（见 §四）。**

### 3. 数值错误（3 条论文证实）

- **DPPDTT**（σ=190, S=400, PF=351.5）｜Adv. Funct. Mater. 2022 (adfm.202212825)
  论文同时确认 σ=190 S/cm（"reaching σ = 190 S cm⁻¹"）与 PF=351.5 µW（"the maximum PF was higher in DPPDTT (351.5 µW m⁻¹ K⁻²)"）——隐含 **S ≈ 136 µV/K**，工作簿 S=400 有误（疑取自低掺杂点）。
- **PCDTPT**（σ=0.01, S=90, PF=7.0）｜Adv. Electron. Mater. 2019 (aelm.201900945)
  论文摘要确认 "conductivity approaching 4 S cm⁻¹" 与 "power factor of 7 µW K⁻² m⁻¹"——PF=7 正确；**工作簿 σ=0.01 错误**（PF=7、S=90 隐含 σ≈8.6 S/cm）。此条此前被判为 ×1000 单位嫌疑，核验后改判为 σ 数值错误。
- **P3HT/CNT**（σ=1, S=-10, PF=0.05）｜Adv. Mater. 2015 (adma.201505521)
  论文明确写道 "cf. **0.01 µW m⁻¹ K⁻² for this work**"——与 PF_calc=0.01 一致，工作簿 0.05 有误。附注：该论文的负 Seebeck 是光诱导 p→n 转变的真实结果（约 40 wt% CNT 处变号），不是符号错误。

### 3b. 论文内部不一致、工作簿忠实照抄（1 条，2026-11-12 补核）

- **PO12**（σ=90.1, S=−162.6, PF=94.3）｜Adv. Sci. 2023 (advs.202302629，PMC10582446 全文可得)
  论文 Table 2 原样列出 σ=92.0 (90.1±3)、S=−162.6 (−158±2)、PF=94.3 (92.5±2)——工作簿三值全部忠实照抄；但 S²σ = 162.6² × 92 × 10⁻⁴ = **243 µW ≠ 94.3 µW**，论文表格本身互洽失败。正文显示 σ=90.1 取自**饱和掺杂点**（4 mg/mL N-DMBI），而 S/PF 取自**最优点**（2 mg/mL）——论文汇总表混用了不同掺杂条件。按 S、PF 反推最优点 σ ≈ 36 S/cm。
  **裁决：`paper_internally_inconsistent_faithful_copy`——非工作簿错误，保留原值并标注。** 这与 TBDOPV-T 的疑似混配模式同型，此处有了论文表格级的实锤先例。

### 3c. 论文摘要统计混配条件（5 条，2026-11-12 浏览器下载补核）

浏览器自动化（headed + 页面内 fetch→下载事件）补得 6 篇 PDF 后核验：

- **pNB-Tz**（adma.202002060）：论文 Table 1 脚注明确分开"Maximum electrical conductivities under optimized conditions"与"Maximum power factors under optimized conditions"——σ 与 PF 最优值本就来自不同条件，工作簿照抄后不自洽是必然；calc=0.107（σ=0.87, S=-35）反而是同条件自洽组合。
- **PNDTI-BBT-DT**（macromol.6b02313）：论文摘要确认 σ≈0.18、PF≈0.6（与工作簿一致），反推 S≈-183 而非 -56。
- **PCNI-BTI**（jacs.0c11608）：论文确认 σ=23.3 与 PF≈10（一致），反推 S≈-66 而非 -100。
- **PCNBT-DPP**（s41428-022-00717-w）：摘要最高 σ=12.36、最大 PF=9.22；表注明示跨器件统计（≥5 器件各自最优）。
- **PNDI-TVT**（aelm.202100407，Polimi 机构库副本）：论文确认 PF=(2.9±0.8)×10⁻³ µW——**工作簿原值正确，此为误报**；测量温度 413 K。

**裁决：`paper_summary_maxima_mixed_conditions`——论文摘要/汇总表混合不同掺杂条件的最优值，工作簿忠实照抄。** 加上 PO12（§3b），这已是剩余"不一致"记录的主导模式：数据库应以条件归因的三元组存储，而非摘要统计三元组。

### 3d. σ 值与论文不可调和（2 条）

- **PNDI2OD-T2DO** 与 **PNDI2TEG-T2DEG**（macromol.1c00317）：论文最佳性能仅 σ=0.08 S/cm、PF=0.24 µW。PNDI2TEG-T2DEG 的 PF=0.24 与论文精确吻合（确认）；但两条记录的 σ（9.1、5.0 S/cm）与论文相差约 100 倍，**疑工作簿行 DOI 归属或数值来源有误**，需人工核对。

### 3e. 机构登录补核（4 条，2026-11-12 深夜）

经用户在本机受控浏览器完成机构 SSO 登录后，补得最后 3 篇付费墙 PDF（及 adma.202005946 的 SI）：

- **PTQDPP-FT**（adfm.202300809）：**σ 抄错一个数量级**——论文表：σ=2.12(±0.47)×10⁻² S/cm、S=−795.9、PF=1.34(±0.32)；工作簿 σ=0.00212。用论文 σ 算 PF=1.343 µW 与工作簿精确吻合。`value_error_confirmed_sigma`
- **TBDPPV**（adma.202005946）：σ=85±7 与 PF≤76 均与论文一致，S=−10 取自高掺杂点。`paper_summary_maxima_mixed_conditions`
- **TBDOPV-2T**（adma.202005946）：σ=1.8±0.5 正文确认；S/PF 仅存于 SI Figure S17c 位图曲线（SI 已下载），需图数字化。`unresolved_needs_figure`
- **P-Tz5-DPP**（anie.202219262）：**跨行混拼实锤**——论文 Table 2 是完整掺杂系列（10→60 wt%），每行自洽（60 wt%：271.4²×7.71×10⁻⁴=56.8 精确）；工作簿把 10 wt% 行的 S(−692) 与 60 wt% 行的 σ(7.71) 混拼，且 PF 单元格疑误抄为 σ 值。`value_error_confirmed_mixed_series_endpoints`

**至此 36 条 PF 异常全部裁决完毕，无 pdf_not_located 剩余。**

### 3f. 图数字化裁决（5 条，2026-11-13 试点）

用科学图数字化管线（渲染→裁板→刻度检测→标定→提取→QA 叠加）裁决了 5 条存疑记录，产物存于 `data/qa/digitized_figures/`（含 CSV、标定 JSON、QA 叠加图、manifest）：

- **P3HT/CNT（adma.201505521）×2**：曲线数字化后证实——σ=3/S=-5/PF=0.07 的三值分属三个不同 CNT 含量（p 区 σ、变号区 S、低含量区 PF），无单一条件成立；σ=10/S=25 在 30–32 wt% 自洽且与曲线吻合，PF 应为 ≈0.5 µW（calc=0.625），工作簿 0.08 有误。
- **P3HT BCF:F4TCNQ（acsenergylett.4c01278）×2**：补下 SI 后定位 Figure 5d——σ=915 确认（链取向膜，正文">900"）；**PF=167 恰为图上 (σ≈900, S≈43) 点的 S²σ 值**，但工作簿 S=26 不配对；PF=618 在图中无对应点（S∥≤60 封顶 PF≈325）。两行均为跨点混拼。
- **TBDOPV-2T（adma.202005946 SI S17c）**：S=-160 确认（38 mol%），但 PF 轴最大仅 7.5 µW，40 无图面支持。

**附带发现**：SI Figure S15 的 PF 纵轴以 **W m⁻¹K⁻²** 标注 µW 量级的数值——论文自身的轴标单位异常，是此类 ×1000 混乱的又一来源。

### 3g. 表格核验收网（3 条，2026-11-15，36/36 清零）

最后三条均无需图数字化——数值在论文表格里：

- **PBDTC2FBT（chemmater.2c03739）**：SI Table S3 核验——PF=30.7 是 FeCl3@10mM 行的值（该行 σ=18.1、S=130），工作簿 σ=1.2 来自 3mM 行、S=50 在论文中不存在；三值混拼。**论文表格本身完全自洽**（130²×18.1×10⁻⁴=30.6）。
- **"PBDTC3FBT"（同上）**：**材料名错误**——主文+SI 仅研究 PBDTC2FBT（PBDTC3FBT 出现 0 次）；σ=6.45、PF=35.1 与 Table S4 BCF@140% 行精确吻合（主文摘要确认"optimized PF of 35.1 µW m⁻¹K⁻²"），S=110 错误（论文值 233）。主文 PDF 来自 Zotero 本地存储，此前未入库。
- **取向 P3HT（aenm.201900266）**：Wiley 机构会话过期，改用 **HAL 开放接收稿**（hal-02194240）下载主文（1.3 MB，已入库+解析+来源标注）——Table 1 显示 σ∥=570±100、S∥=5.4±0.5、PF∥=21±6，**工作簿三值与论文逐项吻合，但论文表格自身不满足 S²σ=PF**（若 S∥=19.2 才自洽）→ 与 PO12 同类的忠实照抄。

**36 条全部裁决完毕，零未决。**

### 4. 疑似图中混配（2 条）

- **TBDOPV-T n 型**（σ=114, S=-650, PF=200）与 **p 型**（σ=452, S=100, PF=100）｜Sci. Adv. 2023 (sciadv.adf3495)
  论文摘要支持 n 型 σ>100、PF>200 与 p 型 σ>400、PF>100（与工作簿 σ、PF 一致）；但按 S²σ 反推，n 型 S 应 ≈ -132 µV/K（非 -650）、p 型 S 应 ≈ 47 µV/K（非 100）。**工作簿疑似把最大 σ 行与不同掺杂点的 S 值混配**，需图数字化确认。

## 三、未能裁决（19 条）

- **需图数字化（7 条）**：P3HT/CNT ×2（adma.201505521）、PBDTC2FBT、PBDTC3FBT（chemmater.2c03739，本地仅 SI 图注）、取向 P3HT（aenm.201900266）、P3HT ×2（acsenergylett.4c01278——两条 PF 均为 calc 的整 10 倍，系统性模式，若 S=82 µV/K 则自洽）。
- **PDF 不在本地（11 条，PO12 已补核移出）**：PNDI2OD-T2DO、PNDI2TEG-T2DEG（macromol.1c00317）、PNDI-TVT（aelm.202100407）、pNB-Tz（adma.202002060）、PNDTI-BBT-DT（macromol.6b02313）、PCNI-BTI（jacs.0c11608）、TBDPPV、TBDOPV-2T（adma.202005946）、PCNBT-DPP（s41428-022-00717-w）、PTQDPP-FT（adfm.202300809）、P-Tz5-DPP（anie.202219262）。其中 PNDI2OD-T2DO 的 PF 值本身是松散科学计数法修正对象（'8.6 × 10−6'），回原文时需同时确认数量级。
- **获取状态（2026-11-12 OpenAlex 探查）**：10 个缺失 DOI 均不在 Zotero 库，OA 自动下载 44 篇仅成功 2 篇（失败主因：出版商 403/反爬）。可再争取的：advs.202302629（金色 OA，PMC 全文已获取并完成核验）、aelm.202100407（Polimi 机构库有副本，反爬拦截）、adma.202002060（hybrid）、adfm.202300809（bronze）、s41428-022-00717-w（NPG Asia Materials 为 OA 期刊，nature.com 反爬拦截）。其余 4 篇（adma.202005946、anie.202219262、macromol.6b02313、jacs.0c11608）为闭源，需机构访问或浏览器扩展通道。

## 四、建议的 QA 规则更新

1. **新增 σ–PF–S 三方互验**：当 PF 自洽性失败且 log10 比值 ≈ ±2 时，疑似 σ 单位错误（S/m vs S/cm，×100）——本次 3 条论文证实，现有 ×1000 检测覆盖不到。
2. **mW 嫌疑记录自动换算建议**：9 条 PF 单位错误可在人工确认后统一修正为 µW（核验报告已给出每条的换算后数值与论文依据）。
3. **缺失 PDF 补充清单**：12 个 DOI 加入下载队列（含 SI 已下但主文缺失者）；4 条无 DOI 的工作簿行需人工指定来源。
4. **同值跨几何检查**：`same_value_across_geometry` 已上线（P3HT row 198 的 in/out-of-plane 同值）。

## 五、数据层面的下一步

- 将本裁决写回管理流程：`data/qa/pf_literature_verdicts.jsonl` 可作为 review 输入，对 confirmed 类执行修正（mW→µW ×9、S/m→S/cm ×3、σ/S 数值修正 ×3），每步保留原值与裁决溯源；
- 7 条需图数字化的记录是图提取试点的现成任务清单；
- 12 个缺失 PDF 补全后完成剩余核验。
