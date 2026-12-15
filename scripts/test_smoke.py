# -*- coding: utf-8 -*-
"""冒烟测试：跑 validate_data + gen_plan 全量，断言本轮实测固化的关键数字。

通过即证明：配置化/数据分离/DSL 配对改造后，封顶/补贴/配对/剔除逻辑与 2026-12-15 实测一致。
用法：python test_smoke.py   （会用真实数据归档重写 fill_plan.json，可接受）
数据：缺省 ~/.workbuddy/data/xianbusy-expclaim-skill/，可用 --data 覆盖。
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

    # ---- 断言 2026-12-15 实测固化的关键数字 ----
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
    assert len(t3) == 12, 'T3 应为 12 行(剔除3餐饮+1错票)'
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

    for t, p in plan.items():
        for r in p['rows']:
            assert r['invTypeId'], '%s 行缺发票类型ID' % r['id']

    # 红线抬头：上海示例建筑绝不进 EKP（p001/p002 T3 两张，2026-12-15 规则）
    all_rows = [r for p in plan.values() for r in p['rows']]
    assert not any('示例建筑' in (r['seller'] or '') or '示例建筑' in (r['src'] or '') for r in all_rows), \
        '红线发票（上海示例建筑）混入了明细！'
    assert not any(r['id'] in ('p001', 'p002') for r in all_rows), 'p001/p002 红线票进入计划明细'

    print('[3/3] 15 项断言全部通过：封顶/补贴/晚数修正/剔除/红线抬头/佐证配对/发票类型 与实测一致')
    print('SMOKE OK')

if __name__ == '__main__':
    main()
