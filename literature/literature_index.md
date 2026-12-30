# 掌柜智元论文文献阅读清单

本清单对应 references.bib。元数据通过 Crossref、arXiv API 或 ACL Anthology 页面核验。file 字段使用项目内相对路径。未标注 file 的条目没有在本次下载中取得开放 PDF，需通过学校数据库、作者主页或 Zotero 手动补充。

## 1. RAG 基础与综述

| BibTeX key | 文献 | 中文核心贡献 | 建议章节 | PDF 状态 |
|---|---|---|---|---|
| lewis2020rag | Lewis et al., 2020 | 将参数化语言模型与非参数向量索引结合，奠定 RAG 生成框架。 | 第2、5章 | 已下载 |
| gao2023ragsurvey | Gao et al., 2023 | 梳理 Naive、Advanced 和 Modular RAG 的检索、生成与增强环节。 | 第2、5章 | 已下载 |
| petroni2021kilt | Petroni et al., 2021 | 提供知识密集型任务基准，强调检索结果与答案证据的联合评测。 | 第2、9章 | 已下载 |

## 2. 混合检索、RRF 与重排

| BibTeX key | 文献 | 中文核心贡献 | 建议章节 | PDF 状态 |
|---|---|---|---|---|
| robertson2009bm25 | Robertson and Zaragoza, 2009 | 说明概率相关性框架和 BM25 的词面相关性计算基础。 | 第2、5章 | 需手动补 PDF，下载接口返回 403 |
| karpukhin2020dpr | Karpukhin et al., 2020 | 证明密集段落检索能够通过双编码器召回语义相关证据。 | 第2、5章 | 已下载 |
| cormack2009rrf | Cormack et al., 2009 | 提出 Reciprocal Rank Fusion，用于融合多个排序结果。 | 第2、5章 | 需手动补 PDF |
| nogueira2019reranking | Nogueira and Cho, 2019 | 使用 BERT 对候选段落进行二阶段重排，提高精排相关性。 | 第2、5章 | 已下载 |

## 3. 证据充分性、引用核验与拒答

| BibTeX key | 文献 | 中文核心贡献 | 建议章节 | PDF 状态 |
|---|---|---|---|---|
| min2023factscore | Min et al., 2023 | 将长文本拆为原子事实，并按可靠来源支持比例评价事实性。 | 第2、5、9章 | 已下载 |
| gao2023rarr | Gao et al., 2023 | 通过检索和修订为生成内容补充归因，提供引用纠错思路。 | 第2、5章 | 已下载 |
| asai2023selfrag | Asai et al., 2023 | 通过自反思控制是否检索、如何生成以及如何批评自身输出。 | 第2、5章 | 已下载 |
| manakul2023selfcheckgpt | Manakul et al., 2023 | 用黑盒采样一致性检测潜在幻觉，为事实核验提供基线。 | 第2、9章 | 已下载 |

## 4. 领域与实体约束检索

| BibTeX key | 文献 | 中文核心贡献 | 建议章节 | PDF 状态 |
|---|---|---|---|---|
| de2020genre | De Cao et al., 2020 | 将实体检索建模为自回归实体名称生成，强调实体身份对知识检索的作用。 | 第2、5章 | 已下载 |
| petroni2021kilt | Petroni et al., 2021 | 以实体和知识源组织知识密集型任务，可用于说明范围与来源约束。 | 第5、9章 | 已下载 |

## 5. 多属性决策与可解释排序

| BibTeX key | 文献 | 中文核心贡献 | 建议章节 | PDF 状态 |
|---|---|---|---|---|
| behzadian2012topsis | Behzadian et al., 2012 | 汇总 TOPSIS 在多领域多属性决策中的应用方式与扩展。 | 第2、6、9章 | 需手动补 PDF |
| opricovic2004topsis | Opricovic and Tzeng, 2004 | 比较 VIKOR 与 TOPSIS 的折中排序特征，为选型算法对照提供依据。 | 第2、6、9章 | 需手动补 PDF |
| salih2019fuzzytopsis | Salih et al., 2019 | 总结模糊 TOPSIS 研究进展，说明不确定属性下的决策扩展方向。 | 第2、10章 | 需手动补 PDF |

## 使用边界

- 商品规格的正式事实仍以当前商品已绑定且已发布的知识资料为准，论文文献只支撑方法论和实验设计。
- 下载成功不等于 Zotero 已导入。需在 Zotero 中导入 references.bib 和 pdfs/ 后再执行全文索引。
- 当前没有可读 Zotero library，因此本清单不能声称已完成 Zotero 回读验收。
