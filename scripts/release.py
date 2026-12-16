# -*- coding: utf-8 -*-
"""release.py — skill 发版一键流水线（攒批到期后用）。

把手工七步串起来并加闸门：
  1) 全部 .py 编译检查
  2) 冒烟测试（基线或 --asserts 数据驱动，可 --skip-tests 跳过——不建议）
  3) skill 目录纯净检（真实数据/会话产物不入包）
  4) CHANGELOG 必须已有该版本条目（防漏记）
  5) 更新 SKILL.md 版本号（frontmatter + 标题）
  6) 打两个 zip：versions/xianbusy-expclaim-skill-vX.Y.Z.zip + workspace 最新包（含包内泄漏断言）
  7) 同步到本地 git 仓并 commit + tag（不 push，推送权在 Mac 端）

用法:
    python release.py --version 2.2.0 [--asserts asserts_batch.json] [--skip-tests] [--dry-run]

--dry-run：跑 1-4 检查并预演，不改 SKILL.md、不写 zip、不动 git。
结尾打印「待上传清单」——资料库覆盖上传（latest 节点 + 版本节点）由 agent 用 LibraryUpload 完成。
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import zipfile

BASE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(BASE)
DEFAULT_WS = r'C:/Users/ql-73-yin-x/WorkBuddy/2026-12-15-11-01-32'
NAME = 'xianbusy-expclaim-skill'
PY = sys.executable


def sh(cmd, cwd=None):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='ignore', cwd=cwd)
    if r.returncode != 0:
        print(r.stdout)
        print(r.stderr)
        raise SystemExit('步骤失败: %s' % ' '.join(cmd))
    return r.stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--version', required=True, help='目标版本号，如 2.2.0')
    ap.add_argument('--asserts', default='', help='数据驱动冒烟的断言文件路径')
    ap.add_argument('--skip-tests', action='store_true', help='跳过冒烟（不建议）')
    ap.add_argument('--ws', default=DEFAULT_WS, help='工作目录（versions/ 与 git 仓所在）')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    v = args.version

    print('[1/7] 编译检查…')
    pys = sorted(glob.glob(os.path.join(BASE, '*.py')))
    sh([PY, '-m', 'py_compile'] + pys)
    print('  %d 个脚本 py_compile OK' % len(pys))

    if not args.skip_tests:
        print('[2/7] 冒烟测试…')
        cmd = [PY, os.path.join(BASE, 'test_smoke.py')]
        if args.asserts:
            cmd += ['--asserts', args.asserts]
        out = sh(cmd)
        assert 'SMOKE OK' in out, '冒烟未通过'
        print('  ' + [l for l in out.splitlines() if 'SMOKE OK' in l][0].strip())
    else:
        print('[2/7] 冒烟测试 —— ⚠ 已跳过（--skip-tests），不建议')

    print('[3/7] skill 目录纯净检…')
    bad = [os.path.basename(p) for p in glob.glob(os.path.join(SKILL, 'scripts', '*'))
           if os.path.isfile(p) and (os.path.basename(p).startswith('_')
                                     or os.path.basename(p) in ('invoices_full.json', 'fill_plan.json')
                                     or os.path.basename(p) == 'ekp-fill-v4.user.js')]
    assert not bad, 'skill 目录残留真实数据/产物: %s' % bad
    print('  无真实数据/会话产物残留 OK')

    print('[4/7] CHANGELOG 条目检…')
    cl = open(os.path.join(SKILL, 'CHANGELOG.md'), encoding='utf-8').read()
    assert re.search(r'^## v%s\b' % re.escape(v), cl, re.M), \
        'CHANGELOG.md 还没有 v%s 条目——先补条目再发版（防漏记）' % v
    print('  v%s 条目已存在 OK' % v)

    if args.dry_run:
        print('（dry-run 到此为止：1-4 检查通过，未改版本号/未打包/未提交）')
        return

    print('[5/7] 更新 SKILL.md 版本号…')
    sk_path = os.path.join(SKILL, 'SKILL.md')
    sk = open(sk_path, encoding='utf-8').read()
    sk2 = re.sub(r'^version: [\d.]+$', 'version: %s' % v, sk, count=1, flags=re.M)
    sk2 = sk2.replace('%s v' % NAME + re.search(r'%s v([\d.]+)' % NAME, sk).group(1),
                      '%s v%s' % (NAME, v), 1)
    open(sk_path, 'w', encoding='utf-8').write(sk2)
    print('  version: %s ✓（frontmatter+标题）' % v)

    print('[6/7] 打包（含包内泄漏断言）…')
    vdir = os.path.join(args.ws, 'versions')
    os.makedirs(vdir, exist_ok=True)
    for f in glob.glob(os.path.join(SKILL, '**', '__pycache__'), recursive=True):
        subprocess.run(['rm', '-rf', f])
    for f in glob.glob(os.path.join(BASE, '*.pyc')):
        os.remove(f)

    def zip_to(out):
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
            for root, dirs, files in os.walk(SKILL):
                dirs[:] = [d for d in dirs if d != '__pycache__']
                for f in sorted(files):
                    if f.endswith('.pyc'):
                        continue
                    p = os.path.join(root, f)
                    z.write(p, os.path.join(NAME, os.path.relpath(p, SKILL)))
        z = zipfile.ZipFile(out)
        leak = [n for n in z.namelist()
                if ('invoices_full' in n and 'schema' not in n) or 'fill_plan' in n
                or re.search(r'/(_chk|_save|_verify|_patch|_fillA|_up|_fin)_', n)]
        assert not leak, '包内泄漏真实数据/产物: %s' % leak
        return os.path.getsize(out)

    p1 = zip_to(os.path.join(vdir, '%s-v%s.zip' % (NAME, v)))
    p2 = zip_to(os.path.join(args.ws, '%s.zip' % NAME))
    print('  v%s 包 %d bytes | latest 包 %d bytes | 泄漏断言 ✓' % (v, p1, p2))

    print('[7/7] 本地 git 提交 + tag（不 push）…')
    repo = os.path.join(args.ws, '%s-repo' % NAME)
    assert os.path.isdir(os.path.join(repo, '.git')), '本地 git 仓不存在: %s' % repo
    for rel in ('SKILL.md', 'CHANGELOG.md'):
        subprocess.run(['cp', os.path.join(SKILL, rel), os.path.join(repo, rel)], check=True)
    for f in pys:
        subprocess.run(['cp', f, os.path.join(repo, 'scripts', os.path.basename(f))], check=True)
    for f in glob.glob(os.path.join(SKILL, 'references', '*')):
        subprocess.run(['cp', f, os.path.join(repo, 'references', os.path.basename(f))], check=True)
    sh(['git', 'add', '-A'], cwd=repo)
    sh(['git', '-c', 'user.name=尹贤', '-c', 'user.email=xianbusy@local',
        'commit', '-q', '-m', 'v%s: 一键流水线发版（release.py 自动提交）' % v], cwd=repo)
    sh(['git', 'tag', 'expclaim-v%s' % v], cwd=repo)
    head = sh(['git', 'log', '--oneline', '-1'], cwd=repo).strip()
    print('  %s（tag: expclaim-v%s）' % (head, v))

    print()
    print('===== 待上传清单（agent 用 LibraryUpload 完成）=====')
    print('1. latest 覆盖上传: %s.zip' % os.path.join(args.ws, NAME))
    print('2. 版本归档上传:    %s-v%s.zip' % (os.path.join(vdir, NAME), v))
    print('3. 三端核对: 本地 HEAD vs Mac 端 vs 远程（认 expclaim-v%s tag）' % v)


if __name__ == '__main__':
    main()
