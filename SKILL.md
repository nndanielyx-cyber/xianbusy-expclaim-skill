---
name: xianbusy-expclaim-skill
version: 2.2.0
description: 差旅报销全流程（阶段一整理发票 + 阶段二 EKP 填报），两阶段可独立执行也可一条龙。当用户说「整理发票」「发票整理」「按行程归档」「识别发票」「核对佐证」时执行阶段一：把一批报销发票/票据（PDF/图片）整理成结构化数据并按出差行程归档，配对佐证材料。当用户说「填写报销」「报差旅」「EKP 报销」「填报销单」「暂存报销单」时执行阶段二：按行程把发票明细填入 EKP 报销系统（ekp.example.com）、上传行级附件并暂存，提交由用户本人核对后点击。若用户说「报销一条龙」则两阶段连跑。
agent_created: true
---

# 差旅报销一条龙（xianbusy-expclaim-skill v2.2.0）

> 版本与回滚：见 `CHANGELOG.md`。改标准只改 `scripts/config.json`；升级前先看变更日志，出问题按日志回滚到旧版 zip / git tag。

## 数据与能力分离（v2.1 起的硬边界）

**skill 只装能力，真实数据永不入 skill / Git 仓 / 发布链**。票据主数据住用户级私有目录：

```
~/.workbuddy/data/xianbusy-expclaim-skill/
├─ invoices_full.json   真实票据主数据（敏感，仅私库）
├─ fill_plan.json       生成的填报清单（可再生成）
└─ gen/                 每次生成的 eval 指令文件（_fillA/_up/_fin/_save/_chk/_verify/_patch）
```

- 路径解析优先级：`--data` 参数 > 环境变量 `XIANBUSY_EXPCLAIM_DATA` > 上述缺省目录 > 兼容 v2.0 旧布局（scripts 目录）。公共实现在 `scripts/common.py`。
- skill 目录只留 `scripts/invoices_schema.json`（schema + 字段说明 + 样例）：新一批报销复制 schema → 逐票填充 → 放进数据目录。
- **为什么要分**：真实数据（91 票金额、公司名）决定 skill 只能住私库；发布/分享链路只对脱敏版有意义。给他人或公开环境用，先脱敏生成独立数据。

## 流程全景

```
阶段一 整理发票                          阶段二 EKP 填报
一批杂乱 PDF/图片                        invoices_full.json（含 tripId/nights/invTypeId）
  → Step1 盘点 → Step2 提取文本/图片       → gen_plan.py 生成填报清单(fill_plan.json)
  → Step3 识别结构化字段                   → gen_v4.py 生成油猴脚本 或 gen_fill.py 生成指令文件
  → Step4 切分行程+配对佐证                → 浏览器填明细+传行级附件+收款金额
  → Step5 按行程归档(文件夹+CSV)            → 暂存（唯一验收标准）→ 用户本人提交
  → invoices JSON + 归档目录 ──接力──▶
```

**两阶段可独立使用**：只说「整理发票」就只跑阶段一；只说「填写报销」就只跑阶段二（数据未就绪时先向用户要阶段一产物，或询问是否现跑阶段一）。数据契约见下节，这是两阶段唯一的交接面。

## 数据契约（两阶段交接面，双方都必须遵守）

阶段一产出的 invoices JSON（最终定稿后即 `invoices_full.json`），每条记录至少含：

| 字段 | 含义 | 阶段二用途 |
|---|---|---|
| `no` / `amount` / `tax` | 发票号 / 价税合计 / 税额 | 明细行金额三件套 |
| `date` | **业务日期**（非开票日） | 选票 + 明细行日期 |
| `category` | 类别（住宿费/机票/高铁/市内交通费/加油费/租车费/退票费…） | 费用类型映射 |
| `dir` / `from` / `to` / `flight` | 方向(out/back)/出发/到达/航班 | 行程切分依据 |
| `tripId` / `tripName` / `cities` | 行程编号 / 目的地城市串 / 涉及城市 | 单票入单、住宿封顶城市判定 |
| `isVoucher` | 是否佐证（true 则不进明细金额） | 剔除出明细、配对上传 |
| `dateBasis` | 业务日期依据 | 人工复核 |
| `_source` | 相对原始目录路径 | 归档复制、b64 上传 |
| `nights`（住宿票） | 实际晚数（票面「天N/间N」核实，商家填错按实际修正） | 住宿封顶计算 |
| `invTypeId`（正式发票） | EKP 发票类型选项 ID（缺省由 gen_v4.py 按票面正文推导） | 发票类型下拉 |
| `excluded` | 剔除标记（错票/不入报销） | 不入明细、不计附件数、不传附件 |

阶段二扩展字段（nights/invTypeId/excluded）由用户核实后补入，阶段一不必产出。

---

# 阶段一：整理发票与按行程归档

触发词：「整理发票」「发票整理」「按行程归档」「识别发票」「核对佐证」。

## 四条硬规则（最高优先级，任何步骤都不得违反）

1. **一个行程 = 一次往返闭环**：从出发城市（如上海）出发 → 回到同一城市算一趟。每张报销单只装一趟，绝不跨行程。行程边界必须由交通票的**出发站/到达站**确定（离沪→最近回沪闭合），不能只靠日期区间猜。日期区间内若藏着两趟（如飞北京 + 高铁望州），必须分开。
2. **开票日期 ≠ 业务日期**：选票/归档按真实业务日期，不是发票开票日。业务日期取自：机票备注里的航班日、入住证明的入住日、高铁票的乘车日、滴滴按金额配对的行程单乘车日、加油/通行费的票面日期。**一律不用开票日兜底本批数据**。
3. **发票与佐证一起走**：正式发票进明细金额行；登机凭证、滴滴行程单、入住证明、租车验车单、订单结算截图只作附件佐证，**不进明细金额**。同一行程的发票和佐证按来源文件名/订单信息配对，一起归档。
4. **佐证不限标准格式**：订单详情截图、结算单等"只有订单信息"的材料（凭订单号/取还车时间/金额能配对即算佐证），不必是规范证明。见 `references/recognition_rules.md`。

## 工作流（六步）

### Step 1：盘点原始文件
列出根目录全部文件（含子目录）记录总数。压缩包（.zip）通常是内部 PDF 的副本，解压后不必重复归档。中文/空格路径的 PDF 需先复制到纯英文短名路径（Step 2 处理）。

### Step 2：批量提取 PDF 文本/图片
用 `scripts/extract_text.py` 生成 `pNNN.pdf` 英文短名 + `map.json` 映射 + `_batch/pNNN.md` 文本。
- 关键坑：PDF 工具处理中文/空格路径报 `exit 4 (cannot read input PDF)`，必须先复制成英文短名。
- 扫描件（登机凭证、验车单、订单截图）没有文字层——**必须转 PNG 后用看图方式识别**，不能按文件名猜。登机凭证文件名毫无规律，血泪教训。
- 工具用法见 `references/tooling.md`（优先环境内置 workbuddy-pdf CLI）。

### Step 3：识别结构化字段
用 `scripts/parse_invoices.py` 从 `_batch/*.md` 提取发票号/金额/税额/开票日期/业务日期/类别/出发到达/方向，输出解析 JSON。
- 金额取所有 `¥` 后数字最大值（价税合计通常最大）；税额从「合计 ¥金额 ¥税额」行取。
- **此步只做机械提取，业务日期/行程归属需人工或按规则复核**。各类别业务日期取法见 `references/recognition_rules.md`。

### Step 4：切分行程 + 配对佐证（最易出错，务必按 `references/trip_rules.md`）
1. 列出全部交通票（机票/高铁/火车/租车）标方向；按日期排序「离出发地→最近回出发地」闭合成趟，得 N 个 `tripId`。
2. 每张票打 `tripId`/`tripName`/出差区间。
3. 佐证配对体检：机票段数=登机凭证张数？滴滴发票=行程单？住宿发票=入住证明（**仅预订平台代开的发票需要；实际商家/酒店直开的不需要**）？租车发票=验车单/结算单？**逐趟核对列缺口让用户补**。
   - 🔴 **租车强制规则**：每张租车发票**必须**配还车验车单或订单结算单（按订单号+取还车时间+金额核对），缺一明确报告，不得静默归档。金额允许税费口径差异。
4. 佐证标 `isVoucher=true`。

### Step 5：按行程归档
用 `scripts/organize_by_trip.py` 按 `tripId` 复制文件（原文件一律不动）：

```
按行程整理/
├─ T1_2026-10-14至10-15_上海-滨城/
│   ├─ 01_明细发票/    （正式发票，文件名带类别前缀）
│   └─ 02_佐证材料/
└─ 整理清单.csv        （utf-8-sig，Excel 可直接打开）
```

文件夹命名规则：`T{编号}_{往返起止}_{出发地}-{目的地}`。
- 目的地以**有住宿发票/入住证明**的城市判定；仅中转不显示。
- 多目的地按业务日期顺序 `-` 连接；连续同城市只写一次；**非连续的重复城市必须保留**（溪山-白石-溪山 不可去重成 溪山-白石，用户明确要求）。
- 城市粒度用发票上的具体地名（滨城/清源/云溪…），出发地用 `--home` 参数（默认上海）。
- 图片类佐证（.jpg/.png）也要复制；归档后做数量/金额校验。

---

# 阶段二：EKP 前期项目报销自动填报

触发词：「填写报销」「报差旅」「EKP 报销」「填报销单」。

按「一次往返上海 = 一个行程 = 一张报销单」，把 invoices_full.json 填入 EKP「前期项目报销-综合费用」：明细行、发票类型、用途、住宿费封顶、出差补贴行、行级附件、收款金额，最终暂存。**提交必须由用户本人核对后点击。**

## 资源

- `scripts/config.json` — **标准与 ID 单一来源**（补贴/封顶/出发地/费用类型 ID/发票类型 ID/佐证配对 DSL/表单 profile）。改标准只改这里。
- `scripts/common.py` — 数据/配置路径公共模块（--data 解析、scaffold 表单阻断）。
- `scripts/invoices_schema.json` — invoices_full.json 的 schema 模板（字段说明+样例），新批次报销从这里起步。
- `scripts/validate_data.py` — 数据体检闸门（ERROR 阻塞填报）：日期/金额勾稽/住宿 nights/发票号重复等。填报前先跑。
- `scripts/test_smoke.py` — 冒烟测试：固化实测数字的回归断言，改脚本/配置后必跑。
- `scripts/gen_plan.py` — 生成 `fill_plan.json`（明细行+佐证 DSL 配对+补贴行+住宿封顶）。行程日期可传 `--trips trips.json`，缺省按票据业务日期 min~max 自动推导；票据根目录 `--root`（默认 `示例票据/2026下半年`）。
- `scripts/gen_fill.py` — 把 fill_plan 每趟生成 5 个 eval 指令文件，输出到 `<数据目录>/gen/`。
- `scripts/gen_verify.py` — 暂存后对账：生成 `_verify_T*.json`，读回窗口明细与 fill_plan 逐行比对，mismatches=[] 即对平。
- `scripts/gen_asserts.py` — 冒烟断言自动生成：暂存+对账验收通过后，把当前 fill_plan 冻结成 `asserts_batch.json`；之后 `test_smoke.py --asserts` 数据驱动回归，新批次不用手写断言。
- `scripts/backfill_seller.py` — 存量数据销方回填：从票面文本/文件名回填缺失 seller（宁缺勿错：销售方区块优先、购买方剔除、唯一候选才可信）。
- `scripts/release.py` — 发版一键流水线：编译→冒烟→纯净检→CHANGELOG 防漏记闸门→版本号→双 zip（含泄漏断言）→git commit+tag；`--dry-run` 预演。
- `scripts/gen_patch.py` — 草稿局部修补：按发票号/行号定位改字段、重算收款金额/附件张数，附暂存指令。
- `scripts/gen_v4.py` — 把数据+config 内嵌进油猴模板生成 `ekp-fill-v4.user.js`，自动推导缺失 invTypeId（低置信告警）。
- `scripts/ekp-fill-v4.template.js` — 油猴脚本模板（面板 UI、选票、填明细、附件上传、补贴行、住宿封顶）。
- `scripts/extract_text.py` / `parse_invoices.py` / `organize_by_trip.py` — 阶段一工具链。
- `references/EKP表单字段地图.md` — EKP 全部字段名、费用类型/发票类型 ID、行级附件机制、行程清单。填表前先读。
- `references/使用说明.md` — 硬规则清单、金额/税额口径、暂存实测记录。
- `references/Agent直填通道.md` — 无油猴面板的多窗口批量填报通道（四步指令流、多窗口管理、通道断开恢复）。
- `references/recognition_rules.md` / `trip_rules.md` / `tooling.md` — 阶段一识别规则、行程切分与配对体检、PDF 工具坑。
- `CHANGELOG.md` — 版本变更日志与回滚方式。

## 佐证配对 DSL（v2.1）

`config.json → voucherMatchers` 是规则数组，每条 `{type, keywords, strategy, ...参数}`：
按 keywords 命中文件名/类别 → 按 strategy 分发配对算法。内置四种：
`didiAB`（滴滴A/B后缀+同目录）、`tailNum`（入住证明尾号正则）、`byDate`（登机凭证按日期+attachCat 回退）、`toCat`（挂指定类别行）。
新票据形态只需在 config 加规则；全新配对算法才需要改 gen_plan.py 的 STRATEGIES。未匹配的佐证一律落 `_orphan` 并报告，绝不静默丢弃。

## 表单 profile（v2.1）

`config.json → formProfiles` 声明支持的 EKP 单据类型：`earlyProject`（前期项目报销-综合费用，status=tested，T1–T7 实测）与 `travelExpense`（差旅费报销单，status=scaffold）。**scaffold 表单 gen_fill/gen_verify/gen_patch 一律拒绝执行**（防字段 ID 猜测）；启用前须按 `references/EKP表单字段地图.md` 实测字段 ID、补齐 profile 并把 status 改为 tested。

## 浏览器控制通道（前置条件）

用户浏览器由本机 browser-agent 服务控制（端口 8753）。所有 JS 通过 eval 注入，复杂参数一律用 `@文件.json` 传参，避免引号转义问题：

```bash
AG="~/.workbuddy/skills/browser-agent/scripts/browser_agent.py"
PY="C:/Users/ql-73-yin-x/.workbuddy/binaries/python/versions/3.13.12/python.exe"
"$PY" "$AG" call eval "@C:/path/to/params.json" --port 8753
"$PY" "$AG" call goto '{"url":"...","wait":"domcontentloaded"}' --port 8753
"$PY" "$AG" call screenshot '{"path":"...","full":true}' --port 8753
```

登录态存于 `_ekp_login_state.json`（storage_state）。**浏览器已开时绝不能再 launch 新实例**；原 page 跟踪的标签页被关闭后控制通道即断、无法重连，需在新实例里带 storage_state 重建。

## 通道选择

- **单张单据 / 已装油猴面板** → 油猴面板流程（见 `references/使用说明.md`）。
- **多张单据批量填（用户填表头、agent 填明细）** → `references/Agent直填通道.md`：gen_plan.py → gen_fill.py → 每窗按 `_fillA→_up→_fin→_save→_chk` 顺序 eval 注入。两通道字段口径完全一致。

## 油猴面板流程概要

1. **生成脚本**（数据有更新时）：`python scripts/validate_data.py` 体检 → `python scripts/gen_v4.py`，`node --check` 校验后导入油猴；改动后跑 `python scripts/test_smoke.py` 回归。
2. **开窗**：新建单 URL `http://ekp.example.com/fs/expense/fs_expense_main/fsExpenseMain.do?method=add&docCategoryId=e03c765d466ff8bae0d31b4b3033b1e6`；每窗记隐藏域 `input[name=fdId]` 建立窗口↔行程映射；表头由用户填写。
3. **填明细**：读表头 `fdBeginDate/fdEndDate` 选区间票据（过滤 `isVoucher`/`excluded`/业务招待费类）；`DocList_AddRow('TABLE_Project')` + `__addFileInput(uid)` + `FS_SetDetailValue(i,obj)` 官方函数回填。
4. **出差补贴行**：每天 100 元 × 表头自然日，一行总额；费用类型=差旅费-其他（`e057a23bde732696b5a86fd647397487`）；发票类型=按规定无需发票（`e0cb9d9c6327494cb2fba382b1150ddd`）；发票类型说明+用途=`出差补贴`；出发地/到达地=上海；无附件。
5. **上传附件**：发票+佐证按行配对转 base64 注入 `Attachment_ObjectInfo[uid].uploadObj.addFiles(files)`，补 `attachmentForms.<uid>.*` 后 `updateInput()`。
6. **收尾**：附件(张)=正式发票数；收款金额=全部明细行本币金额之和（含补贴行）。
7. **暂存**：点「暂存」确认页面「您的操作已成功！」。任何一处校验不过都会阻塞暂存——**能正常暂存是唯一验收标准**。复核草稿走 EKP 首页「我的所有报销」（草稿不在 method=list 列表里）。
8. **对账**（v2.0 新增）：`python scripts/gen_verify.py` 生成 `_verify_T*.json`，在填报窗口或草稿页注入，读回明细与 fill_plan 逐行比对；`mismatches=[]` 且 `rules.relPro=true` 即对平。
9. **修补**（v2.0 新增）：发现差异时 `python scripts/gen_patch.py --trip T2 --invoice <发票号> --set claim=400.00 --recalc-payment` 生成局部修补指令，改后重新暂存。

## 硬规则（全部实测固化，勿改动）

- 业务招待费整类不进系统、不传任何文件；加油/通行/租车归「差旅费-交通」。
- 🚫 **红线抬头**：发票抬头（销方名称或文件名）含「上海示例建筑」等 blockedSellers 字样的**绝对不进 EKP**——不填明细、不传附件、不计附件数（规则 2026-12-15）。四道防线：validate_data E6 阻塞、gen_plan 跳过并打印🚫、油猴面板选票过滤、冒烟断言。名单在 `config.json → blockedSellers`，新增黑名单只改那里。
- 🚫 **购买方抬头硬性条件**（规则 2026-12-16）：留下的发票购买方**一定是「示例大学建筑设计研究院(集团)有限公司」，税号 91310000MA1EXAMPLE0**（`config.json → standard.buyerNames + requiredBuyerTaxId`）。识别用标记法（票面同时出现抬头+税号才算合规；`名称:个人` 判为个人；dzfp 文件名第二段可能是销售方也可能是购买方，**一律不作判定依据**）；判不出留空由 gen_plan 打 ⚠ 请人工核对。buyer 已识别但非示例院 → validate_data E7 阻塞、gen_plan 🚫 剔除。
- ➖ **冲销类票据不入报销单，只取净值**（规则 2026-12-16，同日邮箱复核修订）：红字票（`credit=true` 或金额为负）本身永不入单；只处理票面备注指定的被红冲蓝字（`creditOf`）——全额红冲两者均不入，部分红冲按净额计入，creditOf 不在收集范围（红冲后换开新蓝票）则换开蓝票按净值正常计入。**不得与同额正票盲目配对**。负号解析已修复（取价税合计小写行含负号），但 OCR 仍可能丢符号，`credit` 人工标记保留为复核入口。
- 核销项目名称 = 表头报销内容（`docContent` → `fsExpenseRelateProDetail_Form[0].fdProjectName`）。
- ✏ **人工增补口子（2026-12-16）**：市面仍有手撕定额票/人工机打票/出租车手撕票等无电子链路的票，暂存前后的增补路径：
  1. **主路径（推荐）**：手工票照 `invoices_schema.json` 的 manual=true 模板补进数据（或用 `add_manual.py --trip --category --amount --date --seller --note` 一条命令补录，自动分配 mNNN、记 added 留痕）→ gen_plan（行 remark 自动带「手工补录」痕迹）→ gen_fill **全量重新暂存**（fillA 第一步清行再逐行重填，安全覆盖旧草稿）→ 重新对账。
  2. **页面兜底**：暂存后的 EKP 表单本身就是可编辑网页，人工直接在页面上改金额/加行/删行都允许；工具不锁定、不自动覆盖、提交永远由用户本人点击。小修用 `gen_patch.py --row/--invoice --set 别名=值 --recalc-payment` 定点改。
  3. **数据留痕（必须）**：页面/工具的人工改动要回流数据，否则下次全量重新暂存会冲掉：
     - `gen_patch --invoice X --set date=... --set invMoney=...` 生成指令的同时在记录 `_patchLog` 记 **pending**；页面执行成功后跑 `gen_patch --trip T* --invoice X --mark-applied` 落账（同步 date→date、invoiceNumber→no、invMoney→amount、invTax→tax）；claim/用途/地点等与票面解耦的字段只留痕不回写；
     - 页面直接手改的行，跑 `gen_verify --only T*` 对账列差异，用 `add_manual.py` 补录新行、改字段则照上条留痕；
     - 数据是唯一事实源：**重新暂存前 gen_verify 必须对平**。
  4. **红线不豁免**：手工增补的行同样受购买方抬头/招待费/红线卖家硬规则约束——手工票照票面核对抬头是示例院才补录。
- 明细行出发地/到达地一律填「上海」；普通发票行用途=费用类型名称；补贴行用途=出差补贴。
- 金额口径：报销额=价税合计；有单列税的票填税额，无单列税的留空。
- 💰 **不含税/税额口径（用户 2026-12-16 定稿）**：发票分两类——
  1. **有单列「不含税金额+税额」的票**（数电专票/普票、增值税发票等）：`fdNotTaxMoney = 发票金额 − 票面税额`、`fdTaxMoney = 票面税额`，必须满足**不含税+税额=发票金额**；
  2. **只有总额的票**（火车票/机票行程单/定额票/部分电子凭证等）：不虚拆税——`fdTaxMoney` 留空、`fdNotTaxMoney = 发票金额`。
  ⚠ 限额行的坑：`notTax` 必须用**发票金额**减税额，不能用报销额（claim）减——T1 p014 实测踩坑（票 ¥498 限额报 ¥400，旧公式算出 371.81，正确 469.81）。公式已修入 gen_fill.py；validate/审计按两口径逐行比对（2026-12-16 全量 60 行：59 符合，1 处限额行已修并重新暂存）。
- 住宿封顶：北上广深 500/人/晚、其他城市 400（含临界）；`金额÷晚数>标准` 才超标；超标时 `fdStandardMoney`=标准×晚数，票面三金额（fdInvoiceMoney/fdTotalAmount/fdAmountTax）保持实际；晚数取 `nights`（商家填错按实际修正，实测：北原两晚、云溪一晚）。
- 发票类型挂在发票实体 `fsQksInvoiceEntity_Form[i].fdInvoiceType`，不在明细行。
- 已剔除票（excluded=true）：不入明细、不计附件数、不传附件。
- 多窗口批量填时表头由用户手填，**每窗不同绝不能复刻**；填前逐窗核对表头日期与行程日期一致。
