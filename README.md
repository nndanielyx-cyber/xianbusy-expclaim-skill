# xianbusy-expclaim-skill（公开脱敏版）

差旅报销全流程 skill：**阶段一**把一批报销发票/票据整理成结构化数据并按出差行程归档、配对佐证材料；**阶段二**按行程把明细填入 EKP 报销系统、上传行级附件并暂存（提交由用户本人核对后点击）。两阶段可独立执行，也可一条龙。

> 本仓为**公开脱敏版**，来源私有仓 xianbusy-skills 的 v2.1.0。脱敏范围见 [脱敏说明.md](脱敏说明.md)。
> **私有真实版不公开**；请勿向本仓提交任何真实发票号、公司内部 ID 或真实行程数据。

## 快速开始

1. 把本仓整个目录作为 skill 安装到你的 Agent（SKILL.md 即入口）。
2. 自带虚构演示数据集 `sample-data/`，开箱即可回归验证：
   ```bash
   XIANBUSY_EXPCLAIM_DATA=<本仓>/sample-data python scripts/test_smoke.py
   # 预期：[3/3] 15 项断言全部通过 … SMOKE OK
   # （--data CLI 用法待 v2.1.3：当前版本 validate_data 的 --data 语义=文件路径，传目录会报错）
   ```
3. 适配你自己的环境（三步，详见 脱敏说明.md）：
   - `scripts/config.json`：把占位 hex ID 换成你 EKP 里的科目/发票类型 ID
   - `references/Agent直填通道.md` / `SKILL.md` / `scripts/ekp-fill-v4.template.js`：把 `ekp.example.com` 换成你的 EKP 域名
   - 真实数据目录外置 `~/.workbuddy/data/xianbusy-expclaim-skill/`（或 `--data`/环境变量 `XIANBUSY_EXPCLAIM_DATA` 指定）

## 数据纪律

- 真实数据**永不入仓**：数据外置目录或 `--data` 参数指定
- 泄漏自检：`git ls-files | grep -E "invoices_full|fill_plan"` 应只命中 `sample-data/`
- `sample-data/` 是虚构演示数据（结构完整，金额/日期保留、标识符全部虚构），用于测试与教学
