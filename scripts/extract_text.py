# -*- coding: utf-8 -*-
"""批量把发票 PDF 转成文本,生成英文短名映射。

用法:
    python extract_text.py <发票根目录> <工作目录> [--pdfcli <workbuddy-pdf.exe 路径>]

产出(都在 <工作目录>/_batch/):
    map.json          pNNN.pdf -> 原始文件绝对路径
    pNNN.pdf          原 PDF 的英文短名副本(修中文路径 exit4 问题)
    pNNN.md           提取的文本

说明:
- PDF 工具处理中文/空格路径会报 exit 4,必须先复制成纯英文短名。
- 扫描件(登机凭证/验车单/截图)没有文字层,文本为空 -> 需另行转 PNG 看图识别,
  本脚本会在报告里列出这些"空文本"文件,供人工复核。
"""
import os, sys, json, shutil, subprocess, argparse


def find_pdfcli(explicit=None):
    """定位 workbuddy-pdf CLI,允许环境变量/显式参数覆盖。"""
    if explicit:
        return explicit
    env = os.environ.get('WORKBUDDY_PDF')
    if env:
        return env
    candidate = os.path.expanduser(
        '~/.workbuddy/external-packages/pdf-cli/workbuddy-pdf.exe')
    if os.path.isfile(candidate):
        return candidate
    return None


def collect_pdfs(base):
    out = []
    for root, dirs, files in os.walk(base):
        for f in files:
            if f.lower().endswith('.pdf'):
                out.append(os.path.join(root, f).replace('\\', '/'))
    return sorted(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('base', help='发票根目录(含子目录)')
    ap.add_argument('workdir', help='工作目录,产出写到其下 _batch/')
    ap.add_argument('--pdfcli', default=None, help='workbuddy-pdf.exe 路径(可选)')
    ap.add_argument('--dpi', type=int, default=170, help='扫描件转图 DPI(备用)')
    args = ap.parse_args()

    base = os.path.abspath(args.base)
    workdir = os.path.abspath(args.workdir)
    batch = os.path.join(workdir, '_batch')
    os.makedirs(batch, exist_ok=True)

    pdfcli = find_pdfcli(args.pdfcli)
    pdfs = collect_pdfs(base)
    mp, empty = {}, []

    for i, src in enumerate(pdfs, 1):
        short = f'p{i:03d}.pdf'
        short_path = os.path.join(batch, short)
        shutil.copy2(src, short_path)
        mp[short] = src
        md_path = os.path.join(batch, f'p{i:03d}.md')
        if pdfcli:
            # --format text 让 CLI 输出同目录同名 .txt/.md;不同版本产物名可能不同,
            # 这里统一调用后再归一到 .md
            subprocess.run([pdfcli, short_path, '-f', 'text'],
                           cwd=batch, capture_output=True, text=True)
            txt_path = os.path.join(batch, f'p{i:03d}.txt')
            if os.path.exists(txt_path):
                shutil.copy2(txt_path, md_path)
        text = ''
        if os.path.exists(md_path):
            text = open(md_path, encoding='utf-8', errors='ignore').read()
        if not text.strip():
            empty.append(short)

    json.dump(mp, open(os.path.join(batch, 'map.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)

    print(f'PDF 总数: {len(pdfs)}')
    print(f'map.json: {os.path.join(batch, "map.json")}')
    print(f'pdfcli: {pdfcli or "未找到(仅复制短名,未转文本)"}')
    print(f'空文本/扫描件 {len(empty)} 个(需转 PNG 看图识别):')
    for s in empty:
        print('  ', s, '->', mp[s])


if __name__ == '__main__':
    main()
