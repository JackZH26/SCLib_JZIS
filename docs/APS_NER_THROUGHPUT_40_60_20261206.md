# APS NER 40–60 篇/小时优化记录

### 2026-12-08：固定来源请求的预算准入与回执核验契约完成离线验证

新增 `aps_tc_transition_review_admission.py` 和专用离线 worker，为原 29c9d46d 来源请求核实当前来源、历史去重及预算，并提供未来真实返回的只读核验入口。它只选择 r5–r11，完整保留 r1–r4 的样品归属 hold、11 条分母、7 条覆盖义务和 14 项原生诊断；不能把准备材料转成普通审核或科学接受。没有执行器、模型分派或账本结算动作。

07:46:01 UTC+8 的真实预检确认：请求仍为 58,481 字节，保守输入上界 59,505、输出上限 12,000；按冻结价格和最贵输入缓存类别预估最坏 **20,876,250 nanodollars / $0.020876250**。这不是实际支出、在途预留或账户余额。累计仍为 3883 条 settled / $5.998128675，当日 $0.854528400；每日 $40、阶段 $25、累计 $400、固定截止时间及手动切换 key-03 的约束不变。预检核验现有已授权 key-03 的配置，未打印或复制密钥。来源子进程仅读取 profile 元数据，不读取 credential 文件。

正式报告为 `reports/transition-review-admission-projections/df0f387d2902adef756320fc122007b017b21787afcad69e3e704a027e9259c6.json`，双代码冻结为 `82d5a1e3d566c98d7f3c5c3d6ce517d94606fb50dede3d1ef4372210ce3ba0d5`。独立进程重新核验真实来源及完整历史，报告与 prepare 一致，两份回执仅 mode 不同；沿用原预算检查时间，拒绝超过 900 秒、未来时间或跨日证明，没有刷新旧时间戳。原 92ac 的 287 文件、76 个实际导入来源及另一个明确冻结的 stage 模块均逐一核验；没有调用已完成旧 prepare/verify 入口。

未来回执入口要求实际 request、job、dispatch intent、HTTP、原始响应、key/account、源输入、收费配置与账本一致，并调用原冻结 parser、usage_cost 和 maximum_cost。它要求原 3883 行逐字段摘要完全不变，只允许唯一目标新行；拒绝复用旧 response ID、未知费用、provider hold、缺行、外来证据或空锚点。所有 correct/incorrect/indeterminate 及原 rationale 原样保存。即使将来返回合法，来源/科学/覆盖整体验收、native intake 和发布仍不会自动升级。

37 项纯合成检查通过。原严格 parser 与真实临时 SQLite 的 4 项初步集成检查通过；增加全账本保护后，5 项对应集成检查通过，旧日志保留，未重跑未变的 37 项检查。集成数据完全合成且无 HTTP；原 budget.settle 仅用于临时数据库，不曾修改生产账本。prepare 为 29.167207 秒、0.589567 核、203,161,600 B；独立 verify 为 24.467705 秒、0.584353 核、203,341,824 B，均无 emergency。完整 30 文件与日志、资源、摘要及生产不变证明在 `aps-transition-review-admission-artifacts-76ed65f03e5f4e6339e34f4f843573b90ae93757a541582718cb15fb7fe3ec85.json`。

执行准备状态仍为 false。下一组件是仅允许该固定请求的一次性执行事务：实际执行前重验来源、历史去重、凭据、资源、容量、预算和父控制器锁；原子预留后才能分派，失败或已有 intent 不自动重入，返回后用本契约及新连接核对原账本不变。不得将本次离线预检当作未来有效准入，也不得扩抽取、写 SQL 或发布。本轮零新增 API、费用预留、传输、删除或激活。

### 2026-12-08：七条待审记录的来源审核材料完成离线准备与独立重验

`aps_tc_transition_review_stage.py` 将固定原 capsule、字段投影和数值兼容证明组织成专用的待审视图。实际原 BagIt/XML、原模型 Fact、完整已付窗口、七类请求与响应文件均重新核验；逐条原生诊断和有限数值证明保持绑定。七条待审记录被打包为 **1 个离线请求，58,481 UTF-8 字节、5,577 个独立原文字符**；连同 1,024 字节余量仍在既有上限内。分片校验重建全部原上下文，拒绝缺失、重叠、截断及科学字段变化。没有创建普通审核指针、分派 intent 或模型调用。

正式报告为 `reports/transition-review-stage-projections/29c9d46d37883884e148d751196aef0b2a329bff38ad8de8f2655808544b72ff.json`；双代码冻结为 `9cc05cd76eeb6a88902d0b33c3c1cdade9a5085912ef2ce2a34a530c3bee1bae`。另一个实际进程独立验证得到相同报告，两份回执仅 mode 不同。来源环境仍为原 92ac，287 个冻结文件及 75 个实际导入来源均核验，原生产环境未激活新代码。

历史检查读取 **3,883 份实际留存请求、109,122,418 字节**，并比对完整当前账本。三个导入基线保持原证明，两份未保留请求的历史 synthetic 探针仍明确缺失，未伪造补全。找到该论文 11 个既有覆盖诊断分片，未发现其既有正向来源审核或七条待审核心的精确匹配；覆盖诊断不当作候选接受。原两个 request-only 中止项保留，所有历史请求均未重发。本结果仅证明本阶段的明确比较范围，不是全局科学等价或未来付费许可。

14 项新合成检查通过。prepare 为 27.794693 秒、0.589142 核、203,997,184 B；独立 verify 为 23.090692 秒、0.586767 核、204,390,400 B，均无 emergency。完整 20 文件、日志、资源与精确摘要记录在 `aps-transition-review-stage-artifacts-4dd4a5d67c40b6f1cc05c25bfdfe589a0b1bf6cc6987d5ad707e69e1a98ff7ae.json`。原保护快照 `1589b4489975cab075c2db40154f85bfa4f86a08d51ca9a90301bd0d247d569c`、3883 全 settled / $5.998128675、完整队列均不变。

**分母仍为 11，四条样品归属 hold、七条 incomplete_extraction 义务及原 14 项 native 诊断完整保留。** execution_ready、dispatch、native intake、科学接受和发布均 false；这一步是来源审核材料准备完成，不是论文验收完成。下一组件是为固定请求准备专用来源审核准入和回执验证，继续核对实际来源、历史去重、预算和单控制器资源；不得直接转交普通审核、给未变问题重复付费或升级 SQL/上线资格。

用户本轮要求最新进展时，实际队列仍为 500 篇抽取、20 篇预取、27,787 篇 pending；本地原包 200 个 / 451,603,119 B，可用磁盘约 251.73 GiB。当日 UTC+8 理论费用 $0.854528400、累计 $5.998128675，无未结算或 campaign hold。最近 100 篇抽取速度 58.51 篇/小时；完整链路尚未达标，无生产 SQL 或发布。本轮仅完成离线工程，零新增 API、预留、传输或删除。

### 2026-12-08：有限温度证明建立显式兼容记录，原生拒绝与覆盖义务完整保留

七条字段投影仍被通用数值语法拒绝，因此新增 `aps_tc_transition_numeric.py`：它对固定 88440a capsule、575c3c1c 字段投影及真实原来源运行未修改的原生 validator，然后另存逐条数值兼容记录。每条记录绑定 graph SHA、result ID、quantity 路径、原 Fact SHA、原七类付费文件、完整 paid scope、真实字段见证和原有限标签证明。证明必须从实际 quantity evidence 逐字重建，且 normalizer 输出与原生结果一致；不能用同值的其他记录、其他范围、不同单位或另造的证明替代。

正式报告 `reports/transition-numeric-projections/562b7b7e39d5e55beb45f0dd616fff13be492ec9deaac6f0252111210eeaecec.json` 并列保存原生完整诊断、明确解释的 numeric_raw_requires_review 及其证明、尚未解决的覆盖义务。**原生 14 项问题没有被删除或改写**：7 项有限语法拒绝由独立兼容记录解释，7 项 incomplete_extraction 保留。原生 valid 和兼容 valid 全 false；没有获得科学审核、完整来源或 native intake 许可。没有修改全局 parser、借用 visual 豁免、改变图/数值/原 Fact，四条样品归属 hold 和完整分母 11 原样保留。

双代码冻结为 `c82c029f778c7d86d537d9c58c6572c6e94f765b916d69e36f50d27cfc72a393`，新 worker 使用原 92ac 环境，核验全部 287 个冻结文件和 75 个实际导入来源。prepare 后，另一真实进程独立重验原 BagIt/XML、原付费返回和队列，得到相同报告；两份回执仅 mode 不同。没有重跑完成的旧 capsule 或字段投影 prepare/verify 入口。20 项合成测试通过，覆盖数量/单位/近似标记/温度记法变更、错误字段、越界/外来来源、原文变化、伪造/遗漏/重复证明及未知 lineage/policy 拒绝。

prepare guard 12.229412 秒、0.521976 核、203882496 B；独立 verify 6.856049 秒、0.555403 核、177455104 B，无 emergency。原资源限制、父锁、禁网络/子进程、无 key/DB 环境保持。完整 20 文件摘要、回执及全账本/全队列校验在 `aps-transition-numeric-artifacts-27b41807947b4159c9683b0b9ff143ed9e58b044d85161fb0f60094f720feada.json`。生产仍为 500/20/27787，3883 settled / $5.998128675，零 API、预留、SQL、传输、删除、激活或发布。

下一组件是离线准备显式有界的来源审核 staging：把原始输入、七条字段投影和数值兼容证明一起交由专用来源入口核验，保留四条 held、11 条分母及覆盖义务，并核对历史付费去重。格式和来源重放不授予新科学结论；不能直接普通 audit、付费重问未变输入、入库或上线。

### 2026-12-08：七条待审记录补齐字段见证，保留数值与覆盖两项原生拒绝

此前检查 capsule 的七条待审记录，各有 16–19 项原生校验问题，其中多数源于原图把同一组来源统一挂在 quantity 等宽泛字段，缺少字段专属绑定。本次新增 `aps_tc_transition_fields.py`，只对固定 capsule `88440a0a39b41d69e1ed616d8a4fc2075ddf458de4761ea2f07be2b55e2ea3e0` 中的 r5–r11 追加 128 个字段见证。见证全部复用原图已保留、原 paid scope 内的精确字符区间；样品形态、衬底、样品标签、实验上下文、压力依据、测量归属及判据分别绑定对应来源。样品标签仍是来源限定的转述，不把它冒充原文逐字标签。

正式私有报告为 `reports/transition-field-projections/575c3c1c677aa63094433dec2264747aaa2044c81328c88de98601f825178c4c.json`。真实通用校验在七条中均从原来的 16–19 项降到两项：`incomplete_extraction` 与 `numeric_raw_requires_review`。所有图仍 valid=false；局部有限温度记法证明没有被偷换成全局数值解析通过，也没有借用 visual 数值豁免。原始完整诊断和新完整诊断并列保留。四条样品归属 hold、全部原 Fact、原图及旧 evidence 前缀、数值/单位/近似标记、压力、判据、coverage 和分母 11 均保持。没有新模型审核结论、科学接受、普通 repair 路由或入库许可。

新 worker 的两份代码冻结在 `reports/transition-field-code/283e79f44f1f3d0ce9e339fdd99adb84e4c82997c067f6077fd0b510f75d43b8/`，使用原 92ac 检查环境的 287 个文件，逐一核验 manifest，并核对 74 个实际导入来源。它只为新投影核验真实 BagIt/XML、原付费 job/request/response/scope、当前账本与队列，不重跑已完成的旧 capsule prepare/verify 入口。prepare 和新的独立进程 verify 均首次成功，两份完整回执除 mode 外相同，保护快照仍为 `1589b4489975cab075c2db40154f85bfa4f86a08d51ca9a90301bd0d247d569c`。

16 项合成测试通过，覆盖科学值/判据/压力/样品/完成状态变更、旧证据删除或改写、越过付费范围、来源字节或引用变化、未读来源、外来范围、重复绑定及未知 capsule/policy 拒绝。prepare guard 为 12.231345 秒、0.512617 核、峰值 204603392 B；独立 verify 为 7.144722 秒、0.557168 核、峰值 173785088 B，均无 emergency。20 个代码/测试/回执/日志/资源文件的精确摘要与当前全账本、全队列校验见 `aps-transition-field-artifacts-aa79190751fecf31bf20d208415c0f2b2a1d720a9082a5630f0e82ab93b373ff.json`。这些是工程组件耗时，不是完整链路吞吐。

生产仍为 500 篇抽取、20 篇预取、27787 篇 pending；3883 条费用全 settled，累计 $5.998128675。active de976 和所有原冻结代码保持，零新增 API、费用预留、SQL、传输、删除、激活或发布。下一具体组件是为已固定的有限温度证明建立显式来源绑定的原生兼容验证边界，同时保留通用校验原结果和 incomplete 覆盖义务；不能直接删除错误、重付未变科学输入或把七条待审转成 accepted。

### 2026-12-08：独立来源 capsule 重放完成，原 native 入口保持拒绝待审数据

为 MgTi2O4 的有限温度记法与上下文提案建立了只供检查的 capsule `88440a0a39b41d69e1ed616d8a4fc2075ddf458de4761ea2f07be2b55e2ea3e0`（432752 B，私有 `reports/transition-capsules/`）。它保留原 packet、11 个原候选、完整已付 scope、七类实际请求/响应文件摘要、每条原 Fact、独立修订视图和两种绑定证明。所有 11 条均从真实 BagIt/XML 和实际已付返回重新编译后，逐字段匹配固定的 372b 温度预览与 78a 上下文提案；未调用或重跑两个旧准备入口。四条样品归属疑问继续 held，另外七条仍是待来源审核，均没有新判定。

检查环境 `92ac6f5388783f6b2fddeb8a850084f96811c465a4adfbefec62a2b5ad92aa50` 只增加三个有限模块及两个 worker 脚本，原 de976 的 282 个文件逐字保留，未修改普通 repair/review/paid 路由，也未激活。candidate 报告为 `6a5db111434df0261bf8ce5c0975bf9595d7b6c9db9d92367e706ae3ae503e81`。新 source-only worker 在冻结环境中核验完整 manifest、77 个实际导入的来源文件、原请求身份和前后保护快照。prepare 后由新的独立进程 verify 再次从真实来源重建同一 capsule；除 mode 外，两份完整回执相同。

实际未修改的 canonical source worker（SHA `fb24b5927c9499185b1c6a5047a909bfa6a5f033b3635ed03f5af756c05da24e`）也被调用：它准确拒绝这个没有 accepted handoff / canonical staging 的检查 capsule。该结果证明待审数据没有进入原生入库通道，**不是 native 来源接受、完整 native 兼容或 SQL 准入通过**。capsule 明确不是普通 packet，installable、dispatch_authorized、native_intake_authorized、scientific_acceptance 和 published 全为 false；没有添加 SQL source capsule 的 release/worker allowlist。

同时真实运行通用 `validate_extraction`，原问题完整保存：11 个图仍各有 16–19 项问题，valid 全 false。包括字段专属证据、近似温度前缀的通用解析、原压力/判据文字绑定以及 incomplete_extraction；通用解析器没有继承局部有限语法证明，不能据此抹掉其原拒绝。诊断条目只为稳定序列化排序，内容和图没有改变。下一步须为七条待审记录逐字段补充原 paid scope 内的来源见证，并明确处理有限数值证明在原生验证中的边界；四条样品归属 hold 和完整覆盖义务继续保留，不能将字面重放通过等同科学正确。

冻结、prepare 和独立 verify 均首次成功。prepare guard 12.227388 秒、0.540528 核、峰值 203653120 B；verify 8.150992 秒、0.503284 核、峰值 213073920 B。两个 worker 都禁止网络和子进程、无 key/DB 配置，且在单父锁与原资源 guard 下运行，无 emergency。日志/回执/代码及旧冻结环境保留，不无改动重跑。任务仍为 500 抽取、20 预取，账本 3883 settled / $5.998128675；零 API、费用、生产迁移、传输、删除或发布。

### 2026-12-08：八条测量上下文提案完成，四条样品归属疑问保留

温度记法预览的正式后继 `372b371ccc17f9b32401db093ee9c03f7d48ce84d3b17e6bb268e13ce8b46f48` 已完成，原 05:56 等待记录仅是历史。本次增加有限的 `aps_tc_transition_context.py` 和离线提案入口，处理此前八条残余 hold；未改 active runtime、全局 parser、原 Fact 或原候选。私有报告 `aps-tc-transition-context-proposal-78a4c701724dcf29e10d56da010390684d3e3134c0f3089f5a3f898a52fefa5a.json` 保存完整原 Fact、单独修订视图、旧候选、旧预览、真实来源范围和明确差异。

实际 source / request / response / scope 仍绑定原 DOI 10.1103/blwl-l16s 的单次已付抽取。主文 b11 `[0,254)` 的完整方法句恢复原文的方向括号；b14 `[0,112)` 为已声明常压的四条记录增加原文证据，保留出版者的 NBSP。原截短模型引文仍在原 evidence 前缀中，不被静默替换。只修订独立视图的 measurement_context_raw 并追加这两种完整引文；Tc、近似标记、单位、onset/offset 原判据、样品标签、压力及其他字段保持。常压没有变成 0 GPa，磁体能力没有变成测量磁场，offset 未被改成 zero。

r5/r7/r9/r11 在此提案中解除字面绑定阻断，但仍须 native source-worker 验证及新来源审核；r6/r8/r10 的旧预览逐字保留。r1–r4 虽可编译原文常压和方法句，仍显式持有 `mgti2o4_fig1_sample_specific_tc_unresolved`，内外层状态都保持 held：原文并未在已检查的文字中明确区分这些 Tc 对两个样品各自的归属，不能通过重复两份数值制造独立测量。原 11 条、分母和所有历史结论保留；本组件没有生成可激活 packet/capsule，也没有科学或发布准入。

24 项不同检查通过：17 项有限修订/原 Fact 保留/拒绝科学字段变更，7 项真实字符范围、source SHA 和已付 scope 边界。初版把固定句子写为代码常量，随后在提交前改成固定摘要与私有来源读取，测试使用合成文本；原句及原始代码备份留在私有 reports。该实现修改后的 17 项再次通过，未无改动重跑另 7 项。两次真实 prepare 均成功，初版 `6d8597ed2a0de07485b312227c5262e7c22ba45aafd0c3ab0ba375b1d16aa5d8` 保留；后继仅 context/proposal 两个代码 SHA 变化，完整提案科学内容逐字段相同。

正式 prepare 的 guard 为 12.917337 秒、平均 0.576309 核、峰值 215875584 B，无 emergency。单父锁、无网络 worker、全部原文件/队列/审核/账本保护快照一致，零 API、费用、预留、SQL、下载、传输、删除及发布。账本仍为 3883 settled / $5.998128675。下一组件是把有限温度记法与这份上下文提案组合为有界 capsule，并核实实际 native 来源路径；四条样品归属 hold 必须一并携带，旧覆盖诊断不能转授新候选为 correct。

### 2026-12-08：MgTi2O4 温度前缀的有限解析组件

新增离线 `aps_tc_transition_label.py`，仅为完整的近似 `Tconset` / `Tcoffset` 标量及明确的 `increases to` 写法生成解析表达式，保留原 raw、值、单位、近似标记及原文字面位置。拒绝数值/单位不符、范围、不确定度、否定及截断证据；不推定样品或把 offset 映射为 zero。26 项检查通过（guard 2.035117 秒、峰值 40599552 B），未改 active parser 或调用 API。

首次真实离线预览 `aps-tc-transition-label-preview-77d6f7d44069b15433c4b43369877c680d973a9a0e103e683d275d63d90ea154.json` 核对目标 BagIt、metadata、原全文 bundle、paid scope、11 个原 Fact 及覆盖跟进清单。使用独立函数的局部绑定，原模块和旧编译结果保持。解除这一步记法阻断后，仅 r6/r8/r10 可进入后续来源审核；r1–r4 仍缺常压字面绑定，r5/r7/r9/r11 仍被 measurement_context_unresolved 保留。预览不是 native source-worker 或科学验收通过，未建立 capsule、激活或付费。

原文 main:b00011 的方法句包含 `c axis ([00l] direction).`，原 measurement_context_raw 则以 `c axis.` 结束，不能把二者说成完全相同的字面证据；原句和字段均须保留。main:b00014 和 b00017 有常压表述，但不能把原证据中未绑定的字段直接清除，更不能由约 5.6 K 推定 sample No. 2。原 b00024 的 90% 定义用于 Hc2 提取，也不能替换 onset/offset 判据。

首次预览 guard 12.870451 秒、平均 0.576449 核、峰值 219889664 B，0 API、保护快照不变。后续增加了对仍 held 的行也逐项保存并核实温度原文绑定；该修订的有界 helper `aps-tc-transition-preview-held-proofs-20261208.py` 已启动，但 05:56 仍在原资源准入等待（CPU idle 约 7%），尚无 worker 输出，不能当成验证通过。首次源码与报告、后续 helper 均保留，不启动第二控制器，也不干预其他计算。

**当前状态（2026-12-08 05:34 核实）**：179 个剩余许可请求已全部完成，exec 83455 exit 0；累计 363/369 请求完成独立回执重放。完整 300 案例保留：296 个完整诊断为 266 correct / 18 incorrect / 12 indeterminate，另 2 个未审案例和 2 个 WN 保护案例；不等于科学接受或全文召回验收。新增 $0.409490325，账本 3883 行全部 settled / $5.998128675，无在途或 hold。500 篇抽取、20 篇预取不变，未入库或发布。

终结报告 `aps-coverage-remaining-execution-846194b81a9de12f65c02df97bcd5744c68fcc85aaf301f0fda13170fa64f9a1.json` 和新 journal 的 verified/complete 已保存；原事务不得重入。guard 总计 2350.180453 秒、平均 0.273510 核、峰值 487784448 B，无 emergency。组件时长不能替代完整链路论文吞吐。

诊断中 108 个 no_target_window 均为 correct；188 个完整 held_candidate 为 158 correct、18 incorrect、12 indeterminate。这里 held 的 correct 表示继续隔离得到模型支持，incorrect 是恢复核查线索，并非自动接受候选。尤其 MgTi2O4 的 11 条均提示恢复核查；原候选的实际统一阻断为 `core_tc:numeric_raw_requires_review`，必须查原文及有限记法绑定，不能根据模型结论直接清除 hold。

### 2026-12-08：修复 CI 的离线导入和私有运行时测试边界

14f9f95b 的 Security 成功，但 Test 失败；API job 146970845567 在 scripts/tests 收集阶段有 41 个 ingestion.materials_ner 导入错误，其余已观察的迁移、前端、ingestion 和 API selected regression 作业通过。原完整日志保存在私有 reports，不能把该 head 标为 CI 通过。

离线脚本步骤显式设置 `PYTHONPATH=ingestion:api:scripts`。三个依赖私有 APS 冻结运行时的 overlay 测试移到既有 scripts/runtime_tests，内容未改；公共 CI 不伪造缺失的 aps_ner/aps_capacity 模块，私有检查仍在真实冻结运行时下执行。修复后 API 解释器离线收集 4616 个公共测试成功；三个迁移测试文件在原 guard/父锁下也通过，生产保护快照保持。首次本地 helper 漏了父进程的冻结 import 路径，在 worker 前失败；后续首次收集受 helper 的根目录路径、稀疏检出的 nginx 和三个私有测试影响，8 个错误的日志完整保留。补齐检出并按真实测试边界修正后成功，没有放宽模型或预算保护。

**当前状态（2026-12-08 04:56）**：新的 179 请求执行入口已通过 fresh 来源、全账本/历史请求、预算、资源和单控制器准入，写入唯一 intent 后开始实际分派。启动基线为 3704 条 settled / $5.588638350；04:56:19 已有 1 笔受预算约束的在途预留。原 184 个请求仅只读复用，两个旧付费事务与已完成的财务结算事务均未重入。两个 request-only 中止项和四个 WN 保护项继续保留。500 篇抽取、20 篇预取、27,787 篇 pending 不变，未完成整体验收、生产入库或发布。

### 2026-12-08：179 个未尝试请求的新入口通过检查并开始执行

新增 `aps_ner_coverage_remaining.py` 固定绑定 e6ef 已完成的零 API 结算报告、649870 原停机核验、2de205 账本和同一份 source 300 案例 / 369 分片。它有独立 journal，不继承或调用两个旧 Runtime 的 run，也不改旧脚本、原 paid/预算/parser/ResponseGate 或空证据诊断模块。新准入逐项重放 184 个保留回执：183 个经原冻结校验，index 183 经显式 `aps-empty-anchor-indeterminate/1` 证明重建。未知 response_validation_policy 拒绝，不把旧 parser 的拒绝抹成成功。三套原 journal 的完整文件名和字节摘要全部保持，两个旧进度文件也不允许改为 running。

新分派仍只在原 provider.extract 期间释放 ResponseGate。实际 paid 入口只调用一次；已知锚点/身份诊断仍走原结算器。只有原校验的特定 source-bound 失败才进入已验证的空证据 indeterminate 分类器，重新核全实时账本并在原子事务内结算，费用和原返回保留。correct/incorrect 空证据、未知来源类型、HTTP/usage 未知等继续阻断。没有换科学输入、job 或原付费 policy，也没有自动重试。

7 项新增检查通过。三个真实 paid 入口与临时 SQLite 集成情形验证：空证据 indeterminate 走新证明；未知锚点保持原诊断路径；空证据 correct 仍留 provider_hold 并停止，每笔模拟 provider 均仅调用一次。另核未知证明类型拒绝、两个旧 progress 保持 held，以及真实本地 3704 行 / 184 回执 / 93,389,832 字节旧请求的完整重放和 179 精确剩余集合。生产 API 调用为零、保护快照前后一致、没有生成执行 journal。检查 guard 61.383179 秒、平均 0.595029 核、峰值 311721984 B，无 emergency。

04:56:03 的实际准入重新验证来源、当前 key-03 绑定、原子累计/阶段/当日预算、所有旧请求与原件、资源、缓存与两端磁盘。179 项最坏新增费用为 **$2.985151500**，不是实际消费或账户余额；当日已结算基线 $0.445038075。Mac / VPS 空闲分别 271556968448 / 237369028608 B，本地原包 200。预算的每日 $40 / 阶段 $25 / 累计 $400、低资源与最多三路在途限制均保持。

实际 helper `reports/aps-coverage-remaining-execute-20261208.py`，日志同名 .log/.stderr，结束后才有最终 .resources.json。独立 journal 在 `state/campaign/coverage-remaining-successors/e6ef49590bd3a7c5e1a52e9da3249088f5132e2f7af93b78bec41cb4248d941c/`，保存 admission/baseline-ledger/protected-snapshot/retained-files/intent；已有 journal 拒绝重入。进度为 `state/campaign/coverage-remaining-progress.json`。本次启动父 94060 / worker 94072，后续必须实查存活和进度，不能凭旧 PID 报告运行。代码、检查、helpers 和资源索引为 `aps-coverage-remaining-artifacts-6b3552a9fbad847c05cc54e386b8a519253f4a44abb157199db6118179fa2ae6.json`；其中 admission_not_yet_observed 是生成时历史状态，实际启动以新 admission/intent/请求回执为准。

完成后仍需独立重放全部 363 个已付请求，并核旧账本、所有旧请求字节、三套原 journal、source 分母与最终目录清单。剩余六个未审分片保持，不调用普通全量 coverage.verify 冒充覆盖完成，不升级来源候选、科学接受或 Production-90 发布状态。任何新失败都停止新分派并等待在途返回，保留原件、费用和 held，不自动重启。

**前次状态（2026-12-08 04:39）**：后继执行在 04:22 因一条显式 indeterminate 返回没有证据编号而停止，原 worker 已退出，不能再视作运行中。本轮新增 62 个真实返回，其中 61 个常规核验完成、1 个在保持未确定结论和完整原响应的条件下完成零 API 的已知费用结算。累计 184 个请求具有可重放回执；剩余 179 个从未尝试请求、2 个旧中止请求和 4 个 WN 保护请求分别保留。3704 条账本全部 settled / $5.588638350，无 unknown/reserve/provider/campaign hold；两个原付费事务仍为 held，严禁重入。500 篇抽取、20 篇预取、27,787 篇 pending 不变，未完成整体验收、生产入库或发布。

### 2026-12-08：空证据的未确定返回单独结算，保留科学隔离

后继 exec 58684 已收集 exit 1；父 88082 / worker 88098 已退出，controller.lock 已释放。原运行 1062.774251 秒，平均 0.255484 核、峰值 463994880 B，无资源 emergency。错误为原冻结 parser 的 `aps_audit_verdict_not_source_bound`，并非上一次短暂结算窗口的并发冲突。index 183 / job `f1e63f8ed55314e954771a8623712b39ad8962347fe83c7a76119fed0b3062ff` 返回 HTTP 200、完整 usage 和可计算费用 $0.004566675。第一行原 verdict 就是 indeterminate / quarantined，但 source_checked=true 且 checked_evidence_ids 为空，原校验按预期拒绝。原返回声称没有提供上下文；实际固定请求含该行全部 17 个 context ID 及 4221 字符原文，因此不能把这个模型解释当作传输漏文的证据。第二行只作原 schema/锚点独立检查，未授予科学或生产准入。

离线核验 `aps-coverage-empty-anchor-forensic-649870d6ace716cee311580d8becdadeaf4a5bb552cfa33680ed4ab485f6258f.json` 验证全 3704 行、原 3642 行所有字段、183 个已核验返回、目标失败的 request/intent/job/HTTP/usage、完整 source/369 分片、旧原件和两层 held journal。原 61 笔新增 settled 合计 $0.148788675，另有上述已知费用 provider_hold；没有未知费用或在途请求。完整独立诊断当时为 157 案例 = 143c / 7i / 7u，141 缺片、2 WN 延后，分母仍为 300。执行 57.227400 秒、平均 0.594745 核、峰值 294109184 B，0 API、未改账本。

新 `aps_ner_empty_anchor_diagnostic.py` 只处理原模型已明确给出 indeterminate/quarantined、空证据列表、有效 rationale 和布尔 source_checked 的有限情形。必须有原请求中真实存在的完整上下文；不补证据编号，不推断 source_checked，不改原科学 verdict。派生诊断将缺乏见证的 source_checked 明确记为 false，并保存原字段、原返回、上下文摘要及原因。correct/incorrect 的空证据、foreign peer、缺失身份/上下文、refusal、错误模型和费用不明仍拒绝。原冻结 parser、paid/API/预算、ResponseGate、两个旧执行器均未改动。

已知费用结算通过原 `budget.settle` 执行。事务中 `BEGIN IMMEDIATE` 比较全账本及目标完整旧行，重新绑定原请求/原响应/配置/预留/usage/费用，先保存不可变来源证明，再结算为 audit_diagnostic_quarantined。旧 provider_failed 回执作为 prior_validation_receipt 保留，精确费用和全部其他字段保持。独立新连接重放新证明，确认其余 3703 行、请求/返回字节、原 held journal、queue/cache/current 均未变。整个事务没有新 API、费用变化或新科学票。不是直接 SQL 清 hold，不是改变原输入或 policy 后重复付费。

真实零费用事务 journal 在 `state/campaign/empty-anchor-reconciliations/f1e63f8ed55314e954771a8623712b39ad8962347fe83c7a76119fed0b3062ff/`，含 admission/before-ledger/protected-snapshot/intent/verified/complete；已有 intent 拒绝重入。执行报告 `aps-empty-anchor-reconciliation-execution-e6ef49590bd3a7c5e1a52e9da3249088f5132e2f7af93b78bec41cb4248d941c.json`；新账本 SHA `2de205f203064499c5276c07dbfdcfe1ad0d589b44df7e03382ef447d169777d`。新目标被独立重放，原 183 个复核结果保持并明确复用，累计 184 个请求；完整诊断为 159 案例 = 144c / 7i / 8u，139 缺片、2 WN 延后。该计数仍不是候选接受率、全文 recall 或专家 Gold。

18 项不同检查通过：首轮 17 项含真实临时 SQLite 结算与原请求/返回不变；增加全账本 CAS 后仅重跑 8 项相关检查，10 项未改动 parser 检查不重复。实际事务 guard 28.552839 秒、平均 0.565614 核、峰值 359809024 B，无 emergency。代码、两个成功检查、格式修正前源码、全部 helper/log/resources、原后继退出记录、取证/结算报告和新 journal 完整 SHA 见 `aps-empty-anchor-artifacts-c11f036a7ddd8c62c49578a0f3e324558e2b09ad9c7119c5d27eea6fa83668e4.json`。

下一步必须为真正未尝试的 179 项建立新的有界执行入口，先 fresh 核全 3704 账本/历史请求、完整来源、预算/锁/资源，再只读复用已有 184 项。新入口须明确识别这份新的诊断证明，不能让仍拒绝空证据的旧 parser 冒充其验证器，不能重入两个旧 Runtime 或重发任何原 paid input。两旧 request-only 请求及四 WN 请求继续保留；全体 500 的科学/覆盖/版本/身份和 Production-90 门槛不变。

**前次状态（2026-12-08 04:07）**：原付费入口的并发协调集成检查和未尝试请求后继检查通过。新的单次执行 helper 已通过真实来源、完整账本、资源与预算准入并写入唯一 intent，开始处理原计划中完全未尝试的 241 个请求。04:07:38 已新增核验 2 个真实返回，新增 settled $0.003608475，连同原 122 个已付结果共 124 个；累计 settled 3644 条 / $5.438891475，另有 1 个受预算约束的在途预留。500 篇抽取、20 篇预取、27,787 篇 pending 不变。两个中止请求和四个 WN 请求保持原样，整批科学/覆盖验收、生产入库和发布仍未完成。

04:06:56 的新准入保存完整历史去重和原响应重放结果，241 项最坏新增费用 $4.084752000；这不是实际消费或账户余额。准入时 Mac / VPS 空闲 273871822848 / 237370589184 B，本地原包 200。新固定 journal 已保存 admission、baseline-ledger、protected-snapshot、retained-files、intent；原事务的 held 及所有原件未改。父进程 88082 / worker 88098 的身份仅是本次运行记录，后续需实查，不能据旧 PID 宣称仍在运行。此后不重入后继 Runtime；如有失败，保留原请求和在途结果，按实际 held 复核。

### 2026-12-08：原付费入口实际集成检查通过，启动未尝试部分的后继准入

`test_aps_coverage_gate_paid_entry.py` 使用原冻结 `_paid_chunk_from_source_pin`、真实临时 SQLite 账本和原本地诊断结算入口，仅将 HTTP 传输替换为本地模拟。前三个请求的 HTTP 实际重叠；第三个返回包含错误证据锚点，在原代码写入 provider_hold 后暂停，原预算检查独立确认此时仍拒绝准入。第四个请求由 ResponseGate 阻止进入预算准入，直到原诊断结算完成才继续。四笔最终均 settled，原始失败回执与隔离证明保留，每笔仅一次 provider 调用。该集成检查通过，guard 8.143957 秒、平均 0.516120 核、峰值 201621504 B，真实 API 调用为零。

新增 `aps_ner_coverage_unattempted.py` 只接受原独立复核 26a556 中的 untouched_request_indices，保留完整 source 300 案例、369 个请求及原 job/policy 身份。原事务保持 held，不调用原 Runtime.run，不重发两个 request-only 中止项，不放开 WN 保护。新固定后继 journal 独立保存基线账本、全部旧请求文件摘要、保护快照及唯一 intent；已存在即拒绝重入。实际 paid 调用及必要本地 reconciliation 位于同一 ResponseGate 范围内，仅实际 HTTP 期间释放互斥，最多三路在途、原预算/限速/资源保护不变。最后独立重放全部已付结果并复核旧文件，缺片案例继续保留，不能将 241 项完成等同整项覆盖完成。

15 项边界检查覆盖已付/中止/保护项混入、缺失分母、旧身份或旧进度篡改、生产/缓存/队列/hold 变化，以及结束时原请求字节、旧中止目录和全目录清单变化。另一个真实私有检查通过全部 3642 行账本、原 122 个响应的真实 request/intent/HTTP/费用证明和 93,389,832 字节旧请求；执行前后保护快照一致，无新 journal 或 API。首次真实检查的测试代码误从 audit 模块导入 load_policy，在付费之前退出；修正为实际 aps_throughput.load_policy 后，仅重跑该失败项，通过（其余 15 项未无改动重跑）。成功 guard 59.131100 秒、平均 0.589905 核、峰值 310018048 B，无 emergency；失败与成功原日志均保留。

完整代码、两个测试文件、helper、失败/成功日志和资源记录见私有索引 `aps-coverage-untouched-artifacts-cf9bb04d732df10d4ad16b95c17643821f26c9f9efed0fd93267720fd0853e1b.json`。实际 helper 为 `reports/aps-coverage-untouched-execute-20261208.py`，日志同名 .log/.stderr/.resources.json，进度为 `state/campaign/coverage-untouched-progress.json`，后继 journal 为 `state/campaign/coverage-untouched-successors/26a556953de35ff702887431f9a6508a5f95005b2c7faf2e70e1dadf70c53f6c/`。运行前证明不能转授未来执行；实际新分派以 fresh admission、intent、真实请求与费用回执为准。原冻结 de976 和原执行器四个 code-pin 文件均未修改。

**前次状态（2026-12-08 03:20 停止，本轮独立复核完成）**：覆盖执行器因本地 aps_unsettled_attempt_must_be_reconciled 保护停止新分派，已在途请求均完成。122 个真实请求全部 settled，本轮 $0.291682725，累计 3642 条 / $5.435283000；无 unknown、reserve、provider/campaign hold，原 3520 条所有字段保持。固定 journal 为 held_no_automatic_reentry，禁止重启原 Runtime。尚有 241 个从未创建 attempt 的许可请求、2 个仅写入 request.json/lock 而未到 ledger/job/dispatch-intent/HTTP 的请求，以及原 4 个 WN 保护请求。全部原件保留，未重发任何请求。500 篇抽取、20 篇预取及队列不变，未完成整体验收、生产入库或发布。

### 2026-12-08：并发结算保护触发停止，保留并独立核验全部已付结果

03:20 执行停止时 122/365 个许可请求已由原执行器核验；运行 1815.438822 秒，平均 0.284618 核、峰值 440664064 B，无资源 emergency。现场栈来自冻结预算的 check_unsettled，不能据此声称 API 额度不足。实际 122 个 HTTP 均为 200；120 个 audit_completed，2 个 audit_diagnostic_quarantined。后两者原返回声称 correct，但引用了不属于本案例的 evidence ID；原返回、原 provider_failed 回执、绑定失败及零模型费用的本地结算证明均保留，没有把其原 correct 当作科学通过。

证据支持的解释是：一条 HTTP 已返回但正在做本地隔离结算时，另一线程的准入看到了短暂 provider_hold，按原保护规则停止；该 hold 随后由已在途线程完成原有本地核对并结算。异常现场未捕获触发检查的具体 job，不能仅凭文件时间戳断言是哪一条。最终全部已结算，不需要清账、删 hold 或重复模型调用。

在单父锁和原资源 guard 下进行了零 API 独立复核。报告 **aps-coverage-held-forensic-replay-26a556953de35ff702887431f9a6508a5f95005b2c7faf2e70e1dadf70c53f6c.json** 验证全部 369 原分片、122 个真实 request/intent/HTTP/response/用量费用、本地隔离证明及完整新旧账本；原来源/审核/队列/cache/控制均保持。账本 SHA **aee1746e0ebba9e47752550995675b4da5e66c9a54af12cece99b38cef3a2be5**。首次复核 helper 比较预算配置时遗漏 validate_budget 注入的 throughput，故在只读核验阶段退出；按原 load_policy 还原完整配置后通过，原失败日志仍保留，没有改账或账单。成功复核 51.420979 秒、平均 0.594049 核、峰值 291684352 B，前后保护快照一致。

122 个已核分片只组成 **104 个完整诊断案例（94 correct / 5 incorrect / 5 indeterminate）**，另有 194 个案例缺片、2 个 WN 案例延后，完整分母仍为 300。这些是覆盖诊断状态，不能提升候选来源状态、代替全文召回或形成整个 500 篇的验收结论。两个仅有请求文件的条目是 index 120 / job 377081fac552f51a93ae8c611e0e4b438bc0e9b51e944b25cf84dd6986cbfa9c，及 index 123 / job cbc015db19931f40fbaedf9434c51d9712dfc63303a98490eb49576ceb3a3f1f；原目录不删、不自动重试。

新增离线协调原语 aps_ner_coverage_response_gate.py：让预算准入、原返回验证和必要的本地隔离结算处于同一互斥范围，只在原 provider.extract 的实际调用期间释放互斥，因此 HTTP 仍可三路重叠。原 provider 参数、返回和异常原样传递；同一范围第二次 provider 调用、跨线程/过期范围、嵌套、停止信号仍拒绝。未修改冻结 paid/API/预算模块或原一次性执行器。8 项 guard 测试使用真实 check_unsettled 与独占临时 SQLite，复现 transient hold 的拒绝并验证协调范围内不会暴露该窗口；unknown、provider_hold、无所有者 reserved 仍阻断。另验证三路模拟 HTTP 重叠、原异常恢复锁、不得重试、精确参数传递。8 项通过（pytest 0.43 秒，guard 8.155494 秒，平均 0.468034 核、峰值 201916416 B），没有真实 API 调用。

该原语尚未接入或激活真实付费入口。下一步需要验证与原 paid 入口的实际本地衔接，再为原计划中从未尝试的 241 项建立有界后继；保留原 source/job/policy 身份、重放复用原 122 项，继续保留两个已中止请求与四个 WN 请求，不重入原 journal。任何未来执行仍须新鲜的完整 3642 账本/请求去重、来源、预算、单父锁与资源准入；本报告不授予重新发出已尝试请求的权限。

**启动记录（2026-12-08 02:52）**：有界覆盖诊断执行器通过实际运行前准入并写入唯一 intent，开始处理固定 365 个许可请求。完整 300 案例、369 分片保留，WN 的 2 案例 / 4 请求延后。启动时基线为 3520 settled / $5.143600275；停止及独立核验结果见上。

### 2026-12-08：固定输入的有界覆盖诊断开始执行

aps_ner_coverage_partition.py 固定 84cf33 预检、173af7 完整来源、全部 369 分片和原 paid job 身份；仅分派原 guard 允许的 365 项，最坏新增费用 $6.211165750。实际准入重新核对新 100 篇原文与当前 final、完整 3520 历史去重、原账本及全部保护证据、key-03、单父锁、资源与缓存、两端磁盘，并通过原 SQLite 原子预算入口。02:52:05 准入时 Mac / VPS 空闲为 274281648128 / 237368827904 B，本地原包 200。没有改动冻结 de976、WN 拒付保护、旧负面记录、队列或生产 PostgreSQL。

固定 journal 为 state/campaign/coverage-partition-transactions/173af715fa051ea6a6d457f35dc0ca000dca3ef30dd38988b6f6609e51c29623/，已保存 admission、original-ledger、protected-snapshot、intent。已有 journal 拒绝重新执行；故障保留所有已付请求并停止新分派，等待已在途请求返回，不自动重试。执行时逐项核真实 request、intent、HTTP、response 与 settled 费用；完成后再次独立重放全部许可项，只允许生成明确部分完成的结果，不调用要求全分片完成的普通 coverage.verify。

aps_ner_coverage_dispatch.py 沿用原原子预算与会话所有权，最多 3 个请求在途。升档增加最近半小时真实 settled HTTP 200 的 96 / 160 次门槛，不能用历史累计成功计数升档；缺失或无效 RPM/TPM 时退回每小时 120 次，已知配额留 20% 余量。各档至少 30 分钟、每半小时最多 300 次、原 CPU/内存和每日 $40 / 阶段 $25 / 总计 $400 限制不变。

首轮 30 项离线检查通过。首次真实入口在 intent 和任何 API/费用预留之前发现 requests.json 是数组，而旧 control reader 只接受对象；6.115576 秒退出，账本仍原 3520、无 journal。修复为专用数组读取并核路径、类型和原 SHA，新增真实 369 分片的完整读取检查及数组篡改检查。随后 32 项检查通过（pytest 34.32 秒，guard 43.558592 秒，平均 0.592976 核、峰值 271204352 B），原失败日志保留；私有文件回放检查在无本地材料的 CI 中明确跳过，不假造 fixture。两次成功测试均离线、保护快照前后一致。

实际执行 helper 为 reports/aps-coverage-partition-execute-array-fixed-20261208.py，日志同名 .log/.log.stderr，进度为 state/campaign/coverage-partition-progress.json。首版失败 helper/log 和原 30 项检查日志全部保留。该组件没有新增模型身份或换 policy 对同一科学输入重付，也不把已审但隔离的来源结果当未调用项；即使许可分片全部执行完成，延后案例和整个 500 篇的后续验收、身份、版本及 Production-90 门槛仍须分别满足。

**前次状态（2026-12-08 02:10，整 500 验收清单与新 100 覆盖预检完成）**：生产仍为 de976389 / 500 篇抽取、20 篇预取、27,787 篇 pending；3520 settled / $5.143600275，没有新模型调用、费用预留或生产状态变更。整 500 的 29 批审核记录已核为 25 批通过来源门槛、1 批完成但隔离、3 批无可审候选而需覆盖；累计 148 条来源 accepted / 628 条 quarantined。这是候选行状态，不是 148 篇论文通过完整验收；未 SQL 入库、未发布，完整链路 40–60 篇/小时仍未达标。

### 2026-12-08：修复保留隔离记录的覆盖重放，并消除逐文件容量扫描

新增 aps_ner_acceptance_matrix.py 汇总当前真实 final/evaluation/handoff 与完整队列，核 500 篇、29 批及窗口的 25,000 字符上界。前 400 篇采用原 4d399a 检查点及逐项未变的文件/队列绑定，没有恢复已按授权清理的 Mac 原包或伪称重新阅读全文。矩阵 **8aaa361aa964e26262d32607853b7498befc769b37c3c1637c24b3bce90550da** 保存于 reports/aps-phase500-acceptance-matrix-同SHA.json。来源判定累计 157 correct / 1 incorrect / 6 indeterminate，仅作清单核对，不能用总平均掩盖 4a0c 的 6c1i1u / 75%，也不能删未定项抬分。无可审候选、已审但隔离、来源通过、覆盖、科学/身份、Production-90 准入分别保留。

首轮覆盖预检拒绝 coverage_source_review_replay_changed。只记录真实调用结果、不替换返回值的诊断确认：clbr 批原 sheet 含一条 retained_source_quarantines，旧 coverage preparer 调用 _sheet 时遗漏该参数，重放仅缺这个顶层字段。另核实 4a0c 的 review-current 仍为较早的 limit=50 preparation，audit-current 已是完整 limit=None final。诊断 **faded7f1d3046ed3cd9ee4dd2ce563330d86cf35939b394caf9057d6d9fd449b** 保留全部调用；其中 VP 的嵌套旧范围调用不等于最终重放失败。没有删除原 negative/indeterminate 来获得相等。

新离线适配器 aps_ner_coverage_final_scope.py 选择真实当前 final，验证 decision/evaluation/pointer，再按真实 evaluate_review 的参数方式传递保留隔离记录；未知 context 或任何重放差异仍拒绝。原 paid-return、scope、原文范围与 held Fact 推导循环保持原样，AST 对照检查通过；不改变冻结 de976 或旧付费请求，不创建新的来源判定。空批仍不接受，失败批仍隔离，KV3Sb5 未定项和 WN/La 旧历史完整保留。

实际新 100 篇来源重放和全账本去重通过，形成 **300 个诊断案例：192 held_candidate + 108 no_target_window**；按现有 packing 得到 369 个请求。其中 365 个不触发保护门槛；WN 的 2 个原始案例分成 4 个请求，仍由原 paid-source guard 拒绝并明确延后。全 source、所有分片及延后项均保留，没有剔除案例或假造模型 indeterminate。365 个请求的保守费用上界为 **$6.211165750**，这是计划最坏值，未消费、未预留，也不是账户余额。预检 execution_ready=false；下一组件必须实现完整输入下的有界执行/部分完成核验，不能直接调用全量 coverage CLI 或取消 WN guard。

历史核查覆盖当前全部 3520 条账本、93,389,832 字节的真实 campaign 请求，逐义比较 2263 个旧 coverage 请求的相同窗口/诊断断言，另核全部请求字节；无相同请求或相同窗口诊断重复。两个历史 synthetic probe 未保留请求体的限制如实披露，未补造或任意豁免。该去重不声称证明所有不同科学问题等价。

还定位到实际耗时瓶颈：私有报告每写一个 JSON 都单独申请容量预留，反复扫描整个 APS 目录。02:04 对**本任务 worker** 的一秒采样和其容量锁确认耗时集中在目录遍历；没有采样或干预 DFT。旧写法运行 612.740343 秒后仅落盘 115/369 个分片，遂有意终止该零 API worker（exit -15，无 emergency），保留完整 source/history/requests 与 120 个已写文件；目录 phase500-acceptance-coverage/ece9a606... 不视为完成。

现在整组 375 个报告/分片只申请一次容量预留，逐文件仍检查实际磁盘底线、预留额度、目录范围与不可变字节，最终报告最后写入。5 项真实临时文件系统检查确认一次扫描、原件不能覆盖、项目容量拒绝、越界拒绝、写入时磁盘下降仍拒绝。没有关闭容量检查或放宽阈值。新完整准备与全部落盘 **129.308001 秒**、平均 **0.597652 核**、峰值 **359186432 B（342.547 MiB）**，exit 0 / 无 emergency；旧 612 秒为中止的部分写入，不能冒充完整前后端到端吞吐对照。

正式零费用预检报告 **84cf33bdb83010b8587ddafcc89d67c3d945f851910abdd74280e27a69367b62**，source **173af715fa051ea6a6d457f35dc0ca000dca3ef30dd38988b6f6609e51c29623**、requests **e5875914c355bb95fed76586ed54ccb90b389724c9882d152168e324673fe627**、history **2072eb64e1064fb918706a3756f12c260d13ce2e2a9a4f4e7a59a83250821fa0**。五个基础文件与中止前的版本逐字相同，369 个分片全部核 SHA，改变的是报告写入方式。10 项矩阵检查、8 项新 final/隔离重放检查、5 项容量写入检查通过；原先成功检查未无改动重跑。8 项检查中首次仅函数原始文本末尾换行的测试读取方式不一致，修正取原字节后全通过，失败日志仍保留。

所有代码/helper、诊断、失败/成功日志、资源、私有原件和 375 个成品的 SHA/权限见 **aps-acceptance-coverage-artifacts-cd05aaa3e8de6387173905538c45e88ebb1c3ab78e823f2e17a684bb3755d76a.json**。两次完整保护快照一致；生产 queue68af / ledger09d286、active de976、全部原审核/负面、200 原包不变；父锁已释放，02:10 Mac 空闲 254.61 GiB。没有新模型调用、预算预留、论文传输/删除、生产 SQL 或发布。新代码和私有预检不等于生产激活或 ProductionAdmission。

**前次状态（2026-12-08 01:29，WN 完整审核后继登记已完成）**：一次性零模型费用事务 22a772... 已 complete，生产运行包已从 e59 切换为 de976389...。只有 ordinal 477 的 packet_path 从 aaeb 改为 e1d6，其余 28,306 行与所有队列状态不变。WN 所在批次已正式登记 **14 correct / 0 incorrect / 1 indeterminate，14/15 = 93.33%**，产生 14 条 accepted 私有交接记录、84 条 quarantined；全部原 negative、十五项分母、旧 final 与 87e3 partial resolution 保留。该新增判定是明确披露的有限来源断言复用，零新增模型调用、零独立投票，不能视为专家 Gold 或全文召回结论。仍为 500 篇已抽取、20 篇预取、27,787 篇 pending；3,520 条全部 settled / $5.143600275。整 500 的来源/科学/覆盖验收仍未完成，未 SQL 入库或发布，完整链路 40–60 篇/小时尚未达到。

### 2026-12-08：完整新审核、保留历史与单行队列切换已通过真实控制器验证

新增 `aps_wn_review_successor.py`（SHA `0908d4358b74f0876aa2120c774d98bfd5e79b975786e03ba30b80eec2aaac80`）提供有限后继入口：原范围仍进入原 incomplete/partial resolver；确切的新 WN packet map 必须同时具备真实新 final/evaluation/handoff、完整独立来源重放和不可变后继记录。缺失记录、未知 packet、改变其他 DOI、提升来源指标或改分母均不能由此绕过。旧 `partial.resolved` 的严格原范围未改变，旧 87e3 与原 incomplete-current、原 negative 判定均未覆盖。

`aps_ner_prepare_wn_successor_release.py`（SHA `a764c195f6c52bf70593e9716024aa6ab518f7a59685df7e5e89741ac034a024`）从 729871 冻结 **de97638916678753c49a307060d123014d51e14fb5b73357ad6171d415950f58**，282 文件，仅增加上述模块并改 campaign 两个 incomplete replay 调用，统一经新有界入口。全部 WN compiler_identity 对应字节实核不变，因此沿用原 e1d6 packet、c1b7 sheet、55dac input、767f manifest、e44d decision 与 d57b 派生来源；没有为调度工程重新生成科学输入或重复付费。冻结报告 `aps-wn-successor-candidate-fc6ce3d480337f15895507b4a6f5279138a7af6f48b981042206f37ecc7ce0fb.json` 的未激活标志是其生成时状态，后续实际激活由事务证明。

一次性执行器 `aps_ner_wn_registration_execute.py`（SHA `a28f5110519d49b2b01eed1ccc3340701cb3a7efe26d5e83f2cec06d6677979f`）在单父锁、资源 guard、真实授权范围、完整 3520 账本/零 hold/零费用准入、200 原包及磁盘底线检查后，实际重建 sheet/source/compose/decision，并进入真实 reviewer。新冻结版本还实际运行原 native source worker，Ta 两图像和两行完整语义保持 abca9554...，全部实际导入模块与新 manifest 相符；不是转授 729871 的旧证明。

随后记录唯一 intent，真实 `prepare_review`、`evaluate_review`、后继 `register` 依次执行，未直接搬 staged-decision 作为 final。新 evaluation SHA **1da7ac764cd3a84400f174bb2872166dd3a8f6d525bc99af85e222426cd57e17**，14 条私有 handoff SHA **9af17217c39a532eb8cdc7778684947e9d38532d0d6849adb1190d410d9e329f**。追加后继记录 **27ebf4ee8cbb6da5e4e14719fdaad2911d4dd139271009940470eec4a831d084**，同时绑定原 87e3 与新完整审核；原独立 resolved-current 保持不动。再原子切换 current、用 SQLite `BEGIN IMMEDIATE` 比较全部旧队列后只更新 ordinal 477，并经新连接读回。新 queue SHA **68af2ec9e96389abcdef15a5dcd6e37b348680c9a57b47e499b8bc89c8ef7485**。最后实际调用新 `campaign.pending_source_audit` 与 `completed_audit`，独立重放通过，才记录 verified/complete。原五批报告逐项保持，整体状态仍为 `awaiting_scientific_and_coverage_acceptance`，未授予普通 audit、扩抽取或发布。

事务 **22a77268065d208f8d1762d22dbb8ab4f9fca1c495852014396e56fc2c9e6eb5** 的 plan/完整保护快照/native 原始输出在 `reports/wn-registration-admission/<transaction>/`；固定 journal 在 `state/campaign/wn-registration-transactions/c1b7c7cf7fc314fab314ced106ab0f062462d88e542574437ac2da0ca58ca6f6/`，含 intent/registered/activated/applied/verified/complete。执行报告 `aps-wn-registration-execution-22a77268065d208f8d1762d22dbb8ab4f9fca1c495852014396e56fc2c9e6eb5.json`，内容摘要 f7ff7b26...；已存在 intent 拒绝自动重入，已完成事务、旧 paid job 与成功检查均不得无改动重跑。

本组件 22 项检查通过（pytest 2.80 秒），覆盖精确来源范围、保留未定分母/派生披露、不得提升 Gold/recall/发布、完整 handoff、新旧控制流以及真实临时 SQLite 并发变化时整笔拒绝。tests / prepare / execute 的 guard worker 时间为 12.231407 / 8.153551 / **765.234381 秒**；执行平均 **0.599606 核**、峰值 **440123392 B（419.734 MiB）**、节流 278 秒，无 emergency。此时间包含实际验证和登记，不是端到端论文吞吐。完整代码/helper/测试/日志/资源/事务 SHA 与文件权限见 **aps-wn-successor-artifacts-db1165b3f4c3e9910b49cbf7f7ab3d2f74e5aa7d25836668463cd6d927f0bf6f.json**。私有 helper、报告与日志为 0600。

01:29 独立状态读回确认 active=de976389、3520 settled / 5143600275 nano、unsettled=0、campaign hold=0、ledger SHA 09d286... 原样；队列 499 awaiting_source_review + 1 reused + 20 captured + 27787 pending、旧 resolution 87e3 原样，父锁已释放，Mac 空闲 252.86 GiB。本组件无 API、模型费用预留、远程传输、论文删除或生产 PostgreSQL 连接；本地 SQLite 仅进行上述一行 packet 更新。新运行包的实际 source-worker 兼容已核，但尚未加入 native SQL capsule 的 release/worker 配对，未创建可转交 SQL capsule；未来真实 SQL 仍须所需精确配对、900 秒内 fresh source、科学/覆盖/版本/身份/schema/backup 及 ProductionAdmission 门槛。

下一步转向整 500 的实际验收矩阵与剩余覆盖/身份/入库工作：区分已完成的来源审核、通过项、隔离项和未完成覆盖，不因某个批次隔离就盲目重发已付输入，也不降低 90% 批门槛。保留全部科学不确定项，依据 ArXiv Production-90 的真实入口推进可验收结果；本次 WN 控制器衔接已完成，不再循环做同一来源包装。

### 2026-12-08：正式登记前核实完整新审核与旧 partial 的精确范围边界

新增 `aps_ner_wn_registration_prepare.py`（SHA `60ecae210f8b8bc56119be7df79c3aa824e34107cc1ad30e5ec91573661adf79`）不是执行器，不创建 final/handoff、不改 queue/current。它核此前真实 a8bfb / 17506 的新运行包兼容证明、当前完整账本和受保护快照，在 729871 真正重放 `_sheet` 与连续窗口、`_audit_input`、scoped `compose`，自行重建 decision，再经真实 `_reviewer` 重建和验证。得到原 c1b7/55dac sheet/input、767f manifest、e44d decision、d57b provenance；全部十五项及 La 未定保留，仍无新模型调用或独立投票。

预检的实际控制流发现必须明确的历史范围：旧 `aps_partial_case_audit.resolved(root, batch, old_packets)` 通过，而传入仅 WN 从 aaeb 改为 e1d6 的新完整 packet map 后，真实入口按预期拒绝 `aps_partial_case_audit_resolved_packet_scope_changed`。这是 87e3 对原 e705 范围的正确保护，不是旧 paid 回执损坏、余额不足或新的生产故障。现有 campaign 的 audit/worker 先调用 incomplete replay；不能只改队列再假定完整链路已经兼容，也不能删该 guard、覆盖原 87e3/resolved-current、把草案当作 final，或只改身份 hash 伪称兼容。

独立报告 `aps-wn-registration-preparation-68485a147165741c692baa07c61cc3705a13bedba8d4837fe9834ce97abf6749.json`。固定受保护快照 SHA `75565579717a08a3ca630bb4bfa269efc7c0a75c0f84428f7c3dab6fa6ba4a91`；只提出 ordinal 477 的 packet_path 替换，其余 28,306 行及所有状态原样。原 queue SHA cc377a...，计划 queue SHA `68af2ec9e96389abcdef15a5dcd6e37b348680c9a57b47e499b8bc89c8ef7485`。完整快照、原账本、独立重建 decision 保存于 `reports/wn-registration-preparation/68485a147165741c692baa07c61cc3705a13bedba8d4837fe9834ce97abf6749/`。报告 `activation_ready=false` / `execution_authorized=false` 表示后继验收入口尚未实现，**不是要求用户再次授权全文、key 或已允许的工作**。

零费用检查直接核全部 3,520 条 settled / 5,143,600,275 nano、零 campaign hold、每日 $40/阶段 $25/累计 $400 与期限不变；本地日期当日账本消费为 0，下一步模型费用和预留均为 0，不借用付费预检的正 worst 值或声称账户余额。真实 cache inventory 含 SI/partial/reservation 为 200 DOI，Mac空闲 255.12 GiB；没有远程传输或 VPS 状态变动，不将此当未来准入。

22 项新增边界检查通过（pytest 1.02 秒）。受单父锁和原资源 guard 监督，tests 8.368579 秒 / 0.563432 核 / 188219392 B；真实 prepare 202.965179 秒 / 0.598493 核 / 271253504 B，均 exit 0、无 emergency。完整 helper、日志、资源、快照/账本/decision/代码 SHA 与 0600 权限见 `aps-wn-registration-artifacts-66c0e68e24e067ab844201168b14866cee1d7c7d12b2223b946a129fdf695fc3.json`。保护回执 68b61f... 核 496de7/300943、e59、费用、全部 queue、原 final/partial/resolved-current 与 cache journal 均不变。成功 checks/prepare 不无改动重跑。

下一具体工作应将**有界的完整新审核后继验收入口与一次性零费用登记执行器一并实现**，再统一冻结和验证需要改变的运行包，减少孤立包装反复。旧 partial resolver 保持原范围；只有新正式 final/evaluation 与全部新来源、明确派生 provenance 独立核验后，才能追加关联旧 87e3 与新完整审核的后继记录，让 controller 在该确切新 packet map 下使用新审核。未知/缺失/伪造新 final 或改动其他论文必须继续拒绝。保留全部原历史与十五项分母，现有 e1d6/c1b7 科学输入不因调度衔接再生成或付费。执行前仍须 fresh 源码/来源/预算/锁/资源检查，任何 intent 后失败留 held，不自动重入；完成后才继续余下 500 篇科学/覆盖/身份门槛，不能启动普通 audit、扩抽取或 SQL。

### 2026-12-08：729871 实际 native/source、审核来源及 fresh 封装验证完成

新增独立入口 `aps_ner_wn_reviewed_native_compatibility.py`（SHA `999da2a8bb5e66e4dd32f3d2098230a3641dd9e4969d4078561e3ba546c9bcf6`）保持旧 f847 helper/报告字节不动。它核 e59 与新 729871 冻结 manifest，实际运行原 native worker `fb24b5927c9499185b1c6a5047a909bfa6a5f033b3635ed03f5af756c05da24e`，在新版本读回真实 Ta 两图像及两 native 行，完整语义 SHA 仍为 `abca9554faa9dfcb7476d191fb64c82c979205559b59e01cdc29340bedf42dbe`，加载 78 个冻结模块。未重新运行无改动 e59 worker，而是核其原真实 f4ef 证据与冻结 manifest，比较新执行的完整语义。

新版本实际 repair/review 入口验证 VP 9、clbr 15 个 accepted handoff；原 clbr 未定项仍未接受。WN 11 个原候选、原 La/Ta 历史路由、原付费请求/响应/费用、完整 final/partial 均通过真实来源验证。随后以新运行包再次进入真实 `_reviewer`，独立重建有限复用证明，核新 e1d6/575b、全部十五项、十四项旧判定逐字不变及完整派生来源。来源 SHA `d57b83a0084517a5c078c720c319191a201f363bacfac7ebbe202084203ca712` 与 staged decision `e44d41659c91199129c9934d3e80fdbcb556952b860dbbcba1fc5fd3cbd3cc86` 保持。101 个当前 ingestion 模块全部属于新 manifest；不是借旧 f847 的 f7eb/858 证明。35 个保留 handoff 无新目标，实际 staging/native 入口仍因缺少相应正式验收引用拒绝，不把该有限检查说成所有伪造情形证明。

真实 source 报告：`aps-wn-reviewed-native-source-compatibility-a8bfbdb2691019d862c6c71372d3076ebc31d32ff2183338e151d3204249f34e.json`。只有该证明完成后才将精确 729871/原 worker 配对加入 `materials_aps_source_capsule.py`（SHA `72936aa801f69fb4ca974afcc5406ff22f8e8f003b65c9f823e3130e183151d3`）；七个旧配对及未知身份拒绝保持。新 manifest fixture SHA `079ccb36b22c50de3543161a42f2faf1438c2c9d33d289ad0b03d3eb80e399b2`。再运行真实新 worker，并实际构建/验证 fresh **内存** source capsule，独立报告 `aps-wn-reviewed-native-source-compatibility-17506bedb9542deb0102e049f8c9e8262f664189e6d6d0c4027b1b3218c35171.json`；没有储存可转交 capsule、续期旧时间戳或授予 SQL，真实 SQL 时仍须 900 秒内 fresh 来源验证。

24 项新的兼容边界检查通过（pytest 0.13 秒），16 项针对新 manifest/精确配对的检查通过（pytest 1.91 秒，111 deselected，未跑 owned SQL）。保护边界涵盖复用来源丢失、伪称独立投票、提升草案为 final、改变分母/旧未定项/accepted scope、未知 worker/manifest、过期与改写 source capsule。所有本轮成功检查与 source/capsule 无改动不重复执行。

受 guard 和父 controller.lock 监督，tests/source/capsule-tests/capsule 的 worker 时间分别为 6.118865/200.310885/8.585440/65.507197 秒；source 平均 0.598474 核、峰值 387170304 B；capsule 平均 0.595328 核、峰值 359432192 B，均无 emergency。它们是受监督组件时间，不是端到端吞吐。完整 helper、四组日志、资源、所有代码/fixture/report SHA 与权限见私有 `aps-wn-reviewed-native-artifacts-e5c611090bbc5ed25b37b3988a9f18adf79d5aaed53c4954e5cbcbe7085b2f74.json`。原 helper SHA c17bef... 与旧报告保留，本轮无行为失败或有偿重试。

完整生产/历史保护保持：496de7 / 300943，active e59、3520 settled/$5.143600275、500/20/27787、200 个原包（451603119 B）；本轮零 API、费用预留、SQL、传输、删除、激活或生产新判定。用户 00:21–00:22 最新进度查询已按真实队列/账本答复；最近一次 100 篇抽取为 58.5123 篇/小时，不是当前完整链路速度。

下一组件为**受限的零模型费用正式 review 登记与单行 ordinal 477 packet/current 切换**：重新核完整来源、全部历史/负面、预算、队列、锁和资源后执行独立 compose/verifier/evaluate/register，保留草案与原 final；不得直接搬 stageddecision 当 final，不授予普通 audit、扩抽取或 SQL。其后继续整 500 的其余科学/覆盖/身份门槛，不循环重跑本轮已完成 native 包装。

### 2026-12-08：新 WN context 候选与派生审核记录实际接通，尚未登记 final

`aps_ner_prepare_wn_reviewed_release.py`（SHA `e0375c9949453dc68cf6f128e5544807f7c8759f69a5e1f7c90b9142d01fa16c`）从真实 f84798 构建未激活候选 **7298719f14335e95a8061a91547486f4280fed39f7b6e867b116599b5b019519**：281 个冻结文件，增加 reviewed overlay、有限复用证明、scoped case audit 三模块及原字节 context builder；只改 repair/review 两个原文件。原 e59/f84798、历史编译路由及付费拒绝模块字节保持。candidate 报告 `aps-wn-reviewed-context-candidate-6a983c1571969aff869fccf6d02bd0495bc6f40f0c40204eec0dce6e172dad61.json`，prepare 保护报告 `aps-wn-reviewed-prepare-ce4932fdd22462312f850055cb56314042fc7fb70f7d4c8763d06aac2216d719.json`。

新 `aps_wn_reviewed_overlay.py` SHA `c4a852abccd6eff7b472d1930f9c7dbd70a67350a42e3d243b160c93f33ec75f` 从原 aaeb 派生，实际重放原 BagIt/XML、两付费提取、7d 请求/响应/费用、完整旧 final 与 partial，再重新构造 8fdd 和 d775。它只替换目标 1/r2 的 graph/validation 和独立来源元数据；原 provider Fact、source_result_sha、两付费 scope、其他十候选包括 held 均原样保留。原 680/9d5 仍保留旧 context，没有覆盖或伪称已更新。

新 `aps_wn_scoped_case_audit.py` SHA `1d669204d5bc85d05ed97a15753ee6d8b0aa9fd71e3fb97144635db50b21332b` 使用独立 `responses_wn_scoped_claim_reuse/1` 路径：绑定真实新 packet/编译/candidate/row、全部原身份、完整 evidence、98 行、原 coverage 和十五项分母，再核十四项精确历史复用。目标记录依据已证明的十三字段相等、分类撤回和十项原文锚点映射另行构造，理由明确标示派生复用；原 peer 返回作为 originating review 原样嵌入，未改 row ID 冒充新 provider 返回。La indeterminate 和其他十三项旧 correct 一字不改。

该路径明确 `provider_generated=false`、new_provider_calls=0、new_independent_votes=0，保留原两 row；十五行指标只是描述性指标，不是十五次独立审核或专家 Gold。unknown/null/empty 含义保持，未补条件、推断新独立样品身份或宣称全文召回/图像/SI 已验收。真实 reviewer 对 method/schema/marker 进行专门一致性检查，并走独立重建 verifier，不能落入通用 `audit` 字段的信任分支；伪造 proof 布尔值不构成准入。

实际 staging 入口 `aps_ner_wn_reviewed_stage.py` SHA `c005fcbea1598f1753ed5170beb6e54e10cc5833deee2d5db40ab4bcbe2a5fa5` 核完整新 manifest/transform，通过真正 repair→reader→连续窗口→sheet→audit input，再 compose 并调用真实 `_reviewer` 独立重建和核对。96 个实际当前 ingestion 模块均在 729871 manifest 内。付费公共入口对这个新案例仍在 request/reserve 前真实拒绝。唯一新增 row 为 **575b3a5c94496310e7101297ac43f877064d6fe26853c4affab5820b73b49454**，新 packet **e1d6fb1533440165301754b3c6993fcb8c02e38b6251384feed71f3dd0334e73**、capsule **5e6e085ea94d6c72118d656384a0ea6afc2158c0aa3d3dd641bfbec4a240afcc**。

不可变 stage 报告 `aps-wn-reviewed-stage-eb058882cbc9ac2f8bf667bef10aed84e5607934dd955bcfc2915335b9139558.json`；私有目录 `reports/wn-reviewed-staging/f7174949c7a237b3733b972267b3fe23e4469bf2c73e71b9a9a0100735210e61/` 保存完整 sheet/source/reuse/manifest/decision/已验证 reviewer provenance。sheet SHA `c1b7c7cf7fc314fab314ced106ab0f062462d88e542574437ac2da0ca58ca6f6`，source `55dac74de1b12027679563a75bc590137f80f1a8f3bf426a6e53f44b9c1309c4`，reuse `2c74206a3f2cff88a8063dd86ec445f4031b816137b7eca130ea4703a5912e7f`，派生 manifest `767faaf0a84b93b4ca819e0265972768272595d4308608f86bb605d8969232c5`，未登记 decision `e44d41659c91199129c9934d3e80fdbcb556952b860dbbcba1fc5fd3cbd3cc86`。私有草案为 **14 correct / 0 incorrect / 1 indeterminate = 93.33%**；报告中的 `new_source_verdict=null` 表示没有新的生产已登记判定，与明确列出的 staged_verdict_counts 分开。没有调用 evaluate_review 为此新表登记 final，也没有生成 accepted handoff，不能把草案比例当生产验收已通过。

22 项新增检查通过，pytest 0.76 秒，覆盖全部未改候选/付费身份、旧 row 误用、源/值/图/原 Fact/锚点/proof 篡改、原 reviewer 的错误 method/schema 拒绝，以及新案例实际付费入口拒绝。测试前 CPU 空闲不足时 guard 等待，恢复准入后才启动，没有改变 DFT 或资源阈值；下列 worker 时长不包含该等待，也不作为端到端吞吐。prepare 10.286484 秒、0.570250 核、195,477,504 B；tests 8.148084 秒、0.512291 核、204,308,480 B；实际 stage 264.941454 秒、0.598852 核、244,056,064 B、节流 98 秒，均无 emergency，父锁释放。

helper `aps-wn-reviewed-run-20261208.py` SHA `7eefb8e340d1410f9b0a2ce11731c8943dfb38b5a7f67ead83c5d1fc659b70cb`；测试文件 SHA `e171016e2ef42812797ee0f1a634e2b1d38e5110420f01608f63ba534cdb5081`。prepare/tests/stage 日志 SHA 分别为 `9f4eca371720311879b7b59572663c887043682dfb33b08d81e672bdad6cce18` / `9e815bcfb75bce0460da54fd7182e810b1e7f0f7c5033b95d1fac664a10fc8f7` / `46b715682bcfae258d33c4e7de9a7e65d764426018b7630c274dd2d03e94b102`，资源回执为 `a08599e872fed64d1e10cfc5d9d9e8d46dee9900e78b3e7bf198e215856ff68c` / `ef80808127b0ad0319c6751ebc99a3a07ce71664710fb048379373dcd5020406` / `e8b94a280d5f83d9a250c57e763ca8bd262da718db2e61122c4de4218ad93e86`。私有报告/helper/logs/staged artifacts 均 0600，原文不进 Git。成功 prepare/tests/stage 不无改动重跑。

保护 496de7 / 扩展历史 300943、原 c232/87e3、current=e59、3520 / $5.143600275、500 篇和 200 原包保持不变。零 API/预留/SQL/传输/删除/激活。下一步针对真正新 729871 完成必要 native 兼容及真实 reviewer/provenance 保留验证，不能借 f84798 的 f7eb/858 续期；随后才准备受限、零模型费用的正式登记和单行队列/运行包切换。普通 audit/扩抽取/SQL 仍受原门槛，不能仅凭草案 93.33% 放行。

### WN 分类撤回的有限审核断言子集证明

新增 `aps_wn_scoped_review_reuse.py`（SHA `7a9afe89d27303cac0840ae2d1bc892160981c27bad554286df0a426b63a38af`），只接受固定原 XML、真实已付 7d 请求/响应/费用、2203 审核输入及 8fdd 来源提案。它没有修改 exact-case reuse 或 provider 解析器。十三个剩余 core 字段按完整规范 JSON 逐字段比较，包含条件、Tc、压力、方法、样品、onset、方法语境及空值/空数组；不忽略 context，不容许数值近似、字段删除或其他论文借用。唯一弱化为 sample_form 的 bulk→unresolved；实际共享字段证据契约确认它撤回一个正面分类断言，没有新增物理分类，也不填补缺失条件。

十项图字段见证逐一绑定真实 b19/b56 字符范围，并落在原 7d 返回明确检查的三个 peer 锚点内；包括粉末样品、输运方法、Van der Pauw/DAC 语境、81 GPa、3.83 K、onset 和样品归属。每个锚点核对原块 SHA、原词、区间及原 paid window 0 的身份。这里证明的是已有模型审核所覆盖断言的有限子集，不是独立专家判断、全文召回、图像/SI 审核或新的独立测量身份。

实际入口 `aps_ner_wn_scoped_reuse.py`（SHA `8c3174eac8e91cbaaea2a9380d3afe1bf6981078b7ce49a884d8f73eb31a3ff0`）在真 f84798 环境核全部冻结文件，并经真实 overlay.verify_packet 回放原 XML、两次提取、7d 返回/费用和完整 final/partial，再从来源重建原 8fdd 提案及本次证明。新增证明模块作为显式 SHA 绑定的外部检查器执行，不假称它已经属于 f84798 的冻结 manifest。

不可变报告 `aps-wn-scoped-review-reuse-11427bf947b9bcefb6d8bbdbc03725315d3bf1fbb094abd2bb089252c2d61078.json`，proof SHA `d77502b68bb8330dc8164e90f6ea14205b55a0afcb049e8b6d2a46254a12022e`。证明明确 `provider_generated=false`、`claim_subset_verified=true`、`exact_case_reuse=false`、`target_verdict=null`、`automatic_verdict_reuse_authorized=false`、`target_packet_prepared=false`。原 peer verdict 仅作为带真实付费身份的历史依据保存，未复制为目标判定；两个 row、十五分母和所有原 negative/indeterminate 不变。旧 680/9d5 不含新 context，不能把本报告当成该包已完成修订或验收。

38 项新增检查通过（pytest 1.06 秒），覆盖十三字段逐个改变/删除、同值不同数值编码、未知分类、假 checked anchors、窗口和原词篡改、双方同时修改为另一观测、请求/响应/费用身份替换、伪造接受及缩分母。tests guard 8.151263 秒、平均 0.507308 核、峰值 186,023,936 B；实际 prepare 42.803782 秒、0.578948 核、239,337,472 B、节流 16 秒，无 emergency，父锁释放。成功检查和 prepare 不无改动重跑。

私有 helper `aps-wn-scoped-reuse-run-20261207.py` SHA `d0577d65528871cb97b979e548007dff8028beb888f6f23cee715a499f86510a`；测试文件 SHA `9f0bd6e1dfc282feacd2552734061db2068dbe28c12c902e55490cc36f265ac8`。tests/prepare 日志 SHA 分别为 `26a782b28fb451dddf6854170a299a45b4e4d24bc80ecaa1520dfa0e7ddf84d0` / `984c1cb4b0eedbce711e4f289ac142861fff511e98f7256c982b5e6b042b69cb`，资源回执为 `0f47854f851f414234bf66e166aef9d0dea43adf6a0aa001d6ccd18d5a4c3cd5` / `a634f0fe072f3128db2d073b5eec8710c13bf8802275b342b3ed19ee34e68acb`，私有文件均 0600。保护回执 `aps-wn-scoped-reuse-protection-d941b94bd959cabfd8e537ee1d84f3efc7d795e267ca5487ce6981707983eebb.json` 确认 496de7 / 300943 前后相同：生产、全部历史、3520 费用、500 篇、缓存及 current 均不变。零 API/预留/SQL/传输/删除。

下一组件是将已验证的 context 提案和这一明确披露的复用契约共同绑定至新的候选 packet、row 和审核输入，再实现独立验证该有限关系的审核记录路径。应从原 aaeb 来源派生，保留旧 e59/f847 和全部历史；不能把旧 680/9d5 当新提案、修改旧 verdict、直接使用 proof 的布尔值放行，或以改 policy/row 重付原观察。未来新运行包仍须自己的实际兼容验证；本轮未重复既有 native 包装验证，也未激活任何候选。

### WN 新目标的审核范围与测量语境保留

对新目标与已付 peer 的实际 `core_to_verify`、原始 b19/b56 及已付 7d 审核理由作了逐字段核对。当前两项差异不是可以直接忽略的字符串：目标的 measurement_context_raw 为 `at 81 GPa`，peer 保留 Van der Pauw/DAC 方法语境；另有 sample_form 的 unresolved/bulk 差异。既有字段契约要求按结构化条件与 measurement_context_raw 的并集审核，并禁止仅从 anchors 悄悄补条件。本次没有另行断言某种几何必然是所有测量的必要条件，也没有把两段描述自动解释为相同科学身份，因此当前 exact-case reuse 仍不成立。

`aps_ner_wn_review_scope.py` SHA `90cd6fd699200dd826f2d1b4f8b02e5c96d7286888ee3efa023e1cd109e3edc1` 生成一个独立、未安装的来源修订提案：protocol.details_raw 使用原 b19 `[1520,1618)` 的完整原词 `using the Van der Pauw method, based on a diamond anvil cell (DAC) made of nonmagnetic Be-Cu alloy`，追加同一片段的 `/details_raw` 见证及限制说明。该片段位于原 paid window 0，真实 job/scope 保持原身份；它被已付 peer 审核的 b19 anchor 完整包含。旧目标的 `at 81 GPa` 在既有 pressure.basis_raw 和结构化压力中保留，没有增删或重解释压力、Tc、onset 判据、粉末样品及任何其他科学字段。原 Fact、graph、全部 evidence 和旧判定保留；没有扩展原 window 1，processed/unread 仍为 11/56、outcome=incomplete、generic valid=false。

新提案与已付 peer 的 core 仅剩 sample_form：peer 为 bulk，新提案保持 unresolved。这只是明确了一个可继续审查的“撤回无支持分类”关系，**仍不是 exact-case reuse，更没有自动转授 correct**。两 row 的身份继续分开，十五项分母与所有旧 negative/indeterminate 不变；提案明确 new_source_verdict=null、automatic_verdict_reuse_authorized=false、dispatch_authorized=false。既有拒付策略仍有效，未调用模型。

受监督实际运行在完整核对的 f84798 277 文件环境中，通过真实 overlay.verify_packet 重放原 XML/两 paid 提取/7d 请求费用/当前 final/partial，再独立重建提案。不可变报告 `aps-wn-review-scope-2f638f577337aa9c830b9c582c86396f6203ecf8f6e577c2066b086aae02d402.json`；proposal SHA `8fdd6e2e239a6dbd10016257cbbd1dc4fa4215dfc839c28a077845c813691fda`，graph SHA `efc1cfb5b533eb500f1e504a976cabeeea219ca47e9fb6bb544519709144dc93`。生产与扩展历史保护回执 `aps-wn-review-scope-protection-c0bfd559cb51018424474aa7f58154774f3c35b055180c039347bc916d32b0df.json` 确认 496de7 / 300943 前后不变。

17 项新增私有来源检查通过，pytest 1.16 秒；guard 8.150953 秒、0.549150 核、185,204,736 B。实际 prepare 47.402135 秒、0.593552 核、238,714,880 B、节流 18 秒，无 emergency。helper `aps-wn-review-scope-run-20261207.py` SHA `317487fd0b58a6a87b0120231a83168164e411117f84d48f7dd1e3f7ab445ebc`；tests/prepare 日志 SHA 为 `15d2a5cb344ce83832e3de18b0ddd3f9580597078ddede1a3783946f059c6e0f` / `0fc8549a745b57479f8bbe627294f8938a32ee392336491324eacc10c7792eb3`，对应 resources SHA 为 `94e7d42238601b6cdf22c5c2bd30f97ac3da80fc8fddaa5c9117aad7ef87a335` / `d9aa5d8eca6c1b15b6892946fb4df579ed3407e1d094464a21d7fcad565e36ec`，所有私有文件 0600。无 API/预留/SQL/传输/删除/queue 或 current 变化，仍 500 篇、$5.143600275、200 原包。

下一步只针对这个已具来源支持的提案验证有限分类撤回能否进入明确披露的审核复用流程，绑定原 peer 的真实已付请求与已检查锚点；不能用宽泛语义相似、默认 bulk 或“少一个字段”作通用放行规则。必须保留原判定并在独立审核记录中说明来源，不能伪装新 provider response；若范围不能严格证明则继续 pending。不要重跑已完成 native 兼容或本提案；也不能在尚未生成和验证相应新 packet/审核身份时直接改生产 verdict。

### WN 候选的实际 native 兼容与待审拒绝

独立入口 `aps_ner_wn_native_compatibility.py` SHA `64f48bf999169d81731298fcec9b2d464d27695245681f22c51b590b8bc94dc4` 没有修改旧 partial native helper 的 pin 或回执。它核原 e59 269 文件和新 f84798 277 文件，并分别调用原始 `aps_ner_verified_source_worker.py`（SHA `fb24b5927c9499185b1c6a5047a909bfa6a5f033b3635ed03f5af756c05da24e`）。两真实 Ta native 行、原图像及来源限制的完整语义 SHA 均保持 `abca9554faa9dfcb7476d191fb64c82c979205559b59e01cdc29340bedf42dbe`；实际加载分别为 77 / 78 个冻结模块，没有替换编译器身份或把旧证明续期。

新 f84798 的实际 review/repair 入口还重放 VP 9 项及 clbr 15 项 accepted handoff，与原 e59 证明中的 packet/编译身份完全相同；clbr 的不确定项没有进入 accepted 行。随后经新 repair 和 `_read_candidates` 验证 WN 680bdef packet 的全部 11 个候选及跨窗口来源，严格等于既有新 sheet 对该论文的 11 行。最终实际当前来源模块共 98 个，均在 f84798 manifest 内。14 项复用仍为 13 correct + 1 indeterminate，新的目标没有 verdict，十五项分母保留。

独立检查全部 35 个保留 handoff，没有任何一个引用新 WN packet 或新 row。实际 `stage_handoff` 拒绝将新 sheet 的哈希当作 accepted handoff；真实 native worker 也拒绝将 source packet 哈希当作 canonical staging。这两项是明确的缺失引用拒绝，不能表述为 WN 已完成科学验收，或声称穷尽所有伪造方式。配套实际 staging 测试另验证自洽哈希也不能放行 scientific_acceptance=false 或 synthetic 的 evaluation；没有在生产目录伪造 handoff、判定或 staging。

来源证明为 `aps-wn-native-source-compatibility-f7eb42fa1d235d82400c0c1002767c1af2b90176794f5324effd5e80085add4c.json`。其通过后，`materials_aps_source_capsule.py` 才显式增加 f84798 与原 worker 的配对，旧六对不变、未知组合仍拒绝。再次实时调用 f84798 的真实 native worker，生成仅在内存中的当前 capsule 并往返验证，报告为 `aps-wn-native-source-compatibility-858f6d6fd2824ec384452bfbeb9bedfd57e9875718e1a2df425a319f02219113.json`。没有保存可转交 capsule；日后真实 SQL 仍需 900 秒内重新取得来源证明，不能将此次工程报告作为 SQL 许可。

初次运行在预期拒绝路径上失败：helper 错把 `read_object` 包装的 WorkflowHold 当作 FileNotFoundError。完整失败日志与子进程 stderr `aps-source-compatibility-error-qbiyzdfg.stderr` 保留；失败时脚本原件另存 `aps-wn-native-before-hold-adapter-429feb148f4984c48c19a23c3067e3dd43dadba2ce58e957919bc8adb19427a3.py`。修复只识别精确的 invalid-config→missing-regular-file 因果链，并新增真实入口及无关 hold 拒绝测试，没有放宽来源门槛。初次 23 项检查已通过，修复后最终 25 项通过，不把这两次重复累计；另有 17 项新运行包 capsule/显式配对/prepare 检查通过，95 项无关或已完成检查未重跑，包括 owned SQL。

最终 25 项检查 guard 6.110942 秒、0.428056 核、153,681,920 B；17 项 capsule 检查 8.155877 秒、0.539447 核、198,721,536 B。成功 source 为 183.576524 秒、0.598344 核、359,546,880 B、节流 66 秒；成功 capsule 为 63.712278 秒、0.595207 核、359,399,424 B、节流 22 秒。失败 source 为 181.943820 秒、0.615289 核、359,661,568 B；全部无 emergency。所有真实日志、资源、helper、失败原件和新报告的字节 SHA/权限由私有清单 `aps-wn-native-verification-artifacts-9298d187ea95233b9bbe9d6065a61c56a6641b187b1aaa30fd2808c3bc6836d8.json` 完整记录。helper 原版 SHA `c17bef388ffde630f9091b2047ee653856f2bad2bdc2f78d46f5e3c368487afe`、独立 capsule 测试 helper SHA `6b7bc0b3e79dc56a2283e935f4f573522f7c9d7bb5a0e2bb224b751f4113f507`；私有文件均 0600。

完整生产保护仍为 496de7；本组件额外对全部 reviews/imports/local-cache 及 partial 历史执行前后保护，扩展范围摘要为 `300943898bce25d4d8aa143acc486e0c71f3b2ae9683cc0503614ca92084c2f9`，不是覆盖旧单批历史摘要 1a94。费用、全部队列、200 原包、原判定和 current=e59 不变，零 API/预留/SQL/传输/删除/激活/发布。成功 source/capsule 和最终检查不无改动重跑。

下一组件转向新目标的科学判定依据：实际新 core 与已付 peer 仍有两处差异，measurement_context_raw 描述及 sample_form（新 unresolved、peer bulk）。先独立明确原文支持的断言、撤回不支持的分类后的限定范围及是否存在严格可证的复用关系，保留独立 row/来源窗口/十五项分母和原 negative/indeterminate；不得直接转授 peer correct，不得新增付款或以入库兼容证明代替科学判定。候选尚未激活，普通 audit、扩抽取及 SQL 继续保持原门槛。

### WN 已付 peer 的有限重复付费拒绝

`aps_wn_paid_peer_guard.py`（SHA `9c20f7926bbe2068548cf846f6df9d0a3bdbc0054658c8daa10a09aa1ecabfb6`，policy `aps-wn-paid-peer-repayment-denial/1`）固定 DOI、来源 XML 身份、已保留的字段投影和当前完整审核。新目标 core 与 window 0 / r6 peer 仅 `measurement_context_raw` 不同，其他科学字段相同。组件只在保守拒绝重复付款时排除这一描述字段；它不是身份合并、判定复用或新的付款准入。Tc、压力、方法、样品、判据等任何变化均不能由此得到支付许可。

peer 并非旧 17ac partial 中已完成的案例；当时该项属于未调用部分。现已独立重放真实 19:22 的 job `7d18af34f43befdf48f123abb8f2ec4cd4d3cae67569b4a1f7297f5c52b3b1ed`，绑定原 request / intent / provider response / HTTP receipt / job / settled ledger，并验证其返回与当前 final 的 peer correct 一致。该请求费用 2,248,050 nano 是整个请求块费用，不能当成 WN 单案例费用。目标的旧 indeterminate、其他十四项、十五项分母、负面历史和两项 native 障碍全部保留。旧预检 `semantic_core` 仍包含 context 与 anchors，不能声称原有全局去重已自动覆盖这个情况。

真实不可变报告为 runtime `reports/aps-wn-paid-peer-c9a9995476361c2f2c9456a92c65cdec6469cacd4bf5d0a0930c2636ba225603.json`，拒绝证明 SHA `838d7178b3424c214861679e0b2fcc3e1b9935dfcacaef13c8cd4267bbcf8b66`。实际原始提取来源和当前 final 也已回放。报告明确 `dispatch_guard_integrated=false`、`global_dedup_scan_completed=false`、`target_new_verdict=null`；无新 API、激活、SQL、下载、传输、删除或发布。

新增 41 项私有来源检查通过，pytest 6.49 秒；guard 总耗时 10.201216 秒，平均 CPU 0.509449 核，峰值 RSS 153,468,928 B。真实 prepare 为 26.523039 秒、0.551116 核、207,536,128 B，节流 10 秒，无 emergency。无私有 fixture 的默认收集按预期 1 skip / pytest exit 5，不充当来源验证。helper `aps-wn-paid-peer-run-20261207.py` SHA `701b160bd654fd175f42b4f2554c88392d59eda4facfe3be27429d2b95a125f6`；三组日志、stderr 和 resources 均在 runtime reports 下的 `aps-wn-paid-peer-{tests,prepare,no-fixture}-20261207.log*`，权限 0600。完整生产保护 `496de7ca0af23460e0331a0400893b74b3df5504d437fdfb358aeb699b2b5630`、审核历史 `1a94df98f5a0b52c59af3f099b0bbe4a581f78cb770091c52ed0aef1a519641c` 和缓存前后不变。

本组件完成时的后续工作是将只拒绝付款的证明接入受限 packet / 历史验证路径；该独立检查路由现已完成，见下一节。新 runtime 的 La/Ta 编译与历史兼容仍必须另外验证，不能通过替换 pin、续时间戳或直接转授 peer 判定绕过。当前组件的成功测试与 prepare 不无改动重跑。

### WN 保留原候选的受限 packet / 历史检查路由

`aps_wn_packet_history_route.py`（SHA `61b2318aed6bd546d05f8b5feb64640c584dc322152bde842c6863e8c0505316`，policy `aps-wn-held-packet-history-route/1`）生成独立的 `held_offline_projection` 数据包，原 packet、11 个完整候选、两原付费窗口、十五项最终判定和原 partial resolution 均嵌入保留；拟议 graph 单独存放，没有覆盖原 provider Fact，也没有生成新的来源判定。它不是普通 APS packet，不能写入现有 queue 替换原 packet。

该路由只允许 `inspect`，实际调用 `payment` 会进入已验证的 peer 拒付检查；`ordinary_audit` 和 `native_intake` 因尚未完成的证据义务而拒绝，未知动作也拒绝。新报告明确 `limited_router_payment_denial_enforced=true`，同时 `production_dispatch_integrated=false`、`future_runtime_compatibility_verified=false`。这只证明这个新检查入口的行为，不代表所有现有支付入口或未来运行包已经接入。

真实回放逐一验证 e59 manifest 的 269 文件及实际加载的 repair / review / partial / extraction 模块路径和字节哈希，再核原 WN paid source、peer 实际付费请求与 final，并以原 e59 重建完整 partial resolution。La/Ta 原 capsule 由原历史验证链保留，未修改编译器 pin，也未续旧回执时间。独立重建跨窗 capsule、字段投影和拒付证明后，实际行使四条路由，三条禁止路径均在任何 API/SQL 之前拒绝。

不可变报告为 runtime `reports/aps-wn-packet-history-4fc47f0b287d4f61b9d2eb7c4404dacdc76f18f91286d9269f8f264f32bdd472.json`，独立包 SHA `a8d99fb8afdaecedd6e11e2747f0055273b6ebd17e1415594251fe4521fe4fa7`。35 项新增私有检查通过，pytest 8.35 秒；guard 12.219957 秒、平均 CPU 0.568823 核、峰值 RSS 163,430,400 B。真实 prepare 33.057067 秒、0.590764 核、210,075,648 B，节流 12 秒，无 emergency。初次 Ruff 报私有 fixture 必须先 skip 所致的两处 E402，随后仅添加 noqa 注释，Ruff 通过，已成功的行为测试未无改动重跑。无 fixture 收集按预期 skip，不能充当来源验证。

helper `aps-wn-packet-history-run-20261207.py` SHA `e8fe2d8c774407a5416b72a65b5c67ec725d3fd208251972d2945d22a5a0e785`；日志在 runtime `reports/aps-wn-packet-history-{tests,prepare,no-fixture}-20261207.log*`，均 0600。tests / prepare 日志 SHA 分别为 `eb11724e89f2f77dee5033acb7a501ec75db8961846e3d121276ba7ccc880f92` / `d56cf773e55047c3dc4f0d38910b7144dda2a2f4fa76427bb78dfa641666fb77`；对应资源记录 SHA `509ff0cc8667689149dd4b8d167c93b7e8904e83a10b71447d14b90d13b2cf14` / `437fcbfc249d27af0b2b2f7bef6eb40ef7c46bed7a0bdfb61ef16784ff9f1700`。生产保护 496de7、审核历史 1a94、缓存、全部账本和队列前后不变，新增 API 费用为零。

本路由完成时的下一组件是撤回无来源支持的 bulk 分类；现已以另一个版本完成，见下一节。4fc 原包仍保留 bulk 和两项通用验证问题，未被覆盖。`incomplete_extraction` 来自仍未处理的块或 incomplete outcome，不能直接清空 unread 或改 outcome。

### WN 未支持分类的独立撤回及门槛区分

`aps_wn_unresolved_sample.py`（SHA `96b94cae61d7beab39414f36b4886b99b7209a8ae1a328349e60a3d6c13b0f8e`，policy `aps-wn-unsupported-sample-category-withdrawal/1`）只将 4fc 独立图的 `/samples/0/target_kind` 从 bulk 改为 unresolved，并附加明确的限制说明。实际 graph 为 materials-ner/13，其共享 `evidence_policy` 同样规定 unresolved 不是需要正面见证的物理分类。没有新增或移除引文，没有把其他样品的 bulk 描述移用到粉末，也没有断言整个未读全文都不存在该信息。

Tc、压力、onset 判据、粉末样品文字、方法、其他科学字段及所有原始候选保持不变；原图/Fact/旧 correct 与 indeterminate/十五项分母继续保留。processed 仍为 11、unread 仍为 56、outcome 仍为 incomplete。通用 validator 的问题由两项减为一项，仍为 valid=false；撤回一个不受支持的断言不等于证明样品真实类别，更不等于科学验收。

该单字段弱化仍拒绝新付款。新 core 的哈希确实改变，报告明确 `core_fingerprint_unchanged=false`，以精确的 bulk→unresolved 撤回证明连接原 peer 拒付证据，不冒充与旧 core 字节相同，也不把改字段、改 policy 当作新测量或新支付身份。已在真实保留来源下重建原 envelope、完整 final/partial、原 paid 请求及账本，并实际验证新的拒付入口。未安装到生产调度。

不可变报告为 runtime `reports/aps-wn-unresolved-sample-d3ded00da164d5e33b1603b04100ca88efe2ebec5db8852d45e89a80218941ef.json`，projection SHA `3be869a20ddd26821fc405b7a69842a094f2d47bda915130aa9f93ad886d6d2f`，graph SHA `efc9be1ee706bacb3259e24c108dac66958181b22a5f64cf8dc69ec4d563a4c0`。27 项新增检查通过，pytest 3.26 秒；guard 7.102622 秒、0.557699 核、150,257,664 B；prepare 32.620948 秒、0.569917 核、211,894,272 B，节流 12 秒，无 emergency。无 fixture 收集按预期 skip；未将此当作来源验证。helper SHA `cee1c8df87be574f34e62b2a80f0eda2e8064a3c27e1bdb888c5295430c1929d`，日志和资源位于 runtime `reports/aps-wn-unresolved-sample-{tests,prepare,no-fixture}-20261207.log*`，均 0600。tests/prepare 日志 SHA 为 `686dbfc25cb3a2b5be812d6e5dbe226674dd37006867627042b3a93c70c510ff` / `7bf375db3af640d126765c1ea7a1fda0fa3388b8d9b34c50f80f7334afa05570`，资源记录为 `1abf42418496dae0c3bb333dcef83468aa0242ffacdaf0d5c942f37ada19865e` / `479ba3ca5e15f4bfb6afc7a25fdb68b296600e790cc2482b52a11604d8700651`。保护 496de7、历史 1a94、缓存、费用与生产状态前后不变。

新的代码检查发现需要明确区分门槛：原 e59 `core_tc.py` 在生成每个单结果 graph 时明确固定 `outcome='incomplete'`，同时记录“Core Tc text extraction; no full-paper recall or independent specimen identity is asserted”。WN window 0 的七个 eligible 图都是 processed 58 / unread 9，window 1 的两个 eligible 图都是 9 / 58，另有两个 held 候选无图。这不是本轮新出现的提取失败，也不能把窗口块数相加就宣称科学召回完成。e59 `aps_ner_staging.stage_handoff` 先验证真实 accepted handoff、全部 packet/candidate 来源、eligible 且无 holds、typed 单 Tc graph；它不直接以通用 `validate_extraction.valid` 为 pending staging 的唯一门槛。公开发布仍有独立覆盖和科学验收门槛。

本组件完成时的后续门槛核对现已完成，见下节。目前 WN 未有新 accepted handoff，53b041 的 13/15 来源审核及整阶段验收均未改变，不能入库或发布此修订。

### WN 原始窗口连续性与实际验收门槛

只读诊断 `aps_ner_wn_gate_readiness.py`（SHA `6fed708c41c90fdfa61e201a4c0c72ba38c25e6af5363e5dd073466de53c73be`）在原 e59 冻结环境中核查当前 ordinal 477 的真实 queue/packet、原始归档/XML、两原 paid 请求和完整编译、当前 final，再实际调用已有 `_verify_window_coverage` 和 `_read_candidates`。所有 67 个原文块的字符区间连续、无缺口或重叠，共 29,157 个独立原文字符。两个窗口的独立区间分别为 24,682 和 4,475 字符；按原输入计数契约的 paid source chars 则为 24,722 和 4,515，分别保留，不能混同。两窗均满足 25,000 上限，11 个原始候选包括两个 held 全部保留。

此检查没有修改任何 graph 的 processed/unread/outcome，没有进行图像/SI 阅读或宣称科学召回。对实际 15 个已审案例调用原纯 `_metric`，与当前不可变 evaluation 完全相同：13 correct、0 incorrect、2 indeterminate，86.67%，98 行仍隔离。诊断分别记录了通用 graph 校验、来源审核、accepted handoff、pending staging 和 Production-90 代码身份；没有调用会写回的 evaluate/stage，没有执行 SQL 或公开准入。

不可变报告为 runtime `reports/aps-wn-gate-readiness-3a8d0bfa250da994285a2ae2e25d36ff2ee0fb2fe472ac786d54a3c851de6579.json`，包括每个验证入口的文件 SHA、函数 SHA 和行号。真实运行 26.497015 秒，平均 CPU 0.559585 核，峰值 RSS 207,912,960 B，节流 10 秒，无 emergency。helper SHA `ab37bac26f73ba88ce566ec289528062155ae35e2525066b77f17f38e17e36da`；0600 日志 `aps-wn-gate-readiness-prepare-20261207.log` SHA `749bed4b09237948940ec47aa8a1610774e7c605a54ebf70e20a44354a9e6a4c`，资源 SHA `69dfad3b0939c1082a7136934b9ff301ab82e3f65cfca890156b4f74f09b22f6`。本次只读诊断使用既有真实来源验证器，未修改验收或派发逻辑，没有新增或重跑无改动测试；Ruff 通过。保护 496de7、历史 1a94、费用、队列、缓存与生产状态均不变。

下一步进入未激活的 WN 窄修订 packet 验证与防重复付费集成，保留原始 Fact、其他十个候选、全部十五项历史判定及分母；先验证新运行包的历史兼容，再生成新的 review 视图。不能用当前诊断授予来源通过，也不能因为通用 incomplete 而清空 unread、重付原请求或新增全文完整图要求。Production-90 的 selected-result 范围、科学/版本/覆盖门槛与公开读回仍独立执行。

### 新运行包使用真实 e59 编译器验证历史

`aps_e59_history_route.py`（SHA `1340d13e862c5fed4f8f134449728d1cafaba6d0acb627e8489c042c799a240a`，policy `aps-e59-frozen-capsule-history-route/1`）解决新增 repair 路由会使旧 La/Ta capsule 编译器身份不匹配的问题。它只接受两个固定的当前历史 packet/capsule，不支持任意旧版本或新科学结果。入口核原 e59 的 269 文件，再在独立 Python 包名下加载原始文件字节；每次加载重新检查原 SHA，不使用 pyc、不替换当前 ingestion 模块或 sys.path。验证结束或异常时清理独立命名空间，重入与未知模块直接拒绝。调用的是原 e59 的 `verify_packet` 和真实 `compiler_identity`，不是将新编译器伪装为旧版本。

冻结准备器 `aps_ner_prepare_e59_history_release.py` SHA `7a3c2d839e5ee22e1a3265169fdd7e1907070ef59ed9c76ba0be41c3a92466c7` 产生候选 `263011f4600cfc4f23e61086039952a526b1006508ba04fb961c987f1e1dcceb`，270 文件，仅增加上述模块并修改 `aps_candidate_repair.py` 的两个固定 capsule 分支。aps_review、原 La/Ta capsule、partial/reuse 逻辑和所有旧 release 均保留。准备回执 `aps-e59-history-prepare-f2cb63644a927cae4aec3cee9308fef9988ca7156d9dcc375a27284e1b7b3a4c.json` 指向原候选报告 `aps-e59-history-router-candidate-076baaa6dc281ce906b4d6ee8a7fff244fbb6f0d70c481273f7e25103589320b.json`；候选报告的 compatibility=false 表示其生成时尚未验证，未覆盖该历史状态。

后续 `aps_ner_e59_history_compatibility.py`（SHA `93d6bc2c86a31391172d2c2cac0a9e408e273f0cb5cab6ea62d644742c17cbb5`）在这个新候选实际运行，确认新 repair 的真实身份不同于 e59，再通过已接入的 repair 入口重放 La 两窗（含原空第二窗）及 Ta 一窗。随后以新运行包的真实 `aps_case_reuse.prior_source` 和 `partial.resolution_record` 重建当前完整审核；98 行、15 案例、13 correct / 2 indeterminate、d634 来源、c232 decision、ca08 evaluation 与 87e3 resolution 均逐一相同。83 个实际当前 ingestion 模块全部来自新候选且匹配 manifest；原 capsule 的旧编译器 pin 始终保留。独立真实来源报告为 `aps-e59-history-compatibility-c873b62ecbcbc85169a20ac62ef8074b93c4af41dc494134a71b480a0d7665ee.json`。这证明该特定候选的历史兼容，不是未来所有运行包或 native/SQL 的通行证。

16 项新增检查通过，pytest 7.79 秒；guard 12.238496 秒、平均 CPU 0.537980 核、峰值 RSS 190,316,544 B。冻结 prepare 为 8.707423 秒、0.564855 核、155,385,856 B；真实新运行包兼容重放 43.861141 秒、0.593023 核、201,916,416 B，节流 16 秒，无 emergency。helper `aps-e59-history-run-20261207.py` SHA `078a8f1bfa0887a29b12bb4a33adb495b9271b9eeb05e754213e921787001a46`；全部日志/资源权限 0600。tests/prepare/compatibility 日志 SHA 分别为 `6a8b76f3fa6c651711d210405a2e95529a09f7654df0bbc09b015ed3acd59ce0` / `a6c8c55adc131b305d80e0efea1ca3662f35c60f59305ec86b93d8deefc038d5` / `d6b66d63d15ff368c66a876ff16a5d1e8817c8043dc09612ed28c7b795165e4a`；资源 SHA 分别为 `0ffb45a5b3e7626a7d662b5fda3901868d55e16ff1814c0c338e393a81e75d2e` / `90feaa45240fda7ddbc9f376981d4520ae248a79e92362601b4f777aeb7b9fc9` / `d9e0b573bc592f4c39835eaa3557db4b109b7831104bd902281bd569a16a5407`。成功检查、prepare 和兼容重放不无改动重跑。

完整生产保护 496de7、历史 1a94、缓存、队列、3,520 行账本与 $5.143600275 前后不变，零 API/费用预留/SQL/传输/删除/激活/发布。本组件没有接入 WN graph、没有新 review 视图，也没有授予 peer correct 或付款权限。下一步可在此候选基础上接入有原始 Fact/两 paid window 见证的 WN 窄修订及拒付约束，并对那个新版本再做真实历史与 source/native 兼容；其他十个候选、十五项分母和旧 positive/negative 均继续保留。

### WN 独立修订 packet、新审核视图及真实派发拒付

`aps_wn_source_overlay.py`（SHA `7cc23a1787e6d03a8c9002b86e3b7c15119a8ad1b432c0815cb4a8c77f9f9c6a`，schema `aps-wn-cross-window-source-overlay-capsule/1`）将已经验证的 d3ded 独立图接入完整原始编译结果。只替换 window 1 / r2 的 graph 与相应 validation，并新增独立来源 proof；原 `source_result_sha256` 与 provider Fact 保留，其他十个候选、raw_results、原 scopes、job/response/HTTP/费用身份、数量与阴性均不变。新图仍含 unresolved 样品类别及 incomplete 覆盖限制，没有清空 unread 或伪造全文完整性。新增跨窗见证明确属于原 window 0，不扩大 window 1 的已付范围。

冻结准备器 `aps_ner_prepare_wn_source_release.py` SHA `c0f5975a3fdf6345984b34391212da46d6f816c1fba06f9696e426e4ae708c84` 从未激活 263011 构建候选 `f8479821c5d2a6d02bed10ee6b28c2a538e6b05a12faf2896f348a3fa9274b23`，277 文件：新增七个 WN 模块，仅改变 repair、review、audit 三个路由文件。原 e59 历史隔离路由保留；新 repair 验证完整 capsule，review 分别附加候选和跨窗来源契约。真正的 `_paid_chunk_from_source_pin` 在任何 request 文件、budget reserve 或 provider 之前调用来源拒付函数，公共 paid_chunk 和内部优化入口均覆盖。有限保护识别 WN DOI、该 XML SHA、修订标记或源输入中相同行身份；改 row/policy/core、缺少 chunk 身份字段都不能重新付款。未知改变的同来源案例仍须独立科学准入；其他论文沿原准入路径执行。这不是全局历史去重已完成的证明。

实际新运行包由 `aps_ner_wn_source_stage.py`（SHA `800ce32c13852ed391182e7ce4680f7209327fc4187fcb5213e34c584aea10d8`）受监督运行。它独立核冻结变更范围，再真实回放原 XML、两提取请求/编译、已付 peer 请求与费用、原 final/完整 partial resolution，随后生成新的私有 packet/capsule。经真实 repair→_read_candidates→连续窗口验证→_sheet→_audit_input，得到 98 行、15 个案例；只有目标候选的 row 身份改变，其他十四个科学案例逐字相同。真实 case-reuse 重新核旧 final，得到 14 精确复用（含原 La indeterminate）及 1 个改变后待判案例。随后实际调用新 paid_chunk，以明确拒付异常结束，没有触及请求文件、预留或 API。93 个实际当前 ingestion 模块均属于 f84798 并与其 manifest 相符；生产指针不动。

不可变报告 `aps-wn-source-stage-f8a25192b166adf386c37243493dfe14fdff1116a18a1eac75b22264e66c19c9.json` 保存完整证明。新 capsule 为 `55bcc209728e5e88d0bf7e8b5b0ddb989b3db003d6ccee73a94e7d35d3328f7d`，新 packet `680bdef7e4700a557c299b76352d7234e7e4b143d919311d1dad746bb07a3860`，新 row `9d5a74e6f16ed129cec055c4dbce614a551aff03740ce2dfebd3dfbfdd898541`。完整新 sheet/source/reuse plan 仅另存于 `reports/wn-source-staging/e104e467ae13ea3ea8e4e4cdc14ccd91c76404bf9d0062bd27e6d080f48ba0f3/`，分别 SHA `32b9951d8c9f877afbf6bec0caed5640542c788a362e707e833090ed9479e39c` / `2203c68dd6127745dab7d768e6b14629e5201f2de60b127cd2b1ff1a83dc31aa` / `3824dfef51454e959ac4b5e2c47a8d1e22bdca1163b4c87b6472439780844fa5`。原 sheet/final/resolution/current queue 没有替换，旧目标 indeterminate 未变，peer correct 没有转授新目标。prepare 回执 `591c3fcda33db1be7e32a5f6ef6ba3149232b1c1b2ce3f9f8db22412c55abd92` 指向 candidate 报告 `deb5b842942a744df724e43f0d30ab210aea3ed4906314045098948b85263edb`；生成时尚未重放的 compatibility=false 保留。

17 项新增检查通过，pytest 2.55 秒；guard 6.109545 秒、0.533004 核、155,140,096 B。prepare 为 10.192170 秒、0.500339 核、156,237,824 B；真实 stage 144.892183 秒、0.597888 核、229,949,440 B，节流 54 秒，无 emergency。初次 Ruff 的九处 E701/E702 仅测试文件格式，测试前已格式化并通过检查；没有行为失败或重跑已成功检查。helper `aps-wn-source-run-20261207.py` SHA `7023070800485c8ad42d10b53c8ba1cfc46699ac977ceeb99e34ec104951cdfc`，日志/资源均 0600。prepare/tests/stage 日志 SHA 分别为 `5c96d066afd50911abdc4c7e96abc8bc20a3ec43f997db2800d17ec36bdcd13d` / `2a6cd989abd0bf233f8e678ba55cf4b8c064644ef852fb514b01dc261a33966e` / `1f1c76a9c029ca29787ebfa32c410aa29f04f993343a3145313239702cd802fd`；资源 SHA 分别为 `7b37e19fa0136d8abc8e10e176a4e3e44a77cb6cca77aa8d301d7511412ac19f` / `f247c08b27d5ca2794b4a7e1f2f56bcd7e763cc2b2492667f8ba93fc3741e469` / `520ef4ea0f4d2d1f274038c1ea00080faa6202ebd1a56f7612c48066c2d3af63`。

保护 496de7、历史 1a94、缓存、全部队列/账本、$5.143600275 均保持。仅追加独立私有 packet/capsule/暂存视图，无 API/预留/SQL/传输/删除/激活/发布。新候选尚无 native 兼容证明；下一步验证 f84798 对实际 source/native 入口的兼容及 WN 未获 accepted handoff 时的拒绝路径，同时保留原已通过来源批次。不能直接按旧 peer 判定改新目标为 correct，也不能为了通过阈值删除原分母或再次付款；成功 prepare/17 checks/stage 不无改动重跑。

**历史检查点（2026-12-07 13:09，UTC+8）**：VP 压力下界修复已通过新的真实来源审核，整批 9 个合格审核案例由 8/9 提升为 **9/9 correct**；8 个未变案例精确复用，仅 1 个变化案例新审。该批候选来源审核通过，9 行 accepted、其余 32 行仍 quarantined；这不是全文召回率、专家 Gold 或整批论文发布结论。新增理论费用 **$0.001970550**，累计 **3,517 条全部 settled / $5.135566625**，无 hold 或未知费用。

生产运行包已由 1ac 切到已完成真实 native 来源兼容验证的 `d4e0643c8c446a1c28094f6f85d1a2adbb223236f7685efb281982e537b9073d`，262 文件均保留冻结身份。新受限事务只替换 ordinal 415 的 packet 和本批 review/audit 指针，新增独立压力应用记录，旧方法修复、旧 8/9 负面及旧 400 篇全部证据保留。37 项边界测试通过；受监督执行 171.67 秒、平均 CPU 0.595 核、峰值 RSS 212.05 MiB，无 emergency hold。没有原包传输或删除，也未写入网站数据库。

累计仍为 **500 篇已抽取**，后续预取 20 篇、本地原包 200 篇；最近 100 篇抽取段 58.51 篇/小时。控制状态仍为 `awaiting_incomplete_source_resolution`，其他批次的质量问题、一个不完整审核批次及覆盖诊断未解决，完整链路速度尚未达标，未上线。下一组件先回原文核实 ordinal 481 / DOI `10.1103/clbr-64nf` 的 `around 28.0 GPa` 限定词及对应测量，再准备有来源证据的窄修复；不能仅按审核理由改数值或重付原请求。此次一次性事务已经结束，禁止重复执行。

2026-12-06，用户要求复盘并优化实际论文吞吐。范围为 28,307 篇 APS 全文；保持 VPS 首次归档、Mac 分批处理、key-03、每日 $40 / 累计 $400、阶段 $25、低资源约束及本地最多 200 篇原包。

## 实测基线与瓶颈

目前抽取完成 400 篇，尚未完成整批科学验收与上线。400 篇阶段处于 `awaiting_phase_calibration`。暂停、入库和发布工程时间不能冒充模型处理时间。

| 范围 | 从首篇 worker 到末篇 worker 的抽取速度 | 包含范围 |
| --- | ---: | --- |
| 第 21–100 篇 | 35.92 篇/小时 | worker、期间采集与等待；不含之后审核 |
| 第 101–200 篇 | 42.76 篇/小时 | 同上 |
| 第 201–400 篇 | 61.98 篇/小时 | 同上 |

保留账本共 3,315 次已结算请求，理论费用 $4.755523025，未结算预留为零。历史 settled 行的 `reserved` 求和是历史预留总量，不能当成当前占款。874 次当前 campaign 抽取请求，加复用试点论文的窗口，共覆盖 875 个窗口。抽取约 2.19 次请求/篇；包括审核、校准和修复后的历史平均为 8.28 次非 baseline 请求/篇。这两者均不能直接作为下一批完整链路的单篇成本或速率。

当前 API 暖机上限为 240 次/小时，之后按已有 30 分钟与成功数门槛升到 400、600。按历史 8.28 次/篇，240 次/小时仅支持约 29 篇/小时的理论请求上限，尚未扣除 CPU、网络和验收等待。不能以 API 请求速度代替论文速度。

覆盖审核已经按新增论文划分阶段，并非每次都重审全部旧论文。进一步的主要开销是审核把整个 JSON（含锚点、范围、定位及候选字段）也限制为 25,000 字符，导致一个来源窗口被拆成多个请求。同一窗口中的不同 held 候选还可能重复发送相同来源。

## 已实现的优化

`aps_audit_packing.py` 对新覆盖审核输入提供显式 `aps-coverage-source-packing/1` 策略：

- 每次最多 25,000 个独立原文 Unicode 字符；相同完整上下文按哈希共享。
- 完整严格 schema 请求的 UTF-8 字节数加 1,024，作为保守输入 token 上界，最多 60,000；包括枚举锚点与 JSON 转义开销。
- 每次最多 8 个不同案例，保留 12,000 输出 token 上限。每个案例、原始候选字段和每段原文范围均保留。
- 一个案例需要分段时连续覆盖全部字符；同一 row 的不同部分不能挤进同一个输出槽位。任一负面或不确定判定继续导致隔离。
- 旧输入继续使用原分段与原付费回执；新请求不借用旧响应。已完成阶段禁止切换打包策略后再次计费。

用第 201–400 篇已保存的覆盖审核输入离线比较：415 个案例，原 1,008 个请求，新计划 525 个，减少 **47.92%**。完整字符、范围、案例及定位字段重建通过；最大单次原文 24,981 字符、保守输入上界 59,960、案例数 5。该比较没有调用模型，没有新增下载或删除，也没有新科学判定。

逐篇抽取改为只对目标 DOI 的 BagIt 原包执行全量大小与 SHA 校验，保留完整批次 manifest、传输回执和元数据核验。其他 DOI 的已授权本地清理不会导致整批恢复。恢复目标原包仍经过原有删除日志、VPS、200 篇容量和授权检查；整批审核仍保留默认全批校验语义。

历史覆盖回执校验改成流式生成分段，避免一次保留全部分段对象。原实现还对每个请求重新序列化并哈希整份约 16 MB 输入；改为每次独立校验/覆盖执行在内部先计算完整输入哈希，再用于本次各个请求的身份计算。公开单请求入口继续独立计算完整输入哈希，不接受外部传入的“已验证”标记或哈希。没有跨次缓存来源或放宽响应验证。既有分段、请求哈希、诊断聚合及负面判定语义保持一致。运行包按内容哈希另建，不能原位修改冻结版本。

已安装运行包 `dffeaec598ce380f0847e521a2dc2f085c56cdab4e97841ba41fff88f81c42ed`，共 254 个冻结文件。150 项 NER/覆盖审核/预算/原包缓存回归通过，另 15 项 native 来源信任边界检查通过。NER 回归含真实旧 400 阶段诊断完整重放；总耗时约 59.59 秒、CPU 平均 0.595 核、峰值 RSS 278.61 MiB。当前生效的是按目标 DOI 校验、流式回放与每次覆盖执行只计算一次完整输入哈希；新打包策略保留为新获准批次的显式选项，不重跑已付费阶段。控制文件和阶段状态没有改变，新增模型费用为零。

## 达标方式与执行边界

保持单 controller / 单论文，API 最多 3 个在途；CPU 0.6 核，内存目标 512 MiB、768 MiB 软暂停、1 GiB 紧急阈值，DFT 优先。下一批 20 篇已预取，继续执行本地 200 篇上限与原有安全清理记录。

先完成当前 400 篇的阶段门槛，再以新获准的真实论文批次验证；不为测试重付既有论文，不绕阶段门槛，不运行额外付费 benchmark。API 升档继续使用既有成功数、时间及实际配额响应，保留 20% 配额余量，不手工伪造升档状态。

以至少 100 篇连续新论文统计两项独立指标：抽取完成速度，以及抽取、来源审核、覆盖诊断都完成的论文速度。后者目标 40–60 篇/小时，不能用部分窗口、API 请求数、缓存回放、待审或发布等待代替。记录预算、错误、资源暂停和各阶段耗时。新策略的质量与真实吞吐尚需这批数据验证，离线请求减少比例不是速度承诺。

发布继续执行原 ArXiv Production-90 对齐流程：真实 APS DOI/work 身份、科学/版本/来源门槛、适用备份、迁移、提交后新会话完整读回、公共 API/UI/CSV/ML 一致性。性能改动不会自动放行 pending 数据。

可复现入口：`scripts/aps_ner_throughput_profile.py` 只读账本与 worker 回执；`scripts/aps_ner_packing_preview.py` 比较固定输入；`scripts/aps_ner_prepare_throughput_release.py` 核对全部父版本文件并冻结候选包，默认不激活、不调用 API。

## 续批前的来源检查点

`scripts/aps_ner_cohort_checkpoint.py` 已完成下一批所需的历史证据检查点。第 201–400 篇共 11 个批次逐一重放原包、连续来源窗口、不可变模型返回、修复、来源审查及隔离状态。前 200 篇的 packet 和审查报告哈希与原 400 阶段准入证明完全一致，因此复用该证明，没有重新下载前 200 篇。检查点不允许旧判定变化或新增模型调用。

原 1,008 个覆盖诊断回执完整重放通过。28 个历史跟进项对应当前状态为：4 个已经通过版本化修复与来源审查，23 个继续隔离，1 个无候选窗口仍不确定；没有将不确定窗口改判为正确阴性。候选总数仍为 533，107 个接受、426 个隔离；来源模型判断仍为 110 correct、0 incorrect、3 indeterminate。以上不等于专家 Gold、全文召回率或发布验收。

11 个来源重放 worker 累计约 360.94 秒、CPU 195.95 秒，峰值 RSS 277.23 MiB；各 worker 的平均 CPU 均低于 0.6 核。这是历史证据回放耗时，不能当成新增论文 NER 速度。24 项检查点测试通过，包含缺失/重复批次、证据变更、负面误放行、付费调用与资源超限的拒绝行为。

为了核验第 201–220 篇，按既有授权从 VPS 恢复其 20 个原包，并通过原缓存机制记录本地清理；核验后 Mac 原包仍为 200 篇，预取 20 篇保留。NER、原始模型返回和所有负面证据保持不变，VPS 原件保留。累计模型费用仍为 $4.755523025，本轮新增调用与费用均为零。

不可变检查点为 `4d399a2185a00ebf72111c5c535bee95519d64a20e56a47064d06cda4e67021b`。它只记录已验证的续批前提，不修改阶段或预算。后续控制器使用该检查点执行下面的有界准入。

## 新增 100 篇已进入实际运行

2026-12-06 15:51:07 UTC，400→500 的有界阶段通过来源、两主机容量、资源和预算准入，已开始第 401–500 篇的真实 NER。新运行包为 `ce799db48b3c3964458bb3bbd60ca1f04d469d953b6cd4b1b2711ab664ec0545`，256 个冻结文件；父版本保持不可变。准入回执为 `92dd51c8559ec5c315963a173ee9caf8961eedec7f6744e63623346c9e6b3b72`。

`aps_ner_cohort500.py` 将阶段严格限定为新增 100 篇。每个新 worker 在原预算检查后核对旧 400 篇的队列、packet、审查和控制文件身份；来源审核与覆盖诊断只处理新增批次。新覆盖诊断必须使用显式 source packing。旧判定、隔离、未知窗口和旧计费身份保持不变。预算仍为每日 $40、阶段累计 $25、永久累计 $400，不重置账本。新的准入计划为每台主机预留至少 4 GiB 增长空间，同时保持 Mac 100 GiB / VPS 64 GiB 空闲底线及本地 200 篇缓存机制。

启动时的理论费用基线为 $4.755523025。控制器分别保存开始、抽取完成、review 准备完成、来源审核完成、覆盖诊断完成的不可变时点、队列哈希和费用快照。最后一个阶段还记录未解决诊断数量；计时完成不自动授予科学或发布验收。顺序任务链遇到任何阶段失败即停止，不自动付费重试，也不扩至第 501 篇之后。

该版本的本机验证为 66 项阶段/检查点测试、95 项控制器/覆盖/预算/升档回归，以及 15 项 native 来源边界检查，均通过。每组平均 CPU 低于 0.6 核，最高 RSS 约 118.77 MiB。依赖私有冻结 APS 运行包的两份集成测试保存在 `scripts/runtime_tests`，移动前后字节哈希相同；其 30 项纯控制测试同时提取到默认 CI 的 `scripts/tests/test_aps_cohort500_controls.py`，9 个测试/fixture 函数的 AST 与已执行版本一致（仅移除纯控制测试中的私有运行包路径断言）。本机运行集成测试仍须显式指定冻结包，并经 controller lock 与 resource guard；不能在正在运行的 NER 外并行启动另一套重型测试。

## 新增 100 篇的抽取结果与审核暂停

2026-12-06 17:33:39 UTC，100 篇新增论文抽取完成，累计 500 篇。从准入后开始计时共 6,152.55 秒，抽取段为 **58.51 篇/小时**，新增理论费用 $0.327510625。review 准备于 17:35:54 UTC 完成，原顺序链随后自动进入来源审核。这一速度不含后续来源审核与覆盖诊断，不能据此宣布完整链路目标达成。

17:42:23 UTC，来源审核因一个已保留的 HTTP 200 返回未通过来源绑定校验而自动暂停。请求同时审核两篇论文；模型在第一篇的 `incorrect/quarantined` 结果中额外列入了第二篇的证据 ID。旧 schema 将请求内所有锚点合并成同一个枚举，因此结构校验允许该 ID，本地逐候选来源校验正确拒绝了它。原始请求、响应、负面理由及费用保持不变，未进行付费重试。该请求费用可按已保留 usage 核算为 $0.002476300，但账本仍为 `provider_hold`，不能因费用已知而直接取消暂停。

新增纯组件 `aps_row_audit_schema.py` 将输出按 row ID 分为必填对象，每个对象只允许其自身锚点，保留本地来源、负面与不确定判定校验。15 项离线回归通过，涵盖跨论文锚点、缺失/多余结果、错误行身份、负面误放行、来源未核查及请求范围超限；真实失败响应也在保持字节不变的情况下重现拒绝。资源监督下平均 CPU 0.5055 核、峰值 RSS 125.25 MiB，零模型调用、下载或删除。

此组件尚未接入冻结运行包，不修补既有响应、不修改 ledger、不改变旧请求身份。后续必须设计并验证版本化恢复与来源审核接口，再按既有暂停规则处理失败回执；不能直接重发或把失败判定改成通过。当前来源审核和覆盖诊断尚未全部完成，完整链路速度与质量验收仍待完成。

### 版本化接口与不生效的冻结预览

后续已增加显式 `responses_chunked_source_audit/4` 接口。旧 v1/v2/v3 请求、分段、请求 ID 和负面结果保持原样；只有明确选择 v4 的新请求使用按行约束的输出。v4 的来源分段保留每个原文字符、完整候选及原始锚点，分别限制原文 25,000 字符、完整请求保守输入 60,000、最多 8 个不同案例。review 回放必须进入对应的逐分段验证，不能通过未知版本或不匹配的 provenance 绕过校验。

输出使用固定属性、全部必填和 `additionalProperties: false`，采用[官方 Structured Outputs 文档](https://developers.openai.com/api/docs/guides/structured-outputs)所列的对象与枚举形式；本轮没有调用 API 来测试新格式。`aps_ner_prepare_row_audit_release.py` 核验全部父版本文件后生成候选包 `cbcfbfb762851f562099399accac34df37e79b0e1e56fa50964eee749bd27b7a`（257 文件），仅修改 audit 接口和 review 验证，新增按行 schema 模块，**没有激活**。19 项纯模块检查及 10 项私有运行包接口检查共 29 项通过，包含旧请求字节不变、跨行引用拒绝、未知版本拒绝、provider hold 继续阻断和连续 Unicode 分段。平均 CPU 0.537 核，峰值 RSS 74.98 MiB；真实控制、ledger 和 active release 前后不变。

已有冻结模块 `aps_audit_recovery.py` 可把费用已知的 malformed 返回登记为失败隔离，并明确不接受其中任何科学判定。已在私有完整 ledger 副本中对本次真实返回演练两次：结果幂等，费用不变，原始返回与负面理由不改，其余 3,513 行不变，两个候选均保持未完成来源审核。**真实 ledger 的 provider hold 未动**，这不是实际恢复。

失败批次有 15 个待审案例、7 个旧请求：4 个已结算且回执可重放、1 个失败、2 个尚未调用。仅失败请求涉及的两个完整案例，新接口预览为 1 个请求，最坏预留 $0.012666750；该数不包含另外两个未调用请求、后续批次或覆盖诊断，也不是重试授权。仍需完成部分回执复用与隔离来源的版本化组合，才能形成可执行的恢复方案；不能重付整个批次或改写旧负面来恢复。原 100 篇计时起点不重置，故障及恢复等待时间应进入完整链路统计。

### 部分回执组合与不可达的批次门槛

`aps_partial_audit.py` 已实现只读的版本化清单：从冻结 sheet 重建 source input，核对原请求、job、dispatch intent、HTTP、响应、ledger 和 usage 费用，逐个回放成功请求。缺失分段、未调用请求及 malformed 返回均保持未核状态；同一案例的多个分段只计算一次。失败返回的原始负面理由单独保留，不成为已验证科学判断。已有退役证明也必须与原始返回、旧 receipt 及隔离列表完全一致。

对本次真实批次的只读重放发现：15 个案例中已有 9 个完成有效来源审核，分别为 6 correct、2 incorrect、1 indeterminate。即使剩余 6 个全部正确，该原始批次也只能达到 **12/15＝80%**，低于既有 90% 门槛。这个上界不使用 malformed 返回中的负面判断，也不把未完成案例视为正确。故下一步应优先实现保守的整批隔离记录及后续修复边界，无须为了取得一个已不可能通过的原始批次，先盲目补付剩余请求或重发失败请求。

这仍是恢复方案的离线证据，尚未执行整批隔离或清除真实 hold。清单不是 `aps-source-review/2`、验收结果或 private handoff；现有 `evaluate_review` 仍要求每个案例 `source_checked=true` 和有效锚点，不能接收行政隔离记录来冒充完成审核。即使以后提前隔离，也必须单列未审数量，不能计入完整来源审核或有效上线产出，不能以扩大隔离来证明 40–60 篇/小时达标。

新增 14 项纯聚合检查和 12 项冻结运行包检查共 **26 项通过**，覆盖分段缺失、90% 边界、负面保留、原请求/费用变更、孤立 attempt、复用 extraction 响应及退役证明篡改。第一次测试暴露了 fixture 中共享上下文自动去重和遗漏价格版本的问题，已修正 fixture；失败日志保留。通过轮次平均 CPU 0.563 核、峰值 RSS 105.59 MiB，真实账本、控制文件和 active release 保持不变。

新候选包 `2880275f969a8ab4d60d73c8ef2a5e6ade818f48074b7cc7f56b3f7afa13ac65` 为 258 个文件；上一候选的 257 个文件字节完全相同，只新增只读清单模块，未激活。真实回放报告 SHA 为 `e6b950d40dcb0d351d5e6b25fce58f06afe47fa563952d67500f90ecff9fb6eb`。没有新增 API 请求、下载、删除或科学验收。仍需实现显式的“不完整来源审核且整批隔离”控制器分支，并验证下游覆盖诊断、续批和发布入口不会把它当作完整审核；完成这些检查后才能处理真实失败回执。

### 不完整审核的隔离记录和下游门槛

候选组件 `aps_incomplete_quarantine.py` 现提供独立的 `aps-incomplete-source-quarantine/1` 记录。记录前须重建完整 sheet、核对所有原包和候选来源、复用逐请求证据，并确认原批次即使取乐观上界也无法达到 90%。所有行均保守隔离，已核和未核案例分开记录。malformed 请求尚处于 hold 时只能生成方案；只有既有退役证明通过严格校验后，才能登记到独立的 `incomplete-audits` 与 `incomplete-audit-current`，不写科学审核 final-decision、evaluation 或 handoff。

候选控制器可重放该记录后跳过其付费审核，并在其他批次结束时进入 `awaiting_incomplete_source_resolution`。它不写 `source_audit_completed`，完整链路速率保持空值。来源评价、完整审核复用、覆盖诊断、400→500 准入/应用及完成时点均增加了显式阻断；private handoff 重放也会经过同一来源门槛。旧控制器对于真实 `held` 状态的启动限制保持不变，本轮尚未增加或执行恢复入口。

24 项冻结运行包检查通过，含未退役请求拒绝登记、注册与回放幂等、费用行变化、原负面保留、旧 packet/context 拒绝、损坏指针、8 个实际下游入口和 private handoff 阻断，以及正常完整批次路径不变。真实批次全部 98 行完成离线 sheet 重建：来源审核已核 9 个、未核 6 个，另 83 个不属于 eligible 审核样本；98 行隔离只是方案，**没有在真实状态中登记**。监督运行约 12.55 秒，平均 CPU 0.576 核，峰值 RSS 158.12 MiB。

新候选包 `7d6e1bcac6546d3266d459343f11d9f26befcec3b9ce9c0345d400c819ef0cef` 共 259 文件；新增隔离模块，并在上一候选的 controller、cohort500、review、coverage 四个文件加入分支/门槛，其他原文件不变。预览报告 SHA `7fc1a5a31f28be911c88e8f8d900b45c840007f13fafec7dcc965010f1775878`。active release 仍为 `ce799...`；真实 ledger、hold、控制文件、审核指针和完成时点不变，零 API 调用、下载和删除。下一步是形成受限恢复入口，明确原失败请求零重试、其他未调用批次的 v4 请求身份和费用边界，并完成恢复与 native 来源冻结包的兼容检查；本轮不视为已恢复 NER。

### 恢复范围已核实，质量损耗也是吞吐瓶颈

`aps_ner_cohort500_recovery.py` 已生成只读恢复计划 `e7f91cc5408fba08b38439853ac525d5d376f6941bbf783d6790a42ae0a65bd4`。它重新核对旧 400 篇及其控制/证据不变、当前 100 篇队列、精确失败 job/响应/费用、全部 attempt 目录及账本、本地 200 篇上限，并重放此前已有审核指针的四批。失败批次仍计划零新请求、零重试、98 行保守隔离。

四个有指针批次共 60 篇：其中 1 篇没有 eligible 候选，另外三个批次的 33 个案例为 26 correct、5 incorrect、2 indeterminate。三个批次的完整来源审核准确率分别为 **66.7%、75%、87.5%**，均未达原有 90% 门槛，科学接受均为 false。已有完整回执不等于科学验收通过。这是模型来源审核结果，不是独立专家 Gold 或全文召回率。

保留的负面理由集中在：VP 的准单轴压力方向、无传压介质及 van der Pauw 方法缺失；把 Tc 数值陈述误作判据；压力的“around”限定与结构化 exact/approximate 字段冲突；NbN、KV3Sb5 的 observed 与背景/引用归属未能确认。后续须沿原始模型输出→Fact→候选图→审核输入逐层定位，区分抽取遗漏和转换丢失；只凭审核理由不能改判或自动补写事实。降低这些返工项才有助于提高合格数据产出，扩大隔离不计为提效。

唯一尚未调用的剩余 20 篇属于批次 `8de095...`，完整 sheet 有 3 个 eligible 案例。v4 计划为 **1 次请求**，原文 4,833 字符，保守输入上界 33,249、输出上限 12,000，最坏预留 **$0.014312250**。新 review 引用使用独立的 `…-v4.json` 路径；尚未创建，也未调用 API。原失败批次的两个未调用 chunk 不进入此范围。

20 项恢复范围/精确故障/旧调用与孤立目录拒绝检查通过；真实规划与旧回执重放在资源监督下耗时 18.07 秒，平均 CPU 0.583 核，峰值 RSS 209.38 MiB。原 ledger、控制、status、审核指针和里程碑保持不变，累计理论费用仍 $5.126117975。当前 native capsule 固定 ce79，新候选尚不兼容该固定值；外部来源校验 worker 的哈希已单独核对且未改，不能把它误认为 NER manifest 内的文件，也不能直接改 pin 宣称兼容。执行计划仍为 `execution_ready=false`，尚需受限恢复事务、故障恢复边界及最终 capsule 兼容验证。

### 负面案例已追溯到原始抽取与字段绑定

`aps_ner_quality_trace.py` 对 10 个已完成来源绑定的负面案例，以及失败返回内的 2 个未接受案例进行了只读追踪。它核对原包、bundle、scope、请求/响应、packet 和候选哈希，用原 ce79 编译器重新生成 8 个抽取窗口的候选，结果与留存文件完全一致。失败返回内的判断继续单列，未成为有效科学判定。报告为 `e2c8182824c2596dc2943caf786c49ea850530dcfe8ac78d60fa1302d845391e`。

VP 的三个案例确有一个可明确定位的字段绑定缺口：模型原始 `method_raw` 为 `high-pressure electrical resistance measurements`，在提供给模型的阅读窗口中均有唯一逐字匹配，但不在模型选中的 evidence 引文中，故编译器将其置空。当前唯一文字补充绑定覆盖 context、criterion 和部分 pressure statement，没有覆盖 method。原 evidence 实际也保留了 van der Pauw、无传压介质和准单轴 c 轴相关原文，不能说所有这些文字在原始抽取中消失；问题包括结构字段表达及其归属是否充分。可准备一个独立版本的精确方法文字绑定修复，严格限于同一已提供窗口的唯一位置，并保留原负面结果。仅补上该方法文字并不能证明压力条件已修复或这三个案例已通过审核。

其余两类问题更早发生在模型输出：`10.1103/clbr-64nf` 的原始 pressure quantity 已为 exact、approximate=false，虽然原 pressure statement 写着 `around 28.0 GPa`；`10.1103/bgbf-b39l` 的原始 criterion 已是 Tc=11.2 K 的陈述。此次 12 个案例的 pressure quantity 从原始 Fact 到候选图均未丢失或改变，不能用修改投影器来掩盖原始近似/判据冲突。NbN 和 KV3Sb5 的 measured→observed 是既有映射，归属疑问仍需原文审查，不能改 enum 就宣称解决。

本次真实回放在监督下耗时 6.12 秒，平均 CPU 0.302 核，峰值 RSS 136.38 MiB。账本、控制、status、审核指针、完成时点和 active release 前后不变，新增 API、下载和删除均为零。它只定位返工来源，没有应用修复、恢复生产或形成新的科学验收；完整链路仍未达到可报告的 40–60 篇/小时。

### 已执行零请求的行政恢复，生产审核继续暂停

2026-12-06 19:34:21 UTC，`aps_ner_recovery_transaction.py` 的受限事务已实际执行。它先重放上述固定恢复计划，再以不可变 intent、retired、complete 日志串联已有的严格退役与隔离组件。原失败请求仅完成费用已知的行政退役，原始响应、负面理由、费用及其他 3,513 行账本均不变；没有接受失败响应内的任何科学判断，也没有重发请求。

失败批次的 98 行现已登记为独立的不完整来源隔离记录 `17ac864ad76d64c20801b19cf139e5fbada3dc3861fdd6797cd817db38f63fe3`。仍为 9 个有效已审案例、6 个未完成案例，另 83 个非 eligible 行；未审没有被改成已审或正确。没有写入科学 final-decision、audit-current、handoff、审核完成时点或发布状态。

实际执行报告为 `8b9449ab29a5c40c49a73dbcfd5864916416d03131f4457a75c7fa2f19c707f6`。账本现为 3,514 个 settled，累计理论费用仍 **$5.126117975**，本次新增请求、费用、下载及删除均为零。控制器仍保持原 `held`，active release 与 native capsule 仍为 ce79；剩余 20 篇的新 v4 审核请求尚未执行。行政退役不等于生产恢复，完整链路速率仍未形成。

33 项事务检查覆盖写入 intent 后、ledger 提交后、退役标记后、隔离提交后和完成标记后的中断恢复，并拒绝费用/其他账本/队列/原包清单/状态漂移、丢失或损坏日志、回滚账本及负面误放行。另以原始证据和已有私有退役账本作只读叠加重放，验证真正的分段状态变化与整 sheet 隔离结构。此过程发现并补齐了 summary 中 malformed→retired 的状态比较；已审数量与原负面保持不变。

监督测试还暴露原资源控制器的冷却边界竞态：写入资源心跳后可能刚好跨过截止时刻，第二次读时钟会产生负 sleep。`aps_ner_guard_cooldown.py` 仅将该等待下限固定为零，生成独立不可变监督器；CPU、内存、网络、信号和预算阈值均不改，旧冻结运行包不原位修改。10 项确定性时钟/源代码检查通过，连同事务共 **43 项通过**。测试阶段平均 CPU 0.590 核、峰值 RSS 251.53 MiB；实际行政事务耗时 52.38 秒、平均 CPU 0.594 核、峰值 RSS 205.97 MiB，无紧急资源暂停。正式生产版本以后切换时仍需纳入此竞态修复并核验 native capsule 兼容性。

### VP 的方法与压力条件已有原文限定的修复候选

`aps_ner_method_literal.py` 已生成两种可重放的离线候选，报告 `e41c3aea09d1471e0fc45a31ae9d4e0d7126fe5bd1b22e0283ef25bc8c83240d`。两者只涉及 `10.1103/9xpr-52xx` 原有三个 incorrect 案例，先重放原完整来源审核与每行负面依据，再由原 ce79 编译器生成候选；原始响应、候选、packet、判定、费用和未选中的 held 行 r4 都未改变。

第一种仅绑定已由模型声明、且在同一提供窗口中唯一出现的方法文字，恢复三个原本为 null 的 method。进一步查看完整原始方法段后，发现同一个段落已经明确包含无传压介质、沿 c 轴的准单轴压缩、van der Pauw / 四探针几何及压力校准，因而不需要从 Raman 讨论段拼接条件或凭审核理由补写事实。

第二种候选保留该电阻实验的完整连续方法片段：原 `main:b00011` 的字符 `[146, 1016)`，共 870 字符，quote SHA `595c28f0d846d89fae63af31df2146c46e637af84d2b16332a4ea35d614c2d40`。片段在另一个使用硅油的 PL 实验装置开始之前结束，避免把不同实验的传压介质混在一起。它仅扩展 `method_raw`、`measurement_context_raw` 和对应来源引文，保留原四探针 ab 平面几何、所有旧证据、Tc、压力数值及近似/误差、判据、样品归属和原 pressure statement。第二种候选哈希为 `bb99158ee436841cd17dda6bfe379484a9f21f19a50edd889deedf58b5f62604`；完整原文仍只保存在私有报告和原档案中。

42 项精确文字、歧义/错误段落、不同实验边界、证据保留及科学字段不可变检查通过；真实原包、模型输出、原审核和两个候选也完成重放。初次原候选回放发现重新排序 JSON 会改变未选中畸形行的验证错误文本，已改为读取原始 output_text 回放，并继续逐字保留该行；失败日志留存。成功运行约 8.49 秒，平均 CPU 0.564 核，峰值 RSS 201.03 MiB。

这些候选尚未登记为运行中的 repair，也没有发起付费重审或改判。完整方法上下文现在可以供下一次严格来源审核判断，但不能提前宣称三个案例已正确、批次已达 90%，或完整吞吐已改善。其他近似压力、判据和 observed 归属问题仍须分别处理。

### VP 修复已暂存，重新审核只需覆盖三个变更案例

`aps_ner_vp_repair_stage.py` 已在父 controller lock 和资源监督器下重放完整方法段候选，生成独立、不可变的修复 capsule 与 packet。两次构造得到相同 packet，原队列仍指向旧 packet。草案计划 `ac9cb557ba3e066f7d8aaf29eabce309f47d4ba143da4256e7f1496f521378b1` 保存在私有 `reports/vp-repair-staging`，没有登记到运行中的 `repairs/plans`，也没有修改 review/audit 指针。暂存报告为 `2e570922f7beb221b65996d0b1c93d342feb1381372a56732f8e21c7983d6f61`，新 packet 为 `46836cc8b2c5972184bc25554611cee76b4085841aec551b42c4e449862ae32d`。

完整新 sheet 以 `sample_limit=None` 重建。9 个 eligible 案例中，6 个与原候选及完整来源案例逐字一致，已有正确且完成来源核查的回执可复用；只有 VP 三个确实改变方法/压力上下文的案例进入新请求。原三个 incorrect 判定作为历史负面依据保留，未被改成 correct；未选中的 held 行也保持不变。复用计划逐一重放旧来源审核，不能仅凭 row ID 相同来复用结论。

只读请求计划为 `e5c91e708620f32ff7533a9aae8383f1e20d0449c384da545e5187770f10c4cd`。这三个新增案例在旧 v3 格式下需要 3 次请求，最坏预留 $0.039836750；按行限制锚点的 v4 仅需 **1 次请求，最坏预留 $0.018589750**。该请求保留全部 11,398 个独立原文字符，完整请求保守输入上界 50,359、输出上限 12,000。重新审核完整 9 个案例的 v4 方案仍需 3 次请求，因此复用既有有效回执也能避免额外调用。以上都是离线请求和费用预览，尚无新增 API 消费，不能作为实测吞吐提升。

16 项分区、未核/负面误复用、重复收费及未结算账本拒绝检查通过，真实原文重放、不可变 packet 构造和请求规划也完成。账本、控制、队列、review/audit 指针、完成时点及 active release 在执行前后完全一致；累计理论费用仍 $5.126117975，生产继续保持原 `held`。

下一步须实现显式 `responses_case_reuse_source_audit/2`，在严格复用旧回执的同时，仅对三个新案例使用 v4。当前旧组合器内部固定使用 v3，旧 `apply_plan` 也不接受新组合策略；它默认以 50 行采样准备 review，与此处完整 sheet 的身份不同，不能直接套用。新接口必须保留旧版本字节与语义，验证完整 sheet、请求范围、负面和版本边界，再完成受限暂停恢复入口、正式冻结包及 native capsule 兼容检查。当前草案明确 `dispatch_authorized=false`，没有恢复生产或新增科学验收。

### 复用审核 v2 已完成离线验证，尚未激活

`aps_case_audit_v2.py` 现实现显式 `responses_case_reuse_source_audit/2`：复用案例仍须重放原完整审查及来源，新增案例仅使用按行限制锚点的 v4 请求。组合结果明确标为本地 provenance，而非模型返回；保留每个真实 provider response ID，拒绝重复使用抽取响应、旧审核响应或另一分段的响应。原负面、不确定、保留隔离与全文来源范围继续参与结果判断。

新增回执还必须与原 request 字节、job、dispatch intent、HTTP receipt、已结算账本行和 usage 费用逐一一致。调用前扫描重复 scope、其他策略下的同一输入、孤立 attempt、未结算请求和预算 hold；精确的已结算请求只回放，不再次付费。真正的新调用继续使用原共享预算原子预留、资源监督和速率控制。新入口要求当前生效运行包、处于 `auditing` 的匹配批次及父 controller lock；生产 `held` 或未激活候选不能进入凭据加载和调用。

`aps_ner_prepare_case_v2_release.py` 生成候选包 `1ac1793e99d982cc6948689fcbd9607d880a59afcf243880217a6a0e873e51d9`（260 文件），报告 `9d6393a730a380f3e07e50d2658d8f41a48b9632285cf034ab767835f6c820c5`。只新增 v2 模块，修改 audit/review 的显式版本路由并纳入此前的一行冷却竞态修复。旧 case audit、case reuse 和 candidate repair 模块保持字节一致；旧请求及负面语义保持不变。未知版本或 method/schema 不匹配不能进入一般 audit 字段回退。

28 项 v2 检查和因路由变化重新运行的 10 项旧接口回归共 **38 项通过**。覆盖缺失分段、跨行锚点、假改正确、采样范围变化、旧负面遗漏、费用/请求/回执变化、重复计费、未知版本以及 held/未激活调用阻断。真实 VP 暂存 packet、旧六个审核案例和新三个案例的来源均再次重放，计划仍精确对应原来的单个 v4 job/request；未提供真实新回执时，组合器拒绝生成结果。真实回放报告为 `6319ae1e5dbf541bd729895fa8ef3ef969d4e28635bc9842aa7dab4a3a568876`。监督运行耗时 21.52 秒、平均 CPU 0.586 核、峰值 RSS 213.16 MiB，无紧急暂停。

候选包没有激活；原队列、控制、账本、审核指针和完成时点保持不变，新增请求与费用为零。下一步是针对已暂存的完整 sheet 和精确 packet 实现受限修复应用及恢复事务，处理旧 `apply_plan` 的采样/身份差异并核验 native capsule 兼容性。不能仅替换版本 pin 或调用旧通用应用入口，不能重新编译后默认为同一暂存 packet。生产仍暂停，完整链路 40–60 篇/小时仍未取得实测结果。

### 已将精确暂存的 VP 修复应用到待审队列

`aps_ner_staged_repair_transaction.py` 已完成受限应用。它直接重放并选择已有的 ce79 修复 capsule，避免新审核模块改变编译器身份后产生另一个 packet；完整 sheet 仍为 `988a04cd…`，采样上限明确为 `None`。只把 ordinal 415 的 VP 论文从原 packet 切到已验证的 `46836cc8…`，更新该批的待审 review 引用，并建立独立的 `staged-repair-current/<batch>` 记录。

旧 `audit-current` 继续指向原来含三个 incorrect 的完整审核。旧全局 `repair-current.json` 属于前 400 篇的既有证明，因此没有覆盖；其余 28,306 行队列、所有费用、控制、原包清单及阶段完成时点均保持不变。新记录只有 6 个可复用案例及 3 个待重新审核案例，没有新科学判定、final-decision 或发布许可。

事务先保存不可变 intent 和全部待审文件，再依次提交目标队列、review 指针和独立应用指针，每一步都有校验及持久化日志。40 项检查覆盖文件与数据库提交间的中断、恢复幂等、状态回滚、缺失/损坏日志、范围漂移及费用/负面误改。另以真实全部来源证据配合私有 SQLite/指针副本，在 SQL 提交后主动中断并从磁盘恢复，完成两次幂等复核；真实状态在演练前后完全相同。演练报告 `a31e344c11c04169a2a9dae69c6a5eff9241d5de26e4edc3e60793d0dcdec0e5`，监督运行 110.18 秒，平均 CPU 0.597 核，峰值 RSS 274.98 MiB。

实际应用使用测试后冻结的工具 `9f60c76180f4704b21355f7dc0d8ca051f97ef32172231a6c2639c74bae0406d`，执行报告 `904042bf32c8d938366c9a228af3784f19362608634dbe96738a42f4f893c774`。新 review 引用哈希为 `53537469a86d359f7bf27a7afcf1b106edebd779361759b3c61c7bc7abf59b9a`，独立应用报告为 `4afb0ce9c40f173d3187e13e22327dd6c746333be797eaf70d02e38f964447df`。实际执行 80.86 秒，平均 CPU 0.596 核，峰值 RSS 219.53 MiB，无紧急暂停。

本次实际应用仍为 **零 API 调用、零新增费用**；累计理论费用 $5.126117975，500 篇抽取总数及原 `held` 状态不变，生效运行包仍是 ce79。后续须完成 native capsule 兼容检查与受限审核恢复入口，才能执行已限定的新增审查请求。原失败隔离批不自动重试，修复后尚未审核的三个案例不能计为 correct 或完整吞吐。

### 12 月 7 日：真实来源兼容验证与限定审核恢复

最新 100 篇抽取速度仍为 58.51 篇/小时，完整链路的瓶颈是来源审核失败和证据质量返工。增加抽取并发会扩大待审积压，因此本轮先恢复确定范围的审核。每日 $40、阶段 $25、累计 $400、key-03、最多 3 个 API 在途及低资源约束均保留。

`aps_ner_source_compatibility.py` 在旧 ce79 和新 1ac179 两个冻结包下分别重新验证 Ta 论文的真实已接受 handoff、原文与图像证据。两条原生来源记录的语义哈希完全相同；各自导入的 74/76 个来源文件均与对应冻结 manifest 匹配。兼容报告为 `7e6c5353c9379f9dc81f8f9c69c118fa0579b13e5780d8ae0d4fad65713d5719`。该离线检查不会保存可转交的 capsule，不替代正式写入前 900 秒内的真实来源验证，也未连接 SQL 或发布数据。

capsule 仅增加这一个明确的 runtime/worker 配对，保留旧版本；拒绝未知版本、版本与 worker 不匹配、来源范围扩大及过期证据。32 项检查通过。真实兼容检查耗时 234.22 秒，平均 CPU 0.599 核，峰值 RSS 317.41 MiB。恢复 20 篇此前已清理的原包前，现有缓存流程核验并清理了 20 篇已完成 NER 的本地原包；新增 20 条删除记录和 1 条整批恢复记录，本地论文数保持 200。恢复来自保留的 VPS 归档，无 APS 重复下载、模型调用或 VPS 删除。

`aps_ner_bounded_audit_recovery.py` 将生产恢复限定为两个已有明确请求身份的新范围：VP 修复后的 3 个新案例，以及原未调用的 20 篇批次中的 3 个案例；其余 6 个 VP 审核案例复用原先精确一致的证据。两次请求的合计保守费用上界为 $0.032902。执行前重新校验原 400 篇证明、完整账本和 attempt 目录、已完成的行政退役及隔离、当前 packet/sheet、来源兼容、资源和两端空间；只有这些检查全部成立才切换运行包。31 项测试覆盖费用与范围漂移、重复执行和中途失败，失败保留 held，入口不会自动重启。

本次恢复不重试原失败批次，不扩到第 501 篇，不重置原阶段计时，不提前写来源审核或覆盖诊断完成时点；全部请求结束后仍须如实报告未完成的隔离批次。审核返回和真实费用以下一条执行回执为准，不能用请求计划或软件激活作为科学通过证据。

2026-12-07 05:01:49（UTC+8），上述两次限定请求已实际完成并结算。生效包切换为 `1ac1793e99d982cc6948689fcbd9607d880a59afcf243880217a6a0e873e51d9`，原 ce79 保留。执行计划及日志目录身份为 `f44625020bf86ec7273f281c86f76490a210884a3d683b0dfc7a8f39f62a55f8`，执行报告为 `aps-bounded-audit-recovery-execution-f44625020bf86ec7273f281c86f76490a210884a3d683b0dfc7a8f39f62a55f8.json`。这是一轮已经完成的单次操作，不能重复执行该入口；后续修复需要新的准确范围。

| 新执行范围 | 真实结果 | 新增理论费用 |
|---|---|---:|
| VP 方法证据修复后的 3 个案例，复用此前 6 个正确案例 | 2 个新正确、1 个新不正确；整批由 6/9 提升为 8/9，仍未达 90% | $0.004940550 |
| 第 441–460 篇中的 3 个合格候选 | 3/3 正确，通过本批候选来源审核；覆盖诊断仍待完成 | $0.002537550 |

新出现的 VP 负面指出：原文“17.1 GPa 及以上”的下界条件没有保留在精确 17.1 GPa 的压力结构中。方法上下文补全只解决了两个案例，不应把整篇改判正确。下一步须回到原文确认该数值范围和对应实验，再做带证据的结构化修复。其他原有质量失败和 53b 批次的 6 个未完成案例继续保留，不能用此次成功返回覆盖。

两次请求共 $0.007478100，账本为 **3,516 条全部 settled，总理论费用 $5.133596075**，无 unknown/provider hold。旧 3,514 条账本逐字段不变。整个受监督执行（含测试及两次新鲜预检）134.66 秒，平均 CPU 0.493 核，峰值 RSS 279.59 MiB；两次 HTTP 分别 35.61 和 13.62 秒。

控制器已从原技术故障 `held` 转为 `awaiting_incomplete_source_resolution`：5 个批次的审核步骤已结束，1 个批次来源审核仍不完整；这不是全体科学验收。完整链路速率保持空值，来源审核/覆盖诊断完成时点仍未写入。目标 40–60 篇/小时尚未实测达成，原 100 篇起点仍计入全部故障和等待时间。

### VP 压力下界已回原文核实，语义修复仍待接入

真实来源回放确认，当前负面行 `r3` 的原 XML `main:b00025` 字符 `[1057, 1078)` 为包含端点的压力短语，紧邻同一条 C-structure / 9.4 K 陈述。原文块 SHA 为 `a5506ec3d24c9092ab2db6c1fc8a89eadad4671513059a94087068ca3f8ef721`，该短语 SHA 为 `2fb40ed8379cd9e2f1a3b0f39166511732088d68365887e2b5604f43105eeff6`。证据来自原包重放，而非仅采用审核模型的理由。

提案使用已有 Quantity 的 `relation=ge, lower=17.1, value=null, upper=null, unit=GPa`，保留完整 raw 短语及原文空白形式的独立 witness。派生的 `≥ 17.1 GPa` 只用于解析，不冒充原文引文；不推导压力上界，也不声称所有更高压力的 Tc 恒为 9.4 K。Tc、样品、方法及完整方法上下文、原证据和 held 的同窗 `r4` 均未改动。

新增独立提案模块 `aps_pressure_suffix_bound.py` 只识别完整且唯一的 `At <number> <pressure unit> and above`。30 项测试覆盖端点、单位、近似/误差、严格与包含边界、歧义、仅引用端点、跨位置匹配及其他解析错误。当前 composite/2 的全部 9 个原判定已完整回放，保留 8 correct / 1 incorrect；其余 8 个案例哈希记录用于后续精确复用。

私有提案报告 `aps-vp-pressure-suffix-proposal-04614ced4dcc07a66ec5f5fd51531ddb7ae8e603c610e71198f640242f71007c.json` 同时记录：现行编译器仍以 `numeric_raw_requires_review` 拒绝完整后缀短语。现有 `BOUND_POLICY` 只允许既有 bound 的字段位置修正，不能用于把 `exact` 变成 `ge`。因此尚未注册修复、替换 packet、改变审核或安装新包；下一步需单独版本化的语义修复与编译/回放支持，并保留已有方法修复的来源链。

监督执行 27.91 秒，平均 CPU 0.589 核，峰值 RSS 268.75 MiB。控制、队列、账本、审核指针、完成时点、缓存记录和 current 全部保持不变；零 API 调用、零新增费用、零原包传输或删除。该提案不构成科学验收或吞吐达标。

### 2026-12-07 12:19 UTC+8：压力语义叠加与真实暂存通过

Mac 磁盘恢复至约 260 GiB 后，原 resource guard 完成连续 300 秒健康恢复，再在父 controller lock 下执行构造、24 项测试和真实来源暂存。完整 worker 用时 106.84 秒，平均 CPU 0.597 核，峰值 RSS 274.75 MiB，无 emergency hold。日志为私有 `reports/aps-vp-pressure-stage-check-20261207.log`，SHA `50f1eaa34ef9abbe084f817678a87e83f1fbffdcc88c2064867fe26c276de8a4`；资源回执为同名 `.log.resources.json`。

`aps-pressure-suffix-overlay-capsule/1` 在完整回放旧方法修复的基础上，分别记录原 provider Fact、parent 有效 Fact、原付费阅读范围、原文块/字符范围和真实负面判定。它只修改 r3 的测量压力条件，并添加独立的来源绑定和修复证明；旧 Tc、方法、样品、其他结果及 held r4 保持不变。`parse_extraction` 验证完整图，未知版本、路径越界、已有叠加、非压力改动、错误端点/单位/近似和不合格复用均被拒绝。全局原解析器和历史模型返回不变。

候选运行包 `d4e0643c8c446a1c28094f6f85d1a2adbb223236f7685efb281982e537b9073d` 共 262 文件，仅增加 `aps_pressure_suffix_bound.py`、`aps_pressure_suffix_overlay.py`，并修改 `aps_candidate_repair.verify_packet` 的精确 schema 路由；其余父包文件未变。构造报告 SHA `a5191956b46d4ffa925b24e723c37ae43ede3f81384e231611100d494aa46d1f`。该包未激活，native 来源 capsule 兼容性尚未验证。

真实暂存报告 `aps-vp-pressure-staging-f11b88a6d0a42dfa3216fb4c741680f8523a3041af55dd4d43ac41206cae372b.json` 证明完整 context-4 sheet 中 8 个已正确审核案例逐字保持不变，1 个变化案例需新审。暂存 packet 为 `51b0884987eb4341084de21649f0b6fd44cf3438fabe1c788d84a2437cca1919`，repair capsule 为 `963f94f222fcd595b6eb10959394b645606ee088e563c6cf2783c5305fd40c61`。新审核计划只有 1 次请求，原文 11,398 字符，输入保守上界 29,831，输出上界 12,000，最大预算占用 $0.013457750。新 job `daa73e88df787f7d048a2176c1fcbb6442698eb6e27a0a9afc4e9182b766868b` 尚未调用；这些数值是计划，不是新增账单或新审核结论。

前后 protected-state fingerprint 和缓存日志完全一致，生产 current、队列、审核指针、计时和 3,516 条账本均未改动，本地仍 200 个原包。后续先做候选运行包的真实 native 来源兼容验证，再建立绑定当前 500 篇/3,516 条费用及此次精确暂存身份的新受限应用入口。旧一次性恢复事务不可重跑，通用 apply_plan 不支持此次叠加与 composite/2；不能直接套用。只有新来源审核、其他质量问题及覆盖检查完成后，才能继续扩批和测量完整吞吐。

### 2026-12-07 12:51 UTC+8：压力候选 native 来源兼容完成

新增 `aps_ner_pressure_source_compatibility.py` 使用当前 1ac / 3,516 settled / 500 篇基线，在同一父 controller lock 和原 resource guard 下进行离线来源回放。它不运行硬编码旧 ce79 状态的原 check 入口，也不修改冻结包或现有暂存报告。两批所需原包须已在本地，前后核对完整生产 fingerprint 与缓存日志。

第一阶段真实报告 `aps-pressure-native-source-compatibility-470e2f4b26f8d7905131aad5130b9d330314438d7000fc8c99bbbc2584b329a6.json`：1ac 与 d4 的 Ta 原文、图像、已接受 handoff 和 private staging 均重放为 `abca9554faa9dfcb7476d191fb64c82c979205559b59e01cdc29340bedf42dbe`，各 76 个已加载 ingestion 文件全部匹配各自 manifest。VP 父 packet 回放语义均为 `f81e22a5f7ef75e69e186efe32697b6fcf0cdaafca0ed07e2b366c8a67221847`；新叠加 packet 为 `c5633699e20d1f113240d47667d72a2018d53f7da3b74aee1f8462aee3a01701`，完整 r3 候选与 f11b88a6 暂存完全一致，分别校验 70 / 77 个加载文件。这个来源证明形成后，才把 d4 与原独立 worker `fb24b5927c9499185b1c6a5047a909bfa6a5f033b3635ed03f5af756c05da24e` 加入明确允许配对。

第二阶段报告 `aps-pressure-native-source-compatibility-7a26287bb38efe45c04e16e3255124b7eceea41fb8b126b5541a25e56032e6a0.json` 绑定第一阶段证明及未改变的生产状态，重新启动两个真实独立 source worker，两个运行包的 fresh native capsule 均通过完整校验。未加载或续期旧 capsule，未保存可转交 capsule；报告不能替代真实写入前 900 秒内的正式 verify_staging。

兼容辅助器最初直接序列化 verify_packet 返回的 Path 对象导致离线检查退出；已改为明确的归档相对路径和完整 compilation 身份，并增加路径/内容测试。失败记录保留在 `aps-pressure-native-source-check-20261207.log.stderr`，没有模型请求或生产更改。原 common child 现在保留最多 256 KiB、0600 权限的私有错误诊断，避免丢失真实失败原因。

修正后的来源阶段：9 项测试通过，worker 124.26 秒，平均 CPU 0.598 核，峰值 RSS 313.02 MiB。加入明确配对后的 capsule 阶段：47 项纯测试通过、5 项 owned SQL 测试未运行，worker 107.43 秒，平均 CPU 0.597 核，峰值 RSS 313.30 MiB。两个成功 worker 均无 emergency hold；日志分别为 `aps-pressure-native-source-check-fixed-20261207.log` 与 `aps-pressure-native-capsule-check-20261207.log`，各自附资源回执。

生产 current、控制、队列、所有原审核、隔离、旧 400 repair、原 500 计时起点、费用和缓存日志均未改变。两份成功报告的 before-state SHA 都是 `33ceda6071a97374307f3b49697b4d392cff8eba35e59f59dfc2c31d8929be21`。下一步只准备新的有限事务：精确应用压力叠加并为新 job `daa73e88df787f7d048a2176c1fcbb6442698eb6e27a0a9afc4e9182b766868b` 重新核预算、资源和未尝试状态，保留 8 个复用案例和全部原负面。此次兼容完成不等于新科学验收、数据库入库、发布或完整吞吐达标。

### 2026-12-07 13:09 UTC+8：VP 压力应用与单案例审核成功

新增 `aps_ner_pressure_audit_transaction.py` 绑定原 f11b88a6 暂存、470e2f4b 来源回放、7a26287b fresh capsule 兼容证明，以及 1ac / 500 篇 / 3,516 条账本基线。计划和执行前均真实重建完整 context-4、sample_limit=None 的 sheet，验证原 8 个案例和 1 个变化案例、旧负面、精确 request/chunk/job 身份、key-03、每日 $40 / 阶段 $25 / 永久 $400、两端空间、原包上限及孤立 attempt。实际预留和结算继续使用冻结预算模块的原子准入。模型请求无自动重试，固定 stage 目录只允许一个 intent，部分失败会 held，不会通过新时间戳重开一次操作。

37 项纯测试覆盖当前基线漂移、旧费用更改、新请求增多、错误来源范围、队列非 packet 字段变更、每个有副作用阶段中断后不重复、以及真实单次 dispatch 和升档计数。准备阶段 59.44 秒，平均 CPU 0.595 核、峰值 RSS 196.11 MiB，未调用模型。计划 `aps-pressure-audit-plan-73b610851f10edfb806f1b2ccd50621332e39fb4c82aef4ac7ed18aab5ab1a80.json`，程序 SHA `53d245ad6c967f0c20c8562f733b9841a787a46d6ede5c0bed5ac0ec82cb45e6`。

执行前再次核对完整计划，再按顺序留下 intent / activated / applied / complete。事务目录是 `state/campaign/pressure-audit-transactions/f11b88a6d0a42dfa3216fb4c741680f8523a3041af55dd4d43ac41206cae372b`。生产 current 仅切换符号链接到 d4，原冻结包未重写；ordinal 415 仅 packet_path 从 46836cc8... 改到 51b08849...。新增 `state/campaign/pressure-repair-current/<VP batch>.json`，旧 `staged-repair-current` 方法修复及全局旧 400 repair 不变。

唯一真实请求 job `daa73e88df787f7d048a2176c1fcbb6442698eb6e27a0a9afc4e9182b766868b` 已调用并 settled，HTTP 200 / 14.73 秒，新增理论费用 **1,970,550 纳美元 = $0.001970550**，低于保守预留 $0.013457750。原 3,516 行逐字段哈希不变，新增仅此 job。原 source-input、request 与 chunk 身份完全符合先前暂存，不能再把该 job 当成未调用。

新完整 sheet `ab99c899dcfc969abe048fbb2bebb066317669cf4236447e097dcdd20836783d`，decision `af465b2eb8c46e6d625414fe6ec4fa1fc0a337f7e48795d1806eb62cca215ede`，composite/2 的 9/9 correct 已从真实来源和已结算返回再次重放。私有 handoff 为 `imports/reviewed-handoffs/3c8ee243181b66439dfa6d7ebb6312e2fae489034b4b11415e0120075f2e1f9b.json`。旧 8/9 sheet/decision/response 保留，不改写历史负面。

执行报告 `aps-pressure-audit-execution-73b610851f10edfb806f1b2ccd50621332e39fb4c82aef4ac7ed18aab5ab1a80.json`，报告语义 SHA `afefb7cdd3e752059655869a232215465894878833410d22ccd40389cf60d46e`。执行 worker 171.67 秒，平均 CPU 0.595 核、峰值 RSS 212.05 MiB、CPU throttle 50 秒，无 emergency hold。日志 `aps-pressure-audit-execute-20261207.log` SHA `a3a0b365644348e362f5930453c2759e5f0d21ed15511d80745251ea70dd8a62`；准备日志 SHA `55c0416a9f872689270c22d8e77c774c8dcf7bd041f5b3be73a76f3d4a4ec4c1`；各自附 `.log.resources.json`。

结束后 controller lock 已释放。旧 400 证明、原 500 计时起点、其他 28,306 个队列行、全部未选审核和缓存日志保持不变；原包仍 200、预取 20，没有原包传输或删除。其他批次维持 75%、87.5%、3/3 已通过及一篇 no-eligible；不完整批仍有 6 个未完成案例，原 foreign-anchor 失败不重试。整体科学验收、覆盖诊断、native 数据库入库与发布仍未完成，因此完整吞吐仍为空值。

下一项源限定词核实选定 DOI `10.1103/clbr-64nf` / ordinal 481 / batch 532b06b6... 的 r3，现有负面 row `db67c5b5e3e3be8e0bb1a7fa1323e545d77921689b233588be24fbce1448ec75`、candidate `fc0840f4aa6a677fad90fa33b6cec69085724d04183d5c81fbc9e7ec516e9782`。来源审核指出 `around 28.0 GPa` 被编码为 exact/non-approximate；应先重放原文、付费范围与整条候选，再考虑单独有证据的近似限定修复。该批 KV3Sb5 归属 indeterminate 仍保留，不能通过改枚举或删除负面抬高通过率。

### 2026-12-07：近似压力原文核实与离线编译提案完成

`aps_ner_around_pressure_preview.py` 在已激活的 d4 / 500 篇 / 3,517 settled 基线上，完整重放该批原审核和原包，并重新解析 `10.1103/clbr-64nf` 的 XML。原 `main:b00016` 的 `[892, 907)` 确为 `around 28.0 GPa`，quote SHA 为 `31a8a754bb71fa40278f1e33ae2c01813e9d727fc79288111994590def88bba8`。同块 `[822, 981)` 的原句明确区分 Tc 约 5.1 K / 约 28.0 GPa 的极大值与 Tc 约 3.5 K / 约 34.4 GPa 的极小值。原包、member、bundle、原付费 scope、provider 返回、原 Fact 和完整候选编译均重新核对；这不是仅引用审核模型的理由。

原 Fact 的压力值是 28.0、raw 为 `28.0 GPa`、approximate=false，而 pressure_statement 已保留 `around 28.0 GPa`。新增未安装的 `aps_pressure_approximation.py` 提案只将 pressure.raw 改为原文完整短语、approximate 改为 true。relation=exact 在现有 schema 中仍表示单值结构，近似性质由 approximate=true 明确表达；不增加上下界或误差棒，不改 Tc、方法、判据、样品、归属和原 evidence。

真实离线编译证明现行解析器已支持此表达，无须全局放宽 parser。保留原短语却遗漏 approximate 标志时，解析器能正确给出 `approximation_marker_lost`。新 r3 提案候选 SHA 为 `062ec44790b033f36030edf57c8871245dba442ba584b317453115596d363fc3`；除压力 raw/approximate 和派生 source_result 身份外，与原候选逐字段一致，同窗 r1/r2/r4/r5 全部保持原哈希。完整旧 sheet 的 16 个案例再次回放为 14 correct / 1 incorrect / 1 indeterminate，0 fresh；另外 15 个完整案例哈希保留。这个旧 sheet 重放不是新修复 sheet 的 15+1 暂存证明，KV3Sb5 的 indeterminate 和本行旧 incorrect 均未改写。

34 项纯测试通过，覆盖数值/单位错配、所有权、区间/不等式/误差、限定语缺失、重复位置、否定和 Unicode 空白。首轮检查遇到辅助器返回 dict 却被当作 JSON 文本的类型错误；修正为明确 canonical 序列化后，实际来源回放成功，初次日志保留。无模型请求或生产副作用。成功 worker 用时 15.49 秒，平均 CPU 0.580 核、峰值 RSS 188.80 MiB、throttle 4 秒，无 emergency hold；父 controller lock 已释放。

私有报告 `aps-around-pressure-source-proposal-78ce60c2fe216374d0c5adfde6790f8ac90d7a4f084c08a553896ed1ca2e49cf.json`，成功日志 `aps-around-pressure-preview-check-fixed-20261207.log` SHA `26dd2eb1b35b26b893f0ec21a33fc90e87fc41627325860bce00e87ec08348ec`，附 `.log.resources.json`。前后 protected-state SHA 均为 `8f4b14ea8db37a12aaf908e10ce4c7817fae0623b511c5493e3ab4b26ac6a29e`，缓存日志不变；来源回放阶段额外拒绝网络连接与子进程。零新增 API/费用、零原包传输/删除、零 SQL 入库或发布。

本轮没有注册修复、替换 packet、激活新包或产生新科学判定。下一组件是保留原 provider Fact 和负面身份的独立近似限定修复及真实暂存，证明新 sheet 的 15 个未变案例（含 1 个 indeterminate）与 1 个新审案例的完整分区；不能复用 VP 的一次性事务或其“8 个全正确”断言。之后再验证新运行包的来源兼容性及新请求准入。生产仍是 d4、500 篇、累计 $5.135566625、整体来源审核未完，完整链路吞吐仍为空值。

### 2026-12-07：近似压力的独立修复与真实 15+1 暂存通过

新增 `aps_pressure_approximation_overlay.py` 使用独立 schema `aps-pressure-approximation-overlay-capsule/1`，仅接受没有旧 repair/addition 的原始 paid packet。每次验证都重新核对原包 XML、bundle、付费 scope、provider 返回及原候选完整编译，并绑定真实 finalized incorrect；原始 provider Fact 身份保留，修订 Fact、近似限定词 witness 和新候选拥有独立证明。原图只有 pressure.raw/approximate 改动，新增独立修复来源记录；其他字段及同窗候选逐字段不变。不使用 VP 下界规则或旧通用 presentation/BOUND_POLICY。

候选包 `387017535042ce7d49afbccdb1688350caabb90ae22cdb51e9e4e788049fc939` 有 264 个文件，以当前 d4 为父包，仅新增 approximation/proposal 与 approximation/overlay 两个模块、为 `aps_candidate_repair.verify_packet` 增加精确 schema 路由；VP 路由及其实现保留。候选构造报告为 `aps-around-overlay-candidate-fe3c0c4cb5fbcd32d53b9445ae792e61fac3842e393cd0ca2f907d234983f8ad.json`。候选尚未激活，native 来源兼容性尚未验证。

真实暂存报告 `aps-around-pressure-staging-59bf4236b4f4b2b66c4a254595d2fde4f304d3ea224f8263f5ae879ad3b541b6.json` 绑定 batch 532b06b6... 的实际 19 篇队列（ordinal 480–498），没有假设为 20 篇。新 packet `82e5ed097de0d48ac78c31c9b137fd9969f2e8d47e60facd2ccab628ce24e1a6`，capsule `a8355491aeba80002874e19e3c11e4a383e6f6cc8d573bdde984159bb262cd7a`，新 r3 候选 `49f4364633b13fed1ec6021d9b30a804a28d290dd9c086722948fc4a318402c4`。原 packet 5b0cee2d... 仍是生产队列选择。

完整 context-4、sample_limit=None 的新 sheet 为 `adc9158a3413d71c0b63e636847031ce83b6e2919ed1036c05a823490614402f`：16 个 eligible 审核案例，15 个未变案例精确复用（14 correct + 1 indeterminate），仅修正的 r3 待新审。KV3Sb5 的 indeterminate 判定、全部原锚点和独立 retained-quarantine 记录保持；复用不等于改判正确。15 个未变 source case 与上一轮提案记录的完整哈希完全一致。新 case row 为 `040305d3d5a213f2b31c437773cea957999cf5a3e686a0fa19d21846e7f0a828`。

新审核计划仅一请求：job `27a61cdc51804d1d40c6d9fb22e7f18d3e83ff5066f634f88429785cdc29a623`，request SHA `2f7fe52f615195fcc54cf0105fa2a24716a40adbc2c8f8dd08caa83543eacf45`，chunk SHA `99179af3dad9aa60c6b03fdd9dec341828023f5546a029c6735818c1e5baf7a7`；原文 9,009 字符，输入保守上界 22,133，输出上界 12,000，最大预算占用 **$0.011533250**。该请求尚未调用、尚未预留/结算，不是新增费用或来源审核结论；暂存报告仍明确 dispatch_authorized=false。

42 项检查通过，覆盖压力以外字段、旧 provider 身份、错误单位/端点/误差/不等式、条件归属、原包路径越界、未知路由、VP 路由保留、重新哈希后的 capsule 篡改、原候选文件更改和 14 correct + 1 indeterminate 的复用分区。受监督的构造、测试及真实暂存用时 68.14 秒，平均 CPU 0.596 核、峰值 RSS 276.31 MiB、throttle 18 秒，无 emergency hold。日志 `aps-around-pressure-stage-check-20261207.log` SHA `1633bd1788ce59fc75f8bd966b9848dbe60722cf0decc14471258536684a352d`，附资源回执；父 controller lock 已释放。

前后 protected-state SHA 均为 `8f4b14ea8db37a12aaf908e10ce4c7817fae0623b511c5493e3ab4b26ac6a29e`，缓存日志不变；current 仍 d4、500 篇、3,517 settled、累计 $5.135566625。零 API、新增费用、原包传输/删除或数据库发布。下一步先对 d4 与新 387017 候选进行真实 native 来源兼容验证，包含已接受 Ta/VP 来源语义和新近似修复 replay，再建立绑定本次暂存的新受限应用/审核入口；不能重跑 VP 事务，也不能仅改版本 pin 就认可新包。

### 2026-12-07：近似压力候选的真实 native 来源兼容通过

`aps_ner_around_source_compatibility.py` 使用当前 d4 / 3,517 settled / 500 篇基线，分别启动 d4 与 387017 候选的隔离来源 worker。先核实所需 Ta、VP、clbr 批次原包均已保留于本地，再重放真实 XML、原图像、已接受 handoff、原 paid compilation 与新近似 overlay；没有调用旧的 1ac / 3,516 检查入口。

来源阶段报告 `aps-around-native-source-compatibility-e27d8063b94c56fc9e08d63004299f6028aefda26bf133c63a2ed3528e41113d.json`：两个运行包的 Ta 原文/图像/两条 native 来源语义均为 `abca9554faa9dfcb7476d191fb64c82c979205559b59e01cdc29340bedf42dbe`，各 76 个已加载来源文件均匹配 manifest。当前 VP 9/9 已接受 handoff `3c8ee243...` 完整回放不变，已激活压力 packet 51b08849... 的语义均为 `c5633699e20d1f113240d47667d72a2018d53f7da3b74aee1f8462aee3a01701`。clbr 原始 plain packet 语义均为 `3a609b51c9dd1147ad5411f56fbe9401d2cfccfb3025e62945c5dc799a9fa3db`，候选下新 overlay packet 语义为 `904a54fa56c4ad232937ba0a053d7b50c7369686b8f22d9c9f76f446121096ee`，其 r3 候选与 59bf 暂存完全一致；两个来源子 worker 分别核对 77 / 79 个已加载文件。

上述真实来源证明通过后，`materials_aps_source_capsule.py` 才增加 387017 与原独立 worker `fb24b5927c9499185b1c6a5047a909bfa6a5f033b3635ed03f5af756c05da24e` 的明确配对，原 ce79/1ac/d4 配对保留。随后再次启动两个独立 worker，新鲜 capsule 均完成 build/validate 往返校验。第二阶段报告 `aps-around-native-source-compatibility-4e258ce03405be7837640c676b5a80dd9f4f1e48857454b0d4e7fd704fea01a2.json` 绑定第一阶段证明及相同 protected-state；未续期旧 capsule，未保存可转交 capsule，不替代真正 SQL 写入前 900 秒内的正式验证。

22 项兼容来源/范围检查通过；增加第四个明确配对后，62 项 capsule 身份、来源、时效及范围检查通过，5 项 owned SQL 测试未运行。来源阶段 worker 166.60 秒，平均 CPU 0.598 核、峰值 RSS 313.08 MiB；capsule 阶段 111.98 秒、0.597 核、312.98 MiB。均无 emergency hold，父 controller lock 已释放。日志分别为 `aps-around-native-source-check-20261207.log`（SHA `6f3dee4269977fc333d517844d8469dafd3a684ee733b22a92cc332ba5bdb799`）与 `aps-around-native-capsule-check-20261207.log`（SHA `b2da8b7ceab3ac937ad485ccae76b9897526564d9c6ee71a451c5003f609a1fa`），各附资源回执。

两阶段保护状态 SHA 均为 `8f4b14ea8db37a12aaf908e10ce4c7817fae0623b511c5493e3ab4b26ac6a29e`，缓存记录不变。current 仍 d4，387017 尚未激活；ordinal 481 仍选择原 packet，费用仍 $5.135566625，零 API、SQL、原包传输/删除。原 59bf 暂存报告的 native_compatibility_verified=false 保留其生成时的历史事实，新的两份证明独立记录此次完成。下一步是绑定该暂存和两份兼容证明的新受限应用/审核事务：只允许 job 27a61cdc... 的一个变化案例，保留 14 correct + 1 indeterminate 的复用及全部旧负面，执行前重新核预算、资源、孤立 attempt 和精确请求身份。兼容通过仍不构成新科学判定、全链路验收或上线。

### 2026-12-07：近似压力修复已应用，限定新审通过

新增独立 `aps_ner_around_audit_transaction.py`，绑定 59bf 暂存、e27d 原始来源证明、4e258 fresh capsule 证明和 d4 / 3,517 settled / 500 篇基线。原 VP 事务及旧恢复入口没有重跑或改写。准备和执行前分别重新构建完整 context-4、sample_limit=None 的 sheet，核对原包、原付费范围、完整候选、新请求身份、所有旧账本字段、孤立 attempt、key-03、预算、资源及两端剩余空间。15 个精确复用案例包含 14 correct 和 1 indeterminate；新结果允许真实 correct / incorrect / indeterminate，不预设通过。

59 项纯检查通过，覆盖单次 intent、任一步骤中断后 held 而不自动重试、只修改一个 queue packet、精确新增费用、真实升档计数、原 indeterminate 的判定/理由/锚点保全，以及预算和截止日期不重置。准备 worker 50.52 秒、平均 CPU 0.594 核、峰值 RSS 207.11 MiB，无 API 调用。计划 `aps-around-audit-plan-6b29308d8c5e83be1a738389d27f6e2f75f353160bb1f0a4f4cc59dc920b5474.json`，事务程序 SHA `fca32449102c5ad93a4194704210fcfd8ece21fe681ce265bcf3ace18ea5a229`。

真实执行完成 intent / activated / applied / complete，固定目录为 `state/campaign/around-audit-transactions/59bf4236b4f4b2b66c4a254595d2fde4f304d3ea224f8263f5ae879ad3b541b6`。该入口已完成，不能再次 prepare/execute。current 已切换到 `387017535042ce7d49afbccdb1688350caabb90ae22cdb51e9e4e788049fc939`；原 d4 和其他冻结包保留。ordinal 481 只将 packet_path 从 5b0cee2d... 改为 `82e5ed097de0d48ac78c31c9b137fd9969f2e8d47e60facd2ccab628ce24e1a6`，其余 28,306 行不变。新增独立 around-repair-current 指针，原 VP、方法修复、旧 400 证明及历史事务均保留。

唯一新 job `27a61cdc51804d1d40c6d9fb22e7f18d3e83ff5066f634f88429785cdc29a623` 已真实调用并 settled，HTTP 200 / 9.10 秒，request SHA `2f7fe52f615195fcc54cf0105fa2a24716a40adbc2c8f8dd08caa83543eacf45`，response SHA `fe071cc9f5d3a35f8051f0851ba2415d2b4d6cc84fa5f87c52914bffb9865636`。新增理论费用 **$0.001393175**，低于预留上界 $0.011533250。账本现在 **3,518 条全部 settled，累计 $5.136959800**；旧 3,517 行逐字段哈希不变，无 unknown/provider/campaign hold。不得重新调用本 job 或为同一来源输入更换 policy 重付。

新 r3 判定 correct，该批完整 16 个案例从 14 correct / 1 incorrect / 1 indeterminate 提升为 **15 correct / 0 incorrect / 1 indeterminate，93.75%**，通过本批候选来源审核。sheet `adc9158a3413d71c0b63e636847031ce83b6e2919ed1036c05a823490614402f`，decision `d6845137471cc75edf4e85317834e231a7e37592784b5c2139b053377392f855`，private handoff `301cfcd1660de99b4778c58b4ec8d162d60d8954cde9baebb2050106ad080335`。KV3Sb5 的原 indeterminate 及 retained quarantine、全部 15 个旧判定和原 clbr incorrect 历史证据均保留。这不是全文 recall、独立专家 Gold 或全批数据全部正确。

执行报告 `aps-around-audit-execution-6b29308d8c5e83be1a738389d27f6e2f75f353160bb1f0a4f4cc59dc920b5474.json`，语义 SHA `8d48426f8d9f5abc55246cb6894922e0a18780c72773be7892a54852ae244056`。执行 worker 109.82 秒、平均 CPU 0.597 核、峰值 RSS 219.11 MiB、throttle 28 秒，无 emergency hold。准备日志 SHA `048b3b92cd0ac95a5055edbbe023d43c2b1d0a492f7fa7798f8557848cde7352`；执行日志 SHA `34c247df3e1ac393a23d16bb16e4d4b157dece7f092f92af0626ae2e56d6b8db`，分别为 `aps-around-audit-prepare-20261207.log` / `aps-around-audit-execute-20261207.log`，各附资源回执。worker 已退出，父 controller lock 已释放。

本轮无原包传输、删除或网站 SQL 写入。缓存日志、全部未选审核、控制预算和原 100 篇计时起点保持不变。500 篇抽取、20 篇预取及 27,787 pending 不变；整体仍为 awaiting_incomplete_source_resolution，来源审核未全部完成、完整吞吐为空、未上线。其余 75% 批次、53b 的 6 个未完成案例和覆盖门槛仍待处理。下一具体组件先回原始来源核实 bgbf-b39l r2 的 criterion_raw：不能把 Tc 数值陈述当作实验判据，也不能仅采信审核理由后改字段。

### 2026-12-07：判据原文核实完成，发现同篇两条数值陈述需修正

在当前 387017 / 3,518 settled / 500 篇基线下，先通过独立受监督检查重新解析 `10.1103/bgbf-b39l` 的原始归档 XML，核对原 paid scope、provider Fact、完整候选编译和旧审核。检查报告 `aps-criterion-source-inspection-6a3f0e583241d8a5f5b04c3688c273ded475f95c188e8138777872d1aa804539.json`。该主文共有 30 个原始块、21,073 字符，全部位于同一已付费阅读范围。此次没有读取补充材料，也不声称主文之外完全没有判据。

r2 原文 `main:b00013 [1351,1410)` 只报告 S1NbN 的 Tc 为 11.2 K，没有定义测量判据，quote SHA `fc003cb6e1ba8ebd75c439eebb2344dce34ef6819558ba70cd075b30d129681c`。同一论文的 r1 也有相同字段问题：`main:b00010 [586,682)` 只报告零场 Tc 为 7.6 K，却被放入 criterion_raw，quote SHA `938d1269b794e647c8b688f0782e58fa7c9c41deccbbdf6cff55c28eee3d2382`。原审核把 r1 判为 correct、r2 判为 incorrect；两份原判定完整保留。本次没有改写旧 correct，但后续修改 r1 的来源输入后也必须新审，不能继续将其视为未变案例复用。

主文确有 midpoint 定义，位于 `main:b00010 [940,1041)`，但它明确修饰 **Hc2**，不能移作两条 Tc 的判据，quote SHA `96cee8532be4786423e0369a7c464820bf650116b27a3810bd58f24cbc0143ba`。r1 的零场原句仍保留在原证据和 measurement_context_raw 中；r2 的样品、厚度、基底、电阻方法及 Tc 证据也均保留。

新增 opt-in 提案模块 `aps_tc_value_not_criterion.py`，只识别两种完整数值陈述，核对原数值/单位、measured 来源、unspecified 分类、同一原文位置和命名样品。只把错误的 criterion_raw 改为 null，保持 criterion=unspecified，不填 onset、midpoint、zero resistance，不改 Tc、条件、方法、样品、limitations 或 evidence。它没有注册到生产修复路由，也不修改全局解析器。

`aps_ner_criterion_source_preview.py` 对两个修订 Fact 分别用现行编译器真实编译，证明完整候选除 criterion_raw 和派生 Fact 身份外逐字段不变。提案候选 r1 为 `3a302d5c29447e0cd104108f12a90f7d88db4fe97c95f75192190e89732ecff1`，r2 为 `5fa8e5bfd830f4f3d23717592a3509e426da23ffc12b13e096ec55c43086b81f`。这只是临时编译身份，不是新 repair capsule 或替换后的生产 packet。原 8 个案例仍回放为 6 correct / 1 incorrect / 1 indeterminate；未来修复范围是 **2 个变化案例 + 6 个未变案例（5 correct + 1 indeterminate）**，尚未构造实际新 sheet 或新请求。

因此，即使两条修复均新审 correct，该批最多也只有 **7/8=87.5%**，仍低于现行 90% 门槛。`b5h4-ppdf` 的 NbN 13 K 归属不确定必须保留，不能删掉该案例提高通过率。下一步先核实这条归属的真实来源，再安排合并后的修复暂存与审核，避免把判据修复误称为该批已经通过。

36 项纯边界检查通过（2.32 秒），覆盖真实判据、Hc2、误差/区间/近似、其他数值、来源/样品错误、原文缺失/歧义/否定和重复位置。首轮仅因未使用 import 被 lint 阻止；第二轮纯测试通过，但实际回放发现 r1 的命名样品在 measurement_context_raw，未包含于三个直接 provider quotes。已改为调用原编译器已有的 optional-literal binding，在原 paid scope 内精确恢复同一 `[432,682)` 原文；没有放宽匹配。两轮失败日志保留，不涉及 API 或生产变化。修正后真实回放成功，无改动的 36 项纯测试未重复运行。

最终报告 `aps-tc-value-criterion-source-proposal-734ff289577ef272ae96f3c65bf9027d483b336c3cb54b831c6d9f8fcee7d6e6.json`，模块 SHA `06602a32b203b9b5fbe9572de455f0f0ae0f5cf47f07428a6a6cb421601ea444`，paid scope SHA `a3eed9e2fde41799510074c4e627d148449df34cfa933398e28a87a145ac81e7`。成功 worker 13.13 秒、平均 CPU 0.577 核、峰值 RSS 191.14 MiB，无 emergency hold。日志 `aps-criterion-source-preview-context-20261207.log` SHA `1632e900575fac3a1cd6ffdc57654fcd845ddbcef4b4458f8f39a19909a37042`，附资源回执。

前后 protected-state SHA 均为 `b581f02eaf98fb05e3b988200d8ab16d8a70f10f3118f679fdd888043b958399`，缓存日志不变，父 controller lock 已释放。零新 API/费用、零原包传输/删除、零队列或审核更新、零 SQL/上线。生产仍为 387017、500 篇、累计 $5.136959800；此次源核实和提案不代表新增科学审核通过或完整吞吐提升。


### 2026-12-07：NbN 主文归属核实完成，补充材料目录返回 401

`10.1103/b5h4-ppdf` 的原包回放报告为 `aps-nbn-ownership-source-inspection-14b301647112592a4e2f540f53d7f574526789ada0594a9bc1c23bedb839a937.json`。原归档 XML、paid scope、provider Fact 和完整编译一致。现已查看全部 26 个主文解析块（21,178 字符）；NbN 仅出现在 `main:b00020` 的既往实验比较和 `main:b00022` 的本论文比较实验叙述。后者确实报告 NbN 样品 Tc=13 K，但没有增加 Tc 本身由本文测定的证据。原 observed 候选与 indeterminate 判定保留；measured 到 observed 的映射不是转换错误。此处的查看范围不涵盖原图像、补充材料或全文召回。

新的受监督零 API 检查直接从 SHA 验证后的原 XML 提取参考文献 24：`http://link.aps.org/supplemental/10.1103/b5h4-ppdf`，说明补充材料包含样品、实验设置、数据处理和附加数据。主文指定比较实验见 SM Fig. S17。报告 `aps-nbn-supplement-reference-inspection-61028453ecf266f0d602946cf52053b0db4584f10d11c0916758a14099aaaa87.json` 同时绑定原 XML、BagIt 和元数据。原 BagIt 没有 SI 文件，元数据亦未提供 SI 内容。worker 6.12 秒，平均 CPU 0.394 核，峰值 RSS 152.78 MiB，无 emergency hold。

复用已部署且经哈希及依赖验证的 VPS 独立 helper `9973e36cd25f2a7657b72fcffa4fd440ebe8955bbaa18c55a4abd27ff5470982`，首次网络请求仍由白名单 VPS 以 `sclib-apscap` 身份执行，复核两端授权与 VPS 64 GiB、Mac 100 GiB 空间底线，不修改主采集器。最初适配脚本使用不存在的 parent `object_sha256` 键，在任何来源 HTTP 请求之前退出；已按真实 capture schema 修正为 `sha256`，失败脚本、意图和日志完整保留。

修正后到达真实 APS 补充入口。保留的响应链为原链接 302、同 DOI 正文页面 200、补充材料 JSON 目录 401。组件报告为 `http_hold_no_retry`，没有成功的 assets 报告，没有取得或回传 SI PDF。随后仅通过 SSH 读取 VPS 已保留的 landing/components/response 记录，未再次请求 APS。诊断报告 `aps-nbn-supplement-retained-diagnostic-25a4c88ae8b0362bf845ccf8c5a1991bdd1dd80905d0681235ce4dbe8d7ff587.json`；这是出版商补充目录的访问失败，不能解释为 OpenAI key 额度不足，也不能改路径、伪造身份或重复请求绕过。

私有执行辅助器和日志分别为 `aps-nbn-supplement-source-capture-20261207.py/.log`、`aps-nbn-supplement-source-capture-fixed-20261207.py/.log`、`aps-nbn-supplement-retained-diagnostic-20261207.py` / `aps-nbn-supplement-diagnostic-20261207.log`，各有资源回执。真实捕获尝试 14.27 秒、平均 0.157 核、峰值 170.83 MiB；只读诊断 8.15 秒、0.340 核、172.80 MiB，均无 emergency hold，父锁已释放。VPS 保存所有响应和原件，没有删除动作。

前后保护状态仍为 `b581f02eaf98fb05e3b988200d8ab16d8a70f10f3118f679fdd888043b958399`，本地缓存日志保持不变。500 篇抽取、3,518 条 settled、累计 $5.136959800、200 个本地原包均未推进；零新模型调用、零 SQL 或上线。该篇 SI 后续需在访问条件发生真实变化后再处理；本轮不自动重试。独立的两条 Tc 数值误作判据修复仍可建立来源绑定 capsule，但不得对明知仍低于 90% 的批次盲目付费新审，也不得删去 NbN indeterminate 提高通过率。


### 2026-12-07：两条判据修复 capsule 与六加二离线审核暂存完成

新增 `aps_tc_value_criterion_overlay.py` 的 `aps-tc-value-criterion-overlay-capsule/1` 独立路由，完整重放原始 paid provider 输出、原包、原文范围、编译器和已终结的旧审核。r1 的原始模型判定确为 correct / accepted；由于整个批次未过门槛，批次评估才将行隔离。新 schema 分别保存 r1 的 correct / accepted 与 r2 的 incorrect / quarantined，不改写历史，也不借旧 correct 接受已改动的输入。两条结果只清除非判据的 criterion_raw；原始 provider Fact ID 保留，修订 Fact 和来源证明另有身份，Tc、测量条件、样品、方法、证据以及其余字段逐字段核对。

准备入口 `aps_ner_prepare_criterion_overlay_release.py` 生成候选冻结包 `e77d310f354697c2180dec45a73427598b1f476b87847bb11156b3b9e7c181c3`，共 266 文件，仅增加判据提案和 overlay 两个模块并增加明确 schema 路由；全局解析器不变。构造报告 `aps-tc-value-overlay-candidate-1c920621064c3a3bac027f6c40323490c861313dbf9a6b8d672ea6d8865a91d5.json`。该包未激活，原生产仍 387017，native 兼容未验证。

`aps_ner_criterion_overlay_stage.py` 在同一个真实来源范围构造 packet `75d346ce4e3759df499bc20465ec9fcc5f7dae9a0b3cc3461f3f0e75e783814a`、capsule `ed36ea77d64fbaa811c9eaaeeed4d8cc0e3b93ff10db93fa33d74d5b968f7b20` 并通过新路由重新回放。暂存完整 context-4 / sample_limit=None 的新 sheet `4a41069df33594ac16a1a9d00a85ac4191b388e141078072e0cb19e547e90370`，实际分区为 **2 个新案例 + 6 个原样复用案例（5 correct + 1 indeterminate）**。原 r2 的负面也作为 retained quarantine 保留。修订行身份为 `522a2ccac7e97238493d3624afbca4f963b9a723a2aecb750d080febfd2db7c6` 与 `b5ee98e2ab115761e1795da8103724ff66557b4f71c62d9aa82a0321dcd25f3d`；另外六个完整来源案例哈希与原提案一致。旧 correct 的 r1 没有被复用成新结论。

真实暂存报告 `aps-tc-value-criterion-staging-fb4c41f7e5d6a381985da2cac2a7d7796398a5fc5954f40c4a0f73b31de38ba5.json`，目录 `reports/criterion-staging/fb4c41f7e5d6a381985da2cac2a7d7796398a5fc5954f40c4a0f73b31de38ba5/` 保存新 sheet、source-audit-input、case-reuse-plan 和 fresh-input。即使两条新审均正确，仍最多 7/8=87.5%，所以 dispatch_authorized=false，没有定价/调用新的审核请求，没有激活或推进批次。

26 项新边界检查通过（3.11 秒），验证正确历史不被重写、错误来源不能重新绑定、两个变化案例均需新身份、保留 indeterminate 分母、精确原文空白及明确新路由。原 36 项提案测试没有无改动重跑。真实集成先后发现三个适配问题并保留失败日志：误将 r1 的行判定 accepted 与批次 quarantine 混同；从错误模块引用 `_reviewer`；将 provider 的普通空格与编译器恢复的原文 NBSP 作逐字比较。已分别按原历史、`aps_review._reviewer` 和精确 source_literal 绑定修正，没有放宽来源或科学门槛。失败候选 be5643 / e431df / d31b83 保留未激活，不重跑旧失败入口。

最终准备日志 `aps-criterion-overlay-prepare-literal-20261207.log`：8.31 秒、0.563 核、峰值 182.41 MiB。成功暂存日志 `aps-criterion-overlay-stage-literal-20261207.log`，SHA `e81159f6f96ac0c2735432c9f3d28af7ea16fd4a0cf491e5bc27b478b4c17434`：51.00 秒、0.588 核、峰值 196.50 MiB、throttle 18 秒，无 emergency hold，各附资源回执。父锁已释放；protected-state `b581f02eaf98fb05e3b988200d8ab16d8a70f10f3118f679fdd888043b958399` 与缓存日志不变，原 500 篇、3,518 settled、$5.136959800、200 个本地原包不变，零 API/SQL/原包传输/删除。下一步转向不完整批中 Ta2PdS6 的压力误差原文核实，不对当前仍无法过门槛的判据批盲目付费复审。

### 2026-12-07：Ta2PdS6 压力误差限定已保存，但未投影到原付费审核的核心字段

原包、paid scope、provider Fact、完整编译及不完整审核 inventory 的零 API 回放已完成，报告 `aps-relative-pressure-uncertainty-source-inspection-0f80beeb838d27f611b877d074dbf99c2f3c79854086357b4bd652c92d1628e2.json`。源为 DOI `10.1103/cbw7-hg35`，35 个主文块、22,399 字符，单 paid window 22,540 字符。全部七个原候选已检查；本次人工原文阅读没有覆盖全部 35 块、图像或 SI，不能解释为全文召回验收。

实验段 `main:b00010 [1035,1110)` 明确写明所有测量使用 5% applied-pressure error bars，原块 SHA `11f1c1fd1f71728f78014cf28013789d5a6b6c71c90d6db58e4f1cc3d8716a3f`，quote SHA `b307c070024ac8e83e22bdb797e4e3f673a3c64237ea98fdc4334a238fe73f31`。主文 b00015 支持 58.9 GPa 下零电阻 Tc=2.5 K，以及 130.0 GPa 下 onset=11.2 K、zero=8.5 K。r1–r4 的 provider Fact 和 compiled graph 的 limitations **已经保存**这条压力误差限定，原 evidence anchor 也存在；不能说原模型没有抽到 5%。r1 的压力是 gt 25.6 GPa，不能给它指派一个精确压力。r5/r6 是计算结果，r7 是引用结果，不套用实验误差。

新增 `aps_ner_relative_pressure_preview.py` 逐字重建并核对四个真实历史付费 request.json。r1/r2/r3 分别保留原 correct / incorrect / incorrect；r4 保留 foreign-anchor 返回及 retired 状态，不把退役解释为科学判定，也没有重试该 job。四份实际请求都包含原误差 source anchor，但 core_to_verify 缺少已保存的 limitations，且 pressure quantity 的 uncertainty 仍为 null。定位到冻结 `aps_review.py` 的 `_read_candidates` 投影缺口；源文件 SHA `80ea12d28d74bfc310d23310a5670c119c51130438052d5dd60545bb73f61b03`。这能证明信息未被展示为候选核心字段，不能独自推翻旧审核结论。

新增 opt-in 模块 `aps_relative_pressure_review.py`，policy `aps-retained-relative-pressure-review-proposal/1`，SHA `497510f1e1f117dc29d1542197c7602cc2187f44d07999c45e4777cce5c152f3`。它只在原 Fact、graph、来源锚点、paid passage、候选/行/案例身份均一致且已保留限定时，向审核视图增加 `reported_pressure_uncertainty` 和对应字段契约。明确保留 relative_percent=5、原文、原 range 与测量 pressure condition；不生成 ±2.945/±6.5 GPa，不给 Tc、计算压力、压力分布宽度或置信度添加误差。原 provider Fact、完整 graph、所有数量、原 row/candidate identity 均不改；四个案例的审核视图哈希已改变，旧 correct 也不能当新视图的审核结果复用。

实际四个投影视图保存在 `aps-relative-pressure-review-preview-edbc535dc9d528ae8d107a4c857bb594e299fa5389fd1e8e38f5945007758476.json`。原审核输入 SHA `6f5d17f34b8f16b37df4f2f14512b8b5b8499485ba8ebaf9ab6d4d8fbe0b2636`、inventory SHA `94d83deadb9a67a9aa0a7f643205e488bf18a4513a9955344a5489841759d40d` 保留。另 11 个案例原样保留；其中还包括未完成案例，**不是 11 个已审可复用案例**。四个新视图 r1/r2/r3/r4 的 SHA 分别为 `cdafbf33df94228506c8465bd1e121631fd2b402b9879d9ef3bd53e2953854a4`、`0c8faa98205bf35144eb883227b205c1f444e99728e4ec777d43d1239526d83f`、`184d1313652944d535e659e430de887fb7cd3485616fbc9018b62863ee5f0258`、`7ce5de13e5dd4fd10f6e56fcd64b168f2653acfefcf39fb1eb3794ec1b1bb994`。尚未构造新生产 sheet、capsule 或冻结发布，dispatch_authorized=false，native 兼容未验证，没有新审核或科学通过。

33 项边界测试通过（pytest 0.20 秒，guard worker 3.55 秒、平均 0.514 核、峰值 38.11 MiB），覆盖既有来源/身份、实验与计算/引用边界、gt 不等式、缺失/重复限定、越界 paid scope、错误 passage、伪造绝对误差及所有原字段不变。首次真实适配错误地按 block_id 读取 provider Quote，而真实 schema 使用 passage_id，在报告写入前失败；修正为原编译器的 one-based paid passage 映射，新增错误 passage 检查并重新验证受影响测试。失败日志 `aps-relative-pressure-review-preview-20261207.log` 保留，未发起 API。

最终成功日志 `aps-relative-pressure-review-preview-passages-20261207.log`，SHA `6c7dcee6669bcce9b1c1d1aa67f7af4197410e7feff609b89e01a85e8fcbc8f0`，10.35 秒、平均 0.570 核、峰值 144.69 MiB、throttle 4 秒、无 emergency hold；父锁已释放。protected-state 仍 `b581f02eaf98fb05e3b988200d8ab16d8a70f10f3118f679fdd888043b958399`，缓存日志不变；500 篇、3,518 settled、累计 $5.136959800 不变。下一组件是将这四个来源绑定投影纳入可回放的独立 capsule/明确路由，并针对 partial inventory 分开保留有效旧审核、退役返回和未完成案例。不能硬套 finalized-negative 接口或把这份预览直接作为调度授权。

### 2026-12-07：压力限定 capsule 和不完整审核分区已实际暂存

新增 `aps_relative_pressure_overlay.py`，schema `aps-relative-pressure-review-overlay-capsule/1`。它从原 BagIt、XML、paid scope、provider 输出及完整编译重放四个已保存的压力限定，并重新核对完整旧 partial inventory 的实际请求、响应、结算与退役证明。历史依据是不可变的 incomplete report，没有伪造 final decision，也没有调用 finalized-negative 修复接口。r1 的 correct、r2/r3 的 incorrect 和 r4 的整份退役返回分别保留；r4 返回中的 foreign anchor ID 以及同响应其他行均未删改。

四条候选仅增加独立 `relative_pressure_review_overlay` 证明，去除该证明后的完整编译与原编译逐字段相同。provider Fact 身份、graph、Tc、pressure quantity、误差 null、不等式及其他候选均保持原样。新增明确的 candidate_repair schema 路由以及只对该证明触发的 review core/contract 路由；全局数量解析器、其他来源视图不变。候选冻结包 `8de81769c37c3bbcd5a6cecd3753575757066dcc679ee75a6c719716622025ad` 共 266 个文件，准备报告 `aps-relative-pressure-overlay-candidate-35209e50958a74d81d4cd18b99591d6ca8edb1eed6f7828eead849fb46284d5d.json`。该包未激活，native 兼容尚未验证，生产仍 387017。

实际暂存报告 `aps-relative-pressure-overlay-staging-f1603ac333aa0859df7562cfa019f192c74ba01b5b42f1f1f92b379c7099dc16.json`。新 packet `5b42efd7c2951e5598f01a103041a0613d39707c9f3a40d54c09fd5a1e9a59a3`，capsule `2e4ba7c33a763eacdc55b53dda90ef9e8704f52698223bdd074af8a7c2a594ef`；原 packet97020be保留。完整 context-4 / sample_limit=None 新 sheet `4b67261a7a7abc7c01e7692ecb052233236849517b6191c8216b887099e06664` 仍有 98 行、15 个来源案例，输入 `74a06d567c875bf1e4c65a206b0d382f77341e54b73fce27891c16eb5439b8ef`。四条 candidate/row identity 均因独立证明改变，实际 case 除新 row ID 外与已验证的投影提案逐字段一致；其他 11 个 case 哈希不变。

`aps_ner_partial_case_partition.py` 将这 15 个案例明确分成 **6 个有效已审案例（5 correct + 1 indeterminate）、4 个视图改变案例、4 个从未调用案例，以及 1 个未改变但处于退役响应中的案例**。分区 SHA `7f4823f3919bd16dd53454dc22623a007f3deed59856ddb21df10c38ca95289d`，新 sheet、source input 和分区均保存在 `reports/relative-pressure-staging/f1603ac333aa0859df7562cfa019f192c74ba01b5b42f1f1f92b379c7099dc16/`。6 个有效历史只属于暂存分区，没有写成新生产审核决定；原负面和 indeterminate 未被排除分母。

需要特别保留的第 15 行是 DOI `10.1103/cbbg-r8ns`、LaNiGa2 约 1.98 K、r1，row `4e8dbf37ed2cd6b64d2228a5ed5f702913058e4564463d75b72429b908944e6b`。它与 Ta2PdS6 r4 同属原退役 job `a7ba74b4449aec346b588eb6a3ca392936a9a223c92ef79a76399c5cb4d538fe` 的两行响应。该行原 JSON 虽写 correct，但整个响应尚未通过原验证，不能把它当作已审 correct，也不能当作从未调用而重新付费。当前分区保持 `blocked_paid_cases`，没有调度。下一步应先零 API 核对它的原包、paid source 与完整原响应，评估能否建立独立、严格且保留所有失败历史的逐行验证证明；未验证前不提升结论、不重试原 job，不通过修改无关字段制造新请求。

32 项新增边界检查通过（pytest 0.79 秒；guard worker 6.11 秒、0.414 核、峰值 148.17 MiB），覆盖未完成历史身份、correct/incorrect/retired 区别、原 foreign ID 保留、未改变退役案例禁止复用/再付费、只换 row ID 禁止视为新问题、完整分母、相对误差显式路由及其他代码不变。原 33 项提案测试没有无改动重跑。实际 prepare 和 stage 均首次成功，无 API。准备 worker 6.12 秒、0.440 核、峰值 129.52 MiB；暂存 worker 40.77 秒、0.578 核、峰值 201.92 MiB、throttle 14 秒，无 emergency hold。成功 stage 日志 `aps-relative-pressure-overlay-stage-20261207.log` SHA `67e56e5ca5137373cc5f0fa23d4deb881778eebf80a77f2d81455ce4a6fa9bfb`，测试/准备/暂存各附资源回执，父锁已释放。

前后 protected-state 仍为 `b581f02eaf98fb05e3b988200d8ab16d8a70f10f3118f679fdd888043b958399`，缓存日志不变，500 篇、3,518 settled、$5.136959800、200 个本地原包保持。没有新模型请求、定价、费用、审核结论、队列推进、原包传输/删除、SQL 或上线；dispatch_authorized=false。新候选包和科学审核通过是不同状态，不能将这一离线组件计作完整链路吞吐提升。

### 2026-12-07：LaNiGa2 退役响应诊断及判据适用范围预览完成

对 `10.1103/cbbg-r8ns` 原始 BagIt/XML、两份原付费窗口、provider 输出、完整编译、连续覆盖和原 partial inventory 的离线检查已完成，报告 `aps-laniga-retired-source-inspection-c850ed2e8b2cd95e5764afbb34d8a1b20cca0eb7b6589f40f9e63619dd1665ce.json`。原来源含 64 块、27,390 字符，两个 paid window 分别为 24,680 / 2,900 字符；全部编译/覆盖已重放，但没有人工通读全部主文、图像或 SI，不能称全文召回已验收。原 retired job a7ba74 的完整 request 字节、HTTP 回执、原响应及失败集合均保留；原全响应解析器仍报 `aps_audit_verdict_not_source_bound`。

新增 `aps_retired_row_diagnostic.py` 对完整两行返回做严格结构与锚点诊断。Ta2PdS6 r4 引用的 foreign anchor `e388a6a2b65f63729f8e831c62109341ede7c7e795e019a74a302c426c754319` 实际属于 LaNiGa2 r1；La 行自己的 checked IDs 均在其原案例内。诊断保留每一条原记录、原负面、foreign ID 和整响应失败，不过滤坏行、不修写原返回，不生成新的模型成功回执；**局部绑定通过不构成科学通过或旧判定可复用**。所有行的 scientific_verdict_accepted / prior_verdict_reusable 均为 false，原退役状态及账本不改。

来源核实发现真正的审核范围缺口：原 r1 的常压约 1.98 K 审核只看到 b00031–b00035；b00046 在高压相图段明确规定 Tc 为正常态电阻的 90%，b00044 是高压相图图注，而 b00039 的另一条 90% 判据用于 Hc2。后三块均在原 extraction paid window0 内，却不在该行原审核上下文。不能把高压判据直接套到常压结果，也不能由旧局部上下文推断整篇没有判据。r1 的 approximate 1.98 K、explicit ambient、current (010) plane、unspecified/null criterion 以及全部 Fact、候选核心和原证据保持不变；同篇 r2 不改。

`aps_ner_laniga_retired_preview.py` 通过原运行包重新构建实际来源行，再仅追加 b00039、b00044、b00046 原块及中立的判据适用范围问题。真实预览首次成功，报告 `aps-laniga-retired-review-preview-dbb4981b6a5cfe05e5b8285b8ddc7bc7b66436d5a5068bb2eb42742cba53a73f.json`。原完整 case SHA `fae43bbd8c1a7a9de60da362f37f1436ab8517183410605f372d665ef4dc7c98`，新提案 case SHA `b79dc6a601af400c4859d1a2a60a001106c45448c4327233dfeb235c9858a891`，paid scope `3f5f25b70773b0295e7dd608f25c5e00e5df457a8353c6c898cc6765ba771fc4`。这些完整 case 与去重 chunk 内的紧凑 case 是不同表示，不混用其哈希。提案明确 candidate_fields_changed=false、applicability_resolved=false、dispatch_authorized=false；没有生成或调用新审核请求，没有接受原 correct。

30 项新增边界检查通过（pytest 0.19 秒；guard worker 6.11 秒、平均 0.495 核、峰值 139.44 MiB），覆盖完整返回不可删行/改失败集合、重复 JSON 字段、响应身份、foreign anchor 保全、候选不变和新增上下文必须在原 paid scope 内。真实预览 worker 14.26 秒、平均 0.515 核、峰值 162.89 MiB、throttle 4 秒，无 emergency hold；原来源检查 6.11 秒、0.539 核、152.11 MiB。父 controller lock 已释放。私有 helper 为 `reports/aps-laniga-retired-preview-run-20261207.py`，日志 `aps-laniga-retired-tests-20261207.log` SHA `28e402e5d8633193a2c7837f8d7263664ac142684d7d52873d5f01b31cfb674c`、`aps-laniga-retired-preview-20261207.log` SHA `cb1a366589bea0017b06d8bc324ea13080facc0352dbb352a1ad4a101f3191b0`，均附资源回执。来源检查日志 SHA `c8bda7c8629e760578ad27c09f94b3c0cde4534e4760f8ee08d88cc4a0ee0b51` 保留，不重跑成功来源检查或之前的 32 / 33 项测试。

protected-state 仍为 b581f02e...，缓存日志不变，current 仍 387017，500 篇、3,518 settled、$5.136959800 均未推进。零新 API/费用、原包传输/删除、SQL 或发布。下一组件是为真实新增来源上下文建立独立可回放证明和明确 review 路由，并在兼容压力限定候选包后构建完整新 sheet / 请求视图。必须证明中立问题和三个原块实际进入审核请求；不能仅换 row ID、policy 或无关字段制造新请求。原 f1603ac 暂存仍保留 6 个有效已审、4 个变化、4 个未调用、1 个退役 blocked 的分区，不能将当前诊断当作新科学结果。

### 2026-12-07：LaNiGa2 双窗口来源扩展与压力限定联合暂存完成

新增 `aps_laniga_context_overlay.py` 使用独立 `aps-laniga-criterion-context-overlay-capsule/1`。每次构造或验证均重放原 BagIt/XML、两份原 paid scope、provider 输出、完整编译、连续覆盖与整份 partial 付费历史。只给 window0 的 r1 增加独立来源证明，移除证明后两个窗口的完整编译逐字段等于原结果；r2、window1 的无候选结果和原 paid attempt 全部保留。原 Fact、graph、数量、criterion 和 evidence 不变，不能把新增上下文误写成已确认的常压判据。

新候选运行包从未激活的压力限定候选 8de817 构造，并确认实际生产仍为 387017。最终冻结包 `ef0cd5376173c3d9dac4c4df091822f20cb5c92bd61d4b07695497b6123f512c` 共 267 文件，仅新增 La 模块、明确 candidate_repair 路由及限定 review row/context 路由，保留压力路由和全局解析器。构造报告 `aps-laniga-context-overlay-candidate-bbca814d828d170d734814324e7924bca970b65b7b5f11186413de10e0ea63d0.json`。原已验证的新增 b00039/b00044/b00046 和中立 source_scope_question 已实际进入新 sheet、source case 和审核请求序列化结果；额外证明没有作为科学字段或旧判定发送。

联合暂存报告 `aps-laniga-context-overlay-staging-334f4a2c6c4bdd44fbb1a254f42b6e1fcc6f86a32bc5694f490f6a160668dcd6.json`。La 新 packet `17698a785b250a1d09b0ff6a629e90243baeab838826dec0be36986710412326`、capsule `8bf9683fcb17ff1d0c2100d4fd9669f1497c5c0104583d8f0febb8de089254c2`；r1 新 row `45f680171e6238a6662a7abb7e5b715ebdc03fef8cc49e37a0db2bfc54341f25`，原 Fact ID 不变。针对新增路由导致的 compiler 身份变化，压力限定 capsule 在新运行包下重新从原来源推导，没有仅替换版本 pin：其完整 compilation 和四个审核 case 与 f1603ac 原暂存相同，新 Ta packet `799a54adf5e5ea9b551cc9e100fa2c609382d93fd4b92f7e1d99fc0820fc070d`、capsule `384e3f50dda849306a7f7e29a35f6b6bc7b4b65df98121e1b90092520a6e2cf3`。原所有 capsule / packet / 候选包保留。

完整 context4、sample_limit=None 新 sheet `9dd1d6d4f34f930fbc4d0c3f63125a9d867bdddc4e77a81ffe45069533a68b59` 仍有 98 行、15 个来源案例；source input `208f1bbd9938c68b190ccd0db4eeaaf726ada66d912531b6896662a5567ba7f3`。除 La 新 context 外，其他 14 个完整暂存 case 逐字段相同。新实际分区为 **6 个有效已审（5 correct + 1 indeterminate）、5 个实质变化案例、4 个从未调用案例**，分区 SHA `2d9b6b5e8311a766b93c4bfe36e5a0db9235436181137763efc1ff2d8eeb614a`。原 La 仍未接受；它因真实新增来源问题进入变化集合，而非将原 retired/raw correct 改成成功或未调用。两个退役行、foreign ID、旧压力负面和完整历史均保留。原 f1603ac 的 6+4+4+1 仍是原暂存的有效历史，不回写。

目录 `reports/laniga-context-staging/334f4a2c6c4bdd44fbb1a254f42b6e1fcc6f86a32bc5694f490f6a160668dcd6/` 保存 sheet、source-audit-input、partial-case-partition 和 request-serialization-previews。全部 15 案例生成 3 份离线请求视图，最大完整 UTF-8 为 53,803 字节，加 1,024 预留仍小于 60,000；每请求最多 8 案例、输出上限 12,000。La 案例未被分割，原核心、锚点、全部八个 context 块及中立问题均通过 serializer 往返核对。这些视图**不是付费调度计划**，包括已审案例仅用于全输入兼容验证；未创建 job/attempt、预算预留、费用或模型请求。

首次真实 stage 因旧 fixture 漏掉真实 definition 的 `parameters: []` 而拒绝，发生在生成 La capsule 前。按真实 schema 保留并严格检查空 parameters，补充非空参数拒绝测试；原失败候选 `6add4d9fed0a3d932bfcd3e8aaf4b6752487e6e915e117b30342e72a24bd4da4`、失败日志及资源回执保留，未修改冻结文件。修正后 27 项边界检查通过（pytest 0.78 秒，guard 6.11 秒、0.409 核、147.34 MiB）；覆盖两窗完整性、无候选窗不可丢失、原图不可改、完整退役历史保全、来源范围、中立问题、真实路由与重哈希 capsule 篡改。旧 30 项诊断测试和成功 preview 没有无改动重跑。

最终 prepare 6.12 秒、0.433 核、峰值 129.80 MiB；stage 63.17 秒、0.583 核、峰值 202.11 MiB、throttle 22 秒，无 emergency hold，父锁释放。私有 helper `aps-laniga-context-overlay-run-20261207.py`，成功日志 `aps-laniga-context-overlay-{tests,prepare,stage}-parameters-20261207.log` 各附 resources；stage 日志 SHA `d2b30cdf1fe64a743c54069bba24cd0a47d4c524ffd79faa95aaec0c9a50d1c7`。protected-state b581f02e... 和缓存日志保持，current387017、500 篇、3518 settled、$5.136959800 均不变，零 SQL、传输、删除或发布。

该暂存生成时 ef0cd 未激活，native_compatibility_verified=false，dispatch_authorized=false，没有新科学结论。下一组件以当前 387017/3518/500 为真实基线验证 ef0cd 原生来源兼容，包含既有已接受 Ta/VP/clbr 来源及本次联合新视图；旧兼容入口绑定 d4/3517，不能重跑或只改 pin。新压力限定 overlay 的 compiler 包含路由哈希，旧 VP/近似 overlay 是否受影响须按各自实际绑定文件及完整回放核实，不放宽未知配对拒绝。之后才准备 6 个精确复用、5 个实质变化、4 个未调用的受限审核准入；不能发送上述包含已审案例的三份全量序列化视图来重付。

### 2026-12-07：联合 La/Ta 候选的原生来源与 fresh capsule 兼容通过

新增 `aps_ner_laniga_native_compatibility.py` 独立绑定当前 387017、3,518 settled、500 篇和联合暂存 334f4a2c；没有改写或重跑旧 d4/3517 入口。所有来源子进程使用对应冻结运行包、移除 API/数据库配置，并拒绝网络连接和子进程传输；启动前检查相关原包已在本地，不以兼容检查为理由恢复或下载原包。runpy 启动保留冻结 scripts 的优先顺序，避免 W/scripts 覆盖对应运行包模块。

第一阶段报告 `aps-laniga-native-source-compatibility-acdb0e3fbdcd66c5a905de77c6c8a4e7ba3fc7000cd92cc3f2a9ce774c4e0d7a.json`：387017 与 ef0cd 对真实 Ta XML、图像及已接受两行 native 来源的语义均为 `abca9554faa9dfcb7476d191fb64c82c979205559b59e01cdc29340bedf42dbe`，各 76 个已加载来源文件匹配 manifest。VP 9 行 handoff 3c8ee243... 和 clbr 15 行 handoff 301cfcd1... 均在两个运行包下重新核实；VP 原修复 packet 回放语义仍 `c5633699e20d1f113240d47667d72a2018d53f7da3b74aee1f8462aee3a01701`，clbr 近似 packet 仍 `904a54fa56c4ad232937ba0a053d7b50c7369686b8f22d9c9f76f446121096ee`。原 indeterminate 和 retained quarantine 没有改判。

两个运行包重放 La 的两个原付费窗口以及 Ta 的单个原付费窗口，原 packet/完整编译语义逐字段一致；La 原无候选第二窗仍保留。ef0cd 另外独立核对新 La/Ta capsule、全部 9 个相关候选来源行及完整 15-case source input `208f1bbd9938c68b190ccd0db4eeaaf726ada66d912531b6896662a5567ba7f3`；两个来源 replay worker 分别核实 79 / 84 个实际加载文件。新 La packet 的回放语义 `d8a54f9941dfeae39be0f8c2c6ae786b54bc6413628b0ba657ef5d3ab19308ab`，新 Ta 为 `0f28449c0bbb02e3011f397a21217e0ebdf316a7958e02bcc89e3149f14846ae`。

直接检查实际 compiler 绑定发现，旧 VP suffix 与 clbr approximation overlay **没有绑定 candidate_repair/review 路由文件**，其绑定模块在 ef0cd 中均保持不变，完整真实回放也已通过。因此无需放宽旧 capsule 验证，也没有发生假设中的旧 packet 拒绝。需要重建 compiler capsule 的是新增压力限定模块，已在 334f 暂存中按原来源推导完成；两类不能混同。

上述来源证明通过后，`materials_aps_source_capsule.py` 才加入 ef0cd 与既有独立 worker `fb24b5927c9499185b1c6a5047a909bfa6a5f033b3635ed03f5af756c05da24e` 的第五个明确配对，其他四个配对及未知配对拒绝均保留。随后重新启动两个真实来源 worker，完成 fresh capsule build/validate 往返，报告 `aps-laniga-native-source-compatibility-73a0c946e252e89d5388823dc8c7b52a0ec679866e5613538f9638ec814cf7d6.json`。两边来源仍相同；没有保存可转交 capsule 或续期旧时间戳，正式 SQL 前仍必须在 900 秒内重新验证真实来源。

25 项新兼容边界检查通过（0.21 秒）；扩展为第五个明确配对后，77 项 capsule 身份/来源/时效/范围检查通过（6.83 秒），5 项 owned SQL 测试未运行。第一阶段 worker 193.18 秒、平均 0.598 核、峰值 314.55 MiB、throttle 68 秒；fresh capsule 阶段 109.26 秒、0.597 核、314.80 MiB、throttle 38 秒；均首次成功，无 emergency hold，父锁已释放。私有 helper `reports/aps-laniga-native-run-20261207.py`，source 日志 SHA `87a4433ba9d82b4301332248aad771a8196d9bfc6361854d226a143c05ece02f`，所有测试/source/capsule 日志及资源回执保持 0600。

两阶段 protected-state 都为 b581f02e...，缓存日志不变。current 仍 387017，ef0cd 未激活；500 篇、3,518 settled、$5.136959800、所有审核判定与队列保持。零模型请求、SQL、原包传输或删除。旧 334f 暂存报告的 native_compatibility_verified=false 保留生成时事实，以上两份独立证据记录后续兼容通过。下一组件是绑定该暂存与两份兼容证明的 partial-history 审核准入：6 个精确有效历史（含 1 个 indeterminate）保留，5 个真实变化和 4 个未调用案例独立核新请求与预算；不重跑原 a7ba74，不把原 raw correct 升为通过，也不向包含已审案例的三份全量序列化预览付费。

### 2026-12-07：九个新来源案例的实际请求预检与全账本历史核对完成

新增独立 `aps_ner_laniga_partial_preflight.py`，在 ef0cd 冻结导入环境及当前 387017 / 3,518 settled / 500 篇基线下重新构建完整 context4、sample_limit=None 的 98 行 / 15 案例 sheet。原 paid scope、整份 partial 返回、退役和来源库存均重放；新 sheet/source/partition 与 334f 联合暂存逐字段一致，绑定 acdb 来源证明与 73a0 fresh capsule 兼容证明。6 个精确历史案例（5 correct + 1 indeterminate）全部留在 15 分母中，只有 5 个实质变化和 4 个从未调用案例进入新请求。来源一致性检查没有改成科学接受。

实际预检报告 `aps-laniga-partial-request-preflight-081c544c219b16808f4fb25774e4ee4fc8568ba397f7b96423f70b22e18c70c1.json`，同 SHA 目录 `reports/laniga-partial-preflight/` 保存完整 sheet、source、partition、fresh-input、request-plan 和 historical-attempts。fresh-input SHA `4044f55a08d111ece22402130e3f8f66b1078bd790adcb45ff0afd6e6de530b9`，request-plan SHA `cdfdc1e0ccdfea0b60c799903f68c2bf685057baac5b05d336539aacbe8f1889`。共 **2 个 ROW_POLICY 请求，分别 5 和 4 案例**，逐案恢复完整原文、核心、锚点及中立问题后与新来源一致；没有分割 La 案例，也没有包含六个已审案例。

第一份完整 UTF-8 请求 55,237 字节，保守输入上限 56,261、输出 12,000，最大理论费 20,065,250 纳美元；第二份 33,862 字节，输入上限 34,886、输出 12,000，最大理论费 14,721,500 纳美元。合计 **$0.034786750**，按现行冻结价格中最贵缓存类别和满输出计算，不是已发生费用。两个未执行 job 分别为 `3a98ca7817f957863dbff64058873d11f8cda7bdfeddfb170be218b0f1aeabf9` 和 `1a3115d7d3993a91f2e426b2cf57da5f2448493e1276f2e1c315892ae0adcd60`；request SHA 为 `a4f0d984e38260048d13c3cd2306ebdec980a7774d1cb8ff2bd37f05545b1580`、`7563c5c6f48343d680374e72183cb6cd84f4f3217c833fdae8082985067b8d2a`。所有输出 schema 按行限定可引用的 evidence IDs；新输入不得仅改 policy、row ID 或分块来重复付费。

首次真实预检在历史目录核对处拒绝：3,518 账本行中只有 3,515 个 campaign attempt 目录，其余三行是既有导入的 pilot / key 连通测试费用，并非新的 orphan。没有绕过 baseline 前缀检查，而是为三条固定身份分别核对真实来源：pilot 原账本逐字段、原请求、返回、HTTP receipt 和用量；两条连通测试的既有 synthetic-only / full-corpus=false 回执、返回、用量及精确计费。**两条旧连通测试没有保存原请求字节**，明确记录此限制，不能称为 3,518 份请求逐字比较，也不补造历史请求。最终实际比较 **3,516 份原请求，93,322,416 字节**；其中 202 个 source-audit attempt 还逐一验证原 serializer、chunk 和 dispatch-intent，并与九个新案例的科学核心/锚点/问题作独立于 policy、row ID 和分块的保守比较。没有匹配的旧付费来源案例、输入或请求。全部 3,518 行费用均被覆盖；两条 synthetic 连通测试仅通过原始用途证明排除出来源审核范围，不形成任何通用 baseline 豁免。

最终 40 项边界检查通过（2.57 秒；guard 6.10604 秒、0.468669 核、149,815,296 B），包括不得删除/提升 indeterminate、混入已审或退役案例、改 ID/policy 重付、orphan/unknown/hold、原请求/intent/连通测试回执篡改、虚构 baseline、预算期限与冻结价格。最初 31 项检查与首次预检失败日志保留；新增 baseline 实现后才重跑受影响的测试。成功真实预检 52.05798 秒、0.594223 核、峰值 220,151,808 B、throttle 16 秒，无 emergency hold。helper `reports/aps-laniga-partial-preflight-run-20261207.py`，成功日志 `aps-laniga-partial-preflight-prepare-baseline-20261207.log` SHA `f5c37a3630fae2e3b1972e9032449ffb1f23c9ae04dcb54fa86ad67b9a629b80`，测试日志 SHA `58db1f57815c4dec82a06968775af3dc1546005e868d969a7febb403cfcee925`，均附 0600 资源回执。父锁释放，protected-state b581f02e... 和缓存日志保持。零新模型调用/预留/费用、队列或审核变更、原包传输/删除、SQL 或上线。

本报告是请求预检，`dispatch_authorized=false`，不是一次性执行计划。生产仍为 387017、500 篇、累计 $5.136959800。下一组件必须实现 **partial-history 的完整科学判定合成与独立回放验证**：旧六个有效判定需从整份历史重新绑定，新九个判定需绑定真实新请求、返回和结算，保留旧负面及整份退役证据。现有 `aps_case_reuse` 只支持 finalized decision，不能伪造原 final decision 套用，也不能用 `aps_review` 的通用本地 `audit` 分支绕开新的来源验证。为新策略增加明确冻结路由后，若 `aps_review` 身份改变，须按实际 compiler 依赖重新推导 La/Ta capsule 和 source sheet，并核实其科学输入与这里等价；旧 ef0 compatibility 不自动证明新运行包。随后才构建新的单次 intent/activate/apply/complete 事务，执行前重新核对资源、两端容量、key03 和原子预算；不得直接发送本预检文件或重跑原 a7ba74。

### 2026-12-07：部分审核的独立合成验证器完成真实历史回放并冻结，尚未激活

新增 `aps_partial_case_audit.py`，策略 `responses_partial_case_source_audit/1`，仅允许原 53b041 / 17ac 不完整审核及已核实的 La r1、Ta r1–r4 修订范围。每次重新验证完整原 partial、付费请求/返回和库存，不伪造旧 finalized decision。六个有效旧案例（5 correct、1 indeterminate）原样复用；九个新案例必须逐一对应两份真实 ROW_POLICY request、dispatch intent、HTTP receipt、provider return 和 settled 费用。全部 15 案例保留在分母中，旧负面、整个退役返回及 foreign evidence ID 继续留在完整历史。新增模型结论允许 correct / incorrect / indeterminate，correct 且 quarantined 也不会被自动提升为 accepted。

`compose` 只读取并验证证据，无 provider 入口，不生成假的模型返回。独立 `verify_response` 从原历史和新回执重新生成完整结果。完成记录将写入新的不可变 resolution 及独立指针，原 incomplete 指针不删除、不覆盖；每次通过来源完成门槛前仍需重新验证 resolution、完整请求及判定。来源审核完整与科学接受/发布分别记录，任何缺少真实新付费返回的情况仍拒绝完成。普通 audit CLI 明确拒绝该策略，未来只能由另行核实的一次性事务执行。

初次 46 项测试通过后，真实检查发现 Ta 的来源证明由 `attach_core` 验证后仅投影到 `core.reported_pressure_uncertainty`，并不保留在 review row 顶层。首次检查在任何生产写入前拒绝，原 `aps-partial-verifier-inspect-20261207.log.stderr` 和资源回执保留。按实际 schema 检查完整绑定投影及 `aps-retained-relative-pressure-review-proposal/1`，La 仍检查其顶层独立 overlay；增加缺失投影/错误策略测试。最终 **48 项检查通过（14.19 秒）**，涵盖旧负面与不确定判定保留、完整分母、来源/请求/费用篡改、重复 provider ID、缺失部分、resolution 指针/上下文/队列范围、未知策略拒绝和普通入口不能调度。guard 20.38998 秒、0.513489 核、峰值 161,333,248 B，无 emergency hold；测试日志 SHA `3bcb3049a0091f46bbba28cfe96036bc81a0409ab9093e2c372e5c769683310b`。

修复后的真实零 API 回放成功：`aps-partial-source-verifier-inspection-7791be70c38e41275461e7afe995480c98a47ce84a8ad9ec2a21968c52407e3c.json`。在 ef0 冻结来源环境下重建原 17ac 历史、334f 完整 98 行 / 15 案例，复用计划 SHA `76bd9d04cbf6efc878b56f2e9808e54cb37ce3fd2ddfe24a70872e1e38d8302e` 保存于同 SHA inspection 目录。source `208f1bbd...`、fresh input `4044f55a...`、request plan `cdfdc1e0...` 与 081 预检逐字段一致，历史库存仍 `94d83dea...`；实核五个旧 provider response 身份，包含整退役返回。用空新结果调用合成器确实拒绝 `fresh_parts_incomplete`，不是用模拟返回完成真实审核。worker 26.50729 秒、0.549540 核、峰值 204,685,312 B、throttle 10 秒，无 emergency hold；成功日志 SHA `5665f790e2048683cf6c661d4fdba85c3b196d0820385c4043766c772ce7a49c`。

`aps_ner_prepare_partial_case_release.py` 从 ef0 构建 **e59b2c7cb86fcdbc4f7242ea1e89ff5e82e8522010172e6d5bf2e8df5982f2b9**，269 文件，报告 `aps-partial-source-verifier-candidate-062d711f59d0ff8dfbbfcaab416a1e1760d348a4cfd49617e44cd231ca28f2cb.json`。仅增加验证模块与原 partial partition 脚本，明确修改 `aps_review`、`aps_incomplete_quarantine`、`aps_case_audit_v2` 后续已终结结果复用和 `aps_ner_audit` 入口拒绝路由；全局解析器不变。所有父文件逐个核 SHA，新文件编译通过，旧冻结包不修改。prepare 8.15483 秒、0.414173 核、峰值 154,992,640 B、throttle 2 秒，无 emergency hold；日志 SHA `8273be11bd13f14b8881d33324c59b11d5ada0ccd3b8da1aedb4e3965cad0344`。

新 e59 尚未激活，没有 provider dispatch 入口，原生来源兼容尚未验证。由于 `aps_review` 身份改变，必须从原 paid 来源重新推导 La/Ta capsule、完整 sheet 和请求，再证明科学输入与 334f / 081 等价；不能只替换 compiler pin，也不能将 ef0 的既有兼容证明归给 e59。下一组件是该来源重建与新版本验证，然后才准备一次性受限审核事务。真实回放和冻结前后 protected-state 均为 `b581f02eaf98fb05e3b988200d8ab16d8a70f10f3118f679fdd888043b958399`，父锁已释放。生产仍 387017、500 篇、3,518 settled、$5.136959800，零 API / 预留 / 队列审核改动 / SQL / 传输 / 删除 / 发布。

### 2026-12-07：e59 验证器版本的 La/Ta 来源重建及九案例请求等价检查通过

新增独立 `aps_ner_partial_source_restage.py`，绑定 e59 / 387017 / 3518 / 500 以及原 334f、081、7791 证明。在新冻结环境下从原 provider 返回、paid scope、原包及完整 partial 历史重新调用 La/Ta derive/build/verify；没有修改旧 capsule 的 compiler pin。新旧 capsule 的 compiler 均逐项绑定对应真实 manifest，唯一变化为 `aps_review.py`，其他 capsule 字段、来源证明、负面/整退役历史和所有窗口编译逐字段相同。La 两窗（包括无候选的第二窗）及 Ta 单窗全部保留，原付费 attempt 不变。

实际报告 `aps-partial-source-verifier-restaging-dd5540fee52de56bdb8edb61c563090ccf8e03e6322e722bd729c813a56ae5e6.json`。新 La capsule `6172b816da72d5f0440a5e43f00aeec29e776057234bcffd5f6efff32b37620b`、packet `2ef58c70ee3b8f5363a433e203f009d9e2edc2d91913307a5af324ef7c3c4e0f`；新 Ta capsule `1b571bcb1c9765e228e19b0f59fe006c34b9cd2ae61ff26c507e8442f74f833f`、packet `0f8a129c79f4fae9080b5a1b9243af6b6bf06fe6d37ad8f5a7e050ae5b18900f`。新包独立保存，生产队列仍指向原始 packet。

完整 98 行 sheet 仅允许这两篇的九行来源路径/packet 身份及 coverage receipts 更新，行 ID、科学字段、状态及其余所有字段保持。新 sheet SHA `e705a3a6af191c698a60abf83ca99e9488774939ed2d6365adf0184dd642a1d2`；新 source input `d634a0176a3a5d81fd9fec59bc89914d3c4b0c91fbf738f4c1efb631aa287949` 的全部 **15 案例逐字段相同**，仅外层 sheet 身份变化。La 完整 context、中立问题、core、anchors 与 Ta 5% 限定均保留。partition `bf01e5acd23b9aa154a67ddd16bee0b17956c04a51a936fa1562e4bee1de53a5` 仍为 6 有效历史（5 correct / 1 indeterminate）+ 5 实质修订 + 4 未调用；独立 verifier plan `8f9d56fa054fe772464abda000ce019e9251229d9c15f03531f20127483e1c22` 完整重建并核对，空新结果仍被真实合成器拒绝。

新 fresh input `e82b34e592a221ad817973929c41cf8e62c15aaf4c3faef02fff8bf5e92f48ab`、request plan `46abd3ce3b419e034dad34116c8c4127a8af639d4aefd6ccd7f4be1c3cdb5133` 保存于 `reports/partial-source-restaging/dd5540fe.../`，同目录保留完整 sheet、source、partition、reuse plan 和历史核对。两个请求正文与原 081 **完全相同**，仍 55,237 / 33,862 UTF-8 字节、输出各 12,000、理论上限合计 $0.034786750；新 source 身份对应 job `cd504321a5b75ba70e8cb7f140fe06945388bf4afa2af9aae9d887193c2dc373`、`7d18af34f43befdf48f123abb8f2ec4cd4d3cae67569b4a1f7297f5c52b3b1ed`。原 081 两请求从未调用，因此这里没有以改身份重付历史费用。重新对照全部 3,518 条费用及 3,516 份原请求（含 202 份来源审核）未发现付费输入/正文/科学案例重复，历史核对 SHA 仍 `6fcb419a...`。两条旧连通测试缺少原请求字节的既有局限保留，不补造。预算回执是预检而非实时余额或执行准入，实际调用前仍须原子预留。

30 项新边界测试通过（0.19 秒），覆盖不能借身份迁移改变科学字段/原文/问题/锚点、丢失无候选窗、改动无关行/覆盖/采样、放宽 compiler 文件范围、删除旧不确定/退役记录、改变请求正文或费用。guard 6.11054 秒、0.392656 核、峰值 161,480,704 B；测试日志 SHA `28e402e5d8633193a2c7837f8d7263664ac142684d7d52873d5f01b31cfb674c`。实际 stage 首次成功，100.69174 秒、0.596979 核、峰值 223,952,896 B、throttle 34 秒、无 emergency hold；日志 SHA `ed0a3f94542518be3f23e1937ef8fdebdbe7adab05ebe2627e7009e5de4665a1`。私有 helper `reports/aps-partial-restage-run-20261207.py`，日志/资源回执 0600，父锁释放。无需重复运行已成功测试或 stage。

protected-state b581f02e... 与缓存日志不变，500 篇、3,518 settled、$5.136959800、current387017 保持。零 provider 请求/预留/费用、队列或审核更新、SQL、原包传输/删除或发布。e59 未激活，native_compatibility_verified=false、dispatch_authorized=false。下一步验证 e59 的真实 native、既有 VP/clbr 和新 La/Ta 来源，再核准明确 worker 配对及 fresh capsule；原 ef0 的兼容证明不能替代。之后才连接一次性受限执行事务，不直接调度本次暂存请求文件。

### 2026-12-07：e59 的独立来源回放与 fresh native capsule 兼容完成

新增 `aps_ner_partial_native_compatibility.py`，独立绑定 e59、真实 dd5540 暂存及当前 387017 / 500 / 3518 基线。入口明确检查 partial-verifier restaging schema、两个原目标、6+5+4/15 分区、完整 98 行/15 案例/请求正文等价证明，以及全部七份暂存 artifact；没有重写或重跑旧 ef0 / 334f 入口。新 source worker 在 e59 下实际重建完整 sheet/source 及 `8f9d56fa...` partial reuse plan。新报告同时绑定入口文件 SHA `03cc708003e6116daf1d8471d96d56f859262b9e126bd653389bcfc6ac198e27`；后续 capsule 阶段不能使用改过入口或其他 scope 的旧证明。

来源阶段报告 `aps-partial-native-source-compatibility-f4ef0e6f214c9b190bb4dd72889058f213842ddca72a010d9da27338cf1c8222.json`。387017 / e59 对真实 Ta XML、图像和两行 native 来源的语义均为 `abca9554faa9dfcb7476d191fb64c82c979205559b59e01cdc29340bedf42dbe`，分别 76 / 77 个实际加载文件通过 manifest 检查。VP 9 行、clbr 15 行已接受 handoff 逐字段重放，两版本结果也与原 acdb 的 accepted / parent 来源相同；clbr 的另一个 indeterminate 没有被接受。两版本 La 原两窗与 Ta 原单窗的完整 provider 编译及覆盖一致，原无候选窗口保留。

e59 额外实际验证 dd5540 的两份新 packet/capsule、九行完整来源及全部 15 案例 source `d634a017...`，原 partial 仍完整重放。La 新 packet replay SHA `91b96474edff2b92f4fd85d9c703c9dea84475c4e3d0ad9a583c00942a846e6b`，Ta 为 `0f25e13e4ca26e056bf7f137c64e7607d19513554127e9c048611d98b411d712`；两个广泛来源 worker 各有 79 / 85 个 ingestion 文件绑定实际 manifest。所有原包在本地存在后才开始；没有恢复、传输或下载来源。子 worker 不携带 API/数据库设置，禁止网络与子进程传输。

来源证明通过后，`materials_aps_source_capsule.py` 才加入 e59 与既有 worker `fb24b5927c9499185b1c6a5047a909bfa6a5f033b3635ed03f5af756c05da24e` 的第六个明确配对，其他五个配对和未知配对拒绝保留。新增 fixture 来自 e59 真实 manifest，并核对其 SHA；不复制论文内容。随后重新启动真实 native worker 完成两运行包 fresh capsule build/validate，报告 `aps-partial-native-source-compatibility-b2953402e28184f375dc481b795ad4195df603fe003ec2b437995d211d74e407.json`，明确引用 f4ef 来源证明及相同入口 SHA。两边语义仍一致。没有保存可转交 capsule，没有续用旧完成时间；正式 SQL 前仍须在 900 秒内重新做真实来源验证。

48 项新来源/阶段边界检查通过（2.39 秒；guard 6.11129 秒、0.448366 核、峰值 149,340,160 B）。扩展为第六个配对后的 capsule 身份/来源/时效检查 **92 项通过，5 项 owned SQL 未运行**（7.40 秒；guard 10.56864 秒、0.571526 核、184,713,216 B）。最初新增第六份参数时遗漏第六个 pytest label，collection 在运行测试前拒绝；补齐 label 后才重新执行受影响检查，原失败日志/资源保留，无生产变化。此前成功的 48 项来源测试没有重复。

来源阶段首次成功 198.92051 秒、平均 0.598462 核、峰值 330,940,416 B、throttle 68 秒；fresh capsule 阶段首次成功 103.56288 秒、0.597098 核、331,169,792 B、throttle 36 秒，均无 emergency hold，父锁释放。私有 helper `reports/aps-partial-native-run-20261207.py` 使用 APIPY 父进程、NERPY 子进程、父锁及既有 cooldown guard。日志 SHA：tests `cda904d0a1c9bb9ceb5c61df97e2fd90f632b39549e14f157e00ad2277a6e9ce`；source `26be3260ab4a625b7bb8c58185ee8238f046502166dab6e4252d49e87d69d99a`；capsule-tests-label `80f5f8f9c6b89bf1dff4ba8a56637058c3c03ab3d339ac0d8d0ad0acb7645700`；capsule `06dddccc5b0ce2232176280e54c03b4107df0504a253818c359b3b3fee311371`。日志及资源回执均 0600；这些成功测试/回放不再无改动重跑。

两阶段保护状态仍 b581f02e...，缓存日志、500 篇、3518 settled、$5.136959800、current387017 均保持。e59 原生来源兼容已通过，但仍未激活、未新审、未入库/上线；dd5540 原 native=false 保留生成时事实，后续通过由 f4ef/b295 独立证明。零 API、费用、队列审核更新、SQL、原包传输/删除。下一组件是绑定这些最终版本/来源/请求证明的一次性受限审核事务：仅九个新案例、两次请求，六个历史案例不重付；执行前重新核资源、两端容量、key03、完整历史去重及原子预算。不能直接发送 dd5540 请求文件，也不能调用普通 audit CLI 的拒绝入口。

### 2026-12-07：部分审核事务的实际准备与中断边界验证完成

新增 `aps_ner_partial_transaction_prepare.py`，明确绑定最终 e59 / dd5540 / f4ef / b295，不改冻结运行包或原审核器。它在 e59 环境中再次从真实来源重建完整 98 行 / 15 案例以及 partial reuse plan，重新比较九案例的两个请求、全部 3,518 条历史账本、3,516 份原请求与 202 份来源审核。来源、请求及历史去重结果与 dd5540 完全相同；两条旧合成连通测试没有请求原字节的局限继续保留。

实际准备报告 `aps-partial-audit-transaction-preparation-a4589802e0e70941d60ef001288d2cc62d60016f293a17591ab716afe8f5ff73.json`。报告绑定入口 SHA `76d9151f1c2496d5b856ffe8d8d20659f2bff6b6164393f220dd6f9d97cbff7c`、原账本 `8efc150b...`、历史 `6fcb419a...` 和新的完整保护快照 `6cbde2c1e868be876d3ea1b685f992df098c553d6cbfac9f326d431708e24154`。`reports/partial-transaction-preparation/a4589802.../` 保存保护快照、原完整账本和 prepared review；真实 `reviews/53b041.../e705a3a6.../` 仅新增独立的 sheet、source input、decision template 和 partial reuse plan，原 review-current、audit、incomplete 指针及全部旧审核文件保持。

计划只允许 ordinal 468 La 和 469 Ta 的 `packet_path` 比较后替换；论文状态、其他 28,305 条队列、所有原 negative / retired / foreign ID 证据、原 incomplete 指针、缓存和计时必须保持。两个 job 仍为 cd504321... / 7d18af34...，合计理论上限 $0.034786750。账本增量检查支持每完成一个请求就核对完整历史及精确新增费用，不允许只检查总额。

单次事务状态机已具备独立测试：验证后记录 intent，再激活、安装；两个请求按顺序执行，每个返回先核实真实已付结果再允许下一个；完整 compose 和独立 verify 通过后才登记 resolution，之后评价和完成。首个请求失败不会发第二个，任何普通异常或 KeyboardInterrupt 都进入 held；已有 intent 不可自动重跑。六个旧判定逐字段保持，包括 indeterminate，九个新判定允许 correct / incorrect / indeterminate，不预设通过。即便该 partial 完成，也仍保留其他科学与覆盖门槛、500 篇边界和空的端到端吞吐指标。

**当前仅完成准备器及事务边界状态机，具体生产执行适配器尚未安装；executor_installed=false、dispatch_authorized=false。** 测试使用注入后端验证失败次序，不能算真实 provider 返回。离线 helper 只有 tests / prepare 两种模式，禁止网络和子进程，不读取 API key、不执行 SSH、激活或调度。后续执行器仍须重新核实完整版本/来源/历史及保护状态，实测 Mac/VPS 容量、资源、已授权 key03，并以已结算 + 全部在途预留 + 剩余最坏费用做原子准入；本次预算预检不替代这些实际准入。

77 项新测试首次通过（pytest 6.56 秒；guard 12.25939 秒、0.575459 核、峰值 165,675,008 B、throttle 4 秒）。实际 prepare 首次成功（78.70436 秒、0.596112 核、峰值 265,551,872 B、throttle 24 秒），无 emergency hold，父锁释放。私有 helper `reports/aps-partial-transaction-prepare-run-20261207.py`，测试日志 SHA `1ec7690b017f913030c0f1ec956c1eef0acf9c5311d025f3d2dd5f30c887befb`，prepare 日志 SHA `7982a859292236d7d286ea3e28efae27fc7d7a8c1d02fc4127e90b3b97a17d7b`，日志 / stderr / resources 均 0600。已成功测试和 prepare 不无改动重跑。

生产指纹 b581、缓存不变；500 篇抽取、20 预取、27,787 pending、3,518 settled、$5.136959800、current387017 保持，hold 为零。零新 API / 费用 / 在途预留 / 队列或审核指针改动 / SQL / 传输 / 删除 / 发布。下一具体组件为上述固定计划的生产执行适配器，完成独立边界测试和实时准入后才能单次执行，无需重新询问已经授权的 key03 或全文范围。

### 2026-12-07 19:22：受限事务已完成，九个新案例真实审核返回，整批仍未通过科学门槛

新增生产适配器 `aps_ner_partial_transaction.py`，入口 SHA `5f096472d4d386f698d941e510f1638a3b75573b6399ae59f94955716101060b`。它使用已冻结 e59 的真实 provider、原子费用预留、限速 session、独立 partial verifier 和 review evaluator。没有修改 e59 或全局解析器。35 项独立检查在临时目录使用真实 SQLite 事务和文件操作，覆盖第二条 UPDATE 失败时整体回滚、全队列 compare-and-swap、路径/符号链接、真实激活替换与失败保留、不可重开 intent、失败保留已付文件、拒绝改原 incomplete 指针、精确单请求 session、审核验证失败不得登记 resolution，以及不伪造请求速率；全部通过（4.62 秒）。这些测试与先前 77 项抽象状态机测试分别保留，没有重跑无改动测试。

实际离线执行器来源检查报告 `aps-partial-executor-inspection-adc86ebf9d92e4e650bab14d213b04791a0f60c0b275fdf238015659b5ecdf2e.json`，绑定 a458 / 5f096 / 原完整来源、98 行 / 15 案例、全部历史请求与最终两请求身份，零 API。随后真实执行再次进行即时来源和历史核对、资源监督、授权 key03 私有加载、两端磁盘和预算准入。19:19:28 的准入 Mac 空闲 278,272,086,016 B、VPS 空闲 239,863,365,632 B、本地 200 DOI、全部原费用 settled / reserve 0；两请求最坏总额仍 34,786,750 纳美元，不宣称账户实时余额。按 API key 技能安全复用用户已明确指定的 key03，没有新建或打印密钥。

不可变单次计划与执行报告为 `aps-partial-audit-{plan,execution}-5b8bd8f9e795abe97004b63ee15694af19270c5c0a0186116e16a45990c254e9.json`，事务目录 `state/campaign/partial-audit-transactions/dd5540fe.../` 已有 intent / activated / applied / 两个 paid / verified / complete。**current 已切换至 e59b2c7c...，不是尚未激活。** 队列仅 ordinal 468 La、469 Ta 的 packet_path 改为 dd5540 的真实修订包，其他 28,305 行及论文状态保持。六个有效旧案例逐字段复用，九个新案例经两个顺序请求返回；首个返回独立绑定并结算后才调用第二个，没有自动重试或重付旧 scope。

两个新 job 均 settled：cd504321... 费用 **4,392,425** 纳美元，7d18af34... **2,248,050** 纳美元；合计 **$0.006640475**。原 3,518 行逐字段及排序哈希 `8efc150b...` 未变，当前 **3,520 行全部 settled，总额 $5.143600275，hold 0**。完整新账本哈希 `09d2869361d869a741d35b44504110459e401f7e0683f1f04828d0774a27e688`。独立只读后验报告 `aps-partial-audit-post-execution-3128ac2f619c4614fe47fcc5acb73d043a498a8e4d291bcb9f9476927f323604.json` 保存全部 request / job / dispatch / response / HTTP pins、新旧费用、两行差异和实际 review / resolution 指针。

真实合成返回 SHA `b9cd14ac077fa20ab4d3a6884c6786ae64a30fc7351991f9fc608b92b3eea237`，decision `c23291a1675a5a078ed466b104ac5485fb659b0fff8f4b2dec77a86cad7d269c`，evaluation `ca08b58c0a25db16a2aa7632bacbd9edb424d76741ff28d9f809cbf4b0605806`。新九案例为 **8 correct / 0 incorrect / 1 indeterminate**，加上旧六案例 **5 correct / 1 indeterminate**，完整十五分母为 **13 correct / 0 incorrect / 2 indeterminate = 86.67%**，未达 90%，本批 98 行继续 quarantined，没有私有 accepted handoff。Ta 四个压力限定案例均新审 correct；旧 r2/r3 incorrect 和整份 retired a7ba74 返回仍保留为历史，不能抹除或称旧错误返回本身通过。

两个未决科学问题分别为：

- **LaNiGa2，10.1103/cbbg-r8ns，r1，约 1.98 K / 常压。** 新审核确认候选转变和 (010) 面电流，但无法判断高压相图的 90% 正常态电阻定义是否适用于常压测量；不能移植该判据或由当前锚点排除其适用。新 row `45f680171e6238a6662a7abb7e5b715ebdc03fef8cc49e37a0db2bfc54341f25` 保持 indeterminate。
- **cP6-WN，10.1103/cjqb-59d6，r2，3.83 K / 81 GPa。** 旧有效 indeterminate 原样复用：高压电阻测量有来源，但概述中的磁性与比热方法是否也属于这个 81 GPa 数值仍未确定。row `097c6bcd219a177a82e2704e6693cb76d9b85fff8ec9a66dc31a954a08212269`、原方法/样品/Tc/条件均未改。下一步先零 API 核原 paid 来源和方法归属，只有真实来源支持的科学字段修订才能成为新问题，不能只换 policy / row ID / 文字来再付费。

独立 resolution `87e3d0b4f10015a9498ca347ccad2049d05951340cad2f180b81a5496e1a9b3c` 已通过真实 compose、verify、register 及完成后回放。原 `incomplete-audit-current/53b041...` 的 17ac 指针及原记录永久保留，另写 resolved 指针；这是来源审核缺页的解决，不是科学验收通过。当前状态 **awaiting_scientific_and_coverage_acceptance**，incomplete_batch_count=0、partial_source_resolution_complete=true；整体 source_review_complete / scientific_acceptance 仍 false，端到端吞吐仍 null。500 篇、20 预取、27,787 pending 不变；未扩抽取、未入库、未发布、未传输或删除论文。

私有 helper `reports/aps-partial-executor-run-20261207.py`，tests / inspect 禁网络，execute 在同一个父 controller 锁和低资源 guard 内完成；父进程也会在已建 intent 的 worker 中断时写 held，不允许自动恢复。tests guard 6.71432 秒、0.55443 核、峰值 172,408,832 B；inspect 36.53195 秒、0.59162 核、285,097,984 B；execute **191.71739 秒、0.53448 核、349,945,856 B、throttle 42 秒**，均无 emergency hold，父锁已释放。日志 SHA：tests `017cfb6c78d6cbd761f82818441b3f56d39eeef66cbe4ee25c2f4ab27c0a5757`，inspect `874e4e032fde6edb39d00d940845dd20e07d5a3051bef6104efb83820f6f4da0`，execute `b81485d6ec23832ba62a1a543bec0c6a8e9f2db5063269f65ad180c476ec5578`。所有成功测试、inspect、prepare 和这个 complete 事务均不得重跑或重付。

### 2026-12-07：cP6-WN 原付费来源核实完成，发现跨窗口的方法、样品与判据归属问题

零新 API 的真实来源报告为 `aps-wn-method-source-inspection-76bd491f1a6daa71c6042a96bd0d01b9f4eea238aae2ce8c295f534f8c83432e.json`。它绑定当前 e59 / 3,520 settled / 完整新队列，重新验证最终 53b041 来源审核的原 provider 历史、真实 final decision 和完整十五案例，再从保留 BagIt 的原 XML 构造 bundle、核对两次原 paid request / response / scope / 费用及完整编译。全包 **67 个文本块、29,157 字符；两个原窗口分别 24,722 / 4,515 字符**，保存全部 11 个原候选（含 held）、原 Fact、见证锚点和既有判定。这里的自动编译回放与有针对性的原文阅读不代表人工全文、图像、SI 或召回率审核。

原问题不宜只替换方法名称。`10.1103/cjqb-59d6` window 1 / r2 的 3.83 K、81 GPa 来自总结段 b66，方法沿用总结的电学、磁性和比热概述，样品沿用高质量单晶；当前审查上下文为 b57–59、b65–66。原文更具体的高压实验段 **b56** 明确把该温度归于粉末样品的高压电输运 onset；b19 给出粉末高压实验的 Van der Pauw / DAC 方法。精确来源范围已保存：b56 方法 `[241,291)`、粉末样品 `[365,444)`、onset / 3.83 K / 81 GPa `[774,849)`；b19 样品与方法 `[1437,1549)`。b56 的 block SHA 为 `2c731ace0d7eb408c3528e9704a3c58bfdb8da56eb70bbb9ac96b39a1faa852a`。

**b19、b56 完整位于原 paid window 0，而非目标 window 1，也不在目标当前审核上下文。** window 1 从 b58 图注开始，保留 b66 总结。不能把跨窗口来源伪称原 window-1 paid scope，也不能只扩大 context 后对不变科学输入再次付费。未来修订必须明确绑定两个实际已付窗口，并把方法、样品和 onset 的测量归属一起处理；原 3.83 K、81 GPa 数值和其他原字段保持，不能凭概述把单晶、磁性或比热移植给高压粉末测量。

window 0 / r6（row `6afc51377da0e47473cc8bb7bb8eb86ad4c3b33d207e8af89f7b33c210562d39`）已经保留相同 Tc / pressure，带粉末、电输运、onset 和原 correct 判定。window 1 / r2（row `097c6bcd219a177a82e2704e6693cb76d9b85fff8ec9a66dc31a954a08212269`）保持原 indeterminate。两者原候选、原 paid 返回和全部判定均保留；不以“重复”删除后一案例抬高准确率，也不把前者旧 correct 套用到未来修订。La 的 indeterminate 和完整十五分母保持，本批科学结果仍为 **13 correct / 2 indeterminate，86.67%，98 行隔离**。

私有 helper `reports/aps-wn-method-source-inspect-20261207.py` SHA `3fd75973093f38bf2335c7d95f35a6e8a93f0146bd506002304e8fc90ffe42fa`，父 controller 锁、冻结运行包校验及低资源 guard 内执行，子进程禁止网络/子进程且不携带 key / DB 配置。实际检查首次成功：**24.82373 秒、0.58774 核、峰值 217,612,288 B、throttle 8 秒**，无 emergency hold。日志 SHA `2866806cdbcbbe6289734f310a4c44f6a85c9b6f76faa9eeec01d47e7498fea5`，资源回执 SHA `89e224047ffdb97da9bd8a95a116993afb1ba725d2f32c2be506e57fac8e174b`；helper / 报告 / 日志 / stderr / resources 均 0600。先前交互读取脚本的 `passage_id`、`final-decision.records`、held-row `core` 假设导致只读 KeyError；已按真实 scope、final 指针及 held 结构检查，未作为生产验证结果，也没有因这些错误重跑付费请求。

检查前后保护指纹 `496de7ca0af23460e0331a0400893b74b3df5504d437fdfb358aeb699b2b5630` 与完整本批审核 / 全部 partial-resolution 历史 SHA `1a94df98f5a0b52c59af3f099b0bbe4a581f78cb770091c52ed0aef1a519641c` 均不变，缓存日志不变，父锁释放。**零新费用、预留、生产包或判定修改、SQL、下载、传输、删除及上线。** 成功来源检查不重跑；下一组件是受限的跨原 paid 窗口来源证明与科学归属修订，先实现并验证保留原件、精确字段范围和完整分母，再考虑新审核，不能直接重发原案例。

### 2026-12-07：WN 跨已付窗口归属提案完成真实来源重放与边界验证，尚未安装

新增 `aps_wn_cross_window_ownership.py`，模块 SHA `089883838b9fab3f24cfb39f1caab9d9fc4e43f11942ebcf802682ffdaa18260`，策略 `aps-wn-cross-paid-window-ownership-proposal/1`。真实报告 `aps-wn-cross-window-ownership-proposal-b5a3bd6e212c28877d606739aaaa94e0be4140d2c60db3f13708b1ab3f9ea0b7.json`，内部 proposal SHA `d2a8b4b5db4c20dfd3286675e323134af6309a512dc2f9f3474c7515d614a300`。它从原 BagIt/XML、两个实际 paid job 的完整七类 artifact 和原费用逐一重放两窗完整编译，再独立绑定当前真实 final audit；没有重新执行前一来源检查 helper，也没有调用模型。

提案固定同一 DOI、BagIt、XML、bundle、window 0 / window 1、目标 r2 和原 peer r6。每个已付 scope / request / provider / intent / HTTP / compiled / job / ledger 身份均可回溯；窗口 0 的 b19 / b56 不能改成窗口 1 的既有 paid 内容。只提出五个 core 字段变化：`method`、`method_class`、`sample`、`criterion` 和对应分类状态，分别表达电输运、粉末样品、onset；Tc / pressure / 其他条件、数量、误差、measurement context、sample form 等保持。原 11 个候选和全部 Fact / graph 原样保留，十四个未变审核案例逐一保存 hash，完整分母仍十五。原 peer correct 不会授予修订目标 correct，La indeterminate 也不会被删除。

进一步核到目标原 Fact 含“未识别 onset 或 zero”的 limitation；其依据是 window 1 的有限输入，而 window 0 的具体实验段明确 onset。**提案完整保留这条原始 limitation 及原 graph limitations，并另记原窗口范围与新来源解释。** 当前没有输出可直接编译的新 Fact 或修改后的 graph，避免一边改 onset 一边把旧窗口限制当成全篇现行结论。下一 graph/capsule 组件必须明确表示这一历史限定及其来源范围，并处理新增跨窗见证的实际处理范围；不能删除旧证据或伪称原 window 1 已处理 b19/b56。

首次测试因错误假设 final decision 自带 `batch_id`，得到 19 failed / 34 passed；原失败日志保留。按实际 schema 通过 source 的 batch、decision 的 sheet SHA 和完整 decision digest 绑定，同时补上全部 held/sibling 候选与 Fact 的逐项保护、严格整数窗口编号后，**57 项真实私有来源边界检查通过（6.78 秒）**。覆盖未知策略、错 DOI/XML/窗口/支付、原请求和返回篡改、扩 scope、删除 held/不确定案例、越权改数量/上下文、仅改单个方法而遗留错误样品、丢失旧 limitation、复用旧 correct、伪造可安装/调度/接受等情况。guard 10.19077 秒、0.53699 核、峰值 152,436,736 B，无 emergency hold。论文原文留在私有 artifact，不进入 Git 测试 fixture；未配置私有 fixture 时，实测模块收集 **1 skipped**（pytest exit 5，runner明确核对预期），不能称为 CI 已验证真实来源。加入这一收集入口后未重复已通过的 57 项内容检查。

真实 prepare 首次成功：**25.05315 秒、0.58786 核、峰值 207,093,760 B、throttle 8 秒**，无 emergency hold。私有 helper `reports/aps-wn-ownership-proposal-run-20261207.py` SHA `5799b9ceec10888bfb5edd46d65febcbb7c89bea3b54268b9029c48c65f83b60`，仅 tests / collection / prepare，禁止网络与子进程，父锁及低资源 guard 均有效。失败测试日志 SHA `0c99c23d79924613ba62eb3fdef0178969deb114a382cfee7ac6b7e280851330`；成功测试日志 `46896251f16a1cfe5f170dc1ef607d869a49b2f0361c17eb05cde037bb927465`；无 fixture 收集日志 `c44f07002d4c357379403af7035b2d12427380d768b842bce2d1485167d5ceb1`；prepare 日志 `43fc97ad12e7a2e7d05886e965c6fcf5bed24cedc9424c8e22c6565f10b91d4d`、资源回执 `eb2234f3b5bc5b6f6896aba8d4407ea1ee431925b9e62a3aa3d5f70f018f5620`，私有文件均 0600。

**installable / graph_overlay_implemented / dispatch_authorized / scientific_acceptance 均 false。** 这是已验证的来源绑定和字段修订提案，不是新运行版本、新候选图、新独立判定或发布。current e59、3520 settled / $5.143600275、500 篇、队列、缓存以及保护指纹 496de7 / 历史 1a94 均保持；零新 API、费用、预留、SQL、下载、传输、删除或上线。成功 prepare / 57 项检查不无改动重跑。下一步实现该窄范围的独立 graph/capsule 投影和历史回放路由，明确旧 partial resolution 与新 packet 的关系，再真实验证新版 source/native 兼容；不能直接发送本提案、复用旧兼容 pin 或重发原 paid job。


### 2026-12-07：WN 独立证据图与 capsule 完成，旧 final 和 partial resolution 真实重放

新增 `aps_wn_cross_window_graph.py`（SHA `d07d2f02c57f3282069597255adf37cf260e7794b18077a1106386a6eaa09a1c`），只接收已验证 b5a3 / d2a8 提案与固定原来源。真实报告 `aps-wn-cross-window-graph-fde751969fe4cec27c9b3292e3a2fc2d9678bd5608aa5c1310671a596b38614b.json`，capsule SHA `59d8c316e6794a3e18dc39a7d2c4077a8ee1d726beced4c58ef10a4c545bd697`，独立 graph SHA `f2cac1f878c654a7a19a18d354791a68692b1aae31b1d1e067507d45de38021d`。原 provider Fact 和原 graph 不改写，也没有生成能被普通 audit 安装的 packet。

图投影仅改变目标 WN window 1 / r2 的 sample label、method、method class 和 definition 的 criterion / raw；经现有 context-4 字段投影恰好对应原提案的五项 core 变化。3.83 K / 81 GPa、所有条件、误差、parameters、sample form、measurement context、结果/样品/状态/方法 ID 及其他数据均保持。五个数值/类别路径之外，明确列出四处 evidence 数组、processed / unread 和 limitation 的必要变化，禁止未列明的图变化。b19 / b56 为新增处理的两个原窗口 0 文本块：原图处理 9 块、未读 58 块；新独立图处理 11 块、未读 56 块。这里的新增处理属于离线跨窗投影，不是扩写原 paid window 1。

新版 sample、method、definition 和 sample ownership 的原文见证由通用验证器解析后逐条再次绑定真实窗口 0 的 job / scope / block SHA / 字符区间，共 17 条新字段见证。概述段不再用作被重新归属的方法和 sample_id 证据，原 evidence 数组完整保留在 capsule 的原 candidate 中。原 Fact 的“未识别 onset 或 zero”限定原样保留；新 graph 将其明确写为原 paid window 1 的历史限制，并记录窗口 0 的 onset 来源解释及尚需新审。没有静默删除原限定，也没有把旧局部输入的缺口继续宣称为全篇现行结论。

完整 native validator 同时作用于原图和新图。原图有 14 项问题，新图有 12 项，后者全部为原有问题，没有新增问题；sample label 与 method 的证据缺口被本组件解决。剩余包括 incomplete extraction、sample target_kind、pressure condition / basis、quantity kind、state/protocol identity、origin/source role 和 details_raw 的字段见证义务。**validation.valid=false 原样保存，不能把“没有新增问题”说成通用 native 验收通过。** 后续需基于真实原文处理这些义务，不能直接清除 hold、伪造 ambient / field / specimen identity 或宣称全文覆盖；不将增加证据绑定当作数值修订。

真实 replay 在原 e59 冻结环境核对全部 manifest 文件后执行：从原 BagIt/XML、两个原 paid job 的七类 artifact、实际结算账本和完整两窗编译重建提案；随后独立回放真实 final 和 `aps_partial_case_audit.resolution_record`，精确重建原 resolution `87e3d0b4...`。原 17ac incomplete 指针及原 final / partial / 旧负面均保持。capsule 保存完整旧 final decision、原 resolution、原 Fact / candidate、十个其他候选 pins 和十四个未变审核案例 pins，分母仍十五；原 WN indeterminate、peer correct、La indeterminate 不转授或删除。这个证明适用于原 e59，`future_runtime_history_route_verified=false`；未来新冻结包不能只换 compiler pin 或借用旧兼容结论。

新增 41 项私有来源检查首次通过（pytest 2.21 秒；guard 8.865869 秒、平均 0.565483 核、峰值 153,518,080 B、throttle 2 秒）。覆盖科学值/归属/样品 form/原 context/图 ID、原与新增处理范围、证据窗口/支付身份、历史限定、old verdict、分母、held 候选、capsule 篡改和伪造可安装/接受标志。真实 prepare 首次成功：32.630125 秒、0.576354 核、峰值 205,635,584 B、throttle 12 秒。缺少私有 fixture 的收集实测 1 skipped / pytest exit 5，runner 验证为预期；这不是 CI 的真实来源验证。三次 guard 均无 emergency hold，父锁释放，成功任务不得无改动重跑。

私有 helper `reports/aps-wn-graph-run-20261207.py` SHA `7b65964d8f7fa7cf7524d981c460e5029ad2bbcac8437f61bd0f82720aaea461`，仅 tests / collection / prepare，禁网络和子进程、不携带 key 或 DB 配置。日志 SHA：tests `c0a9864c5f07e08a1330ee8e771efd8f65537fd547f9b27476f18477a6d2af13`，prepare `4ec76e969877c9306f8ae44099d97d177783c300670229a079fd88a20c54e496`，no-fixture `52af1dab3c92f65a8b0484ca3297d0342145dd1a8dd20051caa315513682647e`。对应 resources SHA 为 `858578ee824d8a2c73763fb0e4382d59442828e166564e649ae88ae3454fe49b` / `7869926f493450c51ad16803979edb8c607e6828a3cc42c634ac1fd243646e41` / `e1fd12c505f004a0b7046afeccf3ca782d20c6db757783ed75b3efc6ed4ecf58`；helper、报告、日志及资源回执均 0600。论文原文没有复制进 Git。

前后 protected `496de7ca...`、完整历史 `1a94df98...`、缓存日志、current e59、3520 / $5.143600275、全部队列/审核状态保持；零 API、费用、预留、SQL、下载、传输、删除或发布。该模块没有接入全局 parser / candidate repair / ordinary audit，没有新 runtime 激活。下一组件是受限来源路由及真实必要字段见证投影，显式保留旧 e59 final / partial resolution 的历史验证路径；之后才准备新 runtime 的真来源兼容与新 case reuse，不直接调度这个 capsule。


### 2026-12-07：WN 未变科学字段的八条来源见证补齐，两个明确问题继续保留

新增 `aps_wn_field_evidence.py`（SHA `19a05eebbdffe91741a659d39ad01356599dc9fa5f671053affdfbbfcbeb87c8`），只接受固定 fde / 59d8 parent、未改变的 d07 graph 模块和原 76bd 来源。真实报告 `aps-wn-field-evidence-1b8f67a89982cc1d14eb46a705425e097868f98dc31680f6bd1d7de38426ad6a.json`，projection SHA `81cf47f8081f5050a5ae3ec8a0efde6d04c06a9856d0132695055eb643f09acc`，graph SHA `e148c0c6d506436a6e5b4c02560bd6325bf309a0a7cf37be1de52028b73d5060`。

仅在 state / protocol / result 的 evidence 数组增加八条绑定：pressure condition、pressure basis、details_raw、quantity_kind、state_id、protocol_id、origin 和 source_role。全部来自原 paid window 0 的 b56；`[774,849)` 明确 Tconset / 3.83 K / 81 GPa，`[215,900)` 包含本文 we perform、粉末样品、实测电阻和具体高压结果。每条都核对原 scope / job / 字符区间，再由通用 validator 实际解析确认对应字段。图的科学字段、core、ID、sample form、误差、conditions、limitations、processed / unread 和原历史均不变；这次绑定不能作为再次付费审核相同科学输入的理由。

通用验证问题 **12→2**，`valid=false` 保留：`incomplete_extraction` 以及 `/samples/0/target_kind` 缺少精确来源。粉末样品原 bulk 类别暂不改变，但不假造其正面见证；b19 的 bulk WC 属于另一个对比样品，b66 bulk type-II 概述也不能直接证明高压粉末样品的归属。当前有限图仍有 56 个未读块，不声称全文覆盖或召回率。不清 hold、不授予科学接受，不输出可调度 packet。

真实 prepare 重新核对该新投影所依赖的实际 BagIt/XML、两个原 paid job、完整编译、账本和真实 final；独立重建 parent capsule 后才生成新见证投影。原 partial resolution 的内容/hash 保持，实际 resolution 执行重放证明仍明确引用 fde，本轮没有伪称重新运行注册或续写历史时间。新 proof 不证明未来运行包的历史路由或 native 兼容。

新增 25 项检查首次通过（pytest 2.93 秒；guard 6.471762 秒、0.553023 核、峰值 152,551,424 B）。真实 prepare 首次成功：26.508933 秒、0.564713 核、峰值 207,503,360 B、throttle 10 秒。无私有 fixture 时 1 skipped / pytest exit 5 按预期处理，guard 6.109064 秒、0.449739 核、151,896,064 B。无 emergency hold，父锁释放。成功的 25 项检查、prepare、collection 不无改动重跑，前序 57/41 检查和旧成功 helper 均未重跑。

私有 helper `reports/aps-wn-field-evidence-run-20261207.py` SHA `c4f1ff5f1f523ecb7d0b7a6be8e9929773d04c8dffc6c9cc89c3d42849327596`。tests / prepare / no-fixture 日志 SHA 分别为 `58aab6c434c31134abdf696c33bbb2c95a086fc1e7e8ba09572ab8f6deff974d` / `2e0657e8cf30c0e1b61b08a9f1e4d9de75f143a0556fed41c0411f8114f678c9` / `2c3bbca0a4fcf4e00bad55fced988ad803c2c0b2674020bc489f13e458078a43`；资源回执 SHA 分别为 `258287e71e267c593e3c014c81d8ec97a47f23a66369e1e50216c2b07985765f` / `8c4c07fc18216a93aeab094d96832c1c93d34c9308f55d36581769d8b5a22f90` / `859b73aec1ba6d6c58d703099136abd8fc252d9e8f01c083c328cb6108cf96da`。全部私有报告/日志/helper 0600，原文不进 Git。保护 496de7、历史 1a94、缓存、e59 / 3520 / $5.143600275 / 500 及队列均不变，零 API、预留、SQL、下载、传输、删除或上线。

进一步逐字段比较 1b8 的新 core 与 76bd 的原 window 0 / r6 core，**唯一差异是 `measurement_context_raw`**：目标保留 `at 81 GPa`，peer 是原 Van der Pauw / DAC 方法说明。其余包括方法、粉末样品、onset、数值条件完全相同。原有限 preflight 的 `semantic_core` 只排除外层 row_id / original_context / context_ids / context_part，仍包含 core 的 measurement_context_raw 和 anchors，不能据此声称它已经识别并阻断这个近重复。下一组件优先建立针对这一已付 peer 的有限科学输入比较与非付费历史验证边界，再处理安装路由；不能仅依赖旧 hash 不相等就授权新支付。原 peer correct 不能直接套给目标，目标 indeterminate 和完整十五分母继续保留。没有以这一比较改变原判定，也没有生成新 paid 请求。
