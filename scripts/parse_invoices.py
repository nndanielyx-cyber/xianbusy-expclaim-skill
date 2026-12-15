# -*- coding: utf-8 -*-
"""从 _batch 文本批量提取发票结构化字段。

用法:
    python parse_invoices.py <工作目录> [--base-prefix <原始路径前缀>] [--home <出发城市regex>]

输入: <工作目录>/_batch/map.json + pNNN.md
输出: <工作目录>/invoices_parsed.json + 控制台核对表

注意: 此脚本只做机械提取。业务日期、行程归属必须人工/按 references 规则复核修正,
不要用开票日兜底。提取结果打印在核对表里,逐行核对金额/税额/业务日。
"""
import os, sys, json, re, argparse


def clean(txt):
    txt = re.sub(r'<!-- Image omitted -->', '', txt)
    txt = re.sub(r'<!-- Page \d+ -->', '', txt)
    return txt


def num(s):
    return s.replace(',', '').strip()


def ymd(y, m, d):
    return f'{y}-{int(m):02d}-{int(d):02d}'


class Parser:
    def __init__(self, base_prefix='', home_pattern=r'上海|虹桥|浦东|沪'):
        self.base_prefix = base_prefix.rstrip('/')
        self.HOME = re.compile(home_pattern)

    def category_of(self, orig):
        mapping = [
            ('/住宿/', '住宿费'), ('/机票/', '机票'), ('/高铁/', '高铁'),
            ('/滴滴/', '市内交通费'), ('/租车/', '租车费'),
            ('/通行费/', '通行费'), ('/加油费/', '加油费'),
            ('/火车/', '高铁'), ('/餐饮/', '其他'),
        ]
        for key, val in mapping:
            if key in orig:
                return val
        return '其他'

    def is_voucher(self, orig, txt):
        """判定印证材料(非发票)。订单结算单/截图需人工按 references 规则补充。"""
        if '行程报销单' in orig or '行程单' in orig:
            return '行程单'
        if '入住证明' in orig or '入住凭证' in txt[:200]:
            return '入住证明'
        if '登机凭证' in orig:
            return '登机凭证'
        if '验车单' in orig or '验车' in orig:
            return '还车验车单'
        return ''

    def extract(self, n, orig, txt):
        t = clean(txt)
        cat = self.category_of(orig)
        inv = {
            '_source': orig.replace(self.base_prefix + '/', '') if self.base_prefix else orig,
            'no': '', 'amount': '', 'tax': '', 'date': '', 'bizdate': '',
            'bizdate_end': '', 'seller': '', 'type': '', 'category': cat,
            'from': '', 'to': '', 'dir': '', 'flight': '', 'voucher': '',
            'dateBasis': '', 'note': '',
        }
        inv['voucher'] = self.is_voucher(orig, t)

        # 发票号码: 优先"发票号码:"后, 否则任意 20 位数字
        m = re.search(r'发票号码[:：]?\s*(\d{15,22})', t)
        if not m:
            m = re.search(r'\b(\d{20})\b', t)
        if m:
            inv['no'] = m.group(1)

        # 开票日期
        m = re.search(r'开票日期[:：]?\s*(\d{4})年(\d{1,2})月(\d{1,2})日', t)
        if m:
            inv['date'] = ymd(*m.groups())
            inv['dateBasis'] = '开票日(待业务日覆盖)'

        # 金额: 取所有 ¥/￥ 后数字的最大值 (价税合计通常为最大)
        ys = re.findall(r'[¥￥]\s*([\d,]+\.?\d*)', t)
        if ys:
            vals = [num(x) for x in ys if num(x)]
            try:
                inv['amount'] = max(vals, key=float)
            except Exception:
                inv['amount'] = vals[-1]

        # 税额: 合计行 "¥金额 ¥税额" 或 "金额 税率 税额"
        m = re.search(r'合\s*计\s*[¥￥]\s*[\d,]+\.?\d*\s*[¥￥]\s*([\d,]+\.?\d*)', t)
        if m:
            inv['tax'] = num(m.group(1))
        else:
            m = re.search(r'(\d+\.?\d*)\s*(?:%|不征税|免税)\s*(\d+\.?\d*)', t)
            if m:
                inv['tax'] = num(m.group(2))

        # 销售方: 公司名 (排除购买方, 取另一个)
        comps = re.findall(r'([\u4e00-\u9fa5（）()]{2,30}(?:有限公司|旅行社|酒店|餐厅|管理处|中心))', t)
        comps = [c for c in comps if '示例大学' not in c and '建筑设计' not in c]
        if comps:
            inv['seller'] = comps[0]

        # 业务日期 + 路线, 按类别 (机械提取, 需复核)
        if cat == '机票':
            m = re.search(r'(\d{4})/(\d{1,2})/(\d{1,2})\s*([^\s]+?)-([^\s]+?)\s*([A-Z]\d{3,4})', t)
            if m:
                inv['bizdate'] = ymd(m.group(1), m.group(2), m.group(3))
                inv['from'], inv['to'], inv['flight'] = m.group(4), m.group(5), m.group(6)
        elif cat == '住宿费':
            m = re.search(r'入离日期[:：]\s*(\d{4})/(\d{1,2})/(\d{1,2})\s*-\s*(\d{4})/(\d{1,2})/(\d{1,2})', t)
            if m:
                inv['bizdate'] = ymd(m.group(1), m.group(2), m.group(3))
                inv['bizdate_end'] = ymd(m.group(4), m.group(5), m.group(6))
            if inv['voucher'] == '入住证明':
                m = re.search(r'入住时间\s*(\d{4})年(\d{1,2})月(\d{1,2})日', t)
                if m:
                    inv['bizdate'] = ymd(*m.groups())
        elif cat in ('通行费', '加油费'):
            m = re.search(r'(\d{4})/(\d{1,2})/(\d{1,2})', t) or re.search(r'(\d{4})-(\d{2})-(\d{2})', t)
            if m:
                inv['bizdate'] = ymd(m.group(1), m.group(2), m.group(3))
        elif cat == '高铁':
            m = re.search(r'(\d{4})年(\d{1,2})月(\d{1,2})日\s*\d+:\d+开', t)
            if m:
                inv['bizdate'] = ymd(*m.groups())
            m = re.search(r'([\u4e00-\u9fa5]{1,6}站)\s+[GDC]\d+\s+([\u4e00-\u9fa5]{1,6}站)', t)
            if m:
                inv['from'], inv['to'] = m.group(1), m.group(2)
        elif cat == '市内交通费' and inv['voucher'] == '行程单':
            m = re.search(r'行程起止日期[:：]\s*(\d{4})-(\d{2})-(\d{2})\s*至\s*(\d{4})-(\d{2})-(\d{2})', t)
            if m:
                inv['bizdate'] = ymd(m.group(1), m.group(2), m.group(3))
                inv['bizdate_end'] = ymd(m.group(4), m.group(5), m.group(6))

        if inv['from'] or inv['to']:
            fh = bool(self.HOME.search(inv['from']))
            th = bool(self.HOME.search(inv['to']))
            if fh and not th:
                inv['dir'] = 'out'
            elif th and not fh:
                inv['dir'] = 'back'

        # 若有业务日, 优先它作为 date
        if inv['bizdate']:
            inv['date'] = inv['bizdate']
            inv['dateBasis'] = '票面/备注业务日'
        return inv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('workdir', help='工作目录(含 _batch/)')
    ap.add_argument('--base-prefix', default='', help='原始路径前缀,用于相对化 _source')
    ap.add_argument('--home', default=r'上海|虹桥|浦东|沪', help='出发城市正则')
    args = ap.parse_args()

    batch = os.path.join(os.path.abspath(args.workdir), '_batch')
    mp = json.load(open(os.path.join(batch, 'map.json'), encoding='utf-8'))
    parser = Parser(args.base_prefix, args.home)
    results = []
    for n, orig in sorted(mp.items()):
        md = os.path.join(batch, n.replace('.pdf', '.md'))
        txt = open(md, encoding='utf-8').read() if os.path.exists(md) else ''
        inv = parser.extract(n, orig, txt)
        inv['_id'] = n.replace('.pdf', '')
        results.append(inv)

    out = os.path.join(os.path.abspath(args.workdir), 'invoices_parsed.json')
    json.dump(results, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print(f'解析 {len(results)} 条 -> {out}')
    print(f'{"ID":5s} {"类别":8s} {"号码":21s} {"金额":>9s} {"税额":>8s} {"业务日":11s} {"方向":4s} {"路线":14s}')
    for r in results:
        route = (r['from'] + '→' + r['to']) if (r['from'] or r['to']) else ''
        print(f"{r['_id']:5s} {r['category']:8s} {r['no']:21s} {r['amount']:>9s} {r['tax']:>8s} {r['date']:11s} {r['dir']:4s} {route:14s}")
    print('请逐行核对金额/税额/业务日,并按 references 规则修正后生成最终数据。')


if __name__ == '__main__':
    main()
