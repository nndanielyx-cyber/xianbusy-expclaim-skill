## v2.1.0-public.1 (2026-12-15)

- 公开脱敏版：由私有仓 v2.1.0 脱敏而来（脱敏清单见 脱敏说明.md）
- 修复：test_smoke.py `--data` 现已透传 validate_data/gen_plan（此前仅本进程生效）
- 新增：`sample-data/` 虚构演示数据集，开箱跑通 14 项冒烟断言（SMOKE OK）
- 占位：EKP 域名/内部 ID/发票号/城市全部虚构，适配步骤见 README

# CHANGELOG — xianbusy-expclaim-skill

版本号遵循语义化：主版本=流程/字段口径变化，次版本=新能力，修订号=修 bug。**每次升级：改 SKILL.md frontmatter 的 version → 本文件加条目 → 重打 zip（版本化命名）→ 本地 git commit + tag → 资料库覆盖「latest」节点。**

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

**兼容性**：数据契约不变；14 项冒烟断言在 DSL+数据外置改造后全部通过；gen_v4 产物 69867 字节 node 校验通过。回滚：git tag v2.0.0 或 versions/ 下的 v2.0.0 zip。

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
