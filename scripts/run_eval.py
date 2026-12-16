# -*- coding: utf-8 -*-
"""run_eval.py — browser-agent eval 的安全包装（skill 层，v2.2 攒批新增）。

解决实测三类坑：
1. 复杂 JS 内嵌 JSON 转义失败 → JS 从文件读，直接 HTTP POST，不经双层 JSON 字符串；
2. 探活靠盲试 eval → `probe` 子命令用 /health + document.title 带重试，明确区分
   「服务未起(2) / 通道断(3) / 活着(0)」，避免误 launch 新实例踩翻用户浏览器；
3. 多窗口 eval 要手写 __WIN_Tx 包装 → `--win WIN_T2` 自动包目标窗口上下文，
   窗口不可用时明确报错而不是静默返回 undefined。

用法：
  python run_eval.py probe [--port 8753] [--retries 3]
  python run_eval.py js <file.js> [--win WIN_T2] [--port 8753] [--timeout 120] [--out result.json]

js 文件内容为一段 JS（表达式或 IIFE），返回值即 page.evaluate 的结果。
成功：exit 0，stdout 打印 result（JSON，中文不转义）；--out 另存完整响应。
失败：exit 2 服务/端口不通；exit 3 eval 执行出错（含目标窗口不可用）。
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request

HOST = "127.0.0.1"


def rpc(port, method, params=None, timeout=120):
    """POST /rpc，返回解析后的响应 dict；连接失败抛 ConnectionError。"""
    payload = json.dumps({"method": method, "params": params or {}}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        "http://%s:%d/rpc" % (HOST, port), data=payload,
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))


def health(port, timeout=5):
    try:
        with urllib.request.urlopen("http://%s:%d/health" % (HOST, port), timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "ignore"))
    except Exception:
        return None


def cmd_probe(args):
    last = None
    for i in range(max(1, args.retries)):
        h = health(args.port)
        if h:
            try:
                r = rpc(args.port, "eval", {"js": "document.title + ' @ ' + location.href"}, timeout=10)
                if r.get("ok"):
                    print("ALIVE %s" % json.dumps(r.get("result"), ensure_ascii=False))
                    return 0
                last = r
            except Exception as e:
                last = str(e)
        time.sleep(1)
    print("DEAD port=%s %s" % (args.port, last or "health 不通"))
    return 2 if not health(args.port) else 3


def cmd_js(args):
    if not health(args.port):
        print("服务未运行（port=%s /health 不通）。浏览器已开时绝不能 launch 新实例；先确认后按 Agent直填通道.md 一、重建。" % args.port)
        return 2
    js = open(args.jsfile, encoding="utf-8").read() if args.jsfile != "-" else sys.stdin.read()
    if args.win:
        # 目标窗口上下文：窗口引用失效时显式报错（通道断连的最常见形态）
        js = ("(function(){var w=window[%s];"
              "if(!w||w.closed||!w.document){throw new Error('窗口 %s 不可用：引用丢失或已关闭（通道断连）');}"
              "return w.eval(%s);})()" % (json.dumps(args.win), args.win, json.dumps(js)))
    try:
        r = rpc(args.port, "eval", {"js": js}, timeout=args.timeout)
    except urllib.error.URLError as e:
        print("请求失败：%s" % e)
        return 2
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, indent=1)
    if r.get("ok"):
        print(json.dumps(r.get("result"), ensure_ascii=False, indent=1))
        return 0
    print("eval 出错：%s" % json.dumps(r, ensure_ascii=False))
    return 3


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("probe", help="探活：/health + document.title，带重试")
    p1.add_argument("--port", type=int, default=8753)
    p1.add_argument("--retries", type=int, default=3)
    p1.set_defaults(fn=cmd_probe)

    p2 = sub.add_parser("js", help="从文件执行 JS（无转义风险）")
    p2.add_argument("jsfile", help="JS 文件路径，或 - 读 stdin")
    p2.add_argument("--win", default="", help="目标窗口全局名（如 WIN_T2），在该窗口上下文执行")
    p2.add_argument("--port", type=int, default=8753)
    p2.add_argument("--timeout", type=int, default=120)
    p2.add_argument("--out", default="", help="完整响应另存此路径")
    p2.set_defaults(fn=cmd_js)

    args = ap.parse_args()
    sys.exit(args.fn(args))


if __name__ == "__main__":
    main()
