# -*- coding: utf-8 -*-
"""backfill_seller.py — 给存量 invoices_full.json 回填缺失的销方（seller）字段。

背景：2026-12-16 排查红线票时发现存量 91 票 seller 普遍为空，红线匹配只能靠
文件名兜底。本脚本从两个来源回填（互为兜底）：
1. 票面识别文本 <batch_dir>/<id>.md 的『销售方』区块名称行（复用 parse_invoices.Parser）；
2. _source 原始文件名中的公司名（发票文件常以销方命名）。

用法:
    python backfill_seller.py --batch-dir <_batch目录> [--data <invoices_full.json路径>] [--dry-run]

只填空值/明显坏值（seller 为空或不含公司后缀），已有合法值不动（append-only 原则）。
回填后建议跑 validate_data.py + test_smoke.py 回归。
"""
import argparse
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import common  # noqa: E402
from parse_invoices import Parser  # noqa: E402

SUFFIX_RE = re.compile(r'[\u4e00-\u9fa5（）()]{2,30}(?:有限公司|酒店|宾馆|餐厅|旅行社|管理处|中心|商行|分公司|经营部|服务部)')
GOOD_RE = re.compile(r'(?:有限公司|酒店|宾馆|餐厅|旅行社|管理处|中心|商行|分公司|经营部|服务部)$')

# 文件名中常见的类别/序号等干扰词，从文件名兜底提取时剔除
NOISE = ('住宿', '发票', '机票', '高铁', '滴滴', '租车', '加油', '通行', '餐饮', '火车', '电子', '普通', '专用', '增值税')


def seller_from_filename(src, buyers=()):
    """文件名兜底。注意：部分发票文件按购买方命名，必须同样排除购买方名。"""
    base = os.path.basename(str(src))
    cands = [c.group(0) for c in SUFFIX_RE.finditer(base)]
    cands = [c for c in cands if not any(n in c for n in NOISE)]
    cands = [c for c in cands if not any(b and (b[:8] in c or c[:8] in b) for b in buyers)]
    return cands[0] if cands else ''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--batch-dir', required=True, help='票面识别文本目录（含 <id>.md）')
    ap.add_argument('--data', default='', help='invoices_full.json 路径；缺省取用户数据目录')
    ap.add_argument('--dry-run', action='store_true', help='只报告将回填的条目，不写文件')
    args = ap.parse_args()

    path = common.data_file(args.data) if args.data else common.data_file()
    data = common.load_json(path)
    cfg = json.load(open(os.path.join(BASE, 'config.json'), encoding='utf-8'))
    buyers = cfg.get('standard', {}).get('buyerNames', [])
    parser = Parser('', buyers=buyers)
    filled, still_empty, kept = [], [], 0
    for o in data:
        if not isinstance(o, dict) or o.get('isVoucher'):
            continue
        cur = str(o.get('seller') or '').strip()
        if cur and GOOD_RE.search(cur):
            kept += 1
            continue
        oid = str(o.get('_id') or '')
        seller = ''
        md = os.path.join(args.batch_dir, oid + '.md')
        if os.path.exists(md):
            txt = open(md, encoding='utf-8', errors='ignore').read()
            comps = re.findall(r'([\u4e00-\u9fa5（）()]{2,30}(?:有限公司|旅行社|酒店|餐厅|管理处|中心))', txt)
            seller = parser.seller_of(txt, comps, buyers)
        if not seller:
            seller = seller_from_filename(o.get('_source', ''), buyers)
        if seller:
            filled.append({'_id': oid, 'tripId': o.get('tripId'), 'seller': seller,
                           'old': cur, 'src': str(o.get('_source'))[:60]})
            o['seller'] = seller
            if cur:
                o['sellerPrev'] = cur   # append-only 留痕
        else:
            still_empty.append({'_id': oid, 'src': str(o.get('_source'))[:60]})

    print('合法保留 %d | 回填 %d | 仍缺 %d' % (kept, len(filled), len(still_empty)))
    for f in filled:
        print('  + %-5s %-22s ← %s' % (f['_id'], f['seller'], f['src']))
    for e in still_empty:
        print('  ? %-5s 仍缺销方: %s' % (e['_id'], e['src']))
    if args.dry_run:
        print('（dry-run，未写入）')
        return
    json.dump(data, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('已写回 %s' % path)


if __name__ == '__main__':
    main()
