# -*- coding: utf-8 -*-
"""数据校验：对 invoices_full.json 做完整性/一致性体检（阶段一/二交接前的闸门）

用法：
  python validate_data.py [--root 示例票据/2026下半年]

检查项（ERROR 会阻塞填报，WARNING 提示人工确认）：
  E1 业务日期格式必须是 yyyy-mm-dd
  E2 金额/税额必须是数字且税额≤金额
  E3 每条记录必须有 tripId
  E4 住宿费正式发票缺 nights（封顶计算依赖）
  E5 发票号重复（正式发票之间）
  W1 excluded/isVoucher 记录仍带金额（仅提示，不入明细）
  W2 invTypeId 缺失（gen_v4 可推导，但建议人工定）
  W3 --root 提供时检查 _source 文件是否存在
"""
import json, os, re, argparse
from collections import Counter

import common

CFG = common.config()
BLOCKED = CFG.get('blockedSellers', {}).get('list', [])
DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default='', help='数据目录或 invoices_full.json 文件路径（自适应）；缺省取用户数据目录')
    ap.add_argument('--root', default='', help='提供则校验 _source 文件存在性')
    args = ap.parse_args()
    path = args.data or common.data_file()
    if os.path.isdir(path):   # v2.1.3: 兼容目录语义（与 gen_plan/common 的 --data 对齐）
        path = os.path.join(path, 'invoices_full.json')
    data = common.load_json(path)
    errs, warns = [], []
    seen_no = Counter()

    def num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    for o in data:
        if not isinstance(o, dict):
            errs.append('E0 非法记录: %r' % (o,))
            continue
        rid = o.get('_id') or o.get('no') or '?'
        d = o.get('date') or ''
        if d and not DATE_RE.match(d):
            errs.append('E1 %s 业务日期格式非法: %r' % (rid, d))
        amt, tax = num(o.get('amount')), num(o.get('tax'))
        if o.get('amount') and amt is None:
            errs.append('E2 %s 金额非数字: %r' % (rid, o.get('amount')))
        if amt is not None and tax is not None and tax > amt and amt >= 0:
            # 红字发票金额为负（如 -288.36/-33.17），数值大小比较无意义，跳过 (2026-12-16)
            errs.append('E2 %s 税额>金额: %s > %s' % (rid, tax, amt))
        if not o.get('tripId'):
            errs.append('E3 %s 缺 tripId' % rid)
        if o.get('category') == '住宿费' and not o.get('isVoucher') and not o.get('excluded') \
                and not int(o.get('nights') or 0):
            errs.append('E4 %s 住宿票缺 nights，封顶无法计算' % rid)
        if not o.get('isVoucher') and not o.get('excluded') and BLOCKED:
            blob = (o.get('seller') or '') + ' ' + (o.get('_source') or '')
            hit = next((b for b in BLOCKED if b in blob), None)
            if hit:
                errs.append('E6 %s 抬头命中红线发票（含「%s」），绝不进 EKP——请核实后标记 excluded=true 或移出数据'
                            % (rid, hit))
        if not o.get('isVoucher') and not o.get('excluded') and o.get('buyer'):
            # 购买方抬头硬性条件（规则 2026-12-16）：留下的一定是示例院
            if not any(str(b) == str(o['buyer']) for b in CFG.get('standard', {}).get('buyerNames', [])):
                errs.append('E7 %s 购买方抬头非示例院（%s），硬性条件不入——请核实后标记 excluded=true'
                            % (rid, o['buyer']))
        if not o.get('isVoucher') and not o.get('excluded') and o.get('no'):
            seen_no[str(o['no'])] += 1
        if (o.get('excluded') or o.get('isVoucher')) and o.get('amount'):
            warns.append('W1 %s 为剔除/佐证票仍带金额 %s（不入明细，仅提示）' % (rid, o.get('amount')))
        if o.get('manual'):
            warns.append('W4 %s 手工补录票（手撕定额/人工机打等无电子链路），请核对票面金额/日期/行程归属'
                         % rid)
        if not o.get('isVoucher') and not o.get('excluded') and not o.get('invTypeId'):
            warns.append('W2 %s 缺 invTypeId（gen_v4 可推导，建议人工确认）' % rid)
        if args.root and o.get('_source') and not os.path.exists(os.path.join(args.root, o['_source'])):
            warns.append('W3 %s 文件不存在: %s' % (rid, o['_source']))

    for no, c in seen_no.items():
        if c > 1:
            errs.append('E5 发票号重复 %d 次: %s' % (c, no))
    trips = Counter(o.get('tripId') for o in data if isinstance(o, dict))
    print('记录 %d 条；行程分布: %s' % (len(data), dict(sorted(trips.items()))))
    if warns:
        print('--- WARNING (%d)' % len(warns))
        for w in warns:
            print('  ' + w)
    if errs:
        print('--- ERROR (%d) —— 请修正后再填报' % len(errs))
        for e in errs:
            print('  ' + e)
        raise SystemExit(1)
    print('校验通过：无 ERROR，%d 条 WARNING' % len(warns))


if __name__ == '__main__':
    main()
