# -*- coding: utf-8 -*-
"""人工增补留痕入口：手撕定额/人工机打票、EKP 页面手工增补行 → 落成数据私库 manual=true 记录。

用法：
  python add_manual.py --trip T7 --category 市内交通费 --amount 50.00 --date 2026-12-10 \
      [--seller 溪山出租车] [--no 票面号] [--tax 0] [--cities 溪山] [--note 手撕票] \
      [--photo 照片.jpg] [--type 手撕定额发票] [--dry-run]

背景（规则 2026-12-16）：市面上仍有手撕定额票/人工机打票等无电子链路的票据，
暂存前后的增补都要在数据里留痕——数据是唯一事实源，页面增补不落数据，
下次 gen_fill 全量重新暂存（先清行再重填）就会把人工改动冲掉。

写入手册：
  - _id 自动分配 mNNN；manual=true；added 记录时间与来源
  - validate 报 W4 提醒核对；gen_plan 正常进明细且 remark 带「手工补录」
  - no/_source 为空时天然豁免发票号查重与文件存在性检查

下一步指引（脚本会打印）：
  - 行还没进 EKP：gen_plan → gen_fill --only <trip> 重新暂存（全量同步）
  - 行已在 EKP 页面手工加过：gen_verify --only <trip> 对账确认一致即可
"""
import json, os, argparse, datetime

import common

CATS = ('住宿费', '机票', '高铁', '市内交通费', '打车', '租车费', '通行费', '加油费', '退票费')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--trip', required=True, help='行程编号，如 T7')
    ap.add_argument('--category', required=True, help='费用类别: %s' % '/'.join(CATS))
    ap.add_argument('--amount', required=True, help='票面金额（价税合计）')
    ap.add_argument('--date', required=True, help='业务日期 yyyy-mm-dd')
    ap.add_argument('--no', default='', help='票面发票号（手撕票常无号，留空）')
    ap.add_argument('--tax', default='', help='单列税额（无则留空）')
    ap.add_argument('--seller', default='', help='销售方/开票方名称（手撕票可留空）')
    ap.add_argument('--cities', default='', help='逗号分隔城市，如 溪山 或 上海,滨城')
    ap.add_argument('--note', default='', help='人工核对说明（写 _note）')
    ap.add_argument('--photo', default='', help='票据照片路径（可选，写 _source）')
    ap.add_argument('--type', default='手工补录票', help='票面类型补充词')
    ap.add_argument('--dry-run', action='store_true', help='只预览不写入')
    common.add_data_arg(ap)
    args = ap.parse_args()

    if args.category not in CATS:
        raise SystemExit('类别须为: %s' % '/'.join(CATS))
    try:
        float(args.amount.replace(',', ''))
    except Exception:
        raise SystemExit('金额必须是数字: %r' % args.amount)

    ddir = common.data_dir(args.data)
    dfp = common.data_file(ddir)
    data = json.load(open(dfp, encoding='utf-8'))
    nums = [int(str(t['_id'])[1:]) for t in data
            if str(t.get('_id', '')).startswith('m') and str(t['_id'])[1:].isdigit()]
    rec = {
        '_id': 'm%03d' % (1 + max(nums or [0])),
        'no': args.no, 'category': args.category, 'type': args.type,
        'amount': args.amount, 'tax': args.tax, 'date': args.date,
        'tripId': args.trip,
        'cities': [c.strip() for c in args.cities.split(',') if c.strip()],
        'isVoucher': False, 'excluded': False, 'invTypeId': '',
        'manual': True, 'seller': args.seller, '_source': args.photo,
        'added': {'at': datetime.datetime.now().strftime('%Y-%m-%d %H:%M'),
                  'via': 'add_manual（人工增补留痕）'},
    }
    if args.note:
        rec['_note'] = args.note
    print('待写入记录:')
    print(json.dumps(rec, ensure_ascii=False, indent=1))
    if args.dry_run:
        print('dry-run，未写入')
        return
    data.append(rec)
    json.dump(data, open(dfp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('✅ 已写入 %s（现 %d 条）' % (dfp, len(data)))
    print('下一步:')
    print('  1) python gen_plan.py            # 重新生成计划（手工票进明细，remark 带「手工补录」）')
    print('  2) 行还没进 EKP: python gen_fill.py --only %s 重新暂存（全量覆盖，安全）' % args.trip)
    print('     行已在页面手工加过: python gen_verify.py --only %s 对账确认一致' % args.trip)


if __name__ == '__main__':
    main()
