# -*- coding: utf-8 -*-
"""按行程把发票复制归档成明细/佐证文件夹 + 整理清单 CSV。原件不动。

用法:
    python organize_by_trip.py <invoices.json> <原始发票根目录> <输出目录> [--home 上海] [--trips <trips.json>]

invoices.json 每条记录需含: tripId, tripName, date, category, amount, tax, no,
dateBasis, isVoucher, _source。
tripName = 目的地城市(按有住宿发票的城市判定,多个按时间顺序用 - 连接),中转城市不写。
trips.json(可选): { "T1": {"name":"滨城", "begin":"2026-10-14", "end":"2026-10-15"}, ... }

文件夹命名规则: T{编号}_{往返起止日期}_上海-{目的地城市}
  例: T1_2026-10-14至10-15_上海-滨城 / T4_2026-11-16至11-22_上海-清源-云溪-北原
  中转城市(机票/高铁经停但无住宿的城市)不显示。
"""
import os, sys, json, shutil, csv, argparse
from collections import defaultdict


def build_trip_info(data, explicit=None):
    if explicit:
        return explicit
    info = {}
    for d in data:
        tid = d.get('tripId')
        if not tid:
            continue
        dates = sorted(x.get('date', '') for x in data
                       if x.get('tripId') == tid and x.get('date'))
        begin = end = ''
        if dates:
            begin, end = dates[0], dates[-1]
        rec = info.setdefault(tid, {'name': d.get('tripName', tid),
                                    'begin': begin, 'end': end})
        if d.get('tripName'):
            rec['name'] = d['tripName']
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('invoices', help='最终数据 JSON 路径')
    ap.add_argument('base', help='原始发票根目录')
    ap.add_argument('out', help='输出目录')
    ap.add_argument('--home', default='上海', help='出发城市(默认上海)')
    ap.add_argument('--trips', default=None, help='行程元数据 JSON(可选)')
    args = ap.parse_args()

    base = os.path.abspath(args.base)
    out = os.path.abspath(args.out)
    data = json.load(open(args.invoices, encoding='utf-8'))
    trip_info = build_trip_info(data, json.load(open(args.trips, encoding='utf-8')) if args.trips else None)

    # 文件名 -> 路径 索引(应对 _source 不完整)
    allfiles = []
    for root, dirs, files in os.walk(base):
        for f in files:
            allfiles.append(os.path.join(root, f).replace('\\', '/'))
    byname = defaultdict(list)
    for p in allfiles:
        byname[os.path.basename(p)].append(p)

    def locate(src):
        if not src:
            return None
        c = os.path.join(base, src)
        if os.path.isfile(c):
            return c
        hits = byname.get(os.path.basename(src), [])
        return hits[0] if len(hits) == 1 else None

    groups = defaultdict(list)
    for d in data:
        groups[d.get('tripId') or 'NONE'].append(d)

    os.makedirs(out, exist_ok=True)
    manifest = []
    for tid in sorted(groups):
        if tid not in trip_info:
            print('SKIP unknown trip', tid)
            continue
        name = trip_info[tid]['name']
        begin = trip_info[tid]['begin']
        end = trip_info[tid]['end']
        def short(s):
            return s[5:] if len(s) >= 10 else s
        if begin and end and begin != end:
            period = f'{begin}至{short(end)}'
        else:
            period = begin or end
        # 命名: T{编号}_{往返起止日期}_上海-{目的地城市}
        folder = os.path.join(out, f'{tid}_{period}_{args.home}-{name}')
        sub_formal = os.path.join(folder, '01_明细发票')
        sub_vouch = os.path.join(folder, '02_佐证材料')
        os.makedirs(sub_formal, exist_ok=True)
        os.makedirs(sub_vouch, exist_ok=True)

        items = sorted(groups[tid], key=lambda x: (x.get('date', ''), x.get('category', '')))
        formal = [x for x in items if not x.get('isVoucher')]
        vouch = [x for x in items if x.get('isVoucher')]

        for bucket, dest in ((formal, sub_formal), (vouch, sub_vouch)):
            used = set()
            for d in bucket:
                real = locate(d.get('_source', ''))
                if not real:
                    print('  MISSING FILE:', d.get('_source'))
                    continue
                cat = d.get('category', '')
                base_name = os.path.basename(real)
                target = os.path.join(dest, f'{cat}_{base_name}')
                n = 1
                while target in used or os.path.exists(target):
                    target = os.path.join(dest, f'{cat}_{n}_{base_name}')
                    n += 1
                used.add(target)
                shutil.copy2(real, target)   # 不挑扩展名, jpg/png 同样复制
                manifest.append({
                    '行程': f'{tid} {name}', '区间': period,
                    '用途': '明细发票' if bucket is formal else '佐证附件',
                    '类别': cat, '业务日期': d.get('date', ''),
                    '金额': d.get('amount', ''), '税额': d.get('tax', ''),
                    '发票号': d.get('no', ''), '日期依据': d.get('dateBasis', ''),
                    '归档文件': os.path.basename(target),
                })

        total = sum(float(x.get('amount') or 0) for x in formal)
        taxsum = sum(float(x.get('tax') or 0) for x in formal)
        print(f'{tid} {name} {period}: 明细 {len(formal)} 张 ¥{total:.2f} (税 {taxsum:.2f}) + 佐证 {len(vouch)} 份')

    csv_path = os.path.join(out, '整理清单.csv')
    with open(csv_path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=['行程', '区间', '用途', '类别', '业务日期',
                                          '金额', '税额', '发票号', '日期依据', '归档文件'])
        w.writeheader()
        for row in manifest:
            w.writerow(row)
    print(f'\nCSV: {csv_path} 共 {len(manifest)} 行')


if __name__ == '__main__':
    main()
