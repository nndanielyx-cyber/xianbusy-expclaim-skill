## v2.1.4-public.5 (2026-12-15)

- 同步私库 v2.1.4：`common.py → data_dir()` 公共入口目录/文件自适应——`--data` 四态语义统一（CLI 目录 / CLI 文件路径 / 环境变量 / 缺省），一处修全链（gen_plan/gen_fill/gen_v4/gen_verify/gen_patch/test_smoke 全部对齐）
- 上版登记的「文件路径输入挂 gen_plan 侧」边角闭环；Mac 端四态实跑各 15/15 SMOKE OK（公开版虚构集含文件路径态）
- CLI 路径验证自本版起由挂账转**常态验证项**

# CHANGELOG — xianbusy-expclaim-skill

版本号遵循语义化：主版本=流程/字段口径变化，次版本=新能力，修订号=修 bug。**每次升级：改 SKILL.md frontmatter 的 version → 本文件加条目 → 重打 zip（版本化命名）→ 本地 git commit + tag → 资料库覆盖「latest」节点。**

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
