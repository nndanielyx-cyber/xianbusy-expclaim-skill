# -*- coding: utf-8 -*-
"""把 invoices_full.json 内嵌进 ekp-fill-v4 脚本模板,生成可直接安装的 userscript。

若票记录缺 invTypeId,按票面正文(_batch/<id>.md)与类别自动推导 EKP 发票类型 ID（低置信时告警）。
标准与 ID 均读 config.json（单一来源），并注入模板供运行时使用。
"""
import json, os, glob, argparse, sys

import common

BASE = common.BASE
CFG = common.config()
INV_TYPE_IDS = CFG['invoiceTypeIds']

def pick_inv_type(oid, cat, typ):
    """按票面正文关键词推导发票类型;顺序敏感:旅客运输服务>退票>铁路>行程单>专用>财政>普通。
    返回 (typeKey, confidence)；confidence='low' 表示无票面文本或落到兜底，需人工确认。"""
    t = ''
    if oid:
        for p in (os.path.join(BASE, '_batch', oid + '.md'), os.path.join(BASE, oid + '.md')):
            if os.path.exists(p):
                t = open(p, encoding='utf-8', errors='ignore').read()
                break
    if not t:
        return (INV_TYPE_IDS and 'qtZZ') or 'qtZZ', 'low'
    if '旅客运输服务' in t:
        return 'ptDZlc', 'high'
    if cat == '退票费' or '退票费' in t:
        return 'tltf', 'high'
    if '铁路' in t or '电子客票' in t or cat == '高铁':
        return 'tlDZ', 'high'
    if '航空行程单' in t or ('行程单' in t and cat == '机票'):
        return 'hkxc', 'high'
    if '专用发票' in t:
        return ('zyDZ' if '电子' in t else 'zyZZ'), 'high'
    if '财政' in t:
        return 'czDZ', 'high'
    if '普通发票' in t or '电子发票' in t or '成品油' in (typ or ''):
        return ('ptDZ' if ('电子' in t or '电子' in (typ or '')) else 'ptZZ'), 'high'
    if cat in ('打车', '市内交通费'):
        return 'glsk', 'medium'
    return 'qtZZ', 'low'

data = common.load_json(common.data_file(sys.argv[sys.argv.index('--data') + 1] if '--data' in sys.argv else ''))

lowconf = []
for x in data:
    if not isinstance(x, dict) or x.get('isVoucher') or x.get('excluded'):
        continue
    if not x.get('invTypeId'):
        key, conf = pick_inv_type(x.get('_id', ''), x.get('category', ''), x.get('type', ''))
        x['invTypeId'] = INV_TYPE_IDS[key]
        x['_invTypeConf'] = conf
        if conf != 'high':
            lowconf.append((x.get('_id'), x.get('category'), x.get('no')))
if lowconf:
    print('⚠ 发票类型低置信（无票面文本/兜底），需人工确认:')
    for lc in lowconf:
        print('   %s %s 票号%s' % lc)

# 精简数据结构,减小脚本体积(只保留填表/上传需要的字段)
slim = []
for x in data:
    slim.append({
        'no': x.get('no', ''),
        'amount': x.get('amount', ''),
        'tax': x.get('tax', ''),
        'taxRate': x.get('taxRate', ''),
        'seller': x.get('seller', ''),
        'date': x.get('date', ''),
        'type': x.get('type', ''),
        'category': x.get('category', ''),
        'dir': x.get('dir', ''),
        'from': x.get('from', ''),
        'to': x.get('to', ''),
        'dateBasis': x.get('dateBasis', ''),
        'cities': x.get('cities', []),
        'nights': x.get('nights', 0),
        'tripId': x.get('tripId', ''),
        'tripName': x.get('tripName', ''),
        'isVoucher': bool(x.get('isVoucher')),
        'excluded': bool(x.get('excluded')),
        'invTypeId': x.get('invTypeId', ''),
        'needsReview': bool(x.get('needsReview')),
        '_source': x.get('_source', ''),
    })
data_json = json.dumps(slim, ensure_ascii=False, separators=(',', ':'))

tpl = open(os.path.join(BASE, 'ekp-fill-v4.template.js'), encoding='utf-8').read()
cfg_json = json.dumps(CFG, ensure_ascii=False, separators=(',', ':'))
out = tpl.replace('/*__INVOICE_DATA__*/', data_json).replace('/*__CFG__*/', cfg_json)
open(os.path.join(BASE, 'ekp-fill-v4.user.js'), 'w', encoding='utf-8').write(out)
print('generated ekp-fill-v4.user.js with', len(slim), 'invoices,', len(out), 'bytes')
