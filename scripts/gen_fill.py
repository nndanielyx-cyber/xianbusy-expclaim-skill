# -*- coding: utf-8 -*-
"""从 fill_plan.json 生成每趟行程的 eval 指令文件（agent 直填链路第 2 步）

用法：
  python gen_fill.py [--only T2,T3]

每趟生成 5 个文件（供 browser-agent eval 以 @文件.json 方式注入，T 为窗口名后缀）：
  _fillA_T*.json  填明细：核销项目=报销内容、清行、逐行 FS_SetDetailValue、
                  发票类型/用途/补贴行、建行级附件对象(__addFileInput)、附件张数、收款金额
  _up_T*.json     上传：把 __UPQ 队列里的 b64 转 File 塞进 Attachment_ObjectInfo[uid].uploadObj
  _fin_T*.json    回写校验：注册 attachmentForms.<uid>.* + updateInput()，回读金额/附件数
  _save_T*.json   点「暂存」按钮（lui_toolbar_btn）
  _chk_T*.json    暂存后校验：method/docStatus/弹窗/错误提示

注意：指令 js 通过 window['__WIN_'+T] 引用目标窗口，须先由控制台页建立 __WIN_T2..T7 引用
（见 references/Agent直填通道.md）。b64 随 _fillA 文件较大（每趟 1-2MB），eval 传参用 @文件 方式。
"""
import json, os, base64, argparse

import common

BASE = common.BASE
CFG = common.config()
STD = CFG['standard']
MIME = {'.pdf': 'application/pdf', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg'}

SUB_ITEM = {'itemId': STD['subsidyItemId'], 'itemName': STD['subsidyItemName']}
SUB_INVT = STD['subsidyInvoiceTypeId']   # 按规定无需发票的特殊情形

FILL_TPL = """(function(){
  var T='__T__', W=window['__WIN_'+T], wd=W.document;
  if(!W||W.closed) return JSON.stringify({err:'window closed'});
  var fire=function(el){try{var ev=wd.createEvent('HTMLEvents');ev.initEvent('change',true,false);el.dispatchEvent(ev);}catch(e){}};
  var g=function(n){return wd.getElementsByName(n)[0];};
  var r={steps:[],errs:[]};
  // 0) 核销项目名称=报销内容（用户 2026-12-15 定稿规则）
  var content=(g('docContent')||{}).value||'';
  var rp=g('fsExpenseRelateProDetail_Form[0].fdProjectName');
  if(rp){ rp.value=content; fire(rp); r.steps.push('relPro='+content); } else r.errs.push('no relPro');
  // 1) 报销人
  var cid=(g('fdClaimantId')||{}).value||'', cname=(g('fdClaimantName')||{}).value||'尹贤';
  // 2) 清空现有行(保险)
  var tb=wd.getElementById('TABLE_Project');
  var cnt=0; while(tb.rows.length>1 && cnt++<50){ tb.deleteRow(tb.rows.length-1); }
  var ti=W.DocList_TableInfo['TABLE_Project']; if(ti){ti.lastIndex=ti.firstIndex;}
  // 3) 逐行
  var ROWS=__ROWS__; var SUB=__SUB__;
  var all=ROWS.concat([SUB]); var upq=[];
  all.forEach(function(row,i){
    W.DocList_AddRow('TABLE_Project');
    var uid='';
    if(!row.sub){
      uid='uid_'+parseInt(((new Date().getTime()+Math.random()*100000)*10000)).toString(16)+'_'+i;
      try{ W.__addFileInput(uid); }catch(e){ r.errs.push('addFileInput row'+i+':'+e); }
      upq.push({uid:uid, files:row.files});
    }
    var obj={
      itemId:row.itemId, itemName:row.itemName,
      beginDate:row.date, endDate:(row.date2||row.date),
      startPlace:'__HOME__', arrivalPlace:'__HOME__',
      use:row.use,
      fdStandardMoney:row.claim, fdInvoiceMoney:row.amt, fdNotTaxMoney:row.notTax,
      fdTaxMoney:row.tax, fdTaxAmount:row.tax,
      fdInvoiceNumber:row.no, fdInvoiceId:row.no,
      fdEnclosureId:uid,
      realUserId:cid, realUserName:cname,
      fdInvoiceType:row.invTypeId
    };
    W.FS_SetDetailValue(i,obj);
    var ent=function(k){return wd.getElementsByName('fsQksInvoiceEntity_Form['+i+'].'+k)[0];};
    var e1=ent('fdInvoiceType'); if(e1){e1.value=row.invTypeId; fire(e1);}
    var e2=ent('fdRemarks');     if(e2){e2.value=row.remark; fire(e2);}
    var e3=ent('fdAmountTax');   if(e3) e3.value=row.notTax;  /* 金额(不含税)=发票金额−税额；仅总额票 notTax=amt（2026-12-16 口径） */
    var e4=ent('fdTaxAmount');   if(e4) e4.value=row.tax;
    var e5=ent('fdTotalAmount'); if(e5) e5.value=row.amt;
  });
  // 4) 附件张数(=正式发票数) 与 收款金额(=合计申请金额,含补贴行)
  var att=g('fdAttNumber'); if(att){att.value=String(ROWS.length); fire(att);}
  var total='__TOTAL__';
  var pay=g('fdAccountForms[0].fdPayment'); if(pay){pay.value=total; fire(pay);}
  W.__UPQ=upq;
  r.rows=tb.rows.length-1; r.uids=upq.map(function(u){return u.uid;});
  r.attNum=ROWS.length; r.total=total;
  // 5) 读回首末行校验
  var vr=function(i){var gg=function(k){var e=wd.getElementsByName('fdExpenseProjectDetailForms['+i+'].'+k)[0];return e?e.value:'';};return {i:i,item:gg('fdExpenseItemName'),date:gg('fdBeginDate'),amt:gg('fdStandardMoney'),use:gg('fdUse'),enc:gg('fdEnclosureId')};};
  r.first=vr(0); r.last=vr(all.length-1);
  r.ok=true;
  return JSON.stringify(r);
})()"""

UP_TPL = """(function(){
  var T='__T__', W=window['__WIN_'+T], wd=W.document;
  if(!W||W.closed) return JSON.stringify({err:'window closed'});
  function b64ToFile(b64,name,type){var bin=atob(b64);var arr=new Uint8Array(bin.length);for(var i=0;i<bin.length;i++)arr[i]=bin.charCodeAt(i);return new File([arr],name,{type:type||'application/pdf'});}
  var Q=W.__UPQ||[]; var r={queued:0,errors:[],detail:[]};
  Q.forEach(function(item){
    var o=W.Attachment_ObjectInfo[item.uid];
    if(!o||!o.uploadObj){r.errors.push('no uploadObj '+item.uid);return;}
    var fs=item.files.map(function(f){return b64ToFile(f.b64,f.name,f.mime);});
    try{ o.uploadObj.addFiles(fs); r.queued+=fs.length; r.detail.push({uid:item.uid,n:fs.length,names:item.files.map(function(f){return f.name;})}); }
    catch(e){ r.errors.push(item.uid+' '+e); }
  });
  W.__UPQ=[];
  return JSON.stringify(r);
})()"""

FIN_TPL = """(function(){
  var T='__T__', W=window['__WIN_'+T], wd=W.document;
  if(!W||W.closed) return JSON.stringify({err:'window closed'});
  var r={rows:[],pending:0,errors:[]};
  for(var i=0;i<__N__;i++){
    var enc=(wd.getElementsByName('fsQksInvoiceEntity_Form['+i+'].fdEnclosureId')[0]||{}).value||'';
    if(!enc){r.errors.push('row'+i+' no enc');continue;}
    var idEl=wd.getElementsByName('attachmentForms.'+enc+'.attachmentIds')[0];
    if(!idEl){
      var tr=wd.querySelectorAll('#TABLE_Project tr.fdItem')[i];
      var bf=tr&&tr.querySelector('.billFile');
      if(!bf){r.errors.push('row'+i+' no billFile');continue;}
      var wrap=wd.createElement('div'); wrap.id='_List_fdExpenseAtt_Attachment_'+enc+'_Table';
      var fields={'extParam':'','fdModelName':'com.landray.kmss.fs.expense.model.QksInvoiceEntity','fdKey':enc,'exfdAttTypetParam':'','fdAttType':'','enabledFileType':'*','fdMulti':'','fdModelId':'','deletedAttachmentIds':'','attachmentIds':''};
      Object.keys(fields).forEach(function(k){var inp=wd.createElement('input');inp.type='hidden';inp.name='attachmentForms.'+enc+'.'+k;inp.value=fields[k];wrap.appendChild(inp);});
      bf.appendChild(wrap);
      idEl=wd.getElementsByName('attachmentForms.'+enc+'.attachmentIds')[0];
    }
    var o=W.Attachment_ObjectInfo[enc];
    var stat=(o&&o.uploadObj&&o.uploadObj.fileList||o&&o.fileList||[]).map(function(f){return (f.fileName||'')+':'+(f.fileStatus||'');});
    try{ if(o&&typeof o.updateInput==='function') o.updateInput(); }catch(e){ r.errors.push('row'+i+' updateInput:'+e); }
    var val=idEl?idEl.value||'':'';
    var n=val?val.split(';').filter(function(x){return x;}).length:0;
    if(!n) r.pending++;
    r.rows.push({i:i,uid:enc,att:n,files:stat});
  }
  var pay=wd.getElementsByName('fdAccountForms[0].fdPayment')[0];
  var att=wd.getElementsByName('fdAttNumber')[0];
  var tot=(wd.getElementsByName('fdTotalAmountStandard')[0]||{}).value||'';
  r.payment=pay?pay.value:''; r.attNum=att?att.value:''; r.total=tot;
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


def build(t, p):
    rows = []
    for r_ in p['rows']:
        amt = float(r_['amt']); tax = float(r_['tax'] or 0); claim = float(r_['claim'])
        files = []
        for f in r_['files']:
            b64 = base64.b64encode(open(f, 'rb').read()).decode()
            files.append({'name': os.path.basename(f), 'mime': MIME.get(os.path.splitext(f)[1].lower(), 'application/pdf'), 'b64': b64})
        rows.append({
            'itemId': r_['itemId'], 'itemName': r_['item'], 'no': r_['no'],
            'date': r_['date'], 'use': r_['item'], 'claim': '%.2f' % claim,
            'amt': r_['amt'], 'tax': r_['tax'],
            # 不含税 = 发票金额 − 票面税额（2026-12-16 用户口径：不含税+税额=发票金额；
            # 限额行 claim≠amt 时旧公式 claim−tax 会算错——T1 p014 实测踩坑）。
            # 票面只有总额的票（tax 空→0）不虚拆，不含税=发票金额。
            'notTax': '%.2f' % (amt - tax),
            'remark': r_['remark'], 'invTypeId': r_['invTypeId'], 'files': files,
        })
    sub = {'itemId': SUB_ITEM['itemId'], 'itemName': SUB_ITEM['itemName'], 'no': '',
           'date': p['begin'], 'date2': p['end'], 'use': STD['subsidyLabel'],
           'claim': p['subTotal'], 'amt': p['subTotal'], 'tax': '', 'notTax': p['subTotal'],
           'remark': STD['subsidyLabel'], 'invTypeId': SUB_INVT, 'files': [], 'sub': True}
    total = '%.2f' % (sum(float(r_['claim']) for r_ in p['rows']) + float(p['subTotal']))
    n = len(rows) + 1
    out = {}
    out['_fillA_%s.json' % t] = {'js': FILL_TPL.replace('__T__', t).replace('__ROWS__', json.dumps(rows, ensure_ascii=False)).replace('__SUB__', json.dumps(sub, ensure_ascii=False)).replace('__TOTAL__', total).replace('__HOME__', STD['homeCity'])}
    out['_up_%s.json' % t] = {'js': UP_TPL.replace('__T__', t)}
    out['_fin_%s.json' % t] = {'js': FIN_TPL.replace('__T__', t).replace('__N__', str(n))}
    out['_save_%s.json' % t] = {'js': SAVE_TPL.replace('__T__', t)}
    out['_chk_%s.json' % t] = {'js': CHK_TPL.replace('__T__', t)}
    return out, total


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
        out, total = build(t, plan[t])
        for name, obj in out.items():
            with open(os.path.join(ddir, 'gen', name), 'w', encoding='utf-8') as fh:
                json.dump(obj, fh, ensure_ascii=False)
            print(name, os.path.getsize(os.path.join(ddir, 'gen', name)), 'bytes')
        print('%s 合计申请金额 ¥%s（含补贴）' % (t, total))
    print('done')


if __name__ == '__main__':
    main()
