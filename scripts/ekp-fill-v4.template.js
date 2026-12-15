// ==UserScript==
// @name         EKP 报销单自动填表+自动传附件 V4
// @namespace    http://tampermonkey.net/
// @version      4.0.0
// @description  读表头出差区间→选单一行程→用官方函数自动回填明细(含费用类型)→发票+佐证按行挂到行级附件一起提交。不跨行程,不提交。
// @author       WorkBuddy
// @match        http://ekp.example.com/fs/expense/*
// @match        https://ekp.example.com/fs/expense/*
// @grant        unsafeWindow
// @grant        GM_setValue
// @grant        GM_getValue
// @grant        GM_addStyle
// @run-at       document-idle
// ==/UserScript==

/*
 * EKP 自动填表助手 V3 — 基于真实页面源码 2026-12-15
 *
 * 相比 V2 的关键升级:
 *  1) 明细回填改用页面官方函数 FS_SetDetailValue(row, obj),能一次回填
 *     fdExpenseItemId/fdExpenseItemName(费用类型)、金额、税额、起止地、日期等十几个字段;
 *  2) 附件上传改用官方上传组件: Attachment_ObjectInfo[fdKey].uploadObj.addFiles(files),
 *     走 WebUploader 完整链路(beforeUpload 登记→token→上传→createAttMainInfo 落库→
 *     提交前 updateInput 回写 attachmentForms.<fdKey>.attachmentIds);
 *  3) 费用类型 itemId 自动学习: hook FS_SetDetailValue + 扫描页面现有行,
 *     捕获 itemName→itemId 映射并持久化,首次点一次弹窗后即全自动。
 *
 * 硬规则: 一张单=一次往返行程,按 tripId 只选一趟,绝不跨行程; 佐证材料只传附件不进金额; 不代提交。
 */

(function () {
  'use strict';
  const W = typeof unsafeWindow !== 'undefined' ? unsafeWindow : window;
  const CFG_KEY = 'ekp_fill_v3_cfg';
  const MAP_KEY = 'ekp_fill_v3_itemmap';

  // ===== 内嵌发票数据(由 gen_v3.py 注入) =====
  const INVOICES = /*__INVOICE_DATA__*/;
  // 全局标准配置(由 gen_v4.py 注入,单一来源 config.json)
  const CFG = /*__CFG__*/;
  const STD = CFG.standard;

  // 费用类别 -> EKP 费用类型名(默认值,可在面板改); itemId 另由学习映射补齐
  // 业务招待费类票据(餐饮/其他)一律不进报销系统:不填明细、不传附件
  const EXCLUDE_CATS = new Set(CFG.excludedCategories);
  // 红线发票：抬头（销方/文件名）含这些字样的绝不填进 EKP（规则 2026-12-15）
  const BLOCKED_SELLERS = (CFG.blockedSellers && CFG.blockedSellers.list) || [];
  const isBlockedSeller = inv => BLOCKED_SELLERS.some(s =>
    (inv.seller || '').indexOf(s) >= 0 || (inv._source || '').indexOf(s) >= 0);

  // ===== 出差补贴(标准读 config.json)=====
  const SUBSIDY = {
    perDay: STD.subsidyPerDay,
    itemName: STD.subsidyItemName,
    itemId: STD.subsidyItemId,
    invoiceTypeId: STD.subsidyInvoiceTypeId,
    invoiceTypeText: STD.subsidyInvoiceTypeText,
    remark: STD.subsidyLabel   // 发票类型说明(fdRemarks) 与 用途(fdUse) 都填这个
  };

  // ===== 住宿费标准封顶(标准读 config.json)=====
  // 人均每晚:北上广深≤500(含500),其他城市≤400(含400)。
  // 若 发票金额÷晚数 > 标准 → 超标:报销额(fdStandardMoney,进合计)封顶到 标准×晚数,
  // 发票票面三金额(fdInvoiceMoney/fdTotalAmount/fdAmountTax)仍填实际金额,超标部分自付。
  // 晚数=发票正文"天N/间N/入离日期"核实,已存入数据 nights 字段。
  const HOTEL = {
    firstTier: STD.hotelCap.firstTier,
    capFirst: STD.hotelCap.first, capOther: STD.hotelCap.other
  };
  function hotelCity(inv) {
    const cs = inv.cities || [];
    // 住宿城市取 cities 中属于一线城市的;否则取第一个具体地名
    const hit = cs.find(c => HOTEL.firstTier.includes(c));
    return hit || cs[0] || '';
  }
  function isFirstTier(city) { return HOTEL.firstTier.includes(city); }
  // 返回 {nights, cap, perNight, over, cappedMoney};非住宿返回 null
  function hotelCap(inv) {
    if (inv.category !== '住宿费' || inv.isVoucher) return null;
    const nights = parseInt(inv.nights, 10) || 1;
    const city = hotelCity(inv);
    const cap = isFirstTier(city) ? HOTEL.capFirst : HOTEL.capOther;
    const amt = parseFloat(inv.amount) || 0;
    const perNight = amt / nights;
    const over = perNight > cap;   // 严格大于标准才超标;等于标准(含)合规
    const cappedMoney = over ? +(cap * nights).toFixed(2) : amt;
    return { nights, city, cap, perNight: +perNight.toFixed(2), over, cappedMoney };
  }

  const DEFAULT_CAT2NAME = {
    '机票': '差旅费-交通', '飞机': '差旅费-交通',
    '高铁': '差旅费-交通', '火车': '差旅费-交通', '退票费': '差旅费-交通',
    '市内交通费': '差旅费-交通', '滴滴': '差旅费-交通',
    '住宿费': '差旅费-住宿',
    '加油费': '差旅费-交通', '通行费': '差旅费-交通', '租车费': '差旅费-交通'
    // 餐饮/餐饮费/其他 属业务招待费:整类排除,不进报销系统(见 EXCLUDE_CATS)
  };

  const state = {
    invoices: INVOICES,
    selected: [],
    period: { begin: '', end: '' },
    files: [],          // 用户选的原始 File 对象 {name, webkitRelativePath, file}
    cfg: loadCfg(),
    itemMap: loadItemMap(),   // {费用类型名: itemId}
    preview: []
  };

  function loadCfg() {
    try {
      const c = JSON.parse(GM_getValue(CFG_KEY, ''));
      if (c) { c.mapping = c.mapping || Object.assign({}, DEFAULT_CAT2NAME); return c; }
    } catch (e) {}
    return { claimant: '尹贤', reason: '', mapping: Object.assign({}, DEFAULT_CAT2NAME) };
  }
  function saveCfg() { try { GM_setValue(CFG_KEY, JSON.stringify(state.cfg)); } catch (e) {} }
  function loadItemMap() {
    try { return JSON.parse(GM_getValue(MAP_KEY, '{}')) || {}; } catch (e) { return {}; }
  }
  function saveItemMap() { try { GM_setValue(MAP_KEY, JSON.stringify(state.itemMap)); } catch (e) {} }

  GM_addStyle(`
    #ekpV3Panel{position:fixed;top:0;right:0;width:460px;height:100vh;background:#fff;z-index:99999;
      box-shadow:-2px 0 14px rgba(0,0,0,.28);font:13px/1.5 -apple-system,"Microsoft Yahei",sans-serif;
      display:flex;flex-direction:column;color:#222}
    #ekpV3Panel .hd{padding:12px 16px;background:#1a73e8;color:#fff;font-size:15px;font-weight:600;display:flex;justify-content:space-between;align-items:center}
    #ekpV3Panel .hd button{background:transparent;border:none;color:#fff;font-size:20px;cursor:pointer}
    #ekpV3Panel .bd{flex:1;overflow:auto;padding:12px 16px}
    #ekpV3Panel h4{margin:16px 0 6px;font-size:13px;color:#1a73e8;border-left:3px solid #1a73e8;padding-left:8px}
    #ekpV3Panel .row{margin:5px 0;display:flex;align-items:center;gap:6px}
    #ekpV3Panel label{width:76px;flex-shrink:0;color:#555}
    #ekpV3Panel input,#ekpV3Panel textarea,#ekpV3Panel select{flex:1;padding:5px 7px;border:1px solid #ccc;border-radius:4px;font-size:12px}
    #ekpV3Panel textarea{width:100%;min-height:50px;resize:vertical}
    #ekpV3Panel .btn{padding:8px 12px;background:#1a73e8;color:#fff;border:none;border-radius:4px;cursor:pointer;margin:4px 4px 4px 0;font-size:12px}
    #ekpV3Panel .btn.ghost{background:#f1f3f4;color:#333}
    #ekpV3Panel .btn.big{background:#188038;font-size:13px;padding:10px 14px;font-weight:600}
    #ekpV3Panel table{width:100%;border-collapse:collapse;font-size:11px;margin-top:6px}
    #ekpV3Panel th,#ekpV3Panel td{border:1px solid #ddd;padding:3px 4px;text-align:left}
    #ekpV3Panel th{background:#f5f5f5}
    #ekpV3Panel .tip{color:#888;font-size:11px;margin:4px 0;line-height:1.6}
    #ekpV3Panel .msg{padding:7px 9px;border-radius:4px;margin:6px 0;font-size:12px;background:#e8f0fe;color:#1a73e8}
    #ekpV3Panel .msg.warn{background:#fef7e0;color:#b06000}
    #ekpV3Panel .msg.err{background:#fce8e6;color:#c5221f}
    #ekpV3Panel .msg.ok{background:#e6f4ea;color:#188038}
    #ekpV3Toggle{position:fixed;top:12px;right:12px;z-index:99998;background:#188038;color:#fff;border:none;
      border-radius:20px;padding:9px 15px;cursor:pointer;box-shadow:0 2px 6px rgba(0,0,0,.2);font-size:13px;font-weight:600}
    #ekpV3Panel .badge{display:inline-block;padding:1px 6px;border-radius:10px;font-size:10px;margin-left:4px}
    #ekpV3Panel .badge.on{background:#e6f4ea;color:#188038}
    #ekpV3Panel .badge.off{background:#fce8e6;color:#c5221f}
  `);

  function el(tag, attrs, html) {
    const e = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(k => e.setAttribute(k, attrs[k]));
    if (html != null) e.innerHTML = html;
    return e;
  }
  function $(id) { return document.getElementById(id); }
  function msg(t, type) {
    const box = $('ekpV3Msg');
    if (box) { box.textContent = t; box.className = 'msg' + (type ? ' ' + type : ''); }
    console.log('[EKP-V3]', t);
  }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
  function normDate(v) {
    if (!v) return '';
    const m = String(v).match(/(20\d{2})[\/\-年.](\d{1,2})[\/\-月.](\d{1,2})/);
    return m ? m[1] + '-' + String(m[2]).padStart(2, '0') + '-' + String(m[3]).padStart(2, '0') : '';
  }
  function base(s) { return String(s || '').split('/').pop().split('\\').pop(); }

  // ===== 表头区间 =====
  function readHeadPeriod() {
    const b = document.querySelector('input[name="fdBeginDate"]:not([name*="DetailForms"])');
    const e = document.querySelector('input[name="fdEndDate"]:not([name*="DetailForms"])');
    state.period = { begin: normDate(b ? b.value : ''), end: normDate(e ? e.value : '') };
    if ($('ekpV3Begin')) $('ekpV3Begin').value = state.period.begin;
    if ($('ekpV3End')) $('ekpV3End').value = state.period.end;
    return state.period;
  }

  // ===== 选票:区间内 + 单一 tripId,不跨行程 =====
  function selectByPeriod() {
    const { begin, end } = state.period;
    if (!begin || !end) { state.selected = []; return []; }
    let pool = state.invoices.filter(inv => {
      const d = normDate(inv.date);
      return d && d >= begin && d <= end && !inv.needsReview && !inv.excluded
        && !EXCLUDE_CATS.has(inv.category) && !isBlockedSeller(inv);
    });
    const tids = [...new Set(pool.map(i => i.tripId).filter(Boolean))];
    if (tids.length > 1) {
      const sorted = pool.slice().sort((a, b) => normDate(a.date).localeCompare(normDate(b.date)));
      const first = sorted.find(i => i.tripId);
      const name = first.tripName || first.tripId;
      msg(`区间跨 ${tids.length} 趟出差,按"一张单一个行程"只取最早的「${name}」,其余不动`, 'warn');
      pool = pool.filter(i => i.tripId === first.tripId);
    }
    state.selected = pool.sort((a, b) => normDate(a.date).localeCompare(normDate(b.date)));
    return state.selected;
  }

  // ===== 费用类型 itemId 自动学习 =====
  function learnItem(name, id) {
    if (!name || !id) return false;
    if (state.itemMap[name] === id) return false;
    state.itemMap[name] = String(id);
    saveItemMap();
    console.log('[EKP-V3] 学习费用类型:', name, '=>', id);
    return true;
  }
  function scanExistingItems() {
    // 从页面已填明细行扫描 itemName→itemId
    let n = 0;
    document.querySelectorAll('[name$=".fdExpenseItemId"]').forEach(idEl => {
      const nm = idEl.name.replace('.fdExpenseItemId', '.fdExpenseItemName');
      const nameEl = document.querySelector(`[name="${nm}"]`);
      if (nameEl && nameEl.value && idEl.value) { if (learnItem(nameEl.value.trim(), idEl.value.trim())) n++; }
    });
    return n;
  }
  function hookSetDetailValue() {
    if (W.__ekpHooked) return;
    const orig = W.FS_SetDetailValue;
    if (typeof orig === 'function') {
      W.FS_SetDetailValue = function (row, obj) {
        try { if (obj && obj.itemId && obj.itemName) learnItem(String(obj.itemName).trim(), String(obj.itemId).trim()); } catch (e) {}
        return orig.apply(this, arguments);
      };
      W.__ekpHooked = true;
      console.log('[EKP-V3] 已挂载费用类型学习钩子');
    }
  }

  // ===== 构造一行数据 =====
  function buildRow(inv, rowIndex) {
    const catMap = state.cfg.mapping || DEFAULT_CAT2NAME;
    const itemName = catMap[inv.category] || inv.category || '';
    const itemId = state.itemMap[itemName] || '';
    const amt = parseFloat(inv.amount) || 0;
    const tax = parseFloat(inv.tax) || 0;
    // 住宿超标封顶:报销额(fdStandardMoney)按标准×晚数,票面金额(发票三字段)保持实际
    const hc = hotelCap(inv);
    const claimAmt = hc ? hc.cappedMoney : amt;   // 进合计的报销额
    const notTax = (claimAmt - tax).toFixed(2);   // 不含税随报销额
    return {
      row: rowIndex,
      itemName, itemId,
      id: '', fdId: '',
      fdInvoiceNumber: inv.no || '',
      fdInvoiceId: inv.no || '',
      fdInvoiceMoney: String(amt),               // 发票金额=票面实际(不封顶)
      fdStandardMoney: String(claimAmt),         // 本币报销额=封顶后(进合计)
      fdNotTaxMoney: notTax,
      fdTaxMoney: String(tax),
      // 发票实体:价税合计(总金额)与单列税额。无单列税的票(机票/高铁/退票费/部分通行费)税额留空
      fdAmountTax: String(amt),
      fdTaxAmount: (tax ? String(tax) : ''),
      fdTotalAmount: String(amt),
      fdTaxRate: inv.taxRate || '',
      fdBillCompany: inv.seller || '',
      fdBeginDate: normDate(inv.date),
      fdEndDate: normDate(inv.date),
      fdStartPlace: STD.homeCity,   // 规则:所有明细行出发地都填出发城市(带星号必填)
      fdArrivalPlace: STD.homeCity, // 规则:所有明细行到达地都填出发城市(带星号必填)
      // 用途(摘要)=费用类型名称(用户 2026-12-15 定稿样式:呈报表里每行用途与费用类型一致,带星号必填);
      // 实际使用人=报销人本人,从页面字段读取
      fdUse: itemName,
      fdInvoiceType: inv.invTypeId || '',   // 发票类型(星号必填,挂在发票实体 fsQksInvoiceEntity_Form[i].fdInvoiceType)
      realUserId: state.claimantId || '', realUserName: state.claimantName || '',
      _source: inv._source, _category: inv.category,
      _hotel: hc, _hasItemId: !!itemId
    };
  }

  // ===== 填明细:DocList_AddRow + 官方 FS_SetDetailValue =====
  function getRowCount() {
    return document.querySelectorAll('[name^="fdExpenseProjectDetailForms["][name$="].fdStandardMoney"]').length;
  }
  // 出差天数(自然日含首尾):表头 fdBeginDate~fdEndDate
  function travelDays() {
    const { begin, end } = state.period;
    if (!begin || !end) return 0;
    const b = new Date(begin + 'T00:00:00'), e = new Date(end + 'T00:00:00');
    const d = Math.round((e - b) / 86400000) + 1;
    return d > 0 ? d : 0;
  }
  // 补贴配置(面板可改天数/每天金额,默认自动算自然日×100)
  function subsidyCfg() {
    const daysEl = $('ekpV3SubsidyDays'), perEl = $('ekpV3SubsidyPer');
    const days = parseInt(daysEl && daysEl.value, 10) || travelDays();
    const per = parseFloat(perEl && perEl.value) || SUBSIDY.perDay;
    return { days: days, per: per, total: +(days * per).toFixed(2) };
  }
  function fillDetail() {
    const formal = state.selected.filter(v => !v.isVoucher && !v.excluded);
    if (!formal.length) return msg('所选区间内没有正式发票可填', 'warn');
    const sub = subsidyCfg();
    const totalRows = formal.length + (sub.days > 0 ? 1 : 0);

    // 先扫描一次页面现有费用类型
    const learned = scanExistingItems();
    if (learned) msg(`从页面现有行学到 ${learned} 个费用类型ID`, 'ok');

    const table = document.getElementById('TABLE_Project');
    if (!table) return msg('未找到明细表 TABLE_Project', 'err');
    if (typeof W.DocList_AddRow !== 'function') return msg('未找到 DocList_AddRow,页面可能未加载完', 'err');

    // 补足行数(发票行 + 1 行出差补贴)
    const existing = getRowCount();
    for (let i = existing; i < totalRows; i++) {
      try { W.DocList_AddRow('TABLE_Project'); } catch (e) { console.error(e); }
    }
    const nowRows = getRowCount();
    if (nowRows < totalRows) return msg(`加行失败:需要 ${totalRows} 行,现有 ${nowRows} 行`, 'err');

    // V4:每行独立行级附件对象(uid)。清空旧映射
    state.rowAttach = [];
    let ok = 0, noItemId = [];
    formal.forEach((inv, i) => {
      const row = buildRow(inv, i);
      try {
        // 生成该行的行级附件 uid,并建附件对象(实测链路)
        const uid = 'uid_' + parseInt(((Date.now() + Math.random() * 100000) * 10000)).toString(16) + '_' + i;
        if (typeof W.__addFileInput === 'function') {
          try { W.__addFileInput(uid); } catch (e) { console.error('addFileInput', e); }
        }
        // 用官方函数回填(fdEnclosureId 把 uid 写进行内,提交时按行识别附件)
        const obj = {
          id: '', itemId: row.itemId, itemName: row.itemName,
          fdCompanyId: '', fdStandardMoney: row.fdStandardMoney,
          fdTaxMoney: row.fdTaxMoney, fdTaxRate: row.fdTaxRate,
          fdNotTaxMoney: row.fdNotTaxMoney, fdInvoiceMoney: row.fdInvoiceMoney,
          fdBillCompany: row.fdBillCompany,
          beginDate: row.fdBeginDate, endDate: row.fdEndDate,
          startPlace: row.fdStartPlace, arrivalPlace: row.fdArrivalPlace,
          realUserId: row.realUserId, realUserName: row.realUserName,
          use: row.fdUse,
          fdAmountTax: row.fdAmountTax, fdTaxAmount: row.fdTaxAmount,
          fdTotalAmount: row.fdTotalAmount,
          fdInvoiceType: row.fdInvoiceType,   // 发票类型(星号必填,FS_SetDetailValue 会写入发票实体)
          fdEnclosureId: uid
        };
        if (typeof W.FS_SetDetailValue === 'function') {
          W.FS_SetDetailValue(i, obj);
        }
        // 发票号字段(FS_SetDetailValue 不回填,单独写)
        setField(i, 'fdInvoiceNumber', row.fdInvoiceNumber);
        setField(i, 'fdInvoiceId', row.fdInvoiceId);
        setField(i, 'fdExpenseItemName', row.itemName);
        if (row.itemId) setField(i, 'fdExpenseItemId', row.itemId);
        else noItemId.push(row.itemName);
        // 记录 行→uid→发票 映射,供附件上传按行配对(佐证在上传时按目录/日期/A-B序号配对)
        state.rowAttach.push({ row: i, uid: uid, invoice: inv });
        ok++;
      } catch (e) { console.error('[EKP-V4] 填行失败', i, e); }
    });
    // 预览先放全部发票行,再把补贴行 push 进去
    state.preview = formal.map((v, i) => buildRow(v, i));
    // ===== 出差补贴行(最后一行)=====
    // 每天100元×出差自然日=一行总金额;费用类型差旅费-其他;无需发票;
    // 两个星号文本字段(发票类型说明fdRemarks/用途fdUse)都填"出差补贴";实际使用人=本人;无附件。
    if (sub.days > 0) {
      const r = formal.length;
      const amt = String(sub.total);
      const obj = {
        id: '', itemId: SUBSIDY.itemId, itemName: SUBSIDY.itemName,
        fdCompanyId: '',
        fdStandardMoney: amt, fdInvoiceMoney: '', fdBillCompany: '',
        fdTaxMoney: '', fdTaxRate: '', fdNotTaxMoney: '',
        beginDate: state.period.begin, endDate: state.period.end,
        startPlace: STD.homeCity, arrivalPlace: STD.homeCity,   // 补贴行出发地/到达地都填出发城市(规则)
        realUserId: state.claimantId || '', realUserName: state.claimantName || '',
        use: SUBSIDY.remark,
        fdInvoiceType: SUBSIDY.invoiceTypeId,   // 发票类型=无需发票的特殊情形
        fdRemarks: SUBSIDY.remark,              // 发票类型说明*=出差补贴
        fdInvoiceNumber: '', fdInvoiceId: '',
        fdEnclosureId: ''                       // 补贴行无附件
      };
      try {
        if (typeof W.FS_SetDetailValue === 'function') W.FS_SetDetailValue(r, obj);
        setField(r, 'fdExpenseItemName', SUBSIDY.itemName);
        setField(r, 'fdExpenseItemId', SUBSIDY.itemId);
        state.preview.push({
          row: r, itemName: SUBSIDY.itemName, itemId: SUBSIDY.itemId,
          fdInvoiceNumber: '（无需发票）', fdInvoiceMoney: amt, fdTaxMoney: '',
          fdBeginDate: state.period.begin, _subsidy: true
        });
        ok++;
      } catch (e) { console.error('[EKP-V4] 补贴行填充失败', e); }
    }

    // 附件(张)=正式发票数量(规则:按发票张数填,不含佐证,也不含补贴行)
    const attNumField = document.querySelector('input[name="fdAttNumber"]');
    if (attNumField) attNumField.value = String(formal.length);

    // 收款金额=合计申请金额(规则)。合计=明细行本币金额(fdStandardMoney)之和,含补贴行
    let grand = 0;
    document.querySelectorAll('[name^="fdExpenseProjectDetailForms["][name$="].fdStandardMoney"]').forEach(el => {
      grand += parseFloat(el.value) || 0;
    });
    grand = +grand.toFixed(2);
    const payField = document.querySelector('[name="fdAccountForms[0].fdPayment"]');
    if (payField && grand > 0) {
      payField.value = grand.toFixed(2);
      try { payField.dispatchEvent(new Event('change', { bubbles: true })); } catch (e) {}
      msg(`收款金额已填 ¥${grand.toFixed(2)}(=合计申请金额)`, 'ok');
    } else if (!payField) {
      msg('未找到收款金额字段(fdAccountForms[0].fdPayment)', 'warn');
    }

    // 行级附件对象 uploadObj 是异步创建的(setTimeout 300ms),提示稍候再传
    state.attachReady = false;
    setTimeout(() => { state.attachReady = true; }, 600);

    renderPreview();
    if (noItemId.length) {
      msg(`已填 ${ok} 行(含出差补贴 ¥${sub.total})。⚠ 费用类型「${[...new Set(noItemId)].join('、')}」缺 itemId:请点这几行的费用类型弹窗选一次(脚本会自动学),之后即全自动`, 'warn');
    } else {
      msg(`自动填表完成:${formal.length} 行发票 + 出差补贴 ¥${sub.total}(${sub.days}天×¥${sub.per}),共 ${ok} 行。请核对后传附件`, 'ok');
    }
  }

  function setField(row, suffix, val) {
    if (val === '' || val == null) return;
    const f = document.querySelector(`[name="fdExpenseProjectDetailForms[${row}].${suffix}"]`);
    if (f) {
      const proto = f.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      try { Object.getOwnPropertyDescriptor(proto, 'value').set.call(f, val); } catch (e) { f.value = val; }
      f.dispatchEvent(new Event('input', { bubbles: true }));
      f.dispatchEvent(new Event('change', { bubbles: true }));
      f.dispatchEvent(new Event('blur', { bubbles: true }));
    }
  }

  // ===== V4 行级附件:发票+佐证挂到对应发票明细行 =====
  // 佐证配对规则(同行程内):同批次目录 > 业务日期 > 文件名A/B序号
  function batchOf(p) {
    // 取文件相对路径的父目录名作为批次标识(如"滴滴出行电子发票及行程报销单 (6)")
    const s = (p || '').replace(/\\/g, '/');
    const i = s.lastIndexOf('/');
    return i < 0 ? '' : s.slice(0, i);
  }
  function abKey(name) {
    const m = (name || '').match(/([AB])\.pdf$/i);
    return m ? m[1].toUpperCase() : '';
  }
  // 把佐证文件配对到某个明细行索引,失败返回 -1
  function matchVoucher(vSource, vFile) {
    const rowAttach = state.rowAttach || [];
    const vBatch = batchOf(vSource);
    // 1) 同批次目录的正式发票行
    let cands = rowAttach.filter(ra => batchOf(ra.invoice._source) === vBatch);
    if (cands.length === 1) return cands[0].row;
    if (cands.length > 1) {
      const ab = abKey(vSource);
      if (ab) {
        const hit = cands.filter(ra => abKey(base(ra.invoice._source)) === ab);
        if (hit.length === 1) return hit[0].row;
      }
      // 同目录多张又无A/B线索:按日期匹配
      const d = normDate(state.invoices.find(x => x._source === vSource)?.date);
      const byDate = cands.filter(ra => normDate(ra.invoice.date) === d);
      if (byDate.length === 1) return byDate[0].row;
    }
    // 2) 退而求其次:同类别+同业务日期的正式发票行
    const vInv = state.invoices.find(x => x._source === vSource) || {};
    cands = rowAttach.filter(ra => ra.invoice.category === vInv.category && normDate(ra.invoice.date) === normDate(vInv.date));
    if (cands.length === 1) return cands[0].row;
    return -1;
  }
  // 补齐某 uid 的 attachmentForms 字段(纯脚本建行时 EKP 不会自动生成)
  function ensureAttachFields(uid) {
    const inp = document.querySelector(`[name="attachmentForms.${uid}.attachmentIds"]`);
    if (inp) return;
    const tr = document.querySelectorAll('#TABLE_Project tr.fdItem')[state.rowAttach.find(r => r.uid === uid).row];
    const host = tr ? tr.querySelector('.billFile') : document.getElementById('billFile');
    if (!host) return;
    const wrap = document.createElement('div');
    wrap.id = '_List_fdExpenseAtt_Attachment_' + uid + '_Table';
    const fields = { extParam:'', fdModelName:'com.landray.kmss.fs.expense.model.QksInvoiceEntity', fdKey:uid,
      exfdAttTypetParam:'', fdAttType:'', enabledFileType:'*', fdMulti:'', fdModelId:'', deletedAttachmentIds:'', attachmentIds:'' };
    Object.keys(fields).forEach(k => {
      const h = document.createElement('input'); h.type='hidden';
      h.name = 'attachmentForms.' + uid + '.' + k; h.value = fields[k]; wrap.appendChild(h);
    });
    host.appendChild(wrap);
  }

  function uploadAttach() {
    if (!state.files.length) return msg('没选附件文件。先在上方选择该行程的票据文件夹', 'warn');
    if (!state.rowAttach || !state.rowAttach.length) return msg('请先点「一键自动填明细」,建立行与附件的对应关系', 'warn');
    if (state.attachReady === false) return msg('附件对象正在初始化,请稍等半秒再点上传', 'warn');
    if (!W.Attachment_ObjectInfo) return msg('未找到附件上传组件,页面可能未加载完', 'err');

    // 按文件名把用户选的文件映射为可查表
    const fileByName = {};
    state.files.forEach(o => { fileByName[base(o.name)] = o; });

    // 每行:先放该行发票,再放配对到该行的佐证
    const rowFiles = state.rowAttach.map(() => []);
    const unmatchedVouchers = [];
    state.rowAttach.forEach(ra => {
      const invFile = fileByName[base(ra.invoice._source)];
      if (invFile) rowFiles[ra.row].push(invFile.file);
    });
    state.selected.filter(v => v.isVoucher).forEach(v => {
      const vf = fileByName[base(v._source)];
      if (!vf) return;
      const r = matchVoucher(v._source, vf);
      if (r >= 0) rowFiles[r].push(vf.file);
      else unmatchedVouchers.push(base(v._source));
    });

    let added = 0, errors = [];
    state.rowAttach.forEach(ra => {
      const files = rowFiles[ra.row];
      if (!files.length) return;
      const obj = W.Attachment_ObjectInfo[ra.uid];
      if (!obj || !obj.uploadObj || typeof obj.uploadObj.addFiles !== 'function') {
        errors.push('第' + (ra.row+1) + '行附件对象未就绪'); return;
      }
      try {
        ensureAttachFields(ra.uid);
        obj.uploadObj.addFiles(files); // 发票+佐证一起加到该行,auto上传
        added += files.length;
      } catch (e) { errors.push('第' + (ra.row+1) + '行:' + e.message); console.error(e); }
    });

    // 上传是异步的,等队列完成后回写 attachmentIds(分号拼接多附件)
    const waitUpload = (tries) => {
      let inflight = state.rowAttach.some(ra => {
        const o = W.Attachment_ObjectInfo[ra.uid];
        return o && o.uploadObj && o.uploadObj.isInProgress && o.uploadObj.isInProgress();
      });
      if (inflight && tries > 0) return setTimeout(() => waitUpload(tries - 1), 500);
      let wrote = 0;
      state.rowAttach.forEach(ra => {
        const o = W.Attachment_ObjectInfo[ra.uid];
        if (o && typeof o.updateInput === 'function') {
          try { if (o.updateInput()) wrote++; } catch (e) { errors.push('回写第' + (ra.row+1) + '行:' + e.message); }
        }
      });
      let tail = `已加入 ${added} 个文件到第 ${state.rowAttach.length} 行;上传完成后已回写 ${wrote} 行附件ID。`;
      if (unmatchedVouchers.length) tail += ` ⚠ ${unmatchedVouchers.length} 份佐证未自动配对,请手工上传:${unmatchedVouchers.join('、')}`;
      if (errors.length) tail += ' 错误:' + errors.join(';');
      msg(tail, unmatchedVouchers.length || errors.length ? 'warn' : 'ok');
    };
    setTimeout(() => waitUpload(40), 800);
  }

  // ===== UI =====
  function buildPanel() {
    // 实际使用人 = 报销人本人(从页面表头字段读取,不用硬编码)
    try {
      const cid = document.querySelector('input[name="docCreatorId"]');
      const cnm = document.querySelector('input[name="fdClaimantName"]');
      state.claimantId = cid ? cid.value : '';
      state.claimantName = cnm ? cnm.value : (state.cfg.claimant || '');
    } catch (e) { state.claimantName = state.cfg.claimant || ''; }
    const toggle = el('button', { id: 'ekpV3Toggle' }, '自动填表+传附件 V4');
    document.body.appendChild(toggle);
    const p = el('div', { id: 'ekpV3Panel', style: 'display:none' });
    p.innerHTML = `
      <div class="hd">EKP 自动填表 V3 <button id="ekpV3Close">×</button></div>
      <div class="bd">
        <div id="ekpV3Msg" class="msg">就绪。数据已内嵌 ${state.invoices.length} 张票。</div>

        <h4>① 表头出差区间（读表头 → 自动选单一行程）</h4>
        <div class="row"><label>开始日期</label><input type="date" id="ekpV3Begin"></div>
        <div class="row"><label>结束日期</label><input type="date" id="ekpV3End"></div>
        <button class="btn" id="ekpV3ReadHead">↻ 读取表头并选票</button>
        <div id="ekpV3Sel"></div>

        <h4>② 报销内容 / 费用发生人</h4>
        <div class="row"><label>报销内容</label><input id="ekpV3Reason" placeholder="如：溪山出差差旅费（可留空）"></div>
        <div class="row"><label>费用发生人</label><input id="ekpV3Claimant" value="${esc(state.cfg.claimant)}"></div>

        <h4>③ 出差补贴（每天${CFG.standard.subsidyPerDay}元 × 出差天数，一行填总额）</h4>
        <div class="row"><label>补贴天数</label><input type="number" id="ekpV3SubsidyDays" placeholder="读表头后自动算" min="0"></div>
        <div class="row"><label>每天金额</label><input type="number" id="ekpV3SubsidyPer" value="${CFG.standard.subsidyPerDay}"></div>
        <div class="tip">费用类型=差旅费-其他；发票类型=无需发票的特殊情形；发票类型说明与用途(摘要)都填「出差补贴」；无附件。留天数则按表头起止日期自动算。</div>

        <h4>④ 预览与自动填表</h4>
        <div id="ekpV3Preview"><div class="tip">读取表头后显示将填的明细行</div></div>
        <button class="btn big" id="ekpV3Fill">一键自动填明细</button>

        <h4>⑤ 选择附件（该行程的票据文件夹）</h4>
        <input type="file" id="ekpV3Dir" webkitdirectory directory multiple>
        <div class="tip">选「按行程整理」里对应行程的文件夹（含 01_明细发票 + 02_佐证材料）。浏览器只能由你手动选文件夹,脚本据此自动匹配上传。</div>
        <div id="ekpV3Files" class="tip">未选择文件</div>
        <button class="btn big" id="ekpV3Upload">一键自动传附件</button>

        <h4>⑥ 费用类型映射（可改,ID自动学习）</h4>
        <div id="ekpV3Map"></div>
        <button class="btn ghost" id="ekpV3SaveMap">保存映射</button>
        <button class="btn ghost" id="ekpV3Scan">扫描页面已有费用类型</button>
        <div class="tip">费用类型ID首次需点某行费用类型弹窗选一次,脚本自动捕获并记住,之后全自动。下方显示每个类型是否已学到ID。</div>

        <div class="tip" style="margin-top:16px;color:#c5221f">
          ⚠ 脚本只填表+传附件,绝不点提交。提交前请逐行核对金额、费用类型、附件。
        </div>
      </div>`;
    document.body.appendChild(p);

    toggle.addEventListener('click', () => { p.style.display = p.style.display === 'none' ? 'flex' : 'none'; });
    $('ekpV3Close').addEventListener('click', () => { p.style.display = 'none'; });
    $('ekpV3Reason').value = state.cfg.reason || '';
    $('ekpV3Reason').addEventListener('change', e => { state.cfg.reason = e.target.value; saveCfg(); });
    $('ekpV3Claimant').addEventListener('change', e => { state.cfg.claimant = e.target.value; saveCfg(); });

    $('ekpV3ReadHead').addEventListener('click', () => {
      hookSetDetailValue();
      scanExistingItems();
      const { begin, end } = readHeadPeriod();
      if (!begin || !end) return msg('表头 fdBeginDate/fdEndDate 还没填或格式不对。请先在表头填出差起止日期', 'warn');
      selectByPeriod(); renderSel(); renderPreview();
      // 读表头后自动填补贴天数(自然日含首尾),用户可在面板改
      const daysEl = $('ekpV3SubsidyDays');
      if (daysEl && !daysEl.value) daysEl.value = String(travelDays());
      const formal = state.selected.filter(v => !v.isVoucher && !v.excluded);
      const excludedN = state.selected.filter(v => v.excluded).length;
      const total = formal.reduce((s, v) => s + (parseFloat(v.amount) || 0), 0).toFixed(2);
      const sub = subsidyCfg();
      msg(`表头 ${begin}~${end}:选中 ${formal.length} 行明细(¥${total})+${state.selected.length - formal.length - excludedN} 份佐证${excludedN ? `,剔除 ${excludedN} 张错误发票` : ''}；另加出差补贴 ${sub.days}天×¥${sub.per}=¥${sub.total}。请核对后填表`, 'ok');
    });

    $('ekpV3Fill').addEventListener('click', fillDetail);

    $('ekpV3Dir').addEventListener('change', e => {
      state.files = Array.from(e.target.files).map(f => ({ name: f.name, path: f.webkitRelativePath || f.name, file: f }));
      const picked = pickAttachFiles();
      $('ekpV3Files').innerHTML = `已读 <b>${state.files.length}</b> 个文件,按当前行程匹配 <b>${picked.length}</b> 个:`
        + picked.slice(0, 8).map(o => '<br>· ' + esc(base(o.name))).join('');
      msg(`已读 ${state.files.length} 个附件文件,匹配到当前行程 ${picked.length} 个`, 'ok');
    });
    $('ekpV3Upload').addEventListener('click', uploadAttach);

    $('ekpV3Scan').addEventListener('click', () => {
      const n = scanExistingItems();
      renderMap();
      msg(n ? `扫描到 ${n} 个新费用类型ID` : '页面现有行没有可学习的费用类型ID(先手动选一次费用类型弹窗)', n ? 'ok' : 'warn');
    });
    $('ekpV3SaveMap').addEventListener('click', () => {
      const box = $('ekpV3Map');
      box.querySelectorAll('input[data-cat]').forEach(inp => { state.cfg.mapping[inp.dataset.cat] = inp.value.trim(); });
      box.querySelectorAll('input[data-item]').forEach(inp => { if (inp.value.trim()) state.itemMap[inp.dataset.item] = inp.value.trim(); });
      saveCfg(); saveItemMap(); renderMap();
      msg('费用类型映射已保存', 'ok');
    });
    renderMap();
  }

  function renderSel() {
    const box = $('ekpV3Sel');
    if (!box) return;
    const formal = state.selected.filter(v => !v.isVoucher && !v.excluded);
    const vouchers = state.selected.filter(v => v.isVoucher);
    if (!formal.length) { box.innerHTML = '<div class="msg warn">区间内没有票,检查表头日期</div>'; return; }
    let h = `<div class="msg ok">区间 ${state.period.begin}~${state.period.end} ｜ 行程「${esc(formal[0].tripName || formal[0].tripId)}」｜ 明细 ${formal.length} 行 + 佐证 ${vouchers.length} 份</div>`;
    box.innerHTML = h;
  }
  function renderPreview() {
    const box = $('ekpV3Preview');
    if (!box) return;
    if (!state.preview.length) { box.innerHTML = '<div class="tip">读取表头后显示将填的明细行</div>'; return; }
    let h = '<table><thead><tr><th>费用类型</th><th>ID</th><th>发票号</th><th>票面</th><th>报销额</th><th>日期</th></tr></thead><tbody>';
    state.preview.forEach(r => {
      let claim = r.fdStandardMoney || r.fdInvoiceMoney || '';
      let flag = '';
      if (r._hotel && r._hotel.over) {
        flag = `<div style="color:#c5221f;font-size:10px">住宿超标:${esc(r._hotel.city)} ¥${r._hotel.perNight}/晚&gt;${r._hotel.cap},封顶¥${r._hotel.cappedMoney}(${r._hotel.nights}晚)</div>`;
      }
      h += `<tr><td>${esc(r.itemName)}</td><td>${r.itemId ? '<span class="badge on">有</span>' : '<span class="badge off">缺</span>'}</td><td>${esc(String(r.fdInvoiceNumber).slice(0, 12))}</td><td>${esc(r.fdInvoiceMoney)}</td><td>${esc(claim)}${flag}</td><td>${esc(r.fdBeginDate)}</td></tr>`;
    });
    box.innerHTML = h + '</tbody></table>';
  }
  function renderMap() {
    const box = $('ekpV3Map');
    if (!box) return;
    const mp = state.cfg.mapping || DEFAULT_CAT2NAME;
    const names = [...new Set(Object.values(mp))];
    let h = '<table><thead><tr><th>发票类别</th><th>费用类型名</th><th>ID状态</th></tr></thead><tbody>';
    Object.keys(mp).forEach(cat => {
      h += `<tr><td>${esc(cat)}</td><td><input data-cat="${esc(cat)}" value="${esc(mp[cat])}"></td><td>—</td></tr>`;
    });
    h += '</tbody></table><div class="tip" style="margin-top:8px">费用类型ID（学到后自动填）：</div><table><tbody>';
    names.forEach(nm => {
      const id = state.itemMap[nm] || '';
      h += `<tr><td>${esc(nm)}</td><td><input data-item="${esc(nm)}" value="${esc(id)}" placeholder="点弹窗自动学,或手填"></td></tr>`;
    });
    box.innerHTML = h + '</tbody></table>';
  }

  if (document.body) buildPanel();
  else document.addEventListener('DOMContentLoaded', buildPanel);
})();
