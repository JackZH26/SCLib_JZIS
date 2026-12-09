# APS 原生数据写入与发布合同

2026-12-06，UTC+08:00。状态：有限、pending-only 的 APS 原生 writer 已实现并进行隔离事务验证；未写入正式库、未上线。
本合同针对真实 APS DOI/work 身份，不把 APS 伪装成 ArXiv packet、amendment 或论文版本。
全量任务仍停在 400 篇阶段。用户 12 月 6 日新指令允许 Mac 在核验 NER 完成后清理本地论文原包，最多缓存 200 篇并预取下一批；
见 [Mac 滚动缓存合同](APS_NER_LOCAL_CACHE_POLICY_20261206.md)。VPS 原始归档与 NER 结果/证据保留，VPS 删除仍须整项验收上线后另行收到指令。

## 已有输入与本次核验

- 当前有限原图来源跟进 `ec1f2d1a055669c3420207288fccb22f99aa29f88df0c3bbb3af2f178208703c` 已验证。
  533 条候选中 107 accepted / 426 quarantined；113 个活动模型来源案例为 110 correct / 0 incorrect / 3 indeterminate。
  这不是专家 Gold、全篇图像/SI 召回或全量科学验收。
- 私有 staging 合同为 `aps-private-canonical-staging/1`；它验证实际 handoff、原生候选与图谱，当前不执行正式数据库写入。
  Ta 两条实际 staging 为 `25bb8bec085bf74f3178e97012ce564252af09055f837c59f0f087713807e62f`。
  旧文本不确定、旧 zero 错误、新原图支持三代均保留，不能用新判决改写旧历史。
- 旧 `materials_ner_canonical_bridge.py` 的 catalogue 核验、版本键、原始来源种类及 amendment 读取假定 ArXiv。
  旧 `materials_ner_tc_intake.py` 同样依赖其 packet/projection/selection；不能仅改 `work_id` 前缀复用。
- 旧工作副本的 `figure` 来源约束与草案 0105 迁移已完成历史隔离演练，但不能用于现有生产库。
  生产只读观察确认 head 为 `0118_google_search`，已发布的 0105 是 Materials Family；不得部署旧草案或覆盖已发布迁移。
  新发布工作树从最新 main 创建，改用接在 0118 后的 `0119_materials_figure_source`；新的正向迁移需独立验证。
  显式图像证据与有限资格 API/页面已完成后端 77 项及前端 32 项回归（分别包含早先 47/31 项），但未部署，下载/ML 尚未接入。
  这是本地源码检查结果，尚未核对部署库的实际约束；必须在目标只读 preflight 中确认。
- 发现公共 Materials reader 无条件拼接 ArXiv PDF URL。本次工作副本增加 `materials_source_url.py`，
  APS 使用核对过的 DOI 公共落地页，保留 ArXiv 旧版本行为，身份冲突拒绝。尚未部署。

## 当前主线与冻结来源的分离

新发布工作树为 `/Users/jackzhou/Documents/Sclib/SCWiki/aps-canonical-site`，分支
`codex/aps-native-ner-20261206`，基线 main 为 `00b4f0f40ac392a19fb4bfe219d36037389bdc34`。
旧 `/Users/jackzhou/Documents/Sclib/SCWiki/site` 的大量无关变更保持原样；其旧 API/UI 演练不能冒充当前主线已集成。

`materials_aps_ner_canonical.py` 写入当前主线的完整 ORM，并锁定真实目标和 catalogue 行哈希。
`aps_ner_verified_source.py` 在独立子进程中用已安装的冻结 NER release
`7d1caa6610ccd0b396633c588d87ce508f4e6099136b4956c54baef1fd9fb531`
重验 handoff/staging、原始成员和来源资格，再把有界私有结果交回当前 API。
两侧分别校验 release/脚本/导入模块哈希，不把旧 core_tc、provider 或 quantity 编译器覆盖到新主线。
来源子进程不接收模型密钥或数据库连接字符串；与受守护父工人同一进程组，CPU/RSS 暂停覆盖整个子树。

只读目标观察 `8792f03f49061e5437461c75a5f86bf58e742f0e4056960fd0dfe10489c5cda6`
确认现有 `sclib-api` 候选库仍不接受 `figure`；Ta 的 APS paper 已存在，但 work/map 绑定缺失。
后续只读部署观察 `47d1618fbad76509fcd5cff810c2ffb25fd2e1510e69bc6e2e509a4bf00077e4`
已确认 Nginx 公共 API `/sclib/` 显式路由到同一个候选容器的 8000 端口；公开 health 为 ok，
公开 version 与容器内部 version 一致。实际 API Git 身份为 `be9ecdc96b6bb0a502d0677699dfaae56c091900`，
前端为基线 `00b4f0f40ac392a19fb4bfe219d36037389bdc34`；API 的 db、reader、version 三个源码文件哈希与当前主线基线相同。
这不意味着已部署本次新代码；目标正式指定、生产备份和任何生产写入均未执行。

Ta 的原始 APS 元数据明确给出关联 `arXiv:2505.22274`，该元数据由原 manifest/capture 和内容 SHA 绑定。
进一步只读 catalogue 观察 `0143ac8ca4a31e4cfa51682f3bb94fdb17b197357b5ba5a119e4116840b38d36`
按精确 DOI、供应方明确声明的 ArXiv ID 和已有 work/map 查询，仅得到原 APS paper，work/material 候选为 0。
没有进行题名或公式推断、建立假 preprint 行、补填 active 生命周期或接受任何新身份绑定。
已增加公共路由与元数据保管链的离线边界验证，8 项通过。
缺失的 work/material/sample 绑定必须按真实来源核实；不能因为合成 catalogue fixture 验证成功而填成真实已审绑定。
现已按真实 Ta 来源生成 [来源限定 catalogue 提案](APS_NER_CATALOGUE_PROPOSAL_CONTRACT_20261206.md)。
原提案保留 pending 身份、unknown 生命周期和两个来源样品，不能作为 accepted/active 的 writer 输入。
追加的行政审查/注册组件以明确的登记 current 状态形成有时效的独立评估，保留作者与受限证据；
同一事务重验本地负面状态、目标/schema/行哈希和备份后才可产生真实 writer 绑定，没有生产注册或写入。

当前主线隔离 PostgreSQL 验证共 19 项通过：包含真实保留 Ta 来源两条、合成目标 catalogue、
真实外层提交后新 session 重放新增 0（含 source registry）、未知磁场/压力、PDF 原图 occurrence 与科学资格无损，
以及中途失败/目标或 catalogue 改变时的全回滚和 figure 约束升级/安全降级。
来源校验运行在冻结 NER 子进程，SQL 使用当前主线 ORM。该套件替代本轮旧工作树的 16 项 writer 结果，不相加。
日志 `R/reports/aps-canonical-current-main-postgres-20261206.log`；这是工程验证，不是生产导入或科学验收。
当前主线完整正向链演练已通过，目标 `0119_materials_figure_source`，封存回执
`229032ab39872319ada41a55b10c1df2a4bd5b85a5660e55a56dd95911fa0a26`。
`synthetic=true`、`production=false`、`cleanup_verified=true`，3 组保留数据前后哈希一致。
工人 CPU 451.48637 秒 / 总时长 752.97831 秒，平均 0.599601 核，峰值 RSS 425230336 字节，无应急。
演练期间源码不变已在本次 API 移植前核验；此后的 API/UI 变更有独立回归和单独源码哈希，不能冒充同一演练身份。
没有执行生产备份、迁移、导入或发布。旧 0105 演练仍只作历史证据。

当前主线 API reader 已逐项移植 APS DOI、text/figure 坐标与有限公开资格；
保留原有 300 K 显示范围、family 过滤、UUID 索引连接、source notation 与哈希绑定展示。
83 项离线后端回归通过（包括来源资格、图像和旧 ArXiv 链接，以及当前主线 notation；包含旧 77 项，不相加）。
新增的 reader 接线回归实际核对既有 family 与 source-pinned formula display，没有改写原公式。
当前前端也已按主线组件移植这些资格与两类图像位置，保留主线认证下载、family/分页、数学符号与元数据行为；
当前主线前端组件 41 项通过（涵盖旧来源资格与主线 family/notation、认证下载、分页；不与旧 32 项相加），未部署。
前端依赖按当前主线 frozen lock 安装，复用并核验现有 Node 24.19.0 与 pnpm 9.12.0 原归档；
`package.json` 与锁文件哈希未变，未执行依赖 lifecycle scripts，没有覆盖旧工作树依赖。
完整 TypeScript 两次分别在 320/448 MiB V8 heap 限制下内存耗尽；日志及退出码保留，不能宣称类型检查或完整构建通过。
448 MiB 工人峰值 RSS 632029184 字节，低于 768 MiB 软线，无系统应急；先准备其他组件和独立 CI 检查，
不继续提高 Mac 内存或重复同样的 monolithic 检查，也不解除发布门槛。
上述为历史 Mac 检查。已推送的 `7549619bc1ca7def2b5c855b6819252922e83394` 在独立 CI 中
完成前端 types/build、mobile E2E、API offline 和迁移检查，完整 Test 与 Security 均为 success。
追加的 catalogue 提案、行政审查/注册脚本及其合同不在该提交的 CI 范围内，须按自身提交独立检查；没有生产部署。

## 目标身份与来源

1. 写入前冻结目标实例身份、schema fingerprint、目标 source snapshot 和 catalogue 行哈希。
   在真正的只读事务内使用 `aps_ner_staging.inspect_target` 检查 APS paper/work；不得只相信缓存或公式相同。
2. APS paper 必须 `source=aps`、`id_scheme=doi`，论文 ID、DOI、external ID 不冲突，且有 accepted 的 published/canonical work 绑定。
   撤稿、撤回和被否证状态保持门槛。缺失或多重身份进入 hold，不能自动创建同题 ArXiv 绑定。
   PRL 93.267006 与 cond-mat/0504647 的 DOI 10.1007/BF02769583 不因同题合并。
3. material/sample 绑定须有明确、冻结的 catalogue 或 source-scoped 身份依据；规范化公式不能单独决定科学等价。
   缺失身份只准备待核实清单，不凭 Tc、题名或字符串相似度入库。
4. 原包、成员、capture、解析 bundle、Unicode block/range、窗口请求、原 Fact、修复胶囊、候选、审查及 handoff/staging 全部按哈希绑定。
   原始全文、原图和私有 HTTP 文件保持受限；公开 URL 指向 DOI 落地页，不提供 VPS/Mac 文件路径或原文下载。
5. APS 未提供可证明的 provider revision 时保留 `provider_revision=null`、`version_status=unresolved`。
   revision key 使用真实 APS capture/member 身份；采集日期不是该版本公开日期，不能编造 `v1` 或 `known_by`。
   `source_registry` 当前支持 `pdf/xml` 表示，可继续使用其严格 insert-or-verify 合同。
6. 首次源采集时间来自已绑定批次 manifest 的 `bagit_http.captured_at`；成员在该 ZIP 内的身份与成员哈希分别保留。
   例如 Ta 的 VPS ZIP 回执为 `2026-12-05T05:29:39.833206+00:00`，capture 为
   `786574c034a2726b9ece673aa67fb96c4fbb8b10d07a4375f37029fb08c890ae`。
   不能把 Mac 处理时间、论文出版日期或模型返回时间填成首次源采集时间。
   source registry 的 UUID 可由真实 capture/member 身份确定性派生，但须另存原始 APS capture 哈希，不能把派生 UUID 冒充供应商标识。

## 不可变写入计划

有限计划包含被验证的 staging 引用、所有 catalogue 行哈希、软件/schema 身份和确定性行集合；仅包含当前 accepted 行。
`assertion_key` 标记源断言，不能冒充独立实验。不同候选解释保留候选/图谱哈希与解释版本，不覆盖旧记录。
需要新解释时，以新的事件/claim 身份和明确的 supersedes 关系保留历史；同时遵守现有 `(event_id,result_key)` 唯一约束。

| 行集合 | 必须保留的内容 |
| --- | --- |
| evidence_artifacts | 原成员、额外 SI/原图、解析表示和真实模型来源审查的内容身份；受限访问，不冒充专家审查 |
| research_samples / sample_compositions | 样品标签、来源给定的 form/phase、完整公式与变量；不推纯相、块体或科学等价 |
| material_states / research_protocols | 来源给定的条件、未知压力/磁场、原方法与测量上下文；不补 0 T 或常压 |
| research_events / material_claims | 完整数量、约数/界限、定义原文、qualifiers、limitations、原生身份及 Production-90 审查范围 |
| event_evidence | 字段级原锚点、解析 block 坐标与原图/SI 来源；不能将图点伪装成文字逐点数值 |
| source_revisions / source_captures / claim_source_occurrences | 真实 APS 身份、成员/采集哈希、未解决版本状态及有明确作者身份的绑定审查 |

数量与条件投影复用现有版本化 outcome/condition/result-semantics 合同及校验器。
Ta 的 1%Rn 定义保持原文和未知枚举，不能重新赋为 zero resistance；约 3.8 K 保持约数，不数字化为 3.76 K 或补误差。
不得以 `source_kind=prose` 掩盖正式数值来自原图；先完成 `figure` 语义、数据库约束及相应读写合同，或继续 hold。

必须把以下限定完整存入 claim/event 的版本化元数据，并验证它们与原生候选及审核 core 一致：

- `measurement_scope_qualification`：FeSe 场强未知，不能把仪器 17 T 或另一幅图的 0.6 T 赋给本条 Tc。
- `source_scope_correction`：NbN 的操作温度与 9.4 K Tc 分开。
- `supplement_scope_qualification`：Sr 原始 SI、多相/相归属及 FC/ZFC；不得改成纯块体或把约 3 K 的 SrHg8 归给其他相。
- `figure_scope_qualification`：Ta 原图近似值、器件/图点、1%Rn 定义关联、原 raw 非逐点标签、三代来源历史。

资格缺失、元数据与图谱/数量哈希冲突、来源范围扩张、模型返回/本地来源信封混淆均应拒绝。
不读取密钥或再次派发已付的科学问题来证明同一身份桥接。

### 原图证据不能伪装成文字引文

工作副本 `TcEvidenceLocation` 与 Materials reader 已接入 text/figure 显式类型，后端 77 项、前端 32 项回归通过。
图点的 quote 为 null，绑定原 PDF/来源图哈希、页码、Figure panel 与有限已审资格；不能编造 quote、quote hash 或 Unicode 字符坐标。
真实 Ta 两条 staging 的 4 个 full-page/detail 位置已零网络投影，回执 `5567a876bd0e40270832d839f664bd8166fa9f4fbef52275745b2cd8e40e340a`。
它们仍是拟议 canonical event locators，未写入实际数据库；旧文字证据保留自己的原文范围与哈希。
Ta 原始零电阻文字可证明其原 raw 文字来源，不能被错误标记为正式 Tc 数值的图点证据。

`source_registry.public_locator` 已支持 `figure` 和 `page` 坐标，可用真实 Figure1(b)/page 2 定位原 PDF 中的出现，
不需要捏造 PDF 字节偏移或字符范围。额外图片哈希与裁切来源仍须保留在受限证据元数据中，并作公开有界投影。
页面已分别显示 full page image 与 figure detail，并区分 extracted text wording；两个位置不会因同页同 panel 被错误合并。
API/UI 均未部署，下载/ML、真实 catalogue 绑定与实际目标的 writer 应用仍待完成。最新前端测试 RSS 559.31 MiB，略超 512 MiB 目标但低于 768 MiB 软线，无应急；不代表实际 NER 吞吐。

来源 occurrence 的绑定审核与科学抽取审核分别记录。没有符合既有 registry 审核 payload 的证据时保持 pending，
不能直接把一个模型 NER correct 写成 reviewed 绑定、专家认可或已知版本公开时间。

## 事务与验收

新 [私有 source/native 传输合同](APS_NER_NATIVE_INTAKE_TRANSPORT_20261206.md) 将 fresh Mac 来源验证与 VPS SQL 分开，
在同一外层事务中注册 catalogue、取得真实绑定后再准备 pending canonical 行。
默认跨主机 verify 是只读；dry-run 临时插入与 write-pending 均保留真实备份、最终 schema 和全部来源/科学门槛。

- 默认在隔离环境演练。真实目标先只读 preflight；有明确的 schema/身份、备份和回滚证据后，才执行有限写入。
- 同一事务内获取 advisory lock、锁定并重验 catalogue 行、逐项 insert-or-verify、完整关系读回。
  任何冲突或 readback 差异回滚全部计划；不能用 `ON CONFLICT DO NOTHING` 掩盖其他唯一键或内容冲突。
- 不在内部 helper 提交调用方外层事务。提交成功后才生成成功回执；再次执行完全相同计划必须新增 0 条并读回相同内容。
- 模型来源准入、待发布快照、专家审查和公共可用状态分别记录。400 篇门槛未解除，不自动扩全库或发布。
- 测试 SQL 必须走 `scripts/run_disposable_tests.py` 的独立能力/目标验证，不能把普通 DSN 交给会建表/删表的 API fixture。
  运行工人及测试仍遵守单 controller、CPU 0.6 核、RSS 和 DFT 优先限制。

最小验证集：真实 APS DOI/work fixture；同题不同 DOI 拒绝；版本未知不造 v1；图像/SI/测量资格无损；
未知磁场/压力不变；旧负面保留；held 行无写入；图像来源种类不降级；中途失败全回滚；实际提交后双次导入新增 0；
页面/API/download/ML 对同一冻结快照与资格一致。单元测试、mock SQL 或私有 staging 均不能替代真实事务与公共读回。

公共 Materials 响应须先增加有界的来源资格视图，只发布科学限定、公开坐标与哈希，不透传私有凭据、缓存路径、完整原文或 HTTP。
UI、下载与训练分区必须消费同一版本投影，不能只在 DB 保存限定而让公开结果丢失。
完成全部必要门槛后，按 ArXiv Production-90 的备份、版本 manifest、部署身份/健康与公共行为读回发布。
发布及验收不会触发论文清理。

## APS 下载与训练快照投影

`api/services/materials_aps_export.py` 定义 `aps-public-source-fields/1`，与 API 共用有限资格、
text/figure 位置和 DOI URL 校验。只有符合现有 Production-90 准入与当前生命周期筛选的行才能导出；
私有 pending NER 结果不能单凭已有候选而进入下载。投影不授予科学验收、专家审查或全篇召回保证。

canonical JSONL 在包含 APS 行时使用 `materials-production90-export/3`；原有 ArXiv 行保留既有字段与原文复核路径。
APS 分支只读取同一只读 SQL 快照中的已准入结果、来源修订和位置，不重新读取原论文或输出证据引文。
公开内容保留原数量、条件和科学限定；剥离 `aps_native_origin`、私有原始证据、缓存路径与完整原始结果信封。
原图仍区分 full-page/detail，保留原 PDF/图片哈希、页码、panel、近似值及旧负面判决；未知版本不补 `v1`。
APS 行只允许 `--export-only`，不能写入 ArXiv 的语料账本。

训练快照包含 APS 行时使用 `materials-reported-tc-training-view/3`，保留同一来源投影、
科学限定与审查范围，并校验重复的数量、证据、URL、来源种类及审查字段一致。
这些内容位于 target context / provenance，五项模型输入 allowlist 及既有分区 namespace 不变；
未知压力/磁场不补零，组间隔离不因投影升级重排。纯 ArXiv 快照仍使用原有版本。

本组件通过 39 项隔离测试，包含实际临时 PostgreSQL 的只读导出、原论文读取被禁止、
私有信息移除、原图双视图、限定丢失/篡改拒绝、训练输入隔离和旧导出/训练回归；
该 PostgreSQL 准入为明确的合成 fixture，不是生产科学准入。
`scripts/materials_ner_tc_tabular.py` 定义 `materials-tabular-export/4` 和
`materials-csv-verification/5`，在旧结果/证据/训练列之后增加有类型的位置、完整来源资格与训练来源投影。
APS 证据的引文、解析表示/字符坐标为空，原图保留真实图像位置与哈希；ArXiv 引文保留原字节内容。
验证器从相同 canonical JSONL 重放训练策略，再逐格重建三张 CSV，不把自报验证标志作为准入依据。
相对路径、输入/输出 SHA、列集合、条件未知、图像双视图及非输入 metadata 均受检。

publisher 对新版候选重新执行该验证，再执行真实只读 canonical SQL 重导出与前后状态指纹比较；
APS 行拒绝降级到旧表格策略。复制前再次核验实际 CSV 字节；任一差异保持原 CURRENT。
新版下载身份同时包含表格策略、三张表内容及 canonical 状态，避免与旧同源快照目录冲突；
同一身份的二次发布保留初次时间和全部原字节。实际发布仍须独立的科学准入、备份及生产验收。
上述链路在私有临时 PostgreSQL 与下载目录演练；尚未修改公共下载 CURRENT 或生产数据库，
真实 APS/ArXiv 混合生产快照和所有公共渠道读回仍待完成。
CSV/下载与语言检查共 23 项通过，包含实际 SQL 重导出、第二次发布字节不变、旧策略降级拒绝、
复制前字节变更拒绝，以及撤回后旧下载返回 409 的状态合同。
另以本机保留的既有 ArXiv 下载版本的 8 条真实结果作兼容抽样：8 个结果、31 个证据、7 个训练行，
旧科学/审查/分区列及原引文均一致；新子集拥有独立 dataset version。该抽样不代表全部 12,944 条已重验。

## 历史全库留存容量情景与新缓存策略

下列 89.20 GiB 情景基于 Mac 同时保留全库原包，已被用户新选定的 200 篇滚动原包缓存替代，不再作为要求用户选择新卷的当前阻塞。
新策略仍保留 NER/审查等派生文件；不能仅据论文数上限承诺整个任务的总字节无缺口，须在清理及预取后重新标定。
旧快照和推算保留作历史证据；任何实际写入仍受 100 GiB 空闲底线与容量预留守护。

新的 400 篇实测情景回执：`9c58093a5eca75688eba6d488136a7f38d076d1354212d612736c8098956d80f`。
Mac 当前全保留目录约 1.14 GiB；按每篇整体占用线性外推剩余论文并加 30% 规划余量，预计还需约 103.62 GiB。
当前空闲约 114.42 GiB，保持 100 GiB 底线时，该情景仍缺约 89.20 GiB；128 GiB 项目上限在该情景内。
VPS 同一情景满足 64 GiB 底线。Mac 仅发现现有系统卷，没有可直接选用的另一个挂载卷。

这是非随机样本的规划情景，包含历史固定开销，不能视为确定的全库上界。
可执行的容量选择是：在现有卷增加上述可用余量，或提供至少约 205 GiB 可用总容量的目标卷以承载该情景和 100 GiB 底线。
选择目标后仍须验证根目录/绝对引用兼容、复制哈希、稳定检查点、切换和原副本保留；当前没有执行迁移，也未证明软件已支持根目录迁移。
不删除论文、不擅改路径或放宽底线来腾空间。全库容量未批准，逐下载/写入守护保持。
