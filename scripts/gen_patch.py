# -*- coding: utf-8 -*-
"""草稿局部修补：定位某张发票所在明细行，只改指定字段，再重算收款金额。

用法：
  python gen_patch.py --trip T2 --invoice 26000000000000000060 --set claim=400.00 --recalc-payment
  python gen_patch.py --trip T3 --row 5 --set use=差旅费-住宿 --set remark=一人一间1晚

字段别名（--set 别名=值）：
  detail 行字段: claim(报销额fdStandardMoney) date(date2) use start arrival invoiceNumber
  invoice 发票实体: remark(invoiceType说明) invoiceType invMoney invTax invTotal invAmountTax
选项：
  --recalc-payment  改完后收款金额=全部明细行 fdStandardMoney 之和（含补贴行）
  --attnum N        直接指定附件(张)
数据留痕（规则 2026-12-16：人工增补后数据也应补充留痕）：
  - --invoice 定位 + --set 含可同步字段(date/invoiceNumber/invMoney/invTax)时，
    生成指令的同时在数据记录上追加 _patchLog pending 条目（不直接改字段）；
  - 页面执行 patch 成功（changed 全 true）后跑
    `gen_patch --trip T* --invoice 发票号 --mark-applied`
    把 pending 置 applied 并真正更新记录字段（date→date / invoiceNumber→no /
    invMoney→amount / invTax→tax）；claim/用途/地点等与票面解耦的字段不回写，只在 log 留痕。
  - --row 模式无法映射数据记录，不自动留痕，如需留痕请用 add_manual.py 或改用 --invoice。
生成：_patch_T*_1.json（修补指令）、_save_T*.json、_chk_T*.json（复用暂存/校验模板）
成功判据：patch 回读 changed 全 true 且 errs=[]；随后跑 _save/_chk 重新暂存。
"""
import json, os, argparse, datetime

import common

BASE = common.BASE
CFG = common.config()
STD = CFG['standard']

# 别名 -> (scope, 真实字段名)  scope: detail=明细行 / invoice=发票实体
ALIAS = {
    'claim': ('detail', 'fdStandardMoney'), 'date': ('detail', 'fdBeginDate'),
    'date2': ('detail', 'fdEndDate'), 'use': ('detail', 'fdUse'),
    'start': ('detail', 'fdStartPlace'), 'arrival': ('detail', 'fdArrivalPlace'),
    'invoiceNumber': ('detail', 'fdInvoiceNumber'),
    'remark': ('invoice', 'fdRemarks'), 'invoiceType': ('invoice', 'fdInvoiceType'),
    'invMoney': ('invoice', 'fdInvoiceMoney'), 'invTax': ('invoice', 'fdTaxAmount'),
    'invTotal': ('invoice', 'fdTotalAmount'), 'invAmountTax': ('invoice', 'fdAmountTax'),
}

PATCH_TPL = """(function(){
  var T='__T__', W=window['__WIN_'+T], wd=W?W.document:document;
  if(W&&W.closed) return JSON.stringify({err:'window closed'});
  var fire=function(el){try{var ev=wd.createEvent('HTMLEvents');ev.initEvent('change',true,false);el.dispatchEvent(ev);}catch(e){}};
  var g=function(n){return wd.getElementsByName(n)[0];};
  var r={find:'__FIND__',row:-1,changes:[],errs:[],payment:''};
  var tb=wd.getElementById('TABLE_Project'); var n=tb?tb.rows.length-1:0;
  var find='__FIND__';
  var rowIdx=__ROW__;
  for(var i=0;i<n&&rowIdx<0;i++){
    var e=g('fdExpenseProjectDetailForms['+i+'].fdInvoiceNumber');
    if(e&&(e.value||'')===find) rowIdx=i;
  }
  if(rowIdx<0) return JSON.stringify({err:'未找到行: '+find+'(共'+n+'行)'});
  r.row=rowIdx+1;
  var PATCHES=__PATCHES__;
  PATCHES.forEach(function(p){
    var names=[];
    if(p.scope==='detail') names.push('fdExpenseProjectDetailForms['+rowIdx+'].'+p.field);
    else if(p.scope==='invoice') names.push('fsQksInvoiceEntity_Form['+rowIdx+'].'+p.field);
    else {names.push('fdExpenseProjectDetailForms['+rowIdx+'].'+p.field);
          names.push('fsQksInvoiceEntity_Form['+rowIdx+'].'+p.field);}
    var okAll=true;
    names.forEach(function(nm){
      var el=g(nm);
      if(!el){okAll=false;return;}
      el.value=p.value; fire(el);
    });
    r.changes.push({field:names[0],value:p.value,ok:okAll});
    if(!okAll) r.errs.push('字段不存在: '+names[0]);
  });
  if(__RECALC__){
    var sum=0;
    for(var j=0;j<n;j++){var e=g('fdExpenseProjectDetailForms['+j+'].fdStandardMoney');sum+=parseFloat(e&&e.value||0);}
    var pay=g('fdAccountForms[0].fdPayment'); pay.value=sum.toFixed(2); fire(pay);
    r.payment=sum.toFixed(2);
  }
  var attN=g('fdAttNumber');
  if(__ATTNUM__>=0&&attN){attN.value=String(__ATTNUM__);fire(attN);}
  // 回读校验
  r.changed=r.changes.every(function(c){return c.ok;});
  return JSON.stringify(r);
})()"""

SAVE_TPL = """(function(){
  var T='__T__', W=window['__WIN_'+T], wd=W.document;
  if(!W||W.closed) return JSON.stringify({err:'window closed'});
  var hit=null;
  wd.querySelectorAll('a,button,span,div').forEach(function(b){
    var t=(b.textContent||'').trim();
    if(t==='暂存'&&b.offsetParent!==null&&!hit){
      var p=b; for(var k=0;k<6&&p;k++){ if(p.className&&String(p.className).indexOf('lui_toolbar_btn')>=0){hit=p;break;} p=p.parentElement; }
      if(!hit) hit=b;
    }
  });
  if(!hit) return JSON.stringify({err:'暂存按钮未找到'});
  hit.click();
  return JSON.stringify({clicked:true,cls:String(hit.className).slice(0,60)});
})()"""

CHK_TPL = """(function(){
  var T='__T__', W=window['__WIN_'+T], wd=W.document;
  if(!W||W.closed) return JSON.stringify({closed:true});
  var r={url:(W.location.href.match(/method=(\\w+)/)||['',''])[1],status:''};
  var st=wd.getElementsByName('docStatus')[0]; if(st) r.status=st.value;
  var dlg=[]; wd.querySelectorAll('.lui_dialog,.x-window,[class*=dialog],[class*=msg]').forEach(function(e){if(e.offsetParent!==null&&(e.textContent||'').trim().length<200)dlg.push((e.textContent||'').trim().slice(0,120));});
  r.dialogs=dlg.slice(0,5);
  var errs=[]; wd.querySelectorAll('[class*=error],[class*=invalid],[class*=validate]').forEach(function(e){if(e.offsetParent!==null&&(e.textContent||'').trim())errs.push((e.textContent||'').trim().slice(0,80));});
  r.errors=errs.slice(0,8);
  return JSON.stringify(r);
})()"""


# 可同步到数据记录的 detail/invoice 字段（真名 -> 数据字段）；其余别名只留痕不回写
SYNC = {'fdBeginDate': 'date', 'fdInvoiceNumber': 'no', 'fdInvoiceMoney': 'amount',
        'fdTaxAmount': 'tax'}
REV = {field: alias for alias, (scope, field) in ALIAS.items()}   # 真名 -> 别名


def _record_log(dfp, data, no, entries):
    """按发票号定位记录，追加 _patchLog 条目并落盘。返回 (rec, 写入条数)。"""
    rec = next((r for r in data if str(r.get('no') or '') == str(no)), None)
    if rec is None:
        return None, 0
    rec.setdefault('_patchLog', []).extend(entries)
    json.dump(data, open(dfp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return rec, len(entries)


def _apply_sync(dfp, data, no):
    """mark-applied：pending → applied，真正更新可同步字段。"""
    rec = next((r for r in data if str(r.get('no') or '') == str(no)), None)
    if rec is None:
        raise SystemExit('数据中找不到发票号 %s' % no)
    pend = [e for e in rec.get('_patchLog', []) if e.get('status') == 'pending']
    if not pend:
        print('该记录无 pending 留痕，无需 mark-applied')
        return
    applied = 0
    for e in pend:
        for alias, val in e['fields'].items():
            scope, field = ALIAS.get(alias, (None, None))
            if scope and field in SYNC:
                rec[SYNC[field]] = val
                applied += 1
        e['status'] = 'applied'
        e['appliedAt'] = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
    json.dump(data, open(dfp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('✅ %s 留痕落账: %d 条 pending → applied，字段同步 %d 处（date/no/amount/tax）'
          % (rec.get('_id'), len(pend), applied))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--trip', required=True, help='行程 T2..T7（窗口名后缀）')
    ap.add_argument('--invoice', default='', help='按发票号定位行（与 --row 二选一，优先发票号）')
    ap.add_argument('--row', type=int, default=-1, help='按明细行序号定位（1 起）')
    ap.add_argument('--set', action='append', default=[], metavar='别名=值', help='可多次')
    ap.add_argument('--recalc-payment', action='store_true', help='改后收款金额=各行报销额之和')
    ap.add_argument('--attnum', type=int, default=-1, help='设置附件(张)')
    ap.add_argument('--form', default='earlyProject', help='表单 profile（config.json formProfiles）')
    ap.add_argument('--mark-applied', action='store_true',
                    help='不生成指令：把该发票号记录上的 pending 留痕落账（页面 patch 成功后跑）')
    common.add_data_arg(ap)
    args = ap.parse_args()
    common.check_form_profile(CFG, args.form)
    ddir = common.data_dir(args.data)
    dfp = common.data_file(ddir)

    if args.mark_applied:
        if not args.invoice:
            raise SystemExit('--mark-applied 需要 --invoice 发票号 定位数据记录')
        data = json.load(open(dfp, encoding='utf-8'))
        _apply_sync(dfp, data, args.invoice)
        return

    gendir = os.path.join(ddir, 'gen')
    os.makedirs(gendir, exist_ok=True)
    t = args.trip
    patches = []
    for s in args.set:
        k, _, v = s.partition('=')
        if k not in ALIAS:
            raise SystemExit('未知字段别名 %s（可用: %s）' % (k, ','.join(ALIAS)))
        scope, field = ALIAS[k]
        patches.append({'scope': scope, 'field': field, 'value': v})
    if not patches and not args.recalc_payment and args.attnum < 0:
        raise SystemExit('没有指定任何修改：--set / --recalc-payment / --attnum 至少一项')

    find = args.invoice or ('行%d' % args.row)
    js = (PATCH_TPL.replace('__T__', t).replace('__FIND__', args.invoice)
          .replace('__ROW__', str(args.row - 1 if args.row > 0 else -1))
          .replace('__PATCHES__', json.dumps(patches, ensure_ascii=False))
          .replace('__RECALC__', 'true' if args.recalc_payment else 'false')
          .replace('__ATTNUM__', str(args.attnum)))
    outs = {'_patch_%s_1.json' % t: {'js': js},
            '_save_%s.json' % t: {'js': SAVE_TPL.replace('__T__', t)},
            '_chk_%s.json' % t: {'js': CHK_TPL.replace('__T__', t)}}
    for name, obj in outs.items():
        with open(os.path.join(gendir, name), 'w', encoding='utf-8') as fh:
            json.dump(obj, fh, ensure_ascii=False)
        print(name, os.path.getsize(os.path.join(gendir, name)), 'bytes')
    print('修补目标: %s | 字段: %s | 收款重算=%s 附件张=%s' % (
        find, [p['field'] for p in patches] or '无', args.recalc_payment,
        args.attnum if args.attnum >= 0 else '不变'))
    print('顺序: _patch → 核对返回 changed=true → _save → _chk')

    # 数据留痕（pending）：--invoice 定位且存在可同步字段时，往记录 _patchLog 记一笔，
    # 页面执行成功后跑 --mark-applied 落账（真正更新 date/no/amount/tax）
    if args.invoice and args.row < 0:   # 发票号定位模式；--row 模式无法映射数据记录
        sync_fields = [p['field'] for p in patches if p['field'] in SYNC]
        if sync_fields:
            data = json.load(open(dfp, encoding='utf-8'))
            entry = {'at': datetime.datetime.now().strftime('%Y-%m-%d %H:%M'),
                     'via': 'gen_patch', 'patchFile': '_patch_%s_1.json' % t,
                     'status': 'pending',
                     'fields': {REV[f]: v for f, v in
                                ((p['field'], p['value']) for p in patches if p['field'] in SYNC)}}
            rec, n = _record_log(dfp, data, args.invoice, [entry])
            if rec is None:
                print('⚠ 留痕跳过：数据中找不到发票号 %s（--row 模式请用 add_manual.py）' % args.invoice)
            else:
                print('📝 已记 pending 留痕 → %s._patchLog（%s）' % (rec.get('_id'), ','.join(sync_fields)))
                print('   页面 patch 成功后: python gen_patch.py --trip %s --invoice %s --mark-applied'
                      % (t, args.invoice))


if __name__ == '__main__':
    main()
