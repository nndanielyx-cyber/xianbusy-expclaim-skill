# -*- coding: utf-8 -*-
"""gen_asserts.py — 从 fill_plan 生成下批报销的冒烟断言文件（数据驱动回归）。

背景：test_smoke.py 原有断言是 T1–T7 写死的，换一批报销就得手写。本脚本把
当前计划冻结成 asserts_batch.json，暂存+对账验收通过后，用
`test_smoke.py --asserts asserts_batch.json` 即可对新批次做数据驱动回归——
改动脚本/配置后，计划与「已验收通过时的数字」逐趟比对，防回退。

用法:
    python gen_asserts.py [--plan <fill_plan.json>] [--out <asserts_batch.json>] [--note "..."]

流程约定：暂存+对账（mismatches=[]）通过后生成断言文件 = 该批次数字已验收；
之后每次改脚本/配置，冒烟跑 --asserts 对比即可。
"""
import argparse
import json
import os
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import common  # noqa: E402


def freeze(p):
    rows = sorted([r['no'], '%.2f' % float(r['claim'])] for r in p['rows'])
    total = sum(float(r['claim']) for r in p['rows']) + float(p['subTotal'])
    att = sum(len(r['files']) for r in p['rows'])
    return {
        'rowNum': len(p['rows']),
        'rows': rows,
        'subDays': p.get('subDays'),
        'subTotal': p['subTotal'],
        'total': '%.2f' % total,
        'attNum': att,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--plan', default='', help='fill_plan.json 路径；缺省取用户数据目录')
    ap.add_argument('--out', default='', help='断言文件输出路径；缺省 <数据目录>/asserts_batch.json')
    ap.add_argument('--note', default='', help='备注（如「T8-T12 暂存+对账验收通过 2026-12-20」）')
    args = ap.parse_args()

    plan_path = args.plan or os.path.join(common.data_dir(), 'fill_plan.json')
    plan = json.load(open(plan_path, encoding='utf-8'))
    plan.pop('_orphan', None)
    assert plan, 'fill_plan 为空'
    if any(not p.get('rows') for p in plan.values()):
        raise SystemExit('有行程无明细行——请在暂存+对账验收通过后再生成断言')

    out_path = args.out or os.path.join(common.data_dir(), 'asserts_batch.json')
    doc = {
        '_meta': {
            'generated': datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
            'plan': os.path.abspath(plan_path),
            'note': args.note or '请在暂存+对账验收通过后生成；--note 记录验收依据',
            'usage': 'python test_smoke.py --asserts "%s"' % out_path,
        },
        'trips': {t: freeze(p) for t, p in sorted(plan.items())},
    }
    json.dump(doc, open(out_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('已生成 %s（%d 趟）' % (out_path, len(doc['trips'])))
    for t, f in doc['trips'].items():
        print('  %s 行%d 补贴%s 合计¥%s 附件%d' % (t, f['rowNum'], f['subTotal'], f['total'], f['attNum']))


if __name__ == '__main__':
    main()
