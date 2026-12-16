# -*- coding: utf-8 -*-
"""生成填报清单 fill_plan.json：明细行 + 佐证配对 + 补贴行（agent 直填链路第 1 步）

用法：
  python gen_plan.py [--trips trips.json] [--root 示例票据/2026下半年] [--only T2,T3] [--data 数据目录]

trips.json 格式（可省略）：
  {"T2": {"begin": "2026-10-20", "end": "2026-10-21"}, ...}
省略时按每趟行程票据业务日期（isVoucher 除外）min~max 自动推导补贴天数，并打印供核对。

数据源 invoices_full.json 缺省在 ~/.workbuddy/data/xianbusy-expclaim-skill/（见 common.py）。
输出 fill_plan.json 写到同一数据目录。

佐证配对由 config.json 的 voucherMatchers 驱动（DSL）：每条规则声明
keywords（判定依据）+ strategy（配对算法名），算法实现见本文件 STRATEGIES。
输出 fill_plan.json：每个行程 {begin,end,subDays,subTotal,rows[],vouchers[]}，
其中 rows[].files = [发票文件, 佐证...]（绝对路径），供 gen_fill.py 转 b64。
"""
import json, os, re, argparse
from datetime import date

import common

BASE = common.BASE
CFG = common.config()
STD = CFG['standard']
FT = set(STD['hotelCap']['firstTier'])            # 住宿封顶一档城市
EXCAT = set(CFG['excludedCategories'])            # 业务招待费整类不进系统
BLOCKED = CFG.get('blockedSellers', {}).get('list', [])   # 红线抬头：绝不进 EKP
BUYERS = STD.get('buyerNames', [])                        # 购买方硬性条件：抬头必须是示例院
REQ_BUYER_TAX = STD.get('requiredBuyerTaxId', '')
ITEMS = {k: (v['itemName'], v['itemId']) for k, v in CFG['expenseItems'].items()}
MATCHERS = CFG['voucherMatchers']                 # 佐证配对 DSL 规则


def fpath(root, o):
    return os.path.join(root, o.get('_source', ''))


def days(a, b):
    y1, m1, d1 = map(int, a.split('-')); y2, m2, d2 = map(int, b.split('-'))
    return (date(y2, m2, d2) - date(y1, m1, d1)).days + 1


# ===== 佐证配对策略（config.json voucherMatchers[].strategy 分发）=====
def st_didiAB(v, m, rows, used, root):
    """滴滴行程报销单：A/B 后缀配同目录滴滴发票；无后缀配同目录任意滴滴行"""
    src = v.get('_source', '').replace('\\', '/')
    sfx = 'A' if src.endswith('A.pdf') else ('B' if src.endswith('B.pdf') else '')
    pat = m.get('didiPattern', '滴滴电子发票') + sfx
    vdir = os.path.dirname(src)
    for r in rows:
        rdir = os.path.dirname(os.path.relpath(r['src'], root)).replace('\\', '/')
        if (not sfx or pat in os.path.basename(r['src'])) and rdir == vdir:
            return r
    return None


def st_tailNum(v, m, rows, used, root):
    """入住证明：文件名尾号匹配 src 含同尾号的行"""
    src = v.get('_source', '').replace('\\', '/')
    mo = re.search(m.get('tailRegex', r'(\d{4})\.pdf$'), src)
    tail = mo.group(1) if mo else ''
    for r in rows:
        if tail and tail in r['src']:
            return r
    return None


def st_byDate(v, m, rows, used, root):
    """登机凭证：按佐证日期匹配 attachCat 行，回退首个未占用行"""
    cat = m.get('attachCat', '')
    vdate = str(v.get('date') or '')
    cands = [r for r in rows if r['cat'] == cat and r['id'] not in used]
    by_date = [r for r in cands if r['date'] == vdate] if vdate else []
    return (by_date or cands[:1] or [None])[0]


def st_toCat(v, m, rows, used, root):
    """租车佐证：挂 attachCat 类别的第一行"""
    cat = m.get('attachCat', '')
    cands = [r for r in rows if r['cat'] == cat]
    return cands[0] if cands else None


STRATEGIES = {'didiAB': st_didiAB, 'tailNum': st_tailNum, 'byDate': st_byDate, 'toCat': st_toCat}


def classify(src, cat):
    """按 config DSL 关键词判定佐证类型，返回命中的 matcher 规则"""
    for m in MATCHERS:
        kws = m.get('keywords', [])
        if any(k in src for k in kws) or any(k in cat for k in kws):
            return m
    return None


def auto_dates(inv):
    """按行程内正式票据业务日期 min~max 推导表头日期"""
    ds = sorted(o.get('date') or '' for o in inv
                if isinstance(o, dict) and not o.get('isVoucher') and o.get('date'))
    return (ds[0], ds[-1]) if ds else ('', '')


def is_blocked(o):
    """抬头红线：销方名称或文件名含 blockedSellers 字样即命中（防 seller 字段缺失漏网）"""
    s = (o.get('seller') or '') + ' ' + (o.get('_source') or '')
    return any(b in s for b in BLOCKED)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--trips', default='', help='trips.json 路径（行程表头日期），缺省自动推导')
    ap.add_argument('--root', default='示例票据/2026下半年', help='票据根目录（_source 相对此目录）')
    ap.add_argument('--only', default='', help='只处理指定行程，逗号分隔')
    common.add_data_arg(ap)
    args = ap.parse_args()
    ddir = common.data_dir(args.data)

    data = common.load_json(common.data_file(args.data))
    trips_cfg = common.load_json(args.trips) if args.trips else {}

    trips = {}
    for o in data:
        if isinstance(o, dict) and o.get('tripId'):
            trips.setdefault(o['tripId'], []).append(o)
    todo = [t for t in trips if not args.only or t in args.only.split(',')]
    todo.sort()

    plan = {}
    for t in todo:
        inv = trips[t]
        begin, end = trips_cfg.get(t, {}).get('begin', '') or auto_dates(inv)[0], \
                     trips_cfg.get(t, {}).get('end', '') or auto_dates(inv)[1]
        if not begin or not end:
            print('[%s] 警告：无票据日期且未提供 trips.json，跳过补贴行计算' % t)
        rows, vouchers = [], []
        # 冲销（红字/负数票）处理（规则 2026-12-16，2026-12-16 修订）：
        # 红字票本身永不入单；只额外处理其票面备注指定的被红冲蓝字（creditOf）——
        #   全额红冲（|红字|≥蓝票）→ 两者均不入；部分红冲 → 蓝票按净额计入；
        #   被红冲蓝字不在收集范围（如红冲后换开新蓝票的场景）→ 无需配对剔除，
        #   换开蓝票按净值正常计入。不再与同额正票盲目配对（T3 曾因此整对误删）。
        def _is_credit(o):
            if o.get('credit') is True:
                return True
            try:
                return float(o.get('amount') or 0) < 0
            except Exception:
                return False

        credits = [o for o in inv if not o.get('isVoucher') and not o.get('excluded')
                   and o.get('category') not in EXCAT and not is_blocked(o) and _is_credit(o)]
        skip_no = set()
        net_map = {}   # no -> 净额（部分红冲时覆盖蓝票 claim）
        for c in credits:
            skip_no.add(str(c.get('no')))
            ca = abs(float(c.get('amount') or 0))
            cf = str(c.get('creditOf') or '')
            tgt = next((o for o in inv if str(o.get('no')) == cf and str(o.get('no')) not in skip_no), None)
            if not tgt:
                print('➖ [%s] 红字票 %s（¥%.2f）不入；被红冲蓝字 %s 不在收集范围，换开蓝票按净值计入'
                      % (t, c.get('no'), ca, cf or '未注明'))
                continue
            ta = float(tgt.get('amount') or 0)
            if ca >= ta - 0.005:
                skip_no.add(cf)
                print('➖ [%s] 红字票 %s 按票面备注冲销蓝字 %s（¥%.2f ↔ ¥%.2f），两者均不入'
                      % (t, c.get('no'), cf, ta, ca))
            else:
                net_map[cf] = round(ta - ca, 2)
                print('➖ [%s] 部分红冲：%s 按 ¥%.2f 计入（原 ¥%.2f − 冲销 ¥%.2f）'
                      % (t, cf, ta - ca, ta, ca))
        for o in inv:
            if o.get('isVoucher'):
                vouchers.append(o)
                continue
            if o.get('excluded') or o.get('category') in EXCAT:
                continue
            if str(o.get('no')) in skip_no:
                continue
            if is_blocked(o):
                print('🚫 [%s] %s 抬头命中红线发票（blockedSellers），不入明细不传附件：票号%s 卖家%s 金额%s'
                      % (t, o.get('_id'), o.get('no'), o.get('seller') or '(空，按文件名判定)', o.get('amount')))
                continue
            # 购买方抬头硬性条件（规则 2026-12-16）：留下的一定是示例院+税号
            buyer = str(o.get('buyer') or '')
            if buyer and buyer not in BUYERS:
                print('🚫 [%s] %s 购买方抬头非示例院（%s），硬性条件不入：票号%s 金额%s'
                      % (t, o.get('_id'), buyer, o.get('no'), o.get('amount')))
                continue
            if not buyer and not o.get('isVoucher') and not o.get('manual'):
                # manual 票无电子票面，补录动作本身即人工确认，不再告警
                print('⚠ [%s] %s 购买方未识别（扫描件/票面缺区块），请人工核对抬头是否示例院：票号%s'
                      % (t, o.get('_id'), o.get('no')))
            cs = o.get('cities') or []
            city = next((c for c in cs if c in FT), cs[0] if cs else '')
            n = int(o.get('nights') or 0)
            amt = float(o.get('amount') or 0); tax = float(o.get('tax') or 0)
            over = False; claim = amt
            if o.get('category') == '住宿费' and n > 0:
                cap = STD['hotelCap']['first'] if city in FT else STD['hotelCap']['other']
                over = amt / n > cap          # 等于标准合规
                claim = round(cap * n, 2) if over else amt
            if str(o.get('no')) in net_map:   # 冲销净额覆盖（净值=正票−冲销票）
                claim = net_map[str(o.get('no'))]
                over = False
            remark = ('一人一间%d晚' % n) if o.get('category') == '住宿费' else ''
            if o.get('manual'):   # 手撕/人工机打等补录票，行上留痕便于页面复核（2026-12-16）
                remark = (remark + ' ' if remark else '') + '手工补录'
            cat = o.get('category', '')
            item, itemId = ITEMS['住宿' if '住宿' in cat else '交通']
            rows.append({
                'id': o.get('_id'), 'no': str(o.get('no') or ''), 'cat': cat,
                'item': item, 'itemId': itemId,
                'date': o.get('date') or '', 'amt': '%.2f' % amt,
                'tax': ('%.2f' % tax) if tax else '',
                'claim': '%.2f' % claim, 'capped': over, 'nights': n,
                'remark': remark, 'invTypeId': o.get('invTypeId') or '',
                'seller': o.get('seller') or '', 'src': fpath(args.root, o),
                'files': [fpath(args.root, o)],
            })
        # 佐证配对（config.json voucherMatchers DSL 驱动）
        used = set()
        orphans = []
        unknown_strat = set()
        for v in sorted(vouchers, key=lambda x: str(x.get('_id'))):
            src = v.get('_source', '').replace('\\', '/')
            cat = v.get('category', '')
            m = classify(src, cat)
            matched = None
            if m:
                fn = STRATEGIES.get(m.get('strategy'))
                if fn:
                    matched = fn(v, m, rows, used, args.root)
                else:
                    unknown_strat.add(m.get('strategy'))
            if matched:
                matched['files'].append(fpath(args.root, v))
                used.add(matched['id'])
            else:
                orphans.append({'trip': t, 'id': v.get('_id'), 'src': src,
                               'type': m.get('type', '未识别') if m else '未识别'})
        for s in unknown_strat:
            print('⚠ 配对策略 %s 未实现（config 有规则但 STRATEGIES 无实现），相关佐证落入 orphan' % s)
        sub_days = days(begin, end) if begin and end else 0
        plan[t] = {
            'begin': begin, 'end': end, 'subDays': sub_days,
            'subTotal': '%.2f' % (sub_days * STD['subsidyPerDay']),
            'rows': rows,
            'vouchers': [{'id': v.get('_id'), 'src': fpath(args.root, v)} for v in vouchers],
        }
        if orphans:
            plan['_orphan'] = plan.get('_orphan', []) + orphans

    out = os.path.join(ddir, 'fill_plan.json')
    json.dump(plan, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    orphan = plan.pop('_orphan', [])
    if orphan:
        print('未配对佐证（需手工处理）:', json.dumps(orphan, ensure_ascii=False))
    lowconf = []   # 发票类型低置信：空或落到兜底「其他发票(纸质)」，需人工确认
    qt = CFG['invoiceTypeIds']['qtZZ']
    for t in plan:
        for r in plan[t]['rows']:
            if not r['invTypeId'] or r['invTypeId'] == qt:
                lowconf.append((t, r['id'], r['cat'], r['no'][:20]))
    if lowconf:
        print('⚠ 发票类型低置信（空/兜底qtZZ），需人工确认:')
        for lc in lowconf:
            print('   %s %s %s %s' % lc)
    for t in plan:
        p = plan[t]
        tot = sum(float(r['claim']) for r in p['rows']) + float(p['subTotal'])
        nfiles = sum(len(r['files']) for r in p['rows'])
        print('==== %s %s~%s 明细%d行 附件%d文件 补贴%s天=¥%s 合计¥%.2f' % (
            t, p['begin'], p['end'], len(p['rows']), nfiles, p['subDays'], p['subTotal'], tot))
        for r in p['rows']:
            print('   %-9s %-22s %s 票%s 报%s %s | %d附件 %s' % (
                r['cat'], r['no'][:22], r['date'], r['amt'], r['claim'],
                '超标封顶' if r['capped'] else '', len(r['files']),
                ' + '.join(os.path.basename(f) for f in r['files'])))
    print('已写出', out)


if __name__ == '__main__':
    main()
