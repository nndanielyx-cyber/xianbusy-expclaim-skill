# -*- coding: utf-8 -*-
"""公共工具：skill 能力与用户数据分离的路径解析（v2.1.0）

数据目录解析优先级：
  1. 命令行 --data 参数
  2. 环境变量 XIANBUSY_EXPCLAIM_DATA
  3. ~/.workbuddy/data/xianbusy-expclaim-skill/（用户级数据目录，推荐）
  4. 本 scripts 目录（兼容 v2.0 旧布局）
"""
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_ENV = 'XIANBUSY_EXPCLAIM_DATA'
DEFAULT_DATA_DIR = os.path.join(os.path.expanduser('~'), '.workbuddy', 'data', 'xianbusy-expclaim-skill')


def config():
    """读取 config.json（标准/ID/匹配器/表单 profile 单一来源）"""
    with open(os.path.join(BASE, 'config.json'), encoding='utf-8') as f:
        return json.load(f)


def data_dir(cli=''):
    if cli:
        cli = cli.replace('\\', '/')
        # v2.1.4: 目录语义为主，误传文件路径（.json 或实际存在的文件）则取其所在目录，
        # gen_plan/gen_fill/gen_v4/gen_verify/gen_patch/test_smoke 全部经由本函数自动兼容
        if cli.lower().endswith('.json') or os.path.isfile(cli):
            cli = os.path.dirname(cli) or '.'
        return cli
    env = os.environ.get(DATA_ENV)
    if env:
        return env
    if os.path.isfile(os.path.join(DEFAULT_DATA_DIR, 'invoices_full.json')):
        return DEFAULT_DATA_DIR
    return BASE   # 兼容旧布局


def data_file(cli='', name='invoices_full.json'):
    return os.path.join(data_dir(cli), name)


def load_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def add_data_arg(ap, name='invoices_full.json'):
    ap.add_argument('--data', default='',
                    help='数据目录（含 %s）；缺省: --data > 环境变量 %s > ~/.workbuddy/data/xianbusy-expclaim-skill > 本目录'
                         % (name, DATA_ENV))
    return ap


def check_form_profile(cfg, form):
    """校验表单 profile。scaffold（未实测）的表单直接阻塞，防止字段 ID 猜测填报。"""
    prof = cfg.get('formProfiles', {}).get(form)
    if not prof:
        raise SystemExit('config.json 无表单 profile: %s（可选: %s）'
                         % (form, ', '.join(cfg.get('formProfiles', {}))))
    if prof.get('status') != 'tested':
        raise SystemExit('[%s] 表单 profile 状态=%s（未实测），禁止自动填报。\n'
                         '请先按 references/EKP表单字段地图.md 在页面实测字段ID，'
                         '补齐 profile 后把 status 改为 tested。'
                         % (prof.get('label', form), prof.get('status')))
    return prof
