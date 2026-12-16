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
    def __init__(self, base_prefix='', home_pattern=r'上海|虹桥|浦东|沪', buyers=(), req_tax=''):
        self.base_prefix = base_prefix.rstrip('/')
        self.HOME = re.compile(home_pattern)
        self.buyers = [b for b in buyers if b]
        self.req_tax = req_tax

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

    # 公司后缀与标签词（seller 判定共用）
    COMP_SUFFIX = r'(?:有限公司|酒店|宾馆|餐厅|旅行社|管理处|中心|商行|分公司|经营部|服务部)'
    LABEL_WORDS = ('项目名称', '单位名称', '名称')

    def _comp(self, name):
        mm = re.match(r'(.+?%s)' % self.COMP_SUFFIX, name.strip())
        return mm.group(1) if mm else ''

    def seller_of(self, t, comps, buyers=()):
        """销售方提取（宁缺勿错）：
        1) 『销售方』区块名称行——捕获必须带公司后缀、不是标签词、也不是购买方；
        2) 全文公司名列表剔除购买方——**唯一候选才返回**，多候选返回 ''（人工定）。"""
        m = re.search(r'销\s*售\s*方[\s\S]{0,120}?名\s*称\s*[:：]?\s*([\u4e00-\u9fa5（）()]{2,40})', t)
        if m:
            c = self._comp(m.group(1))
            if c and not any(w in c for w in self.LABEL_WORDS) \
                    and not any(b and b[:6] in c for b in buyers):
                return c
        cands = []
        for c in comps:
            if any(b and (b[:8] in c or c[:8] in b) for b in buyers):
                continue
            if c not in cands:
                cands.append(c)
        return cands[0] if len(cands) == 1 else ''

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

        # 金额: 优先价税合计（小写）行; 否则取 ¥/￥ 后数字中绝对值最大者 (价税合计通常最大)。
        # 2026-12-16 修复: 捕获负号——红字发票 ¥-288.36 曾被当正数解析, 导致冲销对误判整对剔除。
        m = re.search(r'价税合计[\s\S]{0,120}?（小写）\s*[¥￥]\s*(-?[\d,]+\.?\d*)', t)
        if m:
            inv['amount'] = num(m.group(1))
        else:
            ys = re.findall(r'[¥￥]\s*(-?[\d,]+\.?\d*)', t)
            if ys:
                vals = [num(x) for x in ys if num(x)]
                try:
                    inv['amount'] = max(vals, key=lambda v: abs(float(v)))
                except Exception:
                    inv['amount'] = vals[-1]

        # 税额: 合计行 "¥金额 ¥税额" 或 "金额 税率 税额" (均允许负号, 红字票税额为负)
        m = re.search(r'合\s*计\s*[¥￥]\s*-?[\d,]+\.?\d*\s*[¥￥]\s*(-?[\d,]+\.?\d*)', t)
        if m:
            inv['tax'] = num(m.group(1))
        else:
            m = re.search(r'(-?\d+\.?\d*)\s*(?:%|不征税|免税)\s*(-?\d+\.?\d*)', t)
            if m:
                inv['tax'] = num(m.group(2))

        # 红字(负数/红冲)发票识别: 票面"(负数)"标记或金额为负 (2026-12-16)
        if '负数' in t or str(inv.get('amount', '')).startswith('-'):
            inv['credit'] = True
            m = re.search(r'被红冲蓝字数电发票号码[:：]?\s*(\d{15,22})', t)
            if m:
                inv['creditOf'] = m.group(1)

        # 销售方: 公司名 (销售方区块名称行优先; 剔除购买方后唯一候选才可信)
        comps = re.findall(r'([\u4e00-\u9fa5（）()]{2,30}(?:有限公司|旅行社|酒店|餐厅|管理处|中心))', t)
        inv['seller'] = self.seller_of(t, comps, self.buyers)

        # 购买方抬头（硬性条件 2026-12-16: 必须为 buyerNames 抬头 + requiredBuyerTaxId 税号）。
        # 标记法（宁缺勿错）: 票面同时出现要求抬头与税号 → 合规; 明确「名称:个人」→ 个人;
        # dzfp 文件名第二段可能是销售方也可能是购买方, 一律不作判定依据。判不出留空待人工。
        if self.req_tax and self.req_tax in t and any(b in t for b in self.buyers):
            inv['buyer'] = '示例设计院（集团）有限公司'
            inv['buyerTaxId'] = self.req_tax
        elif re.search(r'名\s*称\s*[:：]\s*个人', t) or '个人（个人）' in t:
            inv['buyer'] = '个人'
            inv['buyerTaxId'] = ''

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

    cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.json'), encoding='utf-8'))
    buyers = cfg.get('standard', {}).get('buyerNames', [])
    req_tax = cfg.get('standard', {}).get('requiredBuyerTaxId', '')
    batch = os.path.join(os.path.abspath(args.workdir), '_batch')
    mp = json.load(open(os.path.join(batch, 'map.json'), encoding='utf-8'))
    parser = Parser(args.base_prefix, args.home, buyers, req_tax)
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
