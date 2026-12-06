# APS 来源限定 catalogue 提案

2026-12-06。状态：实际来源提案和追加的行政审查/注册组件已准备；没有正式 catalogue 注册或生产写入。
原提案仍是 unknown/pending，不因追加审查而修改历史。

`scripts/materials_aps_catalogue_proposal.py` 的 `prepare()` 先用独立冻结 NER 运行时重新核验真实 staging/handoff，
再核验原 VPS capture、批次 manifest 原字节与 APS 元数据 SHA，并关联已封存的只读 catalogue 观察。
`project()` 是这些已核验输入的内部纯投影，没有 SQL 或模型派发入口，也不授予任何审查权限。

提案只处理一个明确 DOI、一个原 capture、最多 64 条当前 accepted 的主来源 Tc 断言。
held 来源、未知所有者、额外样品关系、公式未解决、来源版本伪造或 catalogue 已有竞争身份均拒绝。
既有 paper 必须是同一 APS DOI；缺失的 work/material 可形成待核实提案，不能冒充已存在或已审 catalogue。
实际注册前仍须重新检查目标身份、schema、已有行/唯一键冲突以及备份，旧只读观察不替代即时 preflight。

## 提案中的身份与状态

| 对象 | 提案状态与依据 |
| --- | --- |
| work | 独立 APS DOI 范围内的确定性 UUID；原始标题及其格式保留，`publication_status=unknown`、`available_at=null` |
| paper/work 关系 | `match_method=exact_doi`、`review_status=pending`；来源是 APS 期刊记录，不能补作 ArXiv preprint 或接受跨源合并 |
| material | 每个来源断言与其局部 source sample 分配独立的来源范围 ID；`status=pending_review`，不填写 Tc 聚合值、family 或独立实验结论 |
| source snapshot | `building`，独立 manifest SHA 绑定来源、样品范围和观察；不标记 frozen 或公开可用 |

`formula_normalized` 在该草案中仅按原拼写复制，以满足既有列的非空形式；
`composition_status/data` 保持未处理，明确记录这不是化学组成规范化或身份等价键。
不能用该列把同公式器件或不同论文合并。候选样品的物理同一性及跨候选复用保持 unresolved，
`independently_replicated=false`，也不凭候选数量宣称更多独立实验。

APS 元数据明确声明的 ArXiv 关联仅保留为有来源哈希的线索。
在完成跨源身份核验前，新的 work 不填写 `canonical_arxiv_id`，不创建不存在的 ArXiv paper，也不编造版本号。
原元数据的出版日期只保留为该记录的日期，不能代替版本公开时间、首次源采集时间或结果可用时间。

所有新行均是 proposal，`ready_for_catalogue_registration=false`、`usable_for_canonical_writer=false`。
不生成假的新行 SHA，不把 pending work/map 交给要求 accepted/active 来源的 writer，亦未放宽该 writer 的门槛。

## 真实 Ta 来源的有限结果

实际提案回执为 `7f77bbe426f9f7c6210e5058008df0e5fc9d920831d7e4b8230876a965b802c8`，
来源 staging 为 `25bb8bec085bf74f3178e97012ce564252af09055f837c59f0f087713807e62f`。
原 APS 元数据明确 DOI `10.1103/5qvz-d3vl` 和关联 `arXiv:2505.22274`；
它给出期刊与 2025-08-11 日期，没有给出已核实的当前生命周期状态。

提案保留 Device 1 / Device 2 的原样品标签、原公式 `2H-Ta2S3Se`、图谱与资格 SHA，产生两个不同的来源材料 ID。
相同公式和约 3.8 K 不能决定两器件是同一个物理样品；原图证据和三代判决继续由原已审来源合同保管。
该提案仍保留 work 身份、生命周期、材料分配以及实时目标/备份检查的未完成项。

17 项离线边界测试通过，包括同公式/同局部 sample ID 不误合并、元数据/manifest 字节变化、
竞争 catalogue、撤稿、held 来源、伪版本和所有者冲突拒绝，且每次 `prepare()` 都重新调用来源校验。
实际来源重放工人平均 0.594684 核、峰值 RSS 247513088 字节，无应急。
budget.sqlite3 SHA、原包对象清单和缓存日志清单前后一致；新增模型费用、原论文下载/删除、SQL 写入均为 0。

## 生命周期证据

“APS paper 被索引为 published”不能单独证明 work 当前 active，也不能由“没有查到更新”补作 active。
后续可结合供应方的明确更新状态和单独保存的 Crossmark/Crossref 元数据记录，保留各自时间与覆盖范围后作单独判定。
Crossref 说明 Crossmark 可反映更正、撤回与更新，同时指出采用 Crossmark 本身不是保证；
因此缺失、不可用或没有明确状态的响应保持 unknown。[Crossmark 服务说明](https://www.crossref.org/services/crossmark/)

独立元数据检查仍由 VPS 首次保存原响应，只回传有界元数据与回执；不请求 APS 原论文全文、
不跟随出版商全文链接，不因外部服务缺失或失败修改生命周期、科学准入或既有负面记录。

现已由 VPS 保留该 DOI 的 Crossref API 响应和 Crossmark 状态页原 HTML。
实际渲染页面显示 `Document is current`，并列出同一 DOI、标题及 2025-08-11 日期；
已观察到的状态 iframe URL 也由 VPS 单独捕获，原 HTML SHA 为
`48a8b879285c67fa3e5fd4d8ae2053f0616a36cf091dad0fe670842ff58d8e85`。
[该 DOI 的 Crossmark 记录](https://crossmark.crossref.org/dialog/?doi=10.1103/5qvz-d3vl&domain=pdf)

这是登记服务在观察时给出的当前状态信号，两个 Crossref 产品不是两次独立科学复核。
它不证明科学正确、全篇召回、版本号、首次发现或独立样品身份；原 unknown 提案保持不变，
需用追加的身份/生命周期审查记录决定后续注册行，不能直接改写旧提案或补作已上线。
原 API/对话框回执和状态 iframe 回执分别由
`state/campaign/crossref-lifecycle-observation-current.json`、`crossmark-status-observation-current.json` 指向。

## 追加的行政审查与有限注册

`scripts/materials_aps_catalogue_review.py` 分别记录原提案、登记 witness、作者、明确决定、审查时间与范围。
作者种类明确为 `ai_assisted_administrative_review`，不是专家科学复核。
`prepare()` 从保留的 staging、capture/manifest 和元数据重新构造原提案，核验所有引用哈希；
它不重发模型请求，也不替代后续 canonical writer 的独立原始来源重放。

精确 DOI、标题、APS 出版方、出版日期、更新政策与已捕获的明确 current 状态全部一致，
且没有须另行处理的更新关系时，允许形成有时效的 `active` 行政评估。
该评估仅在状态页采集后的 24 小时内用于注册，既有本地负面生命周期覆盖此评估。
原 ArXiv 关系仍只是线索；不作跨源合并、版本/首发时间、独立实验或超导科学接受。
原样品分配保留源断言和局部 source sample 范围，材料继续 `pending_review`，Tc/family 聚合不填。

`registration_plan()` 另建受限审查 artifact 和 building snapshot，按已审精确 DOI 准备 accepted map；
旧 unknown/pending 提案不变，科学与公开准入全部为 false。
`scripts/materials_aps_catalogue_registration.py` 只接受哈希固定的可信私有计划，没有公共写路由或模型调用。
默认 dry-run 回滚 savepoint；实际写入须有目标身份/schema 匹配且 24 小时内的真实 custom-format `pg_dump`、
`pg_restore --list` 可读清单与两者字节 SHA，备份路径仅限指定私有根目录内的 `backups`。
清单可读不冒充完整恢复演练；没有备份则拒绝实际写入。

注册和 pending NER 写入遵守相同全局锁顺序：research integrity、research publication、source lifecycle，再取 APS 锁。
同一 SERIALIZABLE 外层事务中重新核对目标/schema、完整 paper 行哈希、精确 DOI、竞争 work 与本地负面状态。
逐行 insert-or-verify 和完整读回后产生真实 catalogue 行 SHA；JSON 列的未知值写为 SQL NULL，不用 JSON null 绕过约束。
任何冲突回滚整个 savepoint；helper 不提交外层事务，不授予 ProductionAdmission 或公开发布。
调用方只有在 catalogue 和 pending claims 均成功后才提交，再用新 session 验证相同计划重放新增 0。
本组件的隔离 PostgreSQL 测试使用真实测试库备份，不能冒充正式库已备份、注册或发布。

## VPS 私有 preflight 与备份传输

`scripts/aps_ner_vps_admin.py` 仅提供 `preflight` 和 `backup` 两种模式，拒绝未提交源码。
经已固定 SSH 主机和完整 API/PostgreSQL 容器 ID 执行；不增加公共路由，也没有注册、迁移或删除命令。
三个私有脚本按内容 SHA 留存在 VPS，并在 API UID 的独立私有目录执行，前后复核源码；不覆盖 `/app`。
`materials_aps_ner_target.py` 保存与 writer 共用的只读目标函数；writer 导出保持兼容并检查目标表合同一致。

真实 SQL preflight 使用 SERIALIZABLE READ ONLY、语句超时及目标/schema/完整 paper 行哈希，
重新检查登记状态评估时效、同 DOI/供应方关联 work、拟议 ID 冲突和本地负面状态。
它不会通过试插入再回滚冒充只读，也不指定正式导入目标或接受科学数据。

备份在 VPS 保留 custom-format `pg_dump`、`pg_restore --list` 与哈希回执。
API 容器没有 PostgreSQL 客户端，因此使用与 API 数据库端点匹配、ID 已固定的 PostgreSQL 容器现有客户端。
另核 cluster/database/port 指纹、备份前后 API 目标/schema及候选行，预留数据库大小两倍并保持 VPS 64 GiB 空闲底线。
数据库凭据只存在 VPS 内存和子进程环境中，不出现在 argv、Mac 响应、源码或日志；返回错误仅允许有限状态码。
同目标、24 小时内且字节哈希无损的备份可复用，避免重复归档增长；过期旧备份保留，损坏的有效备份拒绝复用。
失败的部分备份保留并报 hold，不自动删除任何论文或其他数据。清单可读仍不等于完整恢复验收。
24 GB 候选库的首次备份触及原 600 秒超时后，保留部分归档；已按精确容器、命令、启动时间核实并停止该次遗留的客户端。
修正版本使用无压缩 custom format、每个数据库客户端最多 3600 秒，并在 VPS 持有单控制器锁。
每个客户端绑定唯一 `PGAPPNAME`；中断/超时时只终止同一容器内标记和程序都匹配的 pg_dump/pg_restore，
不触碰 PostgreSQL 主进程、其他备份或论文文件，并记录中断与部分归档。
第二次完整归档与可读清单已经生成；随后缓存指针的父目录权限检查暴露首次建目录的 umask 差异。
只修正本任务新建的 administration/jobs 与 administration/backups，保持外层私有目录和所有原始论文归档权限不变。
完整归档复用已有字节并重新核 SHA，不重新 pg_dump；新版本在首次任务前显式创建全部 0700 父目录。

这一备份绑定当前实际 schema。后续迁移改变 schema 后，须按最终目标重新准备计划和适用的备份；
已有只读观察、预迁移备份或脚本验证均不代表正式注册、pending intake、ProductionAdmission 或上线完成。
