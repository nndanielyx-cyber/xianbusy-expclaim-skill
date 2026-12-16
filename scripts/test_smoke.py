# -*- coding: utf-8 -*-
"""冒烟测试：跑 validate_data + gen_plan，做回归断言。

两种断言模式：
1. 基线模式（缺省）：断言 2026-12-15 T1–T7 实测固化的关键数字（封顶/补贴/晚数修正/剔除/红线）。
2. 数据驱动模式（--asserts asserts_batch.json）：与本批「暂存+对账验收通过时」冻结的数字
   逐趟比对（行数/每行金额/补贴/合计/附件数）。新批次用 gen_asserts.py 生成断言文件，
   改脚本/配置后跑 --asserts 防回退，无需手写断言。

两模式都执行的通用不变量：每行有发票类型 ID；blockedSellers 红线票绝不进明细；orphan=0。

用法：python test_smoke.py [--asserts <asserts_batch.json>] [--data <数据目录>]
（会用真实数据重写 fill_plan.json，可接受）
"""
import json, os, sys, subprocess

import common

BASE = common.BASE
PY = sys.executable


def run(*a):
    r = subprocess.run([PY] + list(a), capture_output=True, text=True, encoding='utf-8', errors='ignore', cwd=BASE)
    if r.returncode != 0:
        print(r.stdout)
        print(r.stderr)
        raise SystemExit('FAIL: ' + ' '.join(a))
    return r.stdout


def approx(a, b, eps=0.01):
    return abs(float(a) - float(b)) < eps


def load_cfg():
    return json.load(open(os.path.join(BASE, 'config.json'), encoding='utf-8'))


def universal_asserts(plan, cfg):
    blocked = list(cfg.get('blockedSellers', {}).keys())
    all_rows = [r for p in plan.values() for r in p['rows']]
    for r in all_rows:
        assert r['invTypeId'], '%s 行缺发票类型ID' % r['id']
        for b in blocked:
            assert b not in (r['seller'] or '') and b not in (r['src'] or '') and b != r['id'], \
                '红线销方 %s 混入明细（%s）' % (b, r['id'])
    assert not plan.get('_orphan'), '存在未配对佐证 orphan'


def baseline_asserts(plan):
    """2026-12-15 T1–T7 实测固化数字。"""
    t1 = plan['T1']['rows']
    cappedstay = [r for r in t1 if r['no'] == '26000000000000000039']
    assert len(cappedstay) == 1 and cappedstay[0]['capped'] and cappedstay[0]['claim'] == '400.00', 'T1 临江封顶 400 失效'
    assert approx(sum(float(r['claim']) for r in t1), 1102.76), 'T1 明细合计(封顶后)应为 1102.76'

    t2 = plan['T2']
    assert len(t2['rows']) == 5 and t2['subDays'] == 2 and t2['subTotal'] == '200.00'
    assert approx(sum(float(r['claim']) for r in t2['rows']), 2488.68), 'T2 明细合计应为 2488.68'
    jipiao = [r for r in t2['rows'] if r['cat'] == '机票']
    assert all(len(r['files']) == 2 for r in jipiao), 'T2 机票行应各配 1 张登机凭证'

    t3 = plan['T3']['rows']
    assert len(t3) == 11, 'T3 应为 11 行(剔除3餐饮+1错票+红字票1张；换开蓝票¥288.36按净值计入)'
    assert not any(r['no'] == '26000000000000000046' for r in t3), 'T3 红字票(¥-288.36)未剔除'
    fuel = [r for r in t3 if r['no'] == '26000000000000000047']
    assert len(fuel) == 1 and fuel[0]['claim'] == '288.36', 'T3 换开蓝票净值 ¥288.36 应计入'
    assert not any(r['cat'] in ('餐饮', '其他') for r in t3), 'T3 餐饮费未剔除'
    assert not any('1992' in r['amt'] for r in t3), 'T3 滨城¥1992错票未剔除'
    assert plan['T3']['subDays'] == 5 and plan['T3']['subTotal'] == '500.00'

    t4 = plan['T4']['rows']
    twonight = [r for r in t4 if '595.42' in r['amt']]
    onenight = [r for r in t4 if '308.00' in r['amt']]
    assert twonight and twonight[0]['nights'] == 2 and not twonight[0]['capped'], 'T4 北原两晚修正失效'
    assert onenight and onenight[0]['nights'] == 1 and not onenight[0]['capped'], 'T4 云溪一晚修正失效'
    assert plan['T4']['subDays'] == 7 and plan['T4']['subTotal'] == '700.00'

    expect_tot = {'T5': 2024.03, 'T6': 3381.61, 'T7': 3473.78}
    for t, v in expect_tot.items():
        assert approx(sum(float(r['claim']) for r in plan[t]['rows']), v), '%s 明细合计应为 %.2f' % (t, v)
    expect_sub = {'T5': 4, 'T6': 4, 'T7': 4}
    for t, d in expect_sub.items():
        assert plan[t]['subDays'] == d and plan[t]['subTotal'] == '%.2f' % (d * 100), '%s 补贴天数应为 %d' % (t, d)


def asserts_mode(plan, path):
    doc = json.load(open(path, encoding='utf-8'))
    trips = doc['trips']
    missing = [t for t in trips if t not in plan]
    assert not missing, '断言文件引用了计划中不存在的行程: %s' % missing
    for t, f in sorted(trips.items()):
        p = plan[t]
        got_rows = sorted([r['no'], '%.2f' % float(r['claim'])] for r in p['rows'])
        assert len(p['rows']) == f['rowNum'], '%s 行数 %d≠冻结 %d' % (t, len(p['rows']), f['rowNum'])
        assert got_rows == f['rows'], '%s 行明细(发票号/金额)与冻结断言不一致' % t
        assert p['subTotal'] == f['subTotal'], '%s 补贴 %s≠冻结 %s' % (t, p['subTotal'], f['subTotal'])
        assert p.get('subDays') == f['subDays'], '%s 补贴天数与冻结不一致' % t
        got_total = '%.2f' % (sum(float(r['claim']) for r in p['rows']) + float(p['subTotal']))
        assert got_total == f['total'], '%s 合计 %s≠冻结 %s' % (t, got_total, f['total'])
        got_att = sum(len(r['files']) for r in p['rows'])
        assert got_att == f['attNum'], '%s 附件数 %d≠冻结 %d' % (t, got_att, f['attNum'])
    meta = doc.get('_meta', {})
    return len(trips), meta.get('note', '')


def main():
    cli_data = sys.argv[sys.argv.index('--data') + 1] if '--data' in sys.argv else ''
    data_dir = common.data_dir(cli_data)
    # --data 必须透传给子进程（v2.1.2 修复：否则体检/plan 跑在缺省目录，断言却对 --data 目录，结果错位）
    extra = ['--data', data_dir] if cli_data else []
    out = run(os.path.join(BASE, 'validate_data.py'), *extra)
    print('[1/3] validate_data OK（数据目录: %s）' % data_dir)
    print('     ' + out.strip().splitlines()[0])

    out = run(os.path.join(BASE, 'gen_plan.py'), *extra)
    plan = json.load(open(os.path.join(data_dir, 'fill_plan.json'), encoding='utf-8'))
    print('[2/3] gen_plan OK（DSL 配对 + 数据外置）')

    cfg = load_cfg()
    universal_asserts(plan, cfg)

    if '--asserts' in sys.argv:
        path = sys.argv[sys.argv.index('--asserts') + 1]
        n, note = asserts_mode(plan, path)
        print('[3/3] 数据驱动断言 %d 趟全部对平（行数/每行金额/补贴/合计/附件数）' % n)
        if note:
            print('     验收依据: %s' % note)
    else:
        baseline_asserts(plan)
        print('[3/3] 15 项基线断言全部通过：封顶/补贴/晚数修正/剔除/红线抬头/佐证配对/发票类型 与实测一致')
    print('SMOKE OK')


if __name__ == '__main__':
    main()
