## 关于 SeedLit

SeedLit 是一个跨学科文献检索工具。项目最初从林木种苗课题出发，公用版把课题专用词库和分级移出了默认检索流程。任何学科都可以输入自己的主题，统一查看文献标题、作者、出处、DOI 与开放获取入口。

### 这个项目做了什么

SeedLit 将同一组检索词转换成各数据库所需的查询，提供批量检索、短语与布尔查询、年份及文献类型筛选。它保留返回记录的来源标识，按标准化 DOI 去重。缺少 DOI 时，仅在标题、年份和第一作者严格匹配且匹配唯一的情况下合并。公用版可导出 CSV、RIS 和 BibTeX。原有本地工作台另提供个人收藏、课题模板和 PDF 原句与页码审核。

### 数据来源和前人工作

- **OpenAlex** 提供跨学科文献索引。平台说明见 Jason Priem、Heather Piwowar 与 Richard Orr（2022）的预印本。[OpenAlex 平台论文](https://arxiv.org/abs/2205.01833) · [OpenAlex API](https://help.openalex.org/api/)
- **Crossref** 提供 DOI 注册元数据，包括标题、作者、出版物和来源链接。[Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/)
- **Europe PMC** 补充生命科学、医学和预印本书目。平台说明见 Europe PMC Consortium 的《Europe PMC in 2023》，刊于 *Nucleic Acids Research* 2024 年卷期。[Europe PMC 平台论文](https://doi.org/10.1093/nar/gkad1085)
- **Semantic Scholar** 是本地工作台的可选来源。平台介绍见 Rodney Kinney 等人的《The Semantic Scholar Open Data Platform》。[平台论文](https://arxiv.org/abs/2301.10140)

工具界面使用 [Streamlit](https://streamlit.io/)。本地工作台以 [SQLite](https://www.sqlite.org/) 保存记录，通过 [PyMuPDF](https://pymupdf.readthedocs.io/en/latest/) 提取 PDF 文字。项目贡献在于检索适配、去重、工作流和界面。学术索引、标识符和论文内容来自各自的提供方。论文引用请使用原文著录信息与 DOI。

### 版权与免责声明

**默认检索范围不限于 OA 期刊。** 默认返回数据库可提供的书目，范围包括开放文章、订阅文章以及开放情况未标明的记录。“仅看数据源标记的 OA 文献”依据 OpenAlex 或 Europe PMC 对单篇文献给出的标记。结果可能来自全开放期刊、混合期刊中的开放文章、预印本或机构仓储版本。数据源的标记和可达性会随索引更新，具体阅读、下载、引用和再利用权限请查看所访问版本的出版商或仓储许可。免费可读的版本也可能对转载和再分发有额外条件。[DOAJ 关于开放许可和混合期刊的说明](https://doaj.org/apply/copyright-and-licensing/)

公用版展示并导出书目字段及外部链接，论文全文由相应出版商或仓储提供。公用版没有用户上传或服务器代下载 PDF 的入口。部分检索会使用数据源提供的摘要来判断关键词匹配，页面与导出文件只保留书目和链接。对于需要订阅的内容，请通过出版商、图书馆或机构授权渠道访问。Crossref 提醒，API 元数据中的部分摘要可能受著作权保护。[Crossref 关于摘要的说明](https://www.crossref.org/documentation/retrieve-metadata/rest-api/)

论文、图表和附录的权利归相应权利人。即使 SeedLit 源码采用开源许可，该许可的范围也仅限软件。转载、翻译、分享全文或再次分发时，请遵循该文献版本的许可及适用规则。

SeedLit 用于辅助发现和整理文献。上游索引的覆盖、更新时间及书目错误会影响结果，去重也可能漏合并不同版本。单篇记录的 DOI、作者、正文、版本和许可，请在引用或再利用前核对原始页面。发现错链、错误归属或版权问题时，可通过站点发布方提供的维护渠道提交 DOI、相关 URL 和简要说明。

检索词会发送给所选学术数据库，结果仅保留在公用版的当前网页会话。请使用可发送至第三方的主题词。具体站点的访问日志和隐私安排，以该站点运营方发布的信息为准。

### 快速使用

1. 打开「文献检索」。直接输入主题词，或从「试用检索式」选例子。输入 **"large language models" AND education** 可测试人工智能与教育，输入 **"solid-state batteries"** 可测试能源材料。
2. 每行填写一个检索式。双引号表示连续短语，AND、OR、NOT 使用大写。可指定数据源、年份区间、文献类型和结果数。
3. 如需优先找到可读版本，开启「仅看数据源标记的 OA 文献」并点击「检索」。在结果中点击标题可查看来源记录，点击「查阅 OA 来源」可打开数据源标记的开放版本入口。
4. 点击「下载 RIS」后可将书目导入 Zotero。也可下载 BibTeX 或 CSV。请在关闭页面前导出需要保留的书目。

