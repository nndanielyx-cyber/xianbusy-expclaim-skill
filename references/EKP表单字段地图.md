# EKP 报销单字段地图（前期项目报销-综合费用）

来源：`C:\Users\ql-73-yin-x\Desktop\前期项目报销-综合费用.html`（2026-12-15 保存的真实页面）
单据类别：`docCategoryId=e03c765d466ff8bae0d31b4b3033b1e6`
表头：`fdTableHead = 前期项目报销-综合费用`

## 一、表头字段（整张单一份）

| 字段名 | 中文 | 值/说明 | 必填 |
|---|---|---|---|
| docSubject | 主题 | 经营室_尹贤_前期综合_2026-12-15（只读自动生成） | - |
| fdClaimantName | 报销人 | 尹贤 | ✅ |
| fdClaimantNumber | 工号 | 15005 | - |
| fdClaimantDeptName | 部门 | 317-桥梁工程设计院 | - |
| fdCompanyName | 费用归属公司 | 桥梁分院 | ✅ |
| fdCostCenterName | 成本中心 | 院部 | ✅ |
| fdExplainItemName | 说明项 | ✅ |
| fdAccountingDate | 记账日期 | 2026-12-15 | - |
| **fdBeginDate** | **出差起始日期** | **用户填；选票区间的起点** | ✅ |
| **fdEndDate** | **出差结束日期** | **用户填；选票区间的终点** | ✅ |
| fdTravelDays | 出差天数 | 由起止日期自动算 | - |
| fdPeriodId | 期间 | 下拉 | - |
| docContent | 报销内容 | 文本域 maxLength(1500) | ✅ |
| fdAttNumber | 附件(张) | 自动统计 | - |
| fdTotalAmountStandard4View | 金额合计(显示) | 自动 | - |
| fdTaxMoneyTotal | 税额合计 | 自动 | - |
| **fdAccountForms[0].fdPayment** | **收款金额⭐** | **= 合计申请金额**（明细行 fdStandardMoney 之和，含补贴行）。收款人账户名/开户行/账号预填只读 | ✅ |
| fsQksInvoiceEntity_Form[i].fdInvoiceType | 发票类型⭐（发票实体） | 按票面正文判定，ID 已内置数据 `invTypeId`（T1 实测：专用发票电子/列明乘客运输服务/铁路客票电子） | ✅ |

## 二、费用明细行字段（关键！前缀 `fdExpenseProjectDetailForms[i]`）

> 一张发票 = 一行明细。多张发票通过 `DocList_AddRow` 动态加行，`i` 从 0 递增。
> 下面 40 个字段是每行可用的字段：

### 填表要用到的核心字段
| 字段名（去掉前缀） | 中文 | 填什么（来自发票解析） |
|---|---|---|
| fdExpenseItemName | 费用类型 | 机票/住宿费/高铁/市内交通费/加油费/通行费/租车费（弹窗选择，需 fdExpenseItemId） |
| fdExpenseItemId | 费用类型ID | 与名称配套，从费用类型树选 |
| fdStartPlace / fdStartPlace1 | 出发地 | **都填「上海」**（用户 2026-12-15 规则，带星号必填；原按票面城市填已废弃） |
| fdArrivalPlace / fdArrivalPlace1 | 到达地 | **都填「上海」**（用户 2026-12-15 规则，带星号必填；原按票面城市填已废弃） |
| fdBeginDate | 开始日期 | 业务发生日期（发票备注里的真实日期） |
| fdEndDate | 结束日期 | 住宿的退房日 / 同 fdBeginDate |
| fdTravelDays | 天数 | 出差天数（住宿夜数） |
| fdInvoiceNumber | 发票号码 | invoices_full.json 的 `no` |
| fdInvoiceMoney | 发票金额 | `amount`（价税合计） |
| fdTaxMoney | 税额 | `tax` |
| fdTaxRate | 税率 | 从发票提取（6%/3%/13%/不征税） |
| fdNotTaxMoney | 不含税金额 | amount - tax |
| fdStandardMoney | 本币金额 | `amount` |
| fdBillCompany | 开票公司 | `seller` |
| fdUse | 用途(摘要) | 出差事由 / 报销说明 |
| fdRealUserName | 实际使用人 | 尹贤（旅客姓名 required） |
| fdInvoiceId | 发票号 | 同发票号码 |
| fdEnclosureId | 发票上传 | 附件ID（上传后由系统回填，隐藏域） |

### 其他字段（系统/预算/会计，一般不用手填）
fdId, fdCompanyId, fdCostCenterId, fdBudgetProjectId, fdLevelId, fdFeeStatu,
fdBudgetStatu, fdAttachmentStatu, fdRelateStatu, fdIsFinance, fdBudgetJson,
fdBaseCostProjectId, fdBaseCostProjectCode, fdAmortizeAccountId/Name,
fdInAccountId/Name, fdTaxAccountId/Name, fdVatInvoice, fdAmMoney,
fdApprovedTotalMoney, fdStartPlace1, fdArrivalPlace1

## 三、明细行动态添加机制

- 加行函数：`DocList_AddRow("TABLE_Project")`（费用明细表）
- 行索引从 0 递增，每行字段名为 `fdExpenseProjectDetailForms[i].字段名`
- 费用类型是弹窗树选择（`Dialog_TreeList`），选中后回填 `fdExpenseItemId` + `fdExpenseItemName`
- 附件上传：`#fdEnclosureId` 隐藏域 + `<div id="billFile">` 上传区，上传后系统回填附件ID

## 四、必填字段（validate=required）

表头：fdClaimantName, fdCompanyName, fdCostCenterName, fdExplainItemName, fdPassengerName
明细：费用类型（fdExpenseItemName，弹窗选择）

## 五、费用类型选项（发票类型说明 fdRemarks）

- 专用发票（电子）（福利、食品、招待）
- 专用发票（纸质）（福利、食品、招待）
- 其他发票（纸质）（例如出租车、通用机打、定额）
（完整费用类型树在费用类型弹窗里，含：机票/火车/住宿/餐饮/市内交通/加油/过路费等）

## 六、填表策略（V2.1 最终版：表头区间驱动）

**核心：用户填的表头出差区间(fdBeginDate~fdEndDate) = 一次往返上海的行程 = 一张报销单。**

1. **选票**：读取表头 fdBeginDate/fdEndDate → 只选业务日期落在该区间 `[begin, end]` 内的票；区间外的票一张都不碰（天然不跨行程）
2. **日期依据**（开票日≠出差日）：优先用真实业务日期
   - 备注/凭证：机票发票备注里的航班日、入住证明的入住日
   - 配对行程单：滴滴发票无日期，用同名配对的"滴滴出行行程报销单"里的乘车日（按金额A/B配对）
   - 开票日兜底：仅在无业务日期线索时使用（本批数据已全部消除）
3. **明细 vs 佐证**：
   - 正式发票 → 填明细行（费用类型/发票号/金额/税额/税率/开票公司/业务日期/起止地）
   - 登机凭证/行程报销单/入住证明/租车还车验车单 → 只作附件上传，不进明细金额行
4. **费用类型映射**：机票/高铁/市内交通→差旅费-交通，住宿→差旅费-住宿，加油/通行/租车→车辆使用费，餐饮→业务招待费（弹窗里选，映射可在面板改）
5. **只填不提交**：最后提交按钮留给用户；费用类型弹窗需人工确认

## 七、已识别的出差行程（7次往返上海，按交通票闭环切分）

| 行程(tripId) | 离沪→回沪依据 | 明细/佐证 | 金额 |
|---|---|---|---|
| T1 望州① | 10-14 虹桥→望州南 / 10-15 滨城→虹桥 | 6 / 2 | ¥1200.76 |
| T2 凤城 | 10-20 飞凤城 / 10-21 飞回上海 | 5 / 4 | ¥2488.68 |
| T3 望州② | 11-03 虹桥→望州南 / 11-07 滨城→虹桥 | 16 / 2 | ¥8036.16 |
| T4 北京① | 11-16 飞北京 / 11-22 飞回上海 | 9 / 3 | ¥3515.12 |
| T5 望州③ | 11-24 上海→望州南 / 11-27 临江→虹桥 | 12 / 5 | ¥2024.03 |
| T6 北京② | 12-02 飞北京 / 12-05 飞回上海 | 9 / 2 | ¥3381.61 |
| T7 溪山 | 12-06 飞溪山 / 12-09 飞回上海 | 8 / 4 | ¥3473.78 |

### 归档文件夹新命名规则（2026-12-15 用户定）
`T{编号}_{往返起止日期}_上海-{目的地城市}`；目的地城市**以有住宿发票/入住证明的城市判定**，中转城市（经停但无住宿）不显示，多城市按住宿业务日期顺序用 `-` 连接，取发票上具体地名（县级也保留）：

| 行程 | 目的地城市（住宿判定） | 中转不显示 | 归档文件夹名 |
|---|---|---|---|
| T1 | 滨城（临江，10-14 临江示例大酒店） | 望州南 | T1_2026-10-14至10-15_上海-滨城 |
| T2 | 凤城（10-21 凤城莲湖区） | - | T2_2026-10-20至10-21_上海-凤城 |
| T3 | 滨城（11-07 临江示例大酒店） | 望州南 | T3_2026-11-03至11-07_上海-滨城 |
| T4 | 清源(11-17)→云溪(11-18)→北原(11-20) | 北京 | T4_2026-11-16至11-22_上海-清源-云溪-北原 |
| T5 | 南屏（11-24~26 南屏富春大酒店） | 望州南 | T5_2026-11-24至11-27_上海-南屏 |
| T6 | 北京（思邦客/中和丰源/跃龙门酒店） | - | T6_2026-12-02至12-05_上海-北京 |
| T7 | 溪山(12-07)→白石(12-08)→溪山(12-09) | - | T7_2026-12-06至12-09_上海-溪山-白石-溪山 |

⚠ 11-16~11-27 是两趟(北京①+望州③)，绝非一趟；表头若填整段，脚本按 tripId 检测只取最早一趟+警告。
✅ 2026-12-15 16:14 用户补入溪山住宿票 `26000000000000000055`（云南淑妍酒店，¥203.88/税2.02，开票日12-07）→T7 明细。T7 住宿轨迹=溪山(12-07)→白石(12-08)→溪山(12-09)，**非连续的重复城市必须保留**，故文件夹名为「上海-溪山-白石-溪山」（不可去重成"溪山-白石"）。T7 明细 7→8 行、¥3269.90→¥3473.78。数据 90→91 条。
📌 目的地城市串判定规则：**连续多晚同一城市合并（如 T3 滨城、T5 南屏、T6 北京各只写一次）；中间 inserts 别的城市后又回来的，重复城市要按出现顺序如实保留（如 T7 溪山-白石-溪山）**。
✅ 11-14 上海加油票（¥300）经用户确认剔除，不属任何行程，已从数据中移除（84→83 张）。

**重要教训**：行程边界必须由交通票的出发站/到达站（离沪/回沪闭环）确定，不能靠日期区间猜。10/14-10/15 是望州①最短往返，绝不是凤城的一部分。每张票已打 `tripId`/`tripName`，脚本据此分组。

## 八、登机凭证核对（2026-12-15 按图片原件逐张核实）

共 8 张电子登机凭证，根目录 5 张 + 机票目录 3 张。文件名无规律，**必须按图片内容识别，不能按文件名猜**：

| 文件位置 | 航班 | 日期 | 行程段 | 归属 |
|---|---|---|---|---|
| 个人登机凭证.pdf（根） | MU2152 | 10-20 上海→凤城 | T2去 | T2 |
| 个人登机凭证 (1).pdf（根） | FM9204 | 10-21 凤城→上海 | T2回 | T2 |
| 个人登机凭证 (2).pdf（根） | MU5157 | 11-16 上海→北京 | T4去 | T4 |
| 个人登机凭证 (3).pdf（根） | MU5128 | 11-22 北京→上海 | T4回 | T4 |
| 个人登机凭证 (4).pdf（根） | MU6124 | 12-02 上海→北京 | T6去 | T6 |
| 机票/个人登机凭证.pdf | HO1229 | 12-06 上海→溪山 | T7去 | T7 |
| 机票/个人登机凭证 (1).pdf | HO1228 | 12-09 溪山→上海 | T7回 | T7 |
| 机票/个人登机凭证 (2).pdf | MU9192 | 12-05 北京→上海 | T6回 | T6 |

✅ **佐证齐全**：8 张凭证覆盖 T2/T4/T6/T7 四趟飞行的全部 8 个航段，机票发票段数与登机凭证一一对应，无缺口。
✅ 2026-12-15 15:41 用户补充了 T6 去程 `个人登机凭证 (4).pdf`（MU6124，12-02 上海→北京），已按图片核实、入库并归档，T6 缺口已补齐。
⚠ 之前版本曾把机票目录 3 张标错航班/行程且漏掉根目录 4 张，已于 2026-12-15 按图片原件修正并重新归档。

## 九、租车验车单核对（2026-12-15 按图片原件核实）
- `租车/T_IMG_1796814223994.jpg` = **还车验车单**（此前漏归，本次补入）。看图核实：承租人尹贤，取车 2026-12-06、还车 2026-12-09，溪山三义机场取还，签字日期 2026-12-09，出租方溪山木源商贸有限公司。
- 与 T7 溪山（12-06~12-09）完全吻合，配 T7 那张租车发票 ¥514.44（发票号 26000000000000000058）。
- 已作为佐证记录入库（type=还车验车单，isVoucher=true，tripId=T7），归档到 `T7_溪山/02_佐证材料/`，T7 佐证增至 4 份。
- 租车发票共 2 张：p064 ¥514.44→T7（有还车验车单佐证）；p065 ¥744.00→T3 望州②（invoice_1.pdf）。
- `租车/screenshot_20261215_155225_com.hellobike.hmrentcar.png` = **哈啰租车订单结算单**（2026-12-15 补入）。实测确认"结算单有时只有订单信息即可"——看图核实：11-03 15:00 临江滨城站内取车 → 11-07 15:00 还车（4天），GL8，租车费 ¥764-退款 ¥20=¥744，与 T3 租车发票 ¥744 金额吻合；T3 另有滨城餐饮/临江住宿/滨城加油/通行费，确属临江滨城自驾，取还车日与行程 11-03~11-07 一致。已入库（type=租车订单结算单，isVoucher=true，tripId=T3），归档到 `T3_望州②/02_佐证材料/`，T3 佐证增至 3 份。
- **结论**：T3、T7 两张租车发票现在都有订单/验车佐证，无缺口。佐证不一定叫"验车单"，订单详情/结算截图（只有订单信息）同样算佐证，按订单信息配对即可。
- 未归类文件已核清：7 个滴滴 zip（内容已解压归类）、`26000000000000000016.pdf`（与 invoice_1 同号 ¥744 的重复副本）、`26317000004174430283.pdf`（已剔除的 11-14 ¥300 加油票）。均无需归档。


## 十、附件上传机制与规则（2026-12-15 用户明确 + 源码核实）

### 用户规则（硬要求）
1. **佐证材料附在发票里，和发票一起提交，不用单独页面**：登机凭证、行程单、入住证明、验车单、订单结算单等佐证，要作为**对应发票明细行的行级附件**随该发票一起提交；**不传到单据底部独立的通用附件区**（`attachment`/`fdExpenseAtt` 单据级区）。
2. **业务招待费整类不进报销系统**：餐饮/餐饮费/其他 类别的票不填明细、**不上传任何文件**（选票源头即排除）。
3. **加油费/通行费/租车费归"差旅费-交通"**（不再归"车辆使用费"）。

### EKP 真实附件机制（源码核实，供改造依据）
- 每张费用明细行有一个附件对象，fdKey = 该行的 `fdEnclosureId`（uid_xxx 随机串）。
  - 新增明细时 `FS_AddProjectDetailNew()`（HTML 2101 行）：`uid="uid_"+随机` → `__addFileInput(uid)` → 写入行内 `fdEnclosureId`。
  - `__addFileInput(detailId)`（4862 行）：`new Swf_AttachmentObject(detailId, "com.landray.kmss.fs.expense.model.QksInvoiceEntity", detailId, "", "", "edit", supportLarge, ".jpg;.pdf;.ofd;.xml")`，注册到 `Attachment_ObjectInfo[detailId]`，渲染到该行 `.billFile`。
- 提交时 `Com_Parameter.event["submit"]`（5837-5855 行）遍历每行 `.billFile`：
  - 取该行 `fdEnclosureId` → `Attachment_ObjectInfo[detailId].fileList` → 写 `attachmentForms.<detailId>.attachmentIds = ObjectInfo[0].fileKey`。
  - 即**行级附件随该发票明细行一起提交**，这正是用户要的"附在发票里一起提交"。
- 单据级独立附件区（佐证**不要**放这里）：
  - `attachment`（通用，HTML 5447 行，允许全部类型）
  - `fdExpenseAtt`（限 *.pdf，HTML 5611 行）
  - 这两个在 `Attachment_ObjectInfo[fdKey]`，走 `attachmentForms.<fdKey>.attachmentIds`。

### 改造方向（V4 待做，需页面实测）
- 填明细时：每生成一行，为其生成 `fdEnclosureId`（uid）并通过 `__addFileInput(uid)` 建行级附件对象；把该行发票 PDF + 对应佐证 File 一起 `Attachment_ObjectInfo[uid].uploadObj.addFiles(files)`。
- 佐证与发票的配对：按 tripId + 业务日期 + 文件名（同目录/`_source`）匹配到同一明细行。
- 不再使用单据级 `fdExpenseAtt`/`attachment` 上传佐证。
- ⚠ 该改造依赖页面内部对象创建流程，**必须在真实页面实测**才能确认 uid 绑定与提交回写正确；当前会话浏览器工具未挂载，暂以本记录为依据，待新会话接管页面后实施。

## 十一、T1 真实页面实测成功（2026-12-15 17:xx，浏览器控制接管）

### 浏览器控制通道（重要）
- 会话内 `mcp__browser__*` 未挂载时，改用本地 `browser-agent` 技能（Playwright）直接控制浏览器：
  - 服务：`python .../browser-agent/scripts/browser_agent.py serve --port 8753 --headless false`
  - 调用：`python .../browser_agent.py call <method> '<json>'`
  - 登录态：`call save_state` 导出到 `_ekp_login_state.json`，下次 `launch` 带 `storage_state` 免登录。
  - 本机可访问 ekp.example.com（curl 返回 302 跳 login），云端 WebFetch 不行。

### 真实费用类型 itemId（桥梁分院 / docCategoryId=e03c765d466ff8bae0d31b4b3033b1e6）
- 差旅费-住宿 = `e0eb5962224941db230dcd2c1e0c1067`（code ChaiL01）
- 差旅费-交通 = `e0d3d407ba78f65ab9fd0f74af765e0d`（code ChaiL02）
- 业务招待费 = `e00c2b06b0c4156ed0d8c70378483633`
- 车辆使用费 = `e0a114e735a1e78d00e101a8009da6e3`
- 获取方式：`new KMSSData().AddBeanData('fsExpenseProjectFeeTypeService&fdCompanyId=<公司ID>&docCategoryId=<类目ID>').GetHashMapArray()`，返回 id/name/code。公司ID取 `input[name=fdCompanyId]`（如 e010191cb157349e075527891bf74a76）。

### 表头字段
- `input[name=fdBeginDate]` / `input[name=fdEndDate]`：可直接 .val('YYYY-MM-DD')。
- `input[name=fdCompanyIdNew]` 可能为空，需补成 fdCompanyId 的值（否则费用类型弹窗/校验受影响）。

### 明细行（已实测）
- 加行：`DocList_AddRow('TABLE_Project')`；行索引从 0 开始，字段 `fdExpenseProjectDetailForms[i].*`。
- 回填：官方 `FS_SetDetailValue(i, obj)`，obj 字段：
  - `itemId/itemName` → fdExpenseItemId/Name
  - `beginDate/endDate`（内部 substring(0,10)）→ fdBeginDate/fdEndDate
  - `startPlace/arrivalPlace` → fdStartPlace/fdArrivalPlace
  - `use` → fdUse；`realUserName` → 实际使用人
  - `fdStandardMoney`（本币金额/报销额）、`fdInvoiceMoney`、`fdTaxMoney`、`fdNotTaxMoney`
  - `fdInvoiceNumber`、`fdInvoiceId`（发票号）、`fdEnclosureId`（**行级附件uid**）
- 所有字段 readonly 也能被官方函数直接写值（JS 绕过 readonly）。

### 附件机制（关键纠正 + 实测成功）
1. **每张发票明细行有独立附件对象**：fdKey = 该行 `fdEnclosureId`（uid_xxx）。
2. 正确建法（实测可行）：
   ```
   DocList_AddRow('TABLE_Project')                      // 加行
   uid = 'uid_'+随机
   __addFileInput(uid)                                  // 建 Swf_AttachmentObject,注册到 Attachment_ObjectInfo[uid]
   FS_SetDetailValue(i, {..., fdEnclosureId: uid})      // 把 uid 写进行内 fsQksInvoiceEntity_Form[i].fdEnclosureId
   ```
   - `__addFileInput` 后 uploadObj 是**异步**创建的（show() 内 setTimeout 300ms），需等待再 addFiles。
   - ⚠ 不要直接用 `FS_AddProjectDetailNew()`——它内部 `DocList_DeleteRow(newrow)` 会删掉刚加的行。
3. **上传文件（无需文件选择框）**：base64 → Uint8Array → `new File([arr], name, {type})` → `Attachment_ObjectInfo[uid].uploadObj.addFiles([file,...])`。实测 `getStats().successNum` = 文件数，服务器返回 fileKey。
   - 一次 addFiles 传多个 File → 同一行挂多个附件（发票+佐证）。
4. **提交回写（必须做，否则附件丢失）**：
   - EKP 只在点击行、面板移动时才动态生成 `attachmentForms.<uid>.*` 隐藏字段；纯脚本建行没有这些字段。
   - 需为每个 uid 手工补这一套字段到该行 `.billFile` 容器（模板见 submit fn 源码）：
     `attachmentForms.<uid>.{extParam,fdModelName,fdKey,exfdAttTypetParam,fdAttType,enabledFileType,fdMulti,fdModelId,deletedAttachmentIds,attachmentIds}`
     - fdModelName = `com.landray.kmss.fs.expense.model.QksInvoiceEntity`，fdKey=<uid>，enabledFileType=*
   - 补字段后调用 `Attachment_ObjectInfo[uid].updateInput()`：把 fileList 中所有 fileStatus=1 的文档经 `createAttMainInfo(doc)` 转成真实 fdId，**用分号拼接写入 attachmentIds**（多附件就靠分号，实测 row1/row2 各有2个ID）。
5. **重要纠正**：submit fn 用 `ObjectInfo[0].fileKey`，但那是旧逻辑；真正落库靠每段对象的 `updateInput()`（在 confirm 事件里）拼接所有 fileId。实测文件对象的真实落库 ID 字段是 `f.fdId`（上传后经 createAttMainInfo 变成 32位hex），`fileKey` 是上传阶段的 key。

### T1 实测结果（成功，未提交，留用户核对）
- 表头 2026-10-14 ~ 2026-10-15；6 行明细合计 ¥1200.76。
- 8 个附件全部上传成功并写入对应行 attachmentIds：
  - 行1住宿498=住宿发票；行2滴滴14.60=发票A+行程单A；行3滴滴71.66=发票B+行程单B；行4/5/6高铁=各自发票。
- 业务招待费类（餐饮/其他）整类未填未传；加油/通行/租车归差旅费-交通（T1无此类）。

### 可复用脚本（本次实测生成）
- `_t1_full.json`：填表头+6行+建6个附件对象+把文件 base64 存入 window.__T1UP 队列。
- `_t1_upload.json`：从队列取文件 addFiles 到对应 uid。
- `_addfields.json`：补 attachmentForms.<uid>.* 字段。
- `_updateinput.json`：调用各对象 updateInput 写 attachmentIds。
- 账号密码登录后 state 存 `_ekp_login_state.json`。

## 十二、发票金额/税额口径与用户规则补充（2026-12-15）

### 用户明确规则
1. **实际使用人 = 报销人本人**，填姓名 + 对应 userId。页面来源：`input[name=fdClaimantName]`（姓名，如"尹贤"）、`input[name=docCreatorId]`（ID，如 e008ca20faf707bc3ca8dcefa0c4b064）。
   - ⚠ 坑：`FS_SetDetailValue` 只有当 `obj.realUserId` 非空时才写 `fdRealUserId/fdRealUserName`；只传 realUserName 会被清空。必须两个都传。
2. **用途（fdUse）留空不写**。传 `use:''` 即可（官方函数会把 fdUse 清空）。
3. 业务招待费不进系统；加油/通行/租车归差旅费-交通（见前）。

### 出差补贴行规则（2026-12-15 用户明确 + 源码核实）
- **单独一行**，放在所有发票明细之后；每天 100 元 × 出差自然日数（含首尾）= 一行填**总金额**（用户确认"每天100元"）。
- 费用类型=差旅费-其他 `e057a23bde732696b5a86fd647397487`（ChaiL03，`_probe7_out.json` 实测）。
- 发票类型 `fdInvoiceType`=按规定无需发票的特殊情形 `e0cb9d9c6327494cb2fba382b1150ddd`（页面 select 实测，源码 9842 行选项）。
- **三个带星号字段**（用户截图指出）：
  - 原币申报金额 → 填补贴**总金额**（源码 `fdOriginalApplyMoney`，required）。
  - 发票类型说明 → 填「出差补贴」（行内字段 `fsQksInvoiceEntity_Form[i].fdRemarks`，源码 2580 行 `FS_SetDetailValue` 可写）。
  - 用途(摘要) → 填「出差补贴」（行内字段 `fdExpenseProjectDetailForms[i].fdUse`，源码 2360 行 obj.use）。
- **出发地/到达地都填「上海」**（行内 `fdStartPlace`/`fdArrivalPlace`，源码 2337/2342 行 obj.startPlace/arrivalPlace）。
- 实际使用人=报销人本人；无发票号、无附件；**不计入附件(张)**。
- 脚本 `FS_SetDetailValue(r, obj)` 一次写入：`fdStandardMoney`(总额)、`use`、`fdInvoiceType`、`fdRemarks`、`itemId/itemName`、`beginDate/endDate`、`startPlace`(上海)、`arrivalPlace`(上海)、`realUserId/realUserName`。
- ⚠ 注意：普通发票行的用途(fUse)仍按旧规则留空；「用途填出差补贴」只适用于补贴行。

### 住宿费标准封顶（用户规则 2026-12-15）
- 标准：北上广深 ≤500 元/人/晚（含500）、其他城市 ≤400（含400）。判定 `发票金额÷晚数 > 标准` 才算超标。
- 晚数取发票正文「天N/间N/入离日期」，已逐票核实写入 `invoices_full.json` 的 `nights` 字段（19 张住宿票）。gen_v4.py 把 `nights/cities` 带进内嵌数据。
- 超标时：`fdStandardMoney`（本币报销额，进合计）= 标准×晚数；`fdNotTaxMoney`=封顶额−税额；票面三金额 `fdInvoiceMoney/fdTotalAmount/fdAmountTax` 仍填实际，`fdTaxMoney/fdTaxAmount` 按票面。超标差额自付。
- 脚本实现：`HOTEL` 配置块 + `hotelCap(inv)` 返回封顶结果，`buildRow` 用它决定 `fdStandardMoney`；预览红字标注。
- 实测判定（晚数经实测核实修正后）：**仅 p014 T1临江 498/1晚超标→400**。p013 北原 595.42 为**两晚**（297.71/晚）、p012 云溪 308 为**一晚**（308/晚，商家填成两间）、p016 滨城 1592/4晚（398/晚）、p008/p009/p010 北京均不超。
- **p015 滨城 ¥1992 发票剔除**（数据加 `excluded:true`）：不入明细、不计附件(张)、不传附件；¥1592 为实际价格。脚本选中池 `selectByPeriod` 过滤 `!inv.excluded`。
- 当前 T1 页面已按规则修正：住宿报销额 498→400，票面保持498，合计 1400.76→1302.76。

### 发票金额/税额口径（已核实，回答用户"是否区分单列税"）
- `invoices_full.json` 的 `amount` = **价税合计（发票总金额）**，`tax` = 票面单列税额。已用票面文本核实：加油 255.19+33.17=288.36、溪山住宿 201.86+2.02=203.88、租车 658.41+85.59=744.00。
- 65 张正式发票中：
  - **有单列税 38 张**：住宿16、其他3、加油3、市内交通13、租车2、通行费1 —— `tax` 有值。
  - **无单列税 27 张**：机票8、高铁13、退票费2、通行费4 —— `tax` 为空。
- 报销金额口径（填表用）：
  - `fdStandardMoney`（报销额） / `fdInvoiceMoney` / `fdAmountTax`（价税合计） / `fdTotalAmount` = **amount（总金额）** —— 不受是否单列税影响。
  - `fdTaxMoney`（明细税额） / `fdTaxAmount`（发票实体税额） = tax，无单列税则留空。
  - `fdNotTaxMoney` = amount − tax。
- 发票类型（category）已读取并区分：住宿费/机票/高铁/市内交通费/加油费/通行费/租车费/退票费/其他。机票、高铁票、退票费票面不单列税额，金额即价税合计，全额报销。
- ⚠ 数据瑕疵待用户定夺：红冲加油票 26000000000000000046 票面为 -288.36（红字负数），数据 `amount` 记为 +288.36，与蓝字票 26000000000000000047（+288.36）成对（T3）。是否为红冲+重开、应否净额处理，需用户确认；当前按票面绝对值计入。

### T1 最终实测状态（已修正，未提交）
- 6 行：使用人=尹贤(ID已填)、用途空、合计 ¥1200.76。
- 有单列税行：住宿498(税28.19)、滴滴14.60(税0.43)、滴滴71.66(税2.09)；无单列税行：高铁230.50/65/321(税空)。
- 附件：住宿1、滴滴A2(发票+行程单)、滴滴B2(发票+行程单)、高铁各1，共8个。
- V4 脚本已固化：用途留空、实际使用人从页面自动读取、发票实体价税合计/税额字段补齐。

## 十三、附件张数字段（2026-12-15 用户规则）
- 字段 `input[name=fdAttNumber]`（附件(张)），校验 `digits min(1) maxLength(4)`。
- **用户规则：附件数量按发票张数填写**（不含佐证图片/行程单）。即 附件(张) = 正式发票数量 = 明细行数。
- T1：6 张正式发票 → fdAttNumber=6（实际行级附件文件 8 个 = 6 发票 + 2 滴滴行程单佐证，佐证不计入此数）。
- V4 脚本：fillDetail 末尾 `attNumField.value = formal.length`。
