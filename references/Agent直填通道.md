# Agent 直填通道（无油猴面板，browser-agent eval 注入）

适用场景：多张报销单（T2–T7 式多窗口）批量填报。用户手填每窗表头，agent 按规则填明细+附件+暂存，用户最后复核提交。
若只有单张单据且已装油猴面板，走 SKILL.md 主流程即可；本通道不依赖 Tampermonkey。

## 总览

```
<数据目录>/invoices_full.json ──validate_data.py(体检闸门)──▶ gen_plan.py ──▶ fill_plan.json ──gen_fill.py──▶ <数据目录>/gen/ 每趟5个指令文件
                                                                                                                  │
用户开窗+填表头 ◀── 窗口↔行程映射 ── browser-agent eval @文件 注入 ──┘                                            │
(表头日期/报销内容/核销项目)        _fillA→_up→_fin→_save→_chk 顺序执行                                            │
                                                                                                                  ▼
                                        gen_verify.py(_verify 对账) ──有差异──▶ gen_patch.py(_patch 修补→重新暂存)
```

**数据目录（v2.1 起所有文件落点）**：`~/.workbuddy/data/xianbusy-expclaim-skill/`（真实数据+fill_plan+gen/ 指令产物），可用 `--data` 或环境变量 `XIANBUSY_EXPCLAIM_DATA` 改向。eval 注入时 `@` 后跟 `<数据目录>/gen/` 下的指令文件绝对路径。表单 profile 必须 status=tested（缺省 earlyProject），scaffold 会被拒绝。

## 一、浏览器通道（前置）

**推荐入口：`run_eval.py`（v2.2 起的 eval 安全包装）**——JS 从文件读、直接 HTTP POST，无双层 JSON 转义问题；探活带重试并区分三种失败态；`--win` 自动包目标窗口上下文（断连显式报错，绝不静默）：

```bash
RE="C:/Users/ql-73-yin-x/.workbuddy/skills/xianbusy-expclaim-skill/scripts/run_eval.py"
PY="C:/Users/ql-73-yin-x/.workbuddy/binaries/python/versions/3.13.12/python.exe"
"$PY" "$RE" probe --port 8753                 # 探活：exit 0 活 / 2 服务未起 / 3 通道异常
"$PY" "$RE" js @前的js文件.js --port 8753      # 执行 JS 文件（内容含 &&/引号无风险）
"$PY" "$RE" js 步骤文件.js --win WIN_T2        # 在 __WIN_T2 窗口上下文执行；断连 exit 3 报「通道断连」
"$PY" "$RE" js 步骤文件.js --out 结果.json     # 完整响应另存
```

底层直连方式（run_eval 覆盖不到的场景才用）：

```bash
AG="C:/Users/ql-73-yin-x/.workbuddy/skills/browser-agent/scripts/browser_agent.py"
"$PY" "$AG" call eval "@C:/abs/path/params.json" --port 8753   # 复杂 js 一律 @文件 传参
"$PY" "$AG" call goto '{"url":"...","wait":"domcontentloaded"}' --port 8753
"$PY" "$AG" call screenshot '{"path":"...","full":true}' --port 8753
```

硬性经验（踩过的坑；v2 起 browser-agent 已内置 tabs/switch_tab/new_tab/wait_for/attach，多数坑已根治）：
- **浏览器已开时绝不能再 launch 新实例**——工具层已有护栏（重复 launch 直接拒绝）。先用 `run_eval.py probe` 或 `call tabs` 探活；对已开的浏览器用 `call attach '{"cdp":"http://127.0.0.1:9222"}'` 接管（需浏览器带 --remote-debugging-port 启动，close 只断连不关它）。
- 跟踪的标签页被用户关闭：v2 前通道即断无法恢复；**v2 后用 `call tabs` + `call switch_tab '{"index":N}'` 切到别的页即可继续**，不必重开浏览器。
- 多窗口开窗：优先 `call new_tab '{"url":"..."}'`（浏览器 API 级，无弹窗拦截问题）；仍用 `__WIN_Tx` 全局引用模式时，老坑记录如下——直接 `window.open(url)` 在 eval 上下文会被拦截，需先开 about:blank 再由控制台页 `location.assign`。
- JSON 里内嵌含 `&&`/引号的 js 会转义失败：统一走 `run_eval.py js 文件.js`（HTTP 直连，无转义）或 `@文件.json`。
- 异步等待：暂存后、附件组件初始化等场景用 `call wait_for '{"text":"您的操作已成功","timeout":8000}'` 或 js 条件，**不要盲 sleep**。

## 二、多窗口管理（用户填表头模式）

1. **开窗**：agent 先 `goto` 到控制台页（任意 EKP 页面），再在控制台页 eval 批量开窗并把引用挂全局：

```js
var base='http://ekp.example.com/fs/expense/fs_expense_main/fsExpenseMain.do?method=add&docCategoryId=e03c765d466ff8bae0d31b4b3033b1e6';
['T2','T3','T4','T5','T6','T7'].forEach(function(t){
  var w=window.open('about:blank','WIN_'+t);          // 先开空白窗，不拦
  window['__WIN_'+t]=w;
  setTimeout(function(){ try{ w.location.assign(base); }catch(e){} }, 300*t);  // 由控制台页导航，不被拦截
});
```

2. **窗口↔行程映射**：各窗加载后逐窗 eval 读 `input[name=fdId]` 隐藏域，写 `_win_ids.json`（`{"T2":"fdId...","T3":...}`）。
3. **用户填表头**：出差起止日期、报销内容、核销项目、期间由用户手填（**每窗不同，绝不能复刻/复制**）。用户说「表头都填好了」后进入第 4 步。
4. **表头核对**：逐窗读 `fdBeginDate/fdEndDate` 与 fill_plan 的行程日期比对，不一致先停下问用户。

## 三、四步指令执行（每趟顺序执行，不可乱序）

| 步骤 | 文件 | 动作 | 成功判据 |
|---|---|---|---|
| 1 | `_fillA_T*.json` | 填明细（见下） | 返回 `r.ok=true`、`r.rows=明细行数`、`errs=[]` |
| 2 | `_up_T*.json` | b64→File 塞 `uploadObj.addFiles` | `queued=附件文件总数`、`errors=[]` |
| 3 | `_fin_T*.json` | 注册 `attachmentForms.<uid>.*` + `updateInput()` 回写附件ID | `pending=0`、`payment=合计`、`attNum=发票数` |
| 4 | `_save_T*.json` | 点「暂存」按钮 | `clicked=true` |
| 5 | `_chk_T*.json` | 校验结果 | `method=save`、`status` 非空、无 error 弹窗 → 页面「您的操作已成功！」 |
| 6 | `_verify_T*.json`（gen_verify.py） | 对账：读回明细与 fill_plan 逐行比对 | `mismatches=[]` 且 `rules.relPro=true` |
| 7 | `_patch_T*_1.json`（gen_patch.py，按需） | 局部修补：按发票号定位改字段/重算收款 | `changed=true`、`errs=[]`，改后重跑 4→5 |

- 步骤 1 之间可多窗并行（不同 T 互不影响）；同一窗内 1→2 需等附件组件初始化（`__addFileInput` 异步建 `Attachment_ObjectInfo[uid]`，约 0.5–1s）。
- 步骤 4 每窗点暂存后必须等 1–2s 再跑步骤 5（EKP 异步保存跳转）。
- **任何一处校验不过 EKP 都会阻塞暂存**——「能正常暂存」是唯一验收标准。

## 四、_fillA 步骤干了什么（排错用）

1. 核销项目名称 ← 表头报销内容 `docContent`（用户定稿规则：核销项目名称=报销内容）。
2. 清空已有明细行（`TABLE_Project.deleteRow` + `DocList_TableInfo.lastIndex` 重置）。
3. 逐行 `DocList_AddRow` → `__addFileInput(uid)`（建行级附件对象，`fdEnclosureId=uid`）→ `FS_SetDetailValue` 官方函数回填 → 补写发票实体三金额/发票类型/备注。
4. 追加补贴行：差旅费-其他、发票类型=按规定无需发票、发票类型说明+用途=「出差补贴」、出发地/到达地=上海、金额=表头自然日×100、无附件。
5. `fdAttNumber`=正式发票行数；`fdAccountForms[0].fdPayment`=全部明细行金额之和（收款金额=合计申请金额）。
6. 上传队列挂 `window.__UPQ`，供步骤 2 消费。

## 五、佐证配对规则（gen_plan.py 内置）

| 佐证 | 配对逻辑 |
|---|---|
| 滴滴行程报销单 | 文件尾缀 A/B 与同目录 `滴滴电子发票A/B` 配对 |
| 入住证明 | 文件名尾 4 位日期(如 20261127) 匹配含该日期路径的发票行 |
| 登机凭证 | trip 内机票行，先按业务日期匹配，否则取未占用机票行（防重复挂载） |
| 租车验车单 | 挂该行程租车费行 |

配不上的进 `fill_plan.json._orphan`，**绝不静默遗漏**——需提示用户手工补传。

## 六、收尾与复核

- 全部暂存成功后截图留档（`_all7_saved.png` 式）。
- 复核入口：EKP 首页「我的所有报销」`http://ekp.example.com/sys/person/home.do?nav=e09b2d3cc47936e70360826265ecea0f`（草稿不在 method=list 列表里）。
- 提交动作永远由用户本人点。
