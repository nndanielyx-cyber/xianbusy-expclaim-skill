# -*- coding: utf-8 -*-
"""暂存后对账（agent 直填链路第 3 步）：把已暂存/已填报窗口的实际明细与 fill_plan 逐行比对。

用法：
  python gen_verify.py [--only T2,T3]

每趟生成 `_verify_T*.json` eval 指令，注入后：
  - 优先用 window['__WIN_T'] 的 document；找不到（如复核草稿页）则直接用当前 document
  - 读回每行：费用类型/日期/报销额/用途/发票号/附件数，及表头 附件(张)、收款金额、合计
  - 与 fill_plan 期望值比对（按发票号匹配行，补贴行按金额匹配），输出差异清单
  - 同时校验硬规则：核销项目名称=报销内容、用途=费用类型名称、出发地/到达地
成功判据：返回 mismatches=[] 且 every ruleOk=true。
"""
import json, os, argparse

import common

BASE = common.BASE
CFG = common.config()
STD = CFG['standard']

VERIFY_TPL = """(function(){
  var T='__T__', W=window['__WIN_'+T], wd=W?W.document:document;
  if(W&&W.closed) return JSON.stringify({err:'window closed'});
  var g=function(n){return wd.getElementsByName(n)[0];};
  var r={rows:[],mismatches:[],rules:{},errs:[]};
  var EXP=__EXP__;
  var HOME='__HOME__';
  // 1) 明细行读回
  var tb=wd.getElementById('TABLE_Project'); var nrows=tb?tb.rows.length-1:0;
  var actual=[];
  for(var i=0;i<nrows;i++){
    var gv=function(k){var e=wd.getElementsByName('fdExpenseProjectDetailForms['+i+'].'+k)[0];return e?e.value:'';};
    var enc=(wd.getElementsByName('fsQksInvoiceEntity_Form['+i+'].fdEnclosureId')[0]||{}).value||'';
    var att=0;
    if(enc){var idEl=wd.getElementsByName('attachmentForms.'+enc+'.attachmentIds')[0];
      att=idEl?(idEl.value||'').split(';').filter(function(x){return x;}).length:0;}
    var ent=function(k){var e=wd.getElementsByName('fsQksInvoiceEntity_Form['+i+'].'+k)[0];return e?e.value:'';};
    actual.push({i:i,item:gv('fdExpenseItemName'),date:gv('fdBeginDate'),claim:gv('fdStandardMoney'),
      use:gv('fdUse'),no:gv('fdInvoiceNumber'),att:att,
      start:gv('fdStartPlace'),arrival:gv('fdArrivalPlace'),invType:ent('fdInvoiceType')});
  }
  // 2) 期望比对:发票号匹配;补贴行按 use=出差补贴
  var used={};
  EXP.rows.forEach(function(e){
    var hit=null;
    for(var i=0;i<actual.length;i++){ if(!used[i]&&e.no&&actual[i].no===e.no){hit=i;break;} }
    if(hit===null){ for(var j=0;j<actual.length;j++){ if(!used[j]&&!actual[j].no&&actual[j].use==='__SUB__'){hit=j;break;} } }
    if(hit===null){ r.mismatches.push('缺行: '+e.no+' '+e.item+' '+e.claim); return; }
    used[hit]=true; var a=actual[hit];
    var d=[];
    if(e.item&&a.item!==e.item) d.push('费用类型:'+a.item+'≠'+e.item);
    if(e.date&&a.date!==e.date) d.push('日期:'+a.date+'≠'+e.date);
    if(Math.abs(parseFloat(a.claim||0)-parseFloat(e.claim))>0.005) d.push('金额:'+a.claim+'≠'+e.claim);
    if(e.use&&a.use!==e.use) d.push('用途:'+a.use+'≠'+e.use);
    if(a.att!==e.files) d.push('附件数:'+a.att+'≠'+e.files);
    if(a.start!==HOME||a.arrival!==HOME) d.push('出发到达:'+a.start+'→'+a.arrival);
    if(d.length) r.mismatches.push('行'+(hit+1)+'('+e.no+'): '+d.join('; '));
    r.rows.push({i:hit,no:e.no,claim:a.claim,att:a.att,ok:d.length===0});
  });
  actual.forEach(function(a,i){ if(!used[i]) r.mismatches.push('多出行'+(i+1)+': '+(a.no||a.use||a.item)+' '+a.claim); });
  // 3) 表头: 附件张数/收款金额/合计
  var attN=g('fdAttNumber'); attN=attN?attN.value:'';
  var pay=g('fdAccountForms[0].fdPayment'); pay=pay?pay.value:'';
  var tot=(g('fdTotalAmountStandard')||{}).value||'';
  if(attN!==String(EXP.attNum)) r.mismatches.push('附件(张):'+attN+'≠'+EXP.attNum);
  if(Math.abs(parseFloat(pay||0)-parseFloat(EXP.total))>0.005) r.mismatches.push('收款金额:'+pay+'≠'+EXP.total);
  r.actual={attNum:attN,payment:pay,total:tot,rows:nrows};
  // 4) 硬规则:核销项目=报销内容
  var content=(g('docContent')||{}).value||'';
  var rp=(g('fsExpenseRelateProDetail_Form[0].fdProjectName')||{}).value||'';
  r.rules.relPro = (content && rp===content) ? true : (content?('relPro='+rp+' ≠ 报销内容='+content):'no docContent');
  return JSON.stringify(r);
})()"""


def build(t, p):
    rows = [{'no': r['no'], 'item': r['item'], 'date': r['date'], 'claim': r['claim'],
             'use': r['item'], 'files': len(r['files'])} for r in p['rows']]
    rows.append({'no': '', 'item': STD['subsidyItemName'], 'date': p['begin'],
                 'claim': p['subTotal'], 'use': STD['subsidyLabel'], 'files': 0})   # 补贴行
    att_num = len(p['rows'])
    total = '%.2f' % (sum(float(r['claim']) for r in p['rows']) + float(p['subTotal']))
    exp = {'rows': rows, 'attNum': att_num, 'total': total}
    js = (VERIFY_TPL.replace('__T__', t)
          .replace('__EXP__', json.dumps(exp, ensure_ascii=False))
          .replace('__HOME__', STD['homeCity'])
          .replace('__SUB__', STD['subsidyLabel']))
    return {'_verify_%s.json' % t: {'js': js}}, total, att_num


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default='', help='只生成指定行程，逗号分隔')
    ap.add_argument('--form', default='earlyProject', help='表单 profile（config.json formProfiles）')
    common.add_data_arg(ap)
    args = ap.parse_args()
    common.check_form_profile(CFG, args.form)
    ddir = common.data_dir(args.data)
    plan = common.load_json(os.path.join(ddir, 'fill_plan.json'))
    plan.pop('_orphan', None)
    todo = [t for t in plan if not args.only or t in args.only.split(',')]
    todo.sort()
    for t in todo:
        out, total, n = build(t, plan[t])
        for name, obj in out.items():
            with open(os.path.join(ddir, 'gen', name), 'w', encoding='utf-8') as fh:
                json.dump(obj, fh, ensure_ascii=False)
            print(name, os.path.getsize(os.path.join(ddir, 'gen', name)), 'bytes | 期望: %d行 附件%d 合计¥%s' % (n, len(plan[t]['rows']), total))
    print('done')


if __name__ == '__main__':
    main()
