## v2.2.0-public.6 (2026-12-16)

- 同步私库 v2.2.0（不发版口径同步）：不含税/税额两分类口径 + gen_fill `amt−tax` 公式修复；人工增补口子（add_manual + W4 提醒 + gen_patch 两段式留痕）；购买方硬性条件（requiredBuyerTaxId 占位 + E7 校验）；冲销净额规则（credit/creditOf，红字票永不入单、换开蓝票按净值计入，T3 基线 12→11 行）；新增 release.py 发版流水线 / run_eval.py 浏览器评测 / gen_asserts.py 数据驱动断言 / backfill_seller.py
- 脱敏映射扩展：真实购买方税号→占位、新增商户（思邦客/中和丰源/汉庭）→示例名、CHANGELOG 述及的库外发票号→27 前缀虚构续号（共 67 号映射）
- sample-data 同步红字票标记归位；CLI 目录/文件路径两态 15/15 SMOKE OK 实跑

# CHANGELOG — xianbusy-expclaim-skill

版本号遵循语义化：主版本=流程/字段口径变化，次版本=新能力，修订号=修 bug。**每次升级：改 SKILL.md frontmatter 的 version → 本文件加条目 → 重打 zip（版本化命名）→ 本地 git commit + tag → 资料库覆盖「latest」节点。**

**攒批模式（2026-12-16 起）**：日常小改动只进本地 git（本节 Unreleased 攒批留痕，随时可回滚），攒到一组相关的再统一出 tag+zip+资料库；紧急硬规则（如红线类）才单独发版。

## v2.2.0 (2026-12-16)

**不含税/税额口径全面核查（用户 2026-12-16 提出，全量 7 单 60 行比对）**
- 发票两分类口径：有单列税的票 `notTax=发票金额−票面税额`（不含税+税额=发票金额）；只有总额的票（火车票/行程单/定额票）不虚拆，notTax=发票金额、tax 留空。
- **gen_fill.py 公式修复**：notTax 原用 `claim−tax`，限额行（claim≠发票金额）算错——T1 p014（票 ¥498 限额 ¥400）实填 371.81，正确 469.81。改为 `amt−tax` 后重新生成全部 fill 指令产物。
- **T1 草稿已定点修正并重新暂存**（fdNotTaxMoney[0] 469.81，暂存成功，重开终验一致）；其余 59/60 行经 EKP 实读↔票面税额逐行比对全部符合两分类口径，无需改动。
- 对账经验：明细字段真前缀是 `fdExpenseProjectDetailForms[i].*`（非 fs）；暂存跳转后 `__WIN_Tx` 引用失效需重挂。

**EKP 全量实读审计 + 申请金额勾稽模型定稿（用户 2026-12-16 追问「金额对不上为何能暂存」触发的系统核查）**
- 机制澄清：EKP「暂存」只校验表头必填项不做金额勾稽，硬校验在提交节点——错值可暂存但不可能错着提交，系统安全网未被绕过；所有修改均在标准编辑页像人工一样完成，未绕过任何接口/校验。
- 7 单 60 行实读↔票面逐行比对：金额(不含税)零差异、不含税+税额=价税合计零误差；申请金额勾稽 7/7 平（模型=住宿按限额取小 + 补贴 100/天；T1 住宿 498 只算 400 为用户拍板口径）。
- 必填项/附件审计：附件以查看页 `sysAttMain.do?method=download` 下载链接为准（编辑页 DOM 扫描看不到异步渲染的附件区，脚本误报已澄清）；T3 缺哈啰租车订单截图 1 张已补传落库（14/14），其余 6 单附件数与计划完全一致。
- **附件补传技术沉淀**：蓝凌 WebUploader 隐藏 input `__landray_fileuid_*` 直接 set_input_files 不触发上传管线；**png 会被前端 accept 白名单（image/jpeg/pdf/ofd/xml）静默过滤**——原样转 jpg 后经页面全局 `Attachment_ObjectInfo[uid].uploadObj.addFiles([File])`（与人工上传同一管线）上传成功，暂存落库。
- 发票私库 4 张 T3 票 `notTaxFace` 补齐，票面口径 65/65 全覆盖；T1 草稿完整 fdId 找回（e0a1688ebae3bccdedcd967dc4f6f547）。

**人工增补口子（用户 2026-12-16 提出：手撕定额/人工机打票等无电子链路票据需要人工增补通道；同日追加：增补后数据必须留痕）**
- `invoices_schema.json`：新增 `manual=true` 手工补录票模板（no/_source 可空、金额/日期/类别/行程手填、invTypeId 缺省走 gen_v4 兜底）。
- 新增 `add_manual.py`：一条命令补录手工票（自动分配 mNNN、manual=true、added 记时间与来源、`--dry-run` 预览），打印下一步指引（重新暂存 or gen_verify 对账）。
- `validate_data.py`：新增 **W4** 手工票提醒（核对票面金额/日期/行程归属）；manual 票天然豁免 E5 发票号查重/E6 红线文件名/W3 文件存在性（no/_source 空自动跳过）。
- `gen_plan.py`：manual 票正常进明细行，行 remark 自动带「**手工补录**」痕迹便于页面复核；免打「购买方未识别」⚠（补录动作本身即人工确认）。
- `gen_patch.py`：**两段式数据留痕**——`--invoice` 定位 + 含可同步字段（date/invoiceNumber/invMoney/invTax）时生成指令同时记 `_patchLog` **pending**；页面执行成功后 `--mark-applied` 落账（pending→applied 并同步 date/no/amount/tax）；claim/用途/地点等解耦字段只留痕不回写；`--row` 模式无法映射记录，提示走 add_manual。实测：pending→落账→date/amount 更新+日志完整。
- 暂存链路确认全量覆盖语义（fillA 第一步清行再逐行重填）→ **数据是唯一事实源：页面/工具的人工改动必须回流数据，重新暂存前 gen_verify 必须对平**；红线规则对手工增补不豁免。

**购买方抬头硬性条件（用户 2026-12-16 拍板：留下的一定是示例院+税号）**
- `config.json → standard`：新增 `requiredBuyerTaxId: 91310000MA1EXAMPLE0`（抬头名单沿用 buyerNames，含全/半角括号两种变体）。
- `parse_invoices.py`：新增 buyer/buyerTaxId 提取——标记法（票面同时含要求抬头+税号 → 合规；`名称:个人` → 个人；dzfp 文件名第二段销售方/购买方混用，**不作判定依据**），判不出留空。
- `gen_plan.py`：buyer 已识别且非示例院 → 🚫 剔除（同红线抬头四道防线）；buyer 空 → ⚠ 请人工核对抬头。
- `validate_data.py`：新增 **E7** 购买方非示例院阻塞级校验。
- 存量审计（88 份票面文本逐票核对）：**59 张合规**；5 张购买方非示例院——示例建筑×2（红线 seller 已剔除）、滨城示例餐饮餐饮（招待费整类剔除）、示例大酒店（错票已剔除）、T3 红字加油票（buyer=个人，credit+excluded 双标记）——**全部已在不入单状态，无需改计划**；23 条无法判定全是佐证材料（无购买方概念）；_batch 外的 p090（示例连锁溪山专票）从邮箱副本核实合规并回填。
- 计划结果零变化（T1–T7 合计不变），双模式冒烟全绿。

**示例宾馆酒店票核实（邮箱待人工项销账）**
- 诺诺网【溪北市示例宾馆】发票通知（26000000000000000001）链接取票失败进待人工清单——经用户提醒，人工下载件早已在库：`10月-12月报销/住宿/` + 已归档 T6 行程目录，数据已入账（T6 住宿 ¥419）。**待人工清单销账**。
- 同批链接取回的清源示例宾馆宾馆专票（26000000000000000008，¥360，buyer=示例院✓）与库内 T6 记录同号，L3 台账判重无重复计数。

**冲销净额规则（用户 2026-12-16 拍板：冲销类票据不入报销单，只取净值；同日邮箱复核后修订）**
- `parse_invoices.py` 金额解析修复（**根因**）：原正则不捕获负号且用 max 取值，红字发票 ¥-288.36 被当正数——「两张同额正票」是假象。现优先取「价税合计（小写）」行（含负号），红字票自动识别 `credit=true` 并从备注提取 `creditOf`（被红冲蓝字发票号）。
- `gen_plan.py` 冲销逻辑修订（**不再与同额正票盲目配对**——T3 曾因此把换开蓝票误删）：红字票本身永不入单；只处理票面备注指定的 creditOf——全额红冲两者均不入、部分红冲蓝票按净额计入、creditOf 不在收集范围（红冲后换开场景）则换开蓝票按净值正常计入。
- `validate_data.py`：红字票（负金额）跳过税额≤金额校验（-33.17>-288.36 数值成立但对红字票无意义）。
- 数据修正：credit 标记归位——26000000000000000046 为红字票（¥-288.36，购买方=个人，creditOf=27000000000000000002 原蓝票，不在收集范围）；28966605 为换开有效蓝票（购买方=示例院）→ **T3 新口径 11 行 / ¥4030.80（比误删口径多回净值 ¥288.36，用户确认）**。
- 邮箱复核（qqmail-claim，检索窗口放宽至 11-01）：51 张邮件 PDF 唯一加油票为 12 月行程中石化 ¥197.67（已在库）；**T3 无漏收加油票**，被红冲原蓝票 30666855 邮箱/本地均不存在。
- ✅ **T3 草稿已按新口径重新暂存（2026-12-16 用户确认后执行）**：草稿列表定位（金额 4319.16 → fdId）→ `method=edit` 编辑页 → fillA 清行重填 11 行（¥3530.80+补贴 500=**¥4030.80**，单张 288.36 换开蓝票，红字票行/附件均已消失）→ _up 14 个附件全入队 → 暂存「您的操作已成功」→ 重开终验+列表回读均 ¥4030.80。执行注意：暂存跳转后 `__WIN_Tx` 引用失效，需在新上下文重挂再跑对账脚本。
- 基线/数据驱动冒烟断言同步（T3 11 行），全绿。
- ⚠ 邮箱批次待人工：诺诺网【溪北市示例宾馆】发票通知链接取票失败（`示例票据/邮箱收票/_待人工清单.json`）。

**销方字段提取（识别短板补齐 + 存量回填）**
- `parse_invoices.py` seller 提取重写（宁缺勿错）：『销售方』区块名称行优先（须带公司后缀、排除标签词/购买方）→ 全文公司名剔除购买方后**唯一候选才返回**；购买方名单入 `config.json → standard.buyerNames`。
- 新增 `backfill_seller.py`：存量回填（票面文本优先、文件名兜底同样排除购买方；旧值不动，回填留 `sellerPrev`）。存量 91 票：**40 条回填**（示例大酒店/悦都/希尔曼/滴滴系/高速公路集团/赫程国际等，示例建筑红线票 p001/p002 seller 已实）、25 条诚实报缺（多为铁路电子客票，票面无销售方区块，红线风险极低，留人工补）。
- 教训沉淀：发票文件可能按**购买方**命名、负数票 OCR 可能吃掉负号——文件名兜底同样排除购买方。

**冒烟断言自动生成（新批次回归保障）**
- 新增 `gen_asserts.py`：暂存+对账验收通过后冻结 fill_plan → `asserts_batch.json`（每趟行数/每行金额/补贴/合计/附件数）。
- `test_smoke.py` 双模式：基线模式（T1–T7 写死，缺省）+ `--asserts` 数据驱动模式；通用不变量两模式都跑（invTypeId 完整/blockedSellers 红线/orphan=0）。往返实测：7 趟全对平。

**发版一键流水线**
- 新增 `release.py`：编译→冒烟→skill 纯净检→CHANGELOG 防漏记闸门→版本号更新→双 zip（含包内泄漏断言）→本地 git commit+tag（不 push）。`--dry-run` 预演。
- 实测：v2.2.0 发版即 [5]–[7] 打包/提交段首跑，全流程验证通过。

**浏览器控制改进（工具层，browser-agent v1.1.0）**
- `scripts/browser_agent.py` 新增五方法（15 项实测全过，含 CDP attach 断连后浏览器存活验证）：
  - `tabs` / `switch_tab`：多标签页列举与切换——跟踪页被用户关闭后可立即恢复，不再整链报废；
  - `new_tab`：`context.new_page()` 开窗导航，浏览器 API 级，根治弹窗拦截坑；
  - `wait_for`：selector/text/js 三态显式等待，替代盲 sleep；
  - `attach`：CDP 接管已运行浏览器（serve --cdp 或运行时 attach），此模式 close 仅断连不关用户浏览器（实测 Chrome/160 断连后存活）；
  - `launch` 护栏：已有会话拒绝重复 launch（防误开新实例），`force:true` 越过；附带支持 `args` 透传。
- **顺手修掉历史 bug**：`close()` 关闭后不清引用，导致护栏误判「已有会话」（v2 护栏上线后暴露）。
- 诚实边界：attach 需目标浏览器带 `--remote-debugging-port` 启动，用户日常 Chrome 一般没开——真正接管用户现成窗口仍需用户配合或改用 Chrome 快捷方式加参数；EKP 场景下重开+storage_state 恢复登录态仍是主路径。

**浏览器控制改进（skill 层）**
- 新增 `scripts/run_eval.py` — browser-agent eval 安全包装：
  - JS 从文件读、直接 HTTP POST `/rpc`，**根治双层 JSON 转义失败**（含 `&&`/引号实测通过）；
  - `probe` 子命令：/health + document.title 带重试探活，exit 0 活 / 2 服务未起（附「勿盲 launch」指引）/ 3 通道异常——防误开新实例翻掉用户浏览器；
  - `--win WIN_Tx`：自动包目标窗口上下文执行，窗口断连时显式报错（exit 3），不再静默返回 undefined；
  - `--out` 完整响应另存。
- `Agent直填通道.md` 一节改写：run_eval 为推荐入口，底层直连降为兜底；四种用法+退出码表。
- 验证：py_compile 通过；mock 服务 4/4 实测（probe 存活/普通 js 含 `&&`/--win 存活/--win 断连）。
- 工具层（browser-agent 本体）tabs/attach/wait 三件套**未动**，单独一轮再改。

## v2.1.4 (2026-12-15)

**修 bug（Mac 端收口发现的边角，公共入口一处修全链）**
- `common.py → data_dir()` 目录/文件路径自适应：`--data` 传 `.json` 文件路径或实际存在的文件时自动取其所在目录。gen_plan/gen_fill/gen_v4/gen_verify/gen_patch/test_smoke 全部经此函数，**一处修全链对齐**，不再逐脚本打补丁。
- validate_data（v2.1.3 已自适应）不受影响；缺省数据目录解析逻辑不变。

## v2.1.3 (2026-12-15)

**修 bug（Mac 端收口四检暴露的半缺陷，方案②）**
- `validate_data.py --data` 语义对齐：接受**目录或文件路径自适应**（目录时自动拼 `invoices_full.json`），与 gen_plan/common 的目录语义一致。此前 test_smoke 透传目录会撞 `[1/3] IsADirectoryError`（gen_plan 收目录正常）。
- test_smoke 透传保持原样（继续传目录）。环境变量路径不受影响的结论经 Mac 端四检确认；CLI 路径现纳入固定验证项。

## v2.1.2 (2026-12-15)

**修 bug（外部提醒，公开版自带补丁、私库版本轮补齐）**
- `test_smoke.py` `--data` 不透传缺陷：此前 `--data` 只用于读回 plan，未传给子进程 validate_data.py / gen_plan.py——传非缺省数据目录时，体检和 plan 生成跑在缺省目录、断言却对 `--data` 目录，结果错位。修复：`--data` 一并透传两个子进程。
- 回归：缺省目录 15 项断言 SMOKE OK；`--data` 显式传参路径因本机沙箱拦截未能实跑，留待下轮或 Mac 端收口时验证（修复为两行透传逻辑，代码审查无歧义）。

## v2.1.1 (2026-12-15)

**红线抬头规则（用户 2026-12-15 晚下达）**
- 新规则：发票抬头（销方名称或文件名）含「上海示例建筑」字样的发票**绝对不进 EKP**——不填明细、不传附件、不计附件数。名单配置化：`config.json → blockedSellers.list`。
- 四道防线落地：① validate_data.py 新增 E6（未标记 excluded 的红线票直接 ERROR 阻塞填报）；② gen_plan.py 命中即跳过并打印 🚫 告警（匹配 seller+_source，防卖家字段缺失漏网）；③ 油猴模板选票过滤加 `isBlockedSeller`；④ test_smoke 断言 p001/p002 与任何示例建筑票不进计划（14→15 项）。
- 数据处置：现存 2 张示例建筑票（p001 ¥1005 / p002 ¥548，T3，类别=其他）核实**从未进过 EKP**——本被「业务招待费整类排除」规则挡掉；现显式标记 excluded=true + excludedNote 留痕。7 张已暂存单据不受影响（T3 明细 12 行、附件数与实绩一致，冒烟对账 7/7 平）。

## v2.1.0 (2026-12-15)

**数据与能力分离（硬边界）**
- 真实票据数据移出 skill：`invoices_full.json` 迁到用户级私有目录 `~/.workbuddy/data/xianbusy-expclaim-skill/`（fill_plan.json 与 gen/ 指令文件同住）。**skill/Git 仓/发布链只装能力，真实数据只住私库；发布链留给脱敏版**。
- 新增 `scripts/common.py`：数据目录解析（`--data` > 环境变量 `XIANBUSY_EXPCLAIM_DATA` > `~/.workbuddy/data/xianbusy-expclaim-skill` > 兼容 v2.0 旧布局）+ 表单 profile 校验。全部 gen_*/validate_data/test_smoke 统一走它。
- skill 只留 `scripts/invoices_schema.json`（schema+字段说明+样例）：新批次报销复制 schema → 填充 → 放数据目录。
- gen_fill/gen_verify/gen_patch 的指令产物统一输出到 `<数据目录>/gen/`，skill 目录不再被会话产物污染。

**佐证配对 DSL 化**
- `config.json → voucherMatchers` 从「关键词字典」升级为「规则数组」：每条 `{type, keywords, strategy, 参数}`，strategy 分发到 gen_plan.py 内置算法（didiAB/tailNum/byDate/toCat）。新票据形态改 config 加规则即可，全新算法才动代码；未知 strategy 与未匹配佐证一律落 `_orphan` 并告警。

**表单 profile 框架（单据类型扩展起步）**
- `config.json → formProfiles`：`earlyProject`（status=tested，T1–T7 实测）与 `travelExpense`（差旅费报销单，status=scaffold 骨架）。**scaffold 表单 gen_fill/gen_verify/gen_patch 直接拒绝执行**，防止字段 ID 猜测填报；实测补齐 profile 后把 status 改 tested 即可启用。

**兼容性**：数据契约不变；14 项冒烟断言在 DSL+数据外置改造后全部通过；gen_v4 产物 69867 字节 node 校验通过。回滚：git tag `expclaim-v2.0.0` 或 versions/ 下的 v2.0.0 zip。

**tag 命名空间**：skill 版本 tag 改用 `expclaim-v*` 前缀（expclaim-v2.0.0 / expclaim-v2.1.0），与 BrainHub 远程仓的 v1.x/v2.x tag 线隔离，避免同仓共存时撞名误指。

## v2.0.0 (2026-12-15)

**新能力**
- `scripts/config.json` 单一来源：补贴标准、住宿封顶（一档城市/金额）、出发地、费用类型 ID、发票类型 ID、佐证关键词全部配置化；gen_plan/gen_fill/gen_v4/template.js 统一读取。**改标准只改这一个文件**。
- `scripts/validate_data.py` 数据体检闸门：日期格式/金额勾稽/tripId/住宿 nights/发票号重复/文件存在性，ERROR 阻塞填报。
- `scripts/test_smoke.py` 冒烟测试：14 项断言固化实测结果（T1 临江封顶 400、T4 北原两晚/云溪一晚、T3 剔票、各趟补贴与合计），改脚本后回归保障。
- `scripts/gen_verify.py` 暂存后对账：生成 `_verify_T*.json`，读回已填/已暂存窗口的明细与 fill_plan 逐行比对（金额/用途/附件数/收款金额/核销项目规则），mismatches=[] 即对平。
- `scripts/gen_patch.py` 草稿局部修补：按发票号/行号定位，改字段（金额/用途/备注/发票类型等）、重算收款金额、改附件张数，附暂存/校验指令。
- 发票类型推导低置信告警：无票面文本或落兜底 qtZZ 时明确列出「需人工确认」。
- 佐证类型关键词可配置（voucherMatchers），新命名模式改 config 即可，无需动代码。

**规则变更**
- 住宿发票仅预订平台代开的需要入住证明；实际商家直开的不需要（缺入住证明不算体检缺口）。
- 商家直开住宿票的业务日期改用发票备注「入离日期」起日。

**兼容性**：数据契约不变；T1–T7 实测数字全部通过回归（test_smoke）。回滚方式见下。

## v1.1.0 (2026-12-15)

- 合并 `xianbusy-invoice-organizer`（阶段一整理发票）入本包，两阶段数据契约（invoices JSON）明确。
- Agent 直填链路沉淀：gen_plan.py / gen_fill.py 泛化（--trips/--root/--only 参数），references/Agent直填通道.md。
- 行程表更新为最终暂存口径（含补贴/封顶/剔除）。

## v1.0.0 (2026-12-15)

- 初版：T1–T7 共 91 票全部实测暂存成功（油猴面板 + agent 直填双通道）。

## 回滚方式（任选其一）

1. **版本化 zip**：`WorkBuddy/2026-12-15-11-01-32/versions/` 下保留各版 zip，解压覆盖 `~/.workbuddy/skills/xianbusy-expclaim-skill/` 即回滚。
2. **本地 git**：`WorkBuddy/2026-12-15-11-01-32/xianbusy-expclaim-skill-repo/` 每版一个 tag（`git tag` 查看，`git checkout v1.1.0 -- .` 恢复）。
3. **资料库**：latest 节点覆盖更新；如需回滚远端，把旧版 zip 重新上传覆盖即可。
