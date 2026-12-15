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
生成：_patch_T*_1.json（修补指令）、_save_T*.json、_chk_T*.json（复用暂存/校验模板）
成功判据：patch 回读 changed 全 true 且 errs=[]；随后跑 _save/_chk 重新暂存。
"""
import json, os, argparse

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--trip', required=True, help='行程 T2..T7（窗口名后缀）')
    ap.add_argument('--invoice', default='', help='按发票号定位行（与 --row 二选一，优先发票号）')
    ap.add_argument('--row', type=int, default=-1, help='按明细行序号定位（1 起）')
    ap.add_argument('--set', action='append', default=[], metavar='别名=值', help='可多次')
    ap.add_argument('--recalc-payment', action='store_true', help='改后收款金额=各行报销额之和')
    ap.add_argument('--attnum', type=int, default=-1, help='设置附件(张)')
    ap.add_argument('--form', default='earlyProject', help='表单 profile（config.json formProfiles）')
    common.add_data_arg(ap)
    args = ap.parse_args()
    common.check_form_profile(CFG, args.form)
    ddir = common.data_dir(args.data)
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


if __name__ == '__main__':
    main()
