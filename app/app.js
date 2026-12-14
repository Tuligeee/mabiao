'use strict';

const S = {
  role: 'store', me: null, kind: 'pusher',
  brand: null, brandFlags: null, pachFields: ['in_r', 'p_tokens', 'p_out', 'p_cards'],
  meterUnit: 'coin',
  shopId: null, day: null, view: 'entry',
  // 核对页按区间看时放这里：{from,to}；填写/概览仍是单日，切过去会清掉
  range: null,
  shops: [], units: [], entry: [], allRows: [], confirmed: false,
  recon: null, setup: null, bdOk: true,
};

const $ = (id) => document.getElementById(id);
const nf = new Intl.NumberFormat('zh-CN');
const nf1 = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 });
const el = UI.el;

const fmt = (v) => (v === null || v === undefined || v === '' ? '-' : nf.format(Math.round(v)));
const fmt1 = (v) => (v === null || v === undefined || v === '' ? '-' : nf1.format(v));
// 误差容忍线由服务端下发（/api/recon 的 tol，默认 100）：|差| < 100 不报误差、不催填原因
const diffTol = () => { const v = Number(S.recon && S.recon.tol); return v > 0 ? v : 100; };
// 返奖率正常区间也由服务端下发（/api/recon 的 pay_lo / pay_hi，默认 4%~40%）
const payoutBand = () => {
  const d = S.recon || {};
  return [typeof d.pay_lo === 'number' ? d.pay_lo : 0.04,
    typeof d.pay_hi === 'number' ? d.pay_hi : 0.40];
};
const payoutBad = (v) => {
  if (v === null || v === undefined) return false;
  const [lo, hi] = payoutBand();
  return v < lo || v > hi;
};
// 区间只在核对页（含总部各店列表）生效；填写、概览还是单日
const rangeView = () => S.view === 'recon' || S.view === 'hq';
const rangeOf = () => (S.range && S.range.from && S.range.to ? S.range : null);
const dayLabel = (d) => (d && d.span ? d.from + ' ~ ' + d.to : (d && d.day) || S.day);
const md = (v) => String(v || '').slice(5);   // 2026-11-23 → 11-23
const signed = (v) => {
  if (v === null || v === undefined) return '';
  const n = Math.round(v);
  return (n > 0 ? '+' : n < 0 ? '−' : '') + nf.format(Math.abs(n));
};

const TOKEN_KEY = 'meter_token';
const CWSJ_KEY = 'cwsj_token_v1';
// 服务端下发：是否走任务平台单点登录、登录页在本站的相对路径（如 ../cwsj-stg/）
let CFG = { sso: false, login_path: '' };
let SSO_BAR = null;

// 和任务平台同域时，直接复用它的登录态，不用二次登录
// 但主动点过「退出」就不再复用，否则退不掉
function getToken() {
  // 任务平台的 token 优先：码表自己的 meter_token 是旧登录页留下的，可能已经过期
  return localStorage.getItem(CWSJ_KEY)
    || localStorage.getItem(TOKEN_KEY)
    || '';
}

// 部署在 /meter/ 子路径下也能用
const BASE = (() => {
  const p = location.pathname;
  return p.endsWith('/') ? p : p.replace(/[^/]*$/, '');
})();

async function api(path, body) {
  const headers = {};
  const tok = getToken();
  if (tok) headers.Authorization = 'Bearer ' + tok;
  const opt = { headers };
  if (body !== undefined) {
    opt.method = 'POST';
    headers['Content-Type'] = 'application/json';
    opt.body = JSON.stringify(body);
  }
  const r = await fetch(BASE + path.replace(/^\//, ''), opt);
  let data = null;
  try { data = await r.json(); } catch (_) { data = null; }
  if (!r.ok) {
    const err = new Error((data && data.error) || ('HTTP ' + r.status));
    err.status = r.status;
    if (r.status === 401 && CFG.sso) showSsoBar();
    throw err;
  }
  return data;
}

const toast = UI.toast;

/* ------------------------------------------------------------ 历史栈
   视图 = 一条历史；面板只登记，不占历史（返回先关面板再退视图）。 */
const VIEWS = ['entry', 'recon', 'hq', 'overview', 'settings', 'logs'];
const HIST = { promptTs: 0, ready: false };
const DLGS = [];                      // 打开着的面板，后进先出

function trackDlg(close) {
  if (DLGS.indexOf(close) < 0) DLGS.push(close);
}

function untrackDlg(close) {
  const i = DLGS.indexOf(close);
  if (i >= 0) DLGS.splice(i, 1);
}

function viewFromHash() {
  const h = (location.hash || '').replace(/^#/, '');
  return VIEWS.indexOf(h) >= 0 ? h : null;
}

function histUrl(v) {
  return location.pathname + '#' + v;
}

function pushView(v, replace) {
  if (!HIST.ready) return;
  const st = history.state || {};
  if (replace || st.view === v) {
    history.replaceState({ view: v, nav: true }, '', histUrl(v));
    return;
  }
  history.pushState({ view: v, nav: true }, '', histUrl(v));
}

// 开局：栈底放一条「页面自身」，上面再压一条挡板，第一次返回才有得退
function initHistory(startView) {
  histRestore(startView);
  history.pushState({ hold: true, view: startView }, '', histUrl(startView));
  HIST.ready = true;
}

// 不带参数的历史操作，避免 pushView 又改地址
function histRestore(v) {
  history.replaceState({ view: v }, '', histUrl(v));
}

window.addEventListener('popstate', (e) => {
  const st = e.state || {};
  // 1) 有面板开着 → 先关面板，位置补回来，用户不用多按一次
  if (DLGS.length) {
    const close = DLGS.pop();
    try { close(); } catch (err) { /* 面板已卸载就算了 */ }
    history.pushState({ view: S.view, nav: true }, '', histUrl(S.view));
    return;
  }
  // 2) 还停在本应用的某一条视图记录上
  if (st.nav && st.view && VIEWS.indexOf(st.view) >= 0) {
    setView(st.view, { silent: true });
    return;
  }
  if (st.hold && st.view) {
    setView(st.view, { silent: true });
    return;
  }
  // 3) 栈底：第一次提示，两秒内再按才真退出
  const now = Date.now();
  if (now - HIST.promptTs < 2000) {
    history.back();
    return;
  }
  HIST.promptTs = now;
  toast('再按一次退出');
  history.pushState({ hold: true, view: S.view }, '', histUrl(S.view));
});

/* ------------------------------------------------------------ 视图 */
function syncDayLock() {
  const wrap = $('dayPick');
  if (!wrap) return;
  const store = S.role === 'store';
  // 门店：日期只在核对页出现（填写页固定昨天，不需要选）
  // 总部：填写 / 核对 / 全链都能切日期
  const show = store ? ['entry', 'recon'].indexOf(S.view) >= 0
    : ['entry', 'recon', 'overview', 'hq'].indexOf(S.view) >= 0;
  wrap.hidden = !show;
}

/* 手机（竖屏/窄屏）：不提供设置页，页头也不放门店选择器 */
const PHONE_MQ = window.matchMedia('(max-width: 767px)');
function isPhone() { return PHONE_MQ.matches; }

/* 取数方式的中文名：客服用什么词，界面就用什么词 */
function provLabel() {
  return ({ baodian: '宝点', shiruan: '世软', jingjian: '鲸舰', manual: '纯手工' })[S.provider || 'baodian']
    || '宝点';
}

function setView(v, opts) {
  opts = opts || {};
  // 手机上不提供设置页：机台/门店维护只在电脑上做
  if (v === 'settings' && isPhone()) v = 'entry';
  // 操作日志只在电脑上给总部看
  if (v === 'logs' && (isPhone() || S.role === 'store')) v = 'entry';
  // 手机只填数据，全链（总览）也不提供
  if (v === 'overview' && isPhone()) v = 'entry';
  // 各店核对只给总部；门店点进来直接看自己那家
  if (v === 'hq' && S.role === 'store') v = 'recon';
  // 区间只在核对页：离开核对就把区间收回到最后一天，填写/概览仍旧单日
  if (S.range && v !== 'recon' && v !== 'hq') {
    S.day = S.range.to;
    S.range = null;
  }
  S.view = v;
  syncDayLock();
  if (dayPicker) {
    // 进核对页：有区间就显示区间，没有就显示单日；填写/概览永远是单日
    if (S.range && rangeView()) dayPicker.setRange(S.range.from, S.range.to);
    else dayPicker.set(S.day);
  }
  ['entry', 'recon', 'hq', 'overview', 'settings', 'logs'].forEach((k) => {
    $('view-' + k).hidden = k !== v;
  });
  const navKey = v === 'hq' ? 'recon' : v;
  document.querySelectorAll('.nav__item').forEach((b) => {
    if (b.dataset.view === navKey) b.setAttribute('aria-current', 'page');
    else b.removeAttribute('aria-current');
  });
  document.querySelectorAll('.tabbar__b').forEach((b) => {
    if (b.dataset.view === navKey) b.setAttribute('aria-current', 'page');
    else b.removeAttribute('aria-current');
  });
  // 总部从各店列表进店后，留一条回去的路
  if ($('btnHqBack')) $('btnHqBack').hidden = !(v === 'recon' && S.role !== 'store');
  // 各店列表看的是全部店，单选一家店的控件先收起来；门店维护页自己有门店列表，也不用顶部再选一次
  if ($('shopPick')) $('shopPick').hidden = (S.role === 'store') || v === 'hq' || v === 'settings' || v === 'logs';
  // 取数状态是「这家店」的，各店列表和日志页上没有单店，不显示
  if ($('conn')) $('conn').hidden = v === 'hq' || v === 'logs';
  if (v === 'entry') loadEntry();
  if (v === 'recon') loadRecon();
  if (v === 'hq') loadHqList();
  if (v === 'overview') loadOverview();
  if (v === 'settings') loadSettings();
  if (v === 'logs') loadLogs();
  if (!opts.silent) pushView(v, opts.replace);
}

function welcomeDialog(b) {
  const units = b.units || [];
  const pusher = units.filter((u) => (u.kind || 'pusher') !== 'pachinko').length;
  const pach = units.filter((u) => (u.kind || '') === 'pachinko').length;

  const scrim = el('div', 'scrim');
  const dlg = el('div', 'dlg');
  dlg.setAttribute('role', 'dialog');
  dlg.setAttribute('aria-modal', 'true');

  dlg.appendChild(el('h2', 'dlg__t', '先确认一下机台'));
  const body = el('p', 'dlg__d');
  body.textContent = '这家店有 ' + pusher + ' 台推币机、' + pach + ' 台弹珠机。'
    + '先去设置里核对清单，不对的话填出来的数对不上账。';
  dlg.appendChild(body);

  const acts = el('div', 'dlg__acts');
  const go = el('button', 'btn btn--primary', '去核对机台');
  go.type = 'button';
  acts.appendChild(go);
  dlg.appendChild(acts);
  scrim.appendChild(dlg);
  document.body.appendChild(scrim);
  go.focus();

  // 一出现就记下：保证这家店只弹这一次，不依赖用户点没点
  api('/api/shop/welcome', { shop_id: S.shopId || b.shop_id })
    .then(() => { b.units_confirmed = b.units_confirmed || 'now'; })
    .catch(() => {});

  go.addEventListener('click', () => {
    scrim.remove();
    setView('settings');
  });
}

/* ------------------------------------------------------------ 导航 */
// 只有一种机型的店（嘻哈卡卡 36 台全是弹珠机）：进店就落在有数据的那个页签。
// 不然核对/填写开在「推币机」上，一张空表，看着像系统坏了。
function fitKind() {
  const ks = new Set((S.units || []).map((u) => u.kind || 'pusher'));
  if (!ks.size || ks.has(S.kind)) return false;
  S.kind = ks.has('pachinko') ? 'pachinko' : 'pusher';
  return true;
}

/* ------------------------------------------------------------ 录入 */
async function loadEntry() {
  // 门店能改的只有今天和昨天；更早的日期可以翻出来看，但只读
  if (!S.day || (S.today && S.day > S.today)) {
    S.day = S.editDay;
    if (dayPicker) dayPicker.set(S.day);
  }
  refreshBdState();
  const d = await api(`/api/entry?shop_id=${encodeURIComponent(S.shopId)}&day=${S.day}&kind=${S.kind}`);
  S.canEdit = d.can_edit !== false;
  S.allRows = groupByName(d.rows.map((r) => Object.assign({}, r, { comm_count: r.comms.length })),
    S.kind === 'pachinko');
  S.confirmed = !!d.confirmed;
  S.entry = S.allRows.filter((r) => r.active !== false);

  $('confirmPanel').hidden = true;
  setEntryHidden(false);

  if (!S.allRows.length) {
    renderEntry();
    $('entryLede').textContent = isPhone()
      ? '这家店还没有机台，让总部在电脑上把机台加进来'
      : '这家店没有参与核对的机台，去设置里加';
    return;
  }
  const nMach = new Set(S.entry.map((r) => baseName(r.name) || r.name)).size;
  const bits = [S.kind === 'pachinko' ? '弹珠机' : '推币机', nMach + ' 台'];
  if (S.kind === 'pachinko') {
    const ns = [...new Set(S.entry.map((r) => (r.fields || []).length))].filter((x) => x > 0);
    if (ns.length === 1) bits.push('每台填 ' + ns[0] + ' 个数');
    else if (ns.length > 1) bits.push('每台填 ' + Math.min(...ns) + '~' + Math.max(...ns) + ' 个数');
  } else {
    bits.push('每台填 2 个累计读数');
  }
  if (S.role === 'store') {
    bits.push(window.matchMedia('(max-width: 767px)').matches ? S.day.slice(5) : S.day);
  }
  if (!S.canEdit) bits.push('只能看，不能改');
  $('entryLede').textContent = bits.join(' · ');
  if (!S.confirmed) {
    $('confirmPanel').hidden = false;
    setEntryHidden(true);
    renderConfirm();
  } else {
    renderEntry();
  }
}

function renderConfirm() {
  const ul = $('confirmList');
  ul.innerHTML = '';
  // 空壳（没卡头也没读数）是同步/拆分留下的旧行，不占确认清单
  const rows = S.allRows.filter((r) => (r.comms || []).length
    || r.in_r !== null || r.out_r !== null);
  // 一台机一行：多卡头的机台勾一次带整台，跟抄表页的分组口径一致
  const groups = new Map();
  rows.forEach((r) => {
    const k = baseName(r.name) || r.name;
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(r);
  });
  groups.forEach((us, name) => {
    const li = el('li', 'sheet__row');
    const active = us.some((r) => r.active !== false);
    li.dataset.off = active ? 'false' : 'true';

    const cb = el('label', 'cbx');
    const inp = el('input');
    inp.type = 'checkbox';
    inp.checked = active;
    inp.dataset.units = us.map((r) => r.unit_id).join(',');
    inp.addEventListener('change', () => { li.dataset.off = inp.checked ? 'false' : 'true'; });
    const box = el('span', 'cbx__box');
    box.setAttribute('aria-hidden', 'true');
    box.innerHTML = '<svg viewBox="0 0 16 16"><path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
    cb.appendChild(inp);
    cb.appendChild(box);
    cb.appendChild(el('span', 'sheet__name', name));
    li.appendChild(cb);

    const meta = [];
    const pc = us.flatMap((r) => (r.pcomms || []).filter((x) => x && x.comm));
    if (pc.length) meta.push(pc.map((x) => x.p || '未标').join(' / '));
    if (pc.length > 1) meta.push(pc.length + ' 个卡头');
    if (us.some((r) => r.shared)) meta.push('共用码表');
    if (!us.some((r) => r.has_card) && (S.provider || 'baodian') !== 'manual') meta.push(provLabel() + '无数据');
    li.appendChild(el('span', 'sheet__meta', meta.join(' · ')));
    ul.appendChild(li);
  });
  $('confirmHint').textContent = '共 ' + groups.size + ' 台，勾选的要填';
}

async function confirmUnits() {
  const ids = [...document.querySelectorAll('#confirmList input[type=checkbox]')]
    .filter((cb) => cb.checked)
    .flatMap((cb) => String(cb.dataset.units || '').split(','))
    .map((x) => Number(x)).filter(Boolean);
  if (!ids.length) { toast('至少留一台', 'bad'); return; }
  const btn = $('btnConfirm');
  btn.disabled = true;
  try {
    await api('/api/units/confirm', { shop_id: S.shopId, unit_ids: ids });
    toast('清单已确认');
    await loadEntry();
  } catch (e) {
    toast(String(e.message || e), 'bad');
  } finally {
    btn.disabled = false;
  }
}

function baseName(n) {
  // 「冰淇淋嘉年华 (2)」「可乐风暴 733586」「可乐风暴 P2」都归到同一台机
  return String(n || '').replace(/\s*\(\d+\)\s*$/, '').replace(/\s+\d{5,}$/, '')
    .replace(/\s+P\d+$/, '').trim();
}

function pNum(p) {
  // P2 要排在 P10 前面：P 位按数字比，不能按字符串比
  const m = /^P(\d+)$/.exec(String(p || ''));
  return m ? Number(m[1]) : 999;
}

/* 同名/同品牌的排在一起：推币机按机台名，弹珠机按品牌；组内按 P 位 */
function groupByName(rows, isPach) {
  const key = (r) => (isPach ? (r.brand || '未分品牌') : (baseName(r.name) || r.name));
  const order = new Map();
  rows.forEach((r) => {
    const b = key(r);
    if (!order.has(b)) order.set(b, order.size);
  });
  const firstP = (r) => ((((r.pcomms || [])[0] || {}).p) || (r.poss || [])[0] || '');
  rows.sort((a, b) => (order.get(key(a)) - order.get(key(b)))
    || String(firstP(a)).localeCompare(String(firstP(b)))
    || String(a.name).localeCompare(String(b.name)));
  return rows;
}

function renderEntry() {
  const ul = $('entryList');
  ul.innerHTML = '';

  // 推币机：一台机（几个卡头）归一组，组头写机台名，卡上只写 P 位 + 通讯ID
  // 弹珠机：多卡头的按机台归组（一台机一组，组里一行一个卡头）；只有 1 个卡头的仍按品牌
  const isPach = S.kind === 'pachinko';
  const ro = S.canEdit === false;      // 更早的日期：门店只能看，不能改
  const baseOf = (r) => baseName(r.name) || r.name;
  const rows = S.entry.slice();
  const size = {};
  rows.forEach((r) => { const b = baseOf(r); size[b] = (size[b] || 0) + 1; });
  const headsOf = (r) => ((r.pcomms || []).filter((x) => x && x.comm).length || 1);
  const isMulti = (r) => isPach && (headsOf(r) > 1 || (size[baseOf(r)] || 1) > 1);
  const groupKeyOf = (r) => (isMulti(r) ? 'A\t' + baseOf(r)
    : (isPach ? 'B\t' + (r.brand || '未分品牌') : 'K\t' + baseOf(r)));
  rows.sort((a, b) => String(groupKeyOf(a)).localeCompare(String(groupKeyOf(b)), 'zh-Hans')
    || pNum(((a.pcomms || [])[0] || {}).p) - pNum(((b.pcomms || [])[0] || {}).p)
    || String(a.name).localeCompare(String(b.name), 'zh-Hans'));

  const counts = {};
  rows.forEach((r) => {
    const b = groupKeyOf(r);
    counts[b] = (counts[b] || 0) + 1;
  });
  let lastBase = null;

  rows.forEach((r) => {
    const base = groupKeyOf(r);
    const multi = isMulti(r);
    if (base !== lastBase) {
      const gh = el('li', 'entry-group');
      if (multi) {
        gh.appendChild(el('span', 'entry-group__name', baseOf(r)));
        if (r.brand) gh.appendChild(el('span', 'entry-group__tag machine__tag', r.brand));
        gh.appendChild(el('span', 'entry-group__n', counts[base] + ' 个卡头'));
      } else if (isPach) {
        gh.appendChild(el('span', 'entry-group__name', r.brand || '未分品牌'));
        gh.appendChild(el('span', 'entry-group__n', counts[base] + ' 台'));
      } else {
        gh.appendChild(el('span', 'entry-group__name', baseOf(r)));
        if (counts[base] > 1) gh.appendChild(el('span', 'entry-group__n', counts[base] + ' 个卡头'));
      }
      ul.appendChild(gh);
      lastBase = base;
    }

    const li = el('li', 'lrow');
    li.dataset.unit = String(r.unit_id);

    const id = el('div', 'lrow__id');
    const pc = (r.pcomms || []).filter((x) => x && x.comm);
    const nm = /^(.*?)\s+(\d{5,})$/.exec(r.name || '');
    // 组头已经写了机台名：多卡头的组里卡上只写 P 位；单卡头（按品牌分组）才写机台名
    if (!multi) {
      id.appendChild(el('span', 'lrow__name', baseName(nm ? nm[1] : r.name) || r.name));
    }
    if (pc.length) {
      pc.forEach((x) => id.appendChild(el('span', 'lrow__comm', (x.p || '未标') + '：' + x.comm)));
    } else if (nm) {
      id.appendChild(el('span', 'lrow__comm', nm[2]));
    }
    if (r.shared) id.appendChild(el('span', 'lrow__meta', '共用码表'));
    else if (pc.length > 1) id.appendChild(el('span', 'lrow__meta', pc.length + ' 个卡头'));
    if (r.prev_in !== null && r.prev_in !== undefined) {
      const gap = r.win_days && r.win_days > 1;
      const head = gap ? '上次 ' + md(r.prev_day) + '（' + r.win_days + ' 天）' : '昨日';
      const pv = (r.kind === 'pachinko')
        ? head + ' 投币 ' + fmt(r.prev_in)
        : head + ' 入 ' + fmt(r.prev_in) + ' · 出 ' + fmt(r.prev_out);
      id.appendChild(el('span', 'lrow__prev', pv));
    }
    li.appendChild(id);

    const inputs = el('div', 'lrow__inputs');
    if (r.kind === 'pachinko') {
      const flds = r.fields || S.pachFields || [];
      const has = (k) => flds.indexOf(k) >= 0;
      inputs.dataset.n = String(flds.length);
      if (has('in_r')) inputs.appendChild(makeCell(r, 'in_r', r.unit === 'bead' ? '投珠数' : '投币数', 'prev_in', null, ro));
      if (has('p_tokens')) inputs.appendChild(makeCell(r, 'p_tokens', '投珠数', 'prev_tokens', null, ro));
      if (has('p_out')) inputs.appendChild(makeCell(r, 'p_out', '出珠数', 'prev_out_total', null, ro));
      if (has('p_cards')) inputs.appendChild(makeCell(r, 'p_cards', '出卡', 'prev_cards', null, ro));
    } else {
      inputs.appendChild(makeCell(r, 'in_r', '入', 'prev_in', null, ro));
      inputs.appendChild(makeCell(r, 'out_r', '出', 'prev_out', null, ro));
    }
    li.appendChild(inputs);
    li.appendChild(photoBox(r, S.shopId, S.day, shopName(), ro));

    ul.appendChild(li);
  });

  updateProgress();
  refreshNote();
}

function focusUnit(uid) {
  const li = document.querySelector('#entryTables [data-unit="' + uid + '"], #entryCards [data-unit="' + uid + '"]');
  if (!li) return;
  li.scrollIntoView({ block: 'center', behavior: 'smooth' });
  li.dataset.hit = 'true';
  const inp = li.querySelector('.input--num');
  if (inp) setTimeout(() => inp.focus(), 260);
  setTimeout(() => { delete li.dataset.hit; }, 2600);
}

function updateProgress() {
  const total = S.entry.length;
  const filled = S.entry.filter(hasReading).length;
  const box = $('entryProgress');
  if (!total) { box.hidden = true; return; }
  box.hidden = false;
  $('progText').textContent = filled + ' / ' + total;
  $('progHint').textContent = filled === total ? '全店都填了' : '';
  const ticks = $('progTicks');
  if (ticks.childElementCount !== total) {
    ticks.innerHTML = '';
    for (let i = 0; i < total; i++) {
      const t = document.createElement('span');
      t.className = 'tick';
      ticks.appendChild(t);
    }
  }
  [...ticks.children].forEach((t, i) => {
    t.dataset.on = i < filled ? 'true' : 'false';
  });
  $('btnSave').disabled = filled === 0;
  // 没填的机台不算「没拍照」：有的是按周/按月填的，今天本来就不该填
  const noPic = S.entry.filter((r) => r.active !== false && hasReading(r)
    && !(r.photos && r.photos.some((p) => !p.expired))).length;
  const canSubmit = filled > 0;
  const sub = $('btnSubmit');
  if (sub) {
    sub.disabled = !canSubmit;
    sub.textContent = filled ? '提交本次 ' + filled + ' 台' : '提交';
  }
  $('saveHint').textContent = filled === 0
    ? '先填至少一台'
    : (noPic
      ? '还差 ' + noPic + ' 台没拍照 · 仍可提交'
      : '本次填了 ' + filled + ' 台'
        + (filled < total ? '，其余 ' + (total - filled) + ' 台留到下次' : '')
        + '，可以提交');
  $('btnToRecon').hidden = filled === 0;

  // 只读的日期（更早的）：按钮收起来，别让人填半天再被服务端拒
  const ro = S.canEdit === false;
  $('btnSave').hidden = ro;
  if (sub) sub.hidden = ro;
  if (ro) $('saveHint').textContent = '这一天只能看，不能改；要补数据请找总部';
}

function makeCell(row, field, label, prevField, onChange, ro) {
  const cell = el('label', 'cell');
  cell.appendChild(el('span', 'cell__k', label));

  const input = el('input', 'input input--num');
  input.type = 'text';
  input.inputMode = 'numeric';
  input.autocomplete = 'off';
  if (ro) {
    input.readOnly = true;
    input.classList.add('input--ro');
    input.setAttribute('aria-readonly', 'true');
  }
  input.setAttribute('aria-label', row.name + ' 今日' + (label === '入' ? '入币' : '出币'));
  input.placeholder = '';
  if (row[field] !== null && row[field] !== undefined) input.value = String(row[field]);
  cell.appendChild(input);

  const d = el('span', 'cell__d');
  cell.appendChild(d);

  const paint = () => {
    const prev = row[prevField || (field === 'in_r' ? 'prev_in' : 'prev_out')];
    const v = row[field];
    if (prev === null || prev === undefined || v === null || v === undefined) {
      d.textContent = '';
      return;
    }
    const diff = v - prev;
    d.textContent = signed(diff);
    d.dataset.neg = diff < 0 ? 'true' : 'false';
  };
  input.addEventListener('input', () => {
    if (ro) return;                 // 只读日期：就算有脚本改值，也不写进行数据
    const raw = String(input.value || '').replace(/[,\s]/g, '');
    const v = raw === '' ? null : Number(raw);
    input.setAttribute('aria-invalid', raw !== '' && !isFinite(v) ? 'true' : 'false');
    row[field] = raw !== '' && isFinite(v) ? v : null;
    paint();
    if (onChange) onChange();
    else updateProgress();
  });
  input.addEventListener('focus', () => { if (!ro) input.select(); });
  input.addEventListener('keydown', (e) => {
    if (ro || e.key !== 'Enter') return;
    e.preventDefault();
    const all = [...document.querySelectorAll('#entryTables .input--num, #entryCards .input--num')];
    const i = all.indexOf(input);
    if (i >= 0 && i < all.length - 1) all[i + 1].focus();
    else $('btnSave').focus();
  });
  paint();
  return cell;
}

/* ------------------------------------------------------------ 拍照凭证 */
const PHOTO_MAX_SIDE = 1400;
const PHOTO_QUALITY = 0.72;

// 这一行有没有抄读数：除了上币/下币，弹珠机还有投珠/出珠/出卡；纯手工店另有 raw_*
// （undefined 不算抄过，别用 `!== null` 判）
function hasReading(r) {
  const n = (v) => typeof v === 'number' && isFinite(v);
  return n(r.in_r) || n(r.out_r) || n(r.p_tokens) || n(r.p_out) || n(r.p_cards)
    || hasRaw(r);
}

function compressImage(file, stamp) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      const scale = Math.min(1, PHOTO_MAX_SIDE / Math.max(img.width, img.height));
      const cv = document.createElement('canvas');
      cv.width = Math.round(img.width * scale);
      cv.height = Math.round(img.height * scale);
      const g = cv.getContext('2d');
      g.drawImage(img, 0, 0, cv.width, cv.height);
      if (stamp) drawStamp(g, cv.width, cv.height, stamp);
      cv.toBlob((b) => (b
        ? resolve({ blob: b, w: cv.width, h: cv.height })
        : reject(new Error('压缩失败，重拍一张'))), 'image/jpeg', PHOTO_QUALITY);
    };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('这张图读不了，重拍一张')); };
    img.src = url;
  });
}

// 左下角水印：上行「门店 · 机台 · P位」，下行日期时间
function drawStamp(g, w, h, stamp) {
  const big = Math.round(w * 0.045);
  const small = Math.round(w * 0.032);
  const pad = Math.round(w * 0.03);
  g.textBaseline = 'alphabetic';
  g.lineWidth = Math.max(2, Math.round(big * 0.12));
  g.strokeStyle = 'rgba(0,0,0,.55)';
  g.fillStyle = '#fff';
  let y = h - pad - small * 1.4;
  g.font = '600 ' + big + 'px -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif';
  g.strokeText(stamp.title, pad, y);
  g.fillText(stamp.title, pad, y);
  y += Math.round(small * 1.6);
  g.font = '400 ' + small + 'px -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif';
  g.strokeText(stamp.time, pad, y);
  g.fillText(stamp.time, pad, y);
}

function stampNow(row, poi) {
  const d = new Date();
  const p2 = (n) => String(n).padStart(2, '0');
  const when = d.getFullYear() + '-' + p2(d.getMonth() + 1) + '-' + p2(d.getDate())
    + ' ' + p2(d.getHours()) + ':' + p2(d.getMinutes());
  const nm = String(row.name || '').replace(/\s+\d{5,}$/, '');
  const bits = [poi, nm];
  if (row.pos) bits.push('P' + row.pos);
  return { title: bits.filter(Boolean).join(' · '), time: when };
}

function blobToBase64(blob) {
  return new Promise((resolve, reject) => {
    const fr = new FileReader();
    fr.onload = () => resolve(String(fr.result).split(',')[1] || '');
    fr.onerror = () => reject(new Error('读不到照片'));
    fr.readAsDataURL(blob);
  });
}

// 照片带登录态取回来（<img src> 带不了 Authorization）
async function loadPhoto(id, thumb) {
  S.photoUrls = S.photoUrls || {};
  const key = thumb ? id + '#t' : id;      // 缩略图与原图分开缓存，互不顶掉
  if (S.photoUrls[key]) return S.photoUrls[key];
  const tok = getToken();
  const r = await fetch(BASE + 'api/photo' + (thumb ? '/thumb' : '') + '?id=' + encodeURIComponent(id),
    { headers: tok ? { Authorization: 'Bearer ' + tok } : {} });
  if (!r.ok) return null;
  const blob = await r.blob();
  S.photoBlobs = S.photoBlobs || {};
  if (!thumb) S.photoBlobs[id] = blob;     // 存图/分享只认原图
  const url = URL.createObjectURL(blob);
  S.photoUrls[key] = url;
  return url;
}

async function uploadPhoto(shopId, day, row, file, poi) {
  const { blob, w, h } = await compressImage(file, stampNow(row, poi));
  const data = await blobToBase64(blob);
  const d = await api('/api/photo', {
    shop_id: shopId, day, unit_id: row.unit_id, data, w, h,
  });
  row.photos = row.photos || [];
  row.photos.push({ id: d.id, at: d.at });
  S.photoUrls = S.photoUrls || {};
  S.photoUrls[d.id] = URL.createObjectURL(blob);
  return d;
}

// 每台机：缩略图（点开看大图）+ 拍照按钮；一块码表一天可以拍多张
function photoBox(row, shopId, day, poi, ro) {
  const box = el('div', 'pic');
  row.photos = row.photos || [];

  const thumb = el('button', 'pic__thumb');
  thumb.type = 'button';
  const img = el('img', 'pic__img');
  img.alt = row.name + ' 的码表照片';
  img.hidden = true;
  const badge = el('span', 'pic__badge');

  const CAM_SVG = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"'
    + ' stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    + '<path d="M3 8.5h3.2L8 6h8l1.8 2.5H21V19H3z"/><circle cx="12" cy="13.2" r="3.4"/></svg>';
  const btn = el('button', 'btn btn--quiet pic__btn');
  btn.type = 'button';
  const ico = el('span', 'pic__btn-ico');
  ico.innerHTML = CAM_SVG;
  const lbl = el('span', 'pic__btn-t', row.photos.length ? '加一张' : '拍照');
  btn.appendChild(ico);
  btn.appendChild(lbl);
  const setLabel = (t) => { lbl.textContent = t; };

  const file = document.createElement('input');
  file.type = 'file';
  file.accept = 'image/*';
  // 不写 capture：交给手机自己弹「拍照 / 相册 / 文件」，店长自己选
  file.hidden = true;
  const paint = () => {
    const live = row.photos.filter((p) => !p.expired);
    const last = live[live.length - 1];
    if (!last) {
      img.hidden = true;
      badge.hidden = true;
      // 没照片时不占位：只留「拍照」，整组才会跟表头对齐
      thumb.hidden = true;
      setLabel('拍照');
      return;
    }
    thumb.hidden = false;
    thumb.dataset.has = 'true';
    setLabel('加一张');
    badge.hidden = live.length < 2;
    badge.textContent = String(live.length);
    loadPhoto(last.id, true).then((u) => { if (u) { img.src = u; img.hidden = false; } }).catch(() => {});
  };
  paint();

  thumb.addEventListener('click', () => {
    const live = row.photos.filter((p) => !p.expired);
    if (!live.length) { file.click(); return; }
    openViewer(live, 0, row.name, (it) => {
      row.photos = (row.photos || []).filter((p) => p.id !== it.id);
      paint();
      if (typeof updateProgress === 'function') updateProgress();
    });   // 从第一张开始看
  });
  thumb.appendChild(img);
  thumb.appendChild(badge);

  btn.addEventListener('click', () => {
    // 电脑上先「选中」这一格（给粘贴用），再点一下才开选图框；
    // 手机上还是点一下直接拍照/选图，不多一步（2026-12-08）
    if (!isPhone() && pickedBox !== box) { markTarget(box, true); return; }
    file.click();
  });

  // 上传一张（选文件、粘贴截图都走这里）
  const put = async (f) => {
    btn.disabled = true;
    const old = lbl.textContent;
    setLabel('上传中');
    try {
      await uploadPhoto(shopId, day, row, f, poi);
      paint();
      if (typeof updateProgress === 'function') updateProgress();
      toast('照片已存');
    } catch (e) {
      toast(String(e.message || e), 'bad');
      setLabel(old);
    } finally {
      btn.disabled = false;
    }
  };

  file.addEventListener('change', async () => {
    const f = file.files && file.files[0];
    file.value = '';
    if (f) await put(f);
  });

  // Ctrl+V 粘贴截图（任务平台同款）：鼠标停在这一格、或点一下选中，再粘贴，不用先存文件
  if (!ro) {
    btn.title = '选图片；或点一下选中这格，再按 Ctrl+V 粘贴截图';
    box.addEventListener('pointerenter', () => { markTarget(box, false); });
    box.addEventListener('focusin', () => { markTarget(box, false); });
    box.__paste = async (files) => {
      for (let i = 0; i < files.length; i++) await put(files[i]);
    };
  }

  box.appendChild(thumb);
  if (!ro) box.appendChild(btn);   // 只读的日期不给拍照按钮，照片照样能点开看
  if (!ro) box.appendChild(file);
  return box;
}

// 当前要接收粘贴的那一格：点选优先；没点选时用鼠标停的那一格
let pasteBox = null;
let pickedBox = null;

function markTarget(box, picked) {
  if (!picked && pickedBox) return;          // 已经点选了某格，悬停不改目标
  pasteBox = box;
  if (!picked) return;
  const all = document.querySelectorAll('.pic.is-target');
  for (let i = 0; i < all.length; i++) all[i].classList.remove('is-target');
  box.classList.add('is-target');
  pickedBox = box;
  toast('已选中这格：按 Ctrl+V 粘贴截图；再点一下可以选文件');
}

/* 全局粘贴：剪贴板里是图 → 传到刚点过的照片格；纯文字照常进输入框，不拦 */
document.addEventListener('paste', (e) => {
  const cd = e.clipboardData;
  if (!cd || !cd.items) return;
  const files = [];
  for (let i = 0; i < cd.items.length; i++) {
    const it = cd.items[i];
    if (it.kind === 'file' && /^image\//.test(it.type || '')) {
      const f = it.getAsFile();
      if (f) files.push(f);
    }
  }
  if (!files.length) return;                      /* 没有图：交给浏览器默认行为 */
  if (_viewer) return;                            /* 正在看大图，不接管 */
  const live = (b) => b && document.body.contains(b) && b.getClientRects().length && b.__paste;
  const usable = Array.prototype.filter.call(document.querySelectorAll('.pic'), live);
  const host = live(pasteBox) ? pasteBox : (usable.length === 1 ? usable[0] : null);
  if (!host) {
    toast('先点一下（或把鼠标停在那台机上），再按 Ctrl+V');
    return;
  }
  e.preventDefault();
  host.__paste(files);
});

/* ------------------------------------------------------------ 看大图 */
let _viewer = null;

// 工具条图标：线框 + currentColor，不引外部资源
const VW_ICON = {
  rotl: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.5 12a8.5 8.5 0 1 0 2.5-6"/><path d="M3 4.5V9h4.5"/></svg>',
  rotr: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20.5 12a8.5 8.5 0 1 1-2.5-6"/><path d="M21 4.5V9h-4.5"/></svg>',
  zoomOut: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m20 20-4.8-4.8M7.5 10.5h6"/></svg>',
  zoomIn: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m20 20-4.8-4.8M7.5 10.5h6M10.5 7.5v6"/></svg>',
  fit: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5"/></svg>',
  save: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v11"/><path d="m7.5 10 4.5 4.5 4.5-4.5"/><path d="M4 20h16"/></svg>',
  del: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16"/><path d="M9.5 7V4.8h5V7"/><path d="m6.5 7 1 13h9l1-13"/></svg>',
  close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg>',
};

function openViewer(list, start, title, onDelete) {
  const items = (list || []).filter((x) => x && !x.expired);
  if (!items.length) { toast('照片已过期'); return; }
  if (_viewer) { _viewer.remove(); _viewer = null; }
  let idx = Math.min(Math.max(0, start | 0), items.length - 1);
  // 看图状态：旋转角度 / 缩放倍数 / 拖动位移（都在当前这张图上，换图即复位）
  let rot = 0, zoom = 1, panX = 0, panY = 0, drag = null;

  const root = el('div', 'vw');
  root.setAttribute('role', 'dialog');
  root.setAttribute('aria-modal', 'true');
  root.setAttribute('aria-label', (title ? title + ' · ' : '') + '照片');
  root.tabIndex = -1;

  const box = el('div', 'vw__box');
  const bar = el('div', 'vw__bar');
  bar.setAttribute('role', 'toolbar');
  bar.setAttribute('aria-label', '照片操作');
  const stage = el('div', 'vw__stage');
  const img = el('img', 'vw__img');
  img.alt = '';
  const counter = el('div', 'vw__count');
  const prev = el('button', 'vw__nav vw__nav--prev', '‹');
  const next = el('button', 'vw__nav vw__nav--next', '›');
  prev.type = 'button';
  next.type = 'button';
  prev.setAttribute('aria-label', '上一张');
  next.setAttribute('aria-label', '下一张');

  const mk = (act, label, cls) => {
    const b = el('button', 'vw__b' + (cls ? ' ' + cls : ''));
    b.type = 'button';
    b.dataset.act = act;
    b.setAttribute('aria-label', label);
    b.title = label;
    b.innerHTML = VW_ICON[act];
    bar.appendChild(b);
    return b;
  };
  const bRotL = mk('rotl', '向左旋转');
  const bRotR = mk('rotr', '向右旋转');
  bar.appendChild(el('span', 'vw__sep'));
  const bOut = mk('zoomOut', '缩小');
  const bIn = mk('zoomIn', '放大');
  const bFit = mk('fit', '适应窗口');
  bar.appendChild(el('span', 'vw__sep'));
  const bSave = mk('save', '保存');
  const bDel = mk('del', '删除', 'vw__b--del');
  const bClose = el('button', 'vw__close');
  bClose.type = 'button';
  bClose.setAttribute('aria-label', '关闭');
  bClose.title = '关闭';
  bClose.innerHTML = VW_ICON.close;

  // 图片按 contain 铺进 stage，再整体 transform；旋转 90° 后按长宽互换重新算适应倍数
  const view = () => {
    const r = stage.getBoundingClientRect();
    const nw = img.naturalWidth || 1;
    const nh = img.naturalHeight || 1;
    const s0 = Math.min(r.width / nw, r.height / nh) || 1;
    let w = nw * s0, h = nh * s0;
    if (rot % 180) { const t = w; w = h; h = t; }
    const k = (Math.min(1, r.width / w, r.height / h) || 1) * zoom;
    const mx = Math.max(0, (w * k - r.width) / 2);
    const my = Math.max(0, (h * k - r.height) / 2);
    panX = Math.max(-mx, Math.min(mx, panX));
    panY = Math.max(-my, Math.min(my, panY));
    img.style.transform = 'translate(' + panX.toFixed(1) + 'px,' + panY.toFixed(1) + 'px)'
      + ' rotate(' + rot + 'deg) scale(' + k.toFixed(3) + ')';
    img.style.cursor = (mx > 0.5 || my > 0.5) ? 'grab' : 'default';
    bIn.disabled = zoom >= 5;
    bOut.disabled = zoom <= 1;
    bFit.disabled = rot === 0 && zoom === 1 && !panX && !panY;
  };
  const setZoom = (v) => {
    zoom = Math.max(1, Math.min(5, v));
    if (zoom === 1) { panX = 0; panY = 0; }
    view();
  };
  const turn = (d) => {
    rot = (rot + d + 360) % 360;
    panX = 0; panY = 0;
    view();
  };
  const fitAll = () => { rot = 0; zoom = 1; panX = 0; panY = 0; view(); };

  bRotL.addEventListener('click', () => turn(-90));
  bRotR.addEventListener('click', () => turn(90));
  bOut.addEventListener('click', () => setZoom(zoom / 1.25));
  bIn.addEventListener('click', () => setZoom(zoom * 1.25));
  bFit.addEventListener('click', fitAll);
  img.addEventListener('load', view);

  // 手势：单指拖动（放大后）/ 双指捏合 / 单击显隐操作栏 / 双击缩放 / 左右滑换图 / 下滑关闭
  const pts = new Map();
  let pinch = null, moved = false, tapTimer = null, downAt = null;
  const uiToggle = () => { if (isPhone()) root.classList.toggle('vw--bare'); };

  stage.addEventListener('pointerdown', (e) => {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    try { stage.setPointerCapture(e.pointerId); } catch (err) { /* 老浏览器忽略 */ }
    if (pts.size === 1) {
      moved = false;
      downAt = { x: e.clientX, y: e.clientY };
      drag = zoom > 1 ? { x: e.clientX, y: e.clientY, px: panX, py: panY } : null;
      if (drag) img.style.cursor = 'grabbing';
    } else if (pts.size === 2) {
      drag = null;
      const [a, b] = [...pts.values()];
      pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, z: zoom };
    }
  });
  stage.addEventListener('pointermove', (e) => {
    if (!pts.has(e.pointerId)) return;
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pinch && pts.size >= 2) {
      const [a, b] = [...pts.values()];
      setZoom(pinch.z * (Math.hypot(a.x - b.x, a.y - b.y) / pinch.d));
      moved = true;
      return;
    }
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 4) moved = true;
    panX = drag.px + dx;
    panY = drag.py + dy;
    view();
    img.style.cursor = 'grabbing';
  });
  const endDrag = (e) => {
    pts.delete(e.pointerId);
    if (pts.size < 2) pinch = null;
    if (pts.size) return;
    drag = null;
    img.style.cursor = 'default';
    view();
    if (!downAt) return;
    const dx = e.clientX - downAt.x, dy = e.clientY - downAt.y;
    downAt = null;
    if (zoom > 1) return;                 // 放大状态只拖图，不翻页也不关
    if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.4) {
      moved = true;
      if (dx < 0 && idx < items.length - 1) show(idx + 1);
      else if (dx > 0 && idx > 0) show(idx - 1);
    } else if (dy > 90 && Math.abs(dy) > Math.abs(dx) * 1.2) {
      moved = true;
      done();
    }
  };
  stage.addEventListener('pointerup', endDrag);
  stage.addEventListener('pointercancel', endDrag);

  // 单击显隐操作栏；双击缩放（所以单击要等一下，避免双击时闪一下）
  stage.addEventListener('click', () => {
    if (moved) { moved = false; return; }
    if (tapTimer) { clearTimeout(tapTimer); tapTimer = null; return; }
    tapTimer = setTimeout(() => { tapTimer = null; uiToggle(); }, 240);
  });
  stage.addEventListener('dblclick', () => {
    if (tapTimer) { clearTimeout(tapTimer); tapTimer = null; }
    setZoom(zoom > 1 ? 1 : 2.5);
  });
  stage.addEventListener('wheel', (e) => {
    if (!img.naturalWidth) return;
    e.preventDefault();
    setZoom(zoom * (e.deltaY < 0 ? 1.15 : 0.87));
  }, { passive: false });

  // iOS Safari 不认 <a download>，会变成「下载到文件」；有分享能力就走系统分享面板
  // （里面才有「存储图像」＝存进相册），没有才退回下载。
  const saveCurrent = async () => {
    const it = items[idx];
    if (!it) return;
    const base = (title || 'meter') + '_' + String(it.at || '').replace(/[^\d]/g, '').slice(0, 12);
    const name = base + '.jpg';
    // 大图已经加载过，blob 就在缓存里：先走同步分享，iOS 才不会把手势判失效
    let blob = S.photoBlobs && S.photoBlobs[it.id];
    const tryShare = () => {
      if (!blob || !navigator.canShare) return false;
      const file = new File([blob], name, { type: 'image/jpeg' });
      if (!navigator.canShare({ files: [file] })) return false;
      navigator.share({ files: [file], title: name })
        .then(() => toast('已保存到相册'))
        .catch((e) => {
          if (e && e.name === 'AbortError') return;      // 用户自己取消了
          toast('没存上，长按图片也能存', 'bad');
        });
      return true;
    };
    if (tryShare()) return;
    const u = await loadPhoto(it.id).catch(() => null);
    blob = S.photoBlobs && S.photoBlobs[it.id];
    if (tryShare()) return;
    if (!u) { toast('照片没取到'); return; }
    const a = document.createElement('a');
    a.href = u;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    toast('浏览器不支持直接存相册，已下载到文件；长按图片也能存');
  };
  bSave.addEventListener('click', async (e) => {
    e.stopPropagation();
    bSave.disabled = true;
    try { await saveCurrent(); } finally { bSave.disabled = false; }
  });

  // 传错了、拍糊了：当场删掉，不用回总部
  bDel.addEventListener('click', async (e) => {
    e.stopPropagation();
    const it = items[idx];
    if (!it) return;
    if (!window.confirm('删掉这张照片？删了就找不回来')) return;
    bDel.disabled = true;
    try {
      await api('/api/photo/delete', { id: it.id });
      items.splice(idx, 1);
      if (typeof onDelete === 'function') onDelete(it);
      toast('照片已删');
      if (!items.length) { done(); return; }
      if (idx > items.length - 1) idx = items.length - 1;
      show(idx);
    } catch (err) {
      toast(String(err.message || err), 'bad');
    } finally {
      bDel.disabled = false;
    }
  });

  const show = async (n) => {
    idx = n;
    rot = 0; zoom = 1; panX = 0; panY = 0;
    counter.textContent = (n + 1) + ' / ' + items.length;
    prev.disabled = n <= 0;
    next.disabled = n >= items.length - 1;
    img.removeAttribute('src');
    stage.dataset.loading = 'true';
    const u = await loadPhoto(items[n].id).catch(() => null);
    stage.dataset.loading = 'false';
    if (u) img.src = u;
    view();
  };
  prev.addEventListener('click', (e) => { e.stopPropagation(); if (idx > 0) show(idx - 1); });
  next.addEventListener('click', (e) => { e.stopPropagation(); if (idx < items.length - 1) show(idx + 1); });
  bClose.addEventListener('click', (e) => { e.stopPropagation(); done(); });
  root.addEventListener('click', (e) => { if (e.target === root || e.target === box) done(); });

  const onKey = (e) => {
    if (e.key === 'Escape') { done(); return; }
    if (e.key === 'ArrowLeft' && idx > 0) show(idx - 1);
    if (e.key === 'ArrowRight' && idx < items.length - 1) show(idx + 1);
    if (e.key === '+' || e.key === '=') setZoom(zoom * 1.25);
    if (e.key === '-') setZoom(zoom / 1.25);
    if (e.key === '0') fitAll();
    if (e.key === 'r' || e.key === 'R') turn(90);
  };
  document.addEventListener('keydown', onKey);
  // Tab 不跑出弹层（背后页面此时不可操作）
  const onTab = (e) => {
    if (e.key !== 'Tab') return;
    const list2 = [...root.querySelectorAll('button:not([disabled])')];
    if (!list2.length) return;
    const first = list2[0], last = list2[list2.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  };
  root.addEventListener('keydown', onTab);
  const onResize = () => view();
  window.addEventListener('resize', onResize);

  const done = () => {
    document.removeEventListener('keydown', onKey);
    window.removeEventListener('resize', onResize);
    root.remove();
    _viewer = null;
    document.body.style.overflow = '';
  };

  if (items.length > 1) { box.appendChild(prev); box.appendChild(next); }
  box.appendChild(bar);
  box.appendChild(stage);
  box.appendChild(counter);
  box.appendChild(bClose);
  stage.appendChild(img);
  root.appendChild(box);
  document.body.appendChild(root);
  document.body.style.overflow = 'hidden';
  _viewer = root;
  show(idx);
  root.focus();
}

async function openDayPhotos(r) {
  try {
    const d = await api('/api/photos?shop_id=' + encodeURIComponent(S.shopId)
      + '&day=' + encodeURIComponent(S.day) + '&unit_id=' + encodeURIComponent(r.unit_id));
    openViewer(d.photos || [], 0, r.name, () => loadRecon());
  } catch (e) {
    toast(String(e.message || e), 'bad');
  }
}

function refreshNote() {
  // 标了码表清零的机台读数本来就会变小，不算异常
  const bad = S.entry.filter((r) => !r.reset
    && ((r.in_r !== null && r.prev_in !== null && r.in_r < r.prev_in)
      || (r.out_r !== null && r.prev_out !== null && r.out_r < r.prev_out)));
  const note = $('entryNote');
  if (!bad.length) { note.hidden = true; return; }
  note.hidden = false;
  $('noteT').textContent = '有 ' + bad.length + ' 个码表比昨天小';
  $('noteD').textContent = bad.map((r) => r.name).join('、') + '。保存后在核对里标成待确认。';
}

function shopName() {
  const s = (S.shops || []).find((x) => x.id === S.shopId);
  return s ? s.name : '';
}

function filledItems(rows) {
  return rows.filter(hasReading).map((r) => ({
    unit_id: r.unit_id, in_r: r.in_r, out_r: r.out_r,
    p_tokens: r.p_tokens, p_out: r.p_out, p_cards: r.p_cards,
  }));
}

/* 保存 = 暂存，不取宝点数据；提交 = 存完再取数（= 以前的「取数」） */
async function saveDraft(btn) {
  const items = filledItems(S.entry);
  if (!items.length) { toast('还没填读数', 'bad'); return false; }
  const old = btn.textContent;
  btn.disabled = true;
  btn.textContent = '保存中';
  try {
    const res = await api('/api/entry', { shop_id: S.shopId, day: S.day, items, mode: 'save' });
    $('saveHint').textContent = '已暂存 ' + res.saved + ' 台，还没提交';
    toast('已保存');
    return true;
  } catch (e) {
    toast(String(e.message || e), 'bad');
    return false;
  } finally {
    btn.disabled = false;
    btn.textContent = old;
    updateProgress();
  }
}

async function submitDay(btn) {
  const rows = S.entry.filter((r) => r.active !== false);
  const filled = rows.filter(hasReading);
  if (!filled.length) {
    toast('还没填读数', 'bad');
    return;
  }
  const noPic = filled.filter((r) => !(r.photos && r.photos.some((p) => !p.expired)));
  if (noPic.length) {
    const names = noPic.slice(0, 6).map((r) => baseName(r.name) || r.name).join('、');
    const more = noPic.length > 6 ? ' 等 ' + noPic.length + ' 台' : '';
    const ok = window.confirm('还有 ' + noPic.length + ' 台没拍照：\n' + names + more
      + '\n\n照片只是核对凭证，不影响提交。仍要提交吗？');
    if (!ok) return;
  }
  // 混着周期填：这次没填的机台不拦提交，但要说清楚留给下次
  const skipped = rows.filter((r) => !hasReading(r));
  if (skipped.length) {
    const names = skipped.slice(0, 6).map((r) => (baseName(r.name) || r.name)
      + (r.prev_day ? '（上次 ' + md(r.prev_day) + '）' : '（还没填过）')).join('、');
    const more = skipped.length > 6 ? ' 等 ' + skipped.length + ' 台' : '';
    const ok = window.confirm('这次只提交 ' + filled.length + ' 台，另有 ' + skipped.length
      + ' 台不填：\n' + names + more + '\n\n这些机台留到下次再填？');
    if (!ok) return;
  }
  btn.disabled = true;
  $('saveHint').textContent = '提交中';
  try {
    await api('/api/entry', { shop_id: S.shopId, day: S.day, items: filledItems(filled), mode: 'submit' });
    if (S.provider === 'manual') {
      $('saveHint').textContent = '已提交';
      toast('已提交 ' + filled.length + ' 台');
      setView('recon');
      return;
    }
    $('saveHint').textContent = '已存 ' + filled.length + ' 台，正在取数';
    await api('/api/fetch', { shop_id: S.shopId, day: S.day });
    $('saveHint').textContent = '已提交';
    toast('已提交 ' + filled.length + ' 台');
    setView('recon');
  } catch (e) {
    $('saveHint').textContent = '卡头没取到，读数已保存';
    toast('读数已保存；卡头没取到，再点一次「提交」会自动补（'
      + String(e.message || e) + '）', 'bad');
  } finally {
    btn.disabled = false;
    updateProgress();
  }
}

/* ------------------------------------------------------------ 核对 */
const TONE = {
  '正常': 'ok',                    // 绿
  '有误差': 'bad',                 // 红：两边都有数但差不为 0（2026-12-13 与返奖率对调）
  '返奖率异常': 'warn',            // 黄：返奖率出了 4%~40% 区间（是偏向，不是差错）
  '码表比昨天小': 'bad',           // 红：读数倒退，要人查
  '卡头窗口内没有数据': 'mute',     // 灰：宝点没数，不是错
  '卡头今天没有数据': 'mute',
  '卡头取数失败': 'bad',           // 红：这天取数没成功，不是没营业
  '只抄表（无卡头）': 'mute',
  '第一次填': 'warn',
  '今天还没填': 'warn',
  '区间内还没填': 'warn',
  '卡头区间内没有数据': 'mute',
};

function toneOf(text) {
  if (TONE[text]) return TONE[text];
  if (text && text.indexOf('窗口内有') === 0) return 'bad';
  if (text && text.indexOf('区间内有') === 0) return 'bad';
  if (text && text.indexOf('区间内') === 0) return 'warn';   // 区间内 N 天没填
  return '';
}


function statusTag(text) {
  const s = el('span', 'st');
  s.dataset.tone = toneOf(text);
  s.appendChild(el('span', 'st__dot'));
  s.appendChild(el('span', null, text));
  return s;
}

function hasRaw(r) {
  return r.raw_tokens != null || r.raw_cards != null || r.raw_in != null || r.raw_out != null;
}

// 核对结论条的分段：跟表格同一份口径（status + diff），不再单看「投币那一格有没有数」。
// 没有投币项的机型（投珠玩法、品牌勾了「不显示投币数」）in_r 永远是空，
// 老写法按 in_r 判「填没填」，这批机台会整片显示成「没填」（2026-12-09 修）。
function reconCounts(rows, tol) {
  const c = { ok: 0, bad: 0, miss: 0, na: 0 };
  (rows || []).forEach((r) => {
    if (r.status === '今天还没填' || r.status === '区间内还没填') { c.miss += 1; return; }
    if (r.status === '有误差' || r.status === '返奖率异常') { c.bad += 1; return; }
    if (r.status === '正常' && r.diff !== null && r.diff !== undefined) { c.ok += 1; return; }
    // 填了但比不了：卡头没取到数、第一次填、没有投币项、只抄表
    c.na += 1;
  });
  return c;
}

async function loadRecon() {
  try {
    const rg = rangeOf();
    const d = rg
      ? await api(`/api/recon/span?shop_id=${encodeURIComponent(S.shopId)}`
        + `&from=${encodeURIComponent(rg.from)}&to=${encodeURIComponent(rg.to)}`
        + `&kind=${S.kind}`)
      : await api(`/api/recon?shop_id=${encodeURIComponent(S.shopId)}&day=${S.day}&kind=${S.kind}`);
    // 纯手工店没有卡头，核对接口只给增量（第一次填全是空）：补一份当天填的累计读数
    if (S.provider === 'manual' && !rg) {
      try {
        const e = await api(`/api/entry?shop_id=${encodeURIComponent(S.shopId)}&day=${S.day}&kind=${S.kind}`);
        const byId = {};
        (e.rows || []).forEach((x) => { byId[x.unit_id] = x; });
        (d.rows || []).forEach((r) => {
          const x = byId[r.unit_id];
          if (!x) return;
          r.raw_in = x.in_r; r.raw_out = x.out_r;
          r.raw_tokens = x.p_tokens; r.raw_cards = x.p_cards;
          if (hasRaw(r) && (r.status === '第一次填' || r.status === '今天还没填')) {
            r.status = '只抄表（无卡头）';
          }
        });
      } catch (err) { /* 没读到就算了 */ }
    }
    S.recon = d;
    renderRecon();
  } catch (e) {
    toast(String(e.message || e), 'bad');
  }
}

async function crossdayFix() {
  const btn = $('btnCrossday');
  const ok = await UI.confirm({
    title: '按跨天营业日重取？',
    body: '按 ' + S.day + ' 06:00 ~ 次日 05:59:59 重取这一天的卡头数据；'
      + '码表读数不动，只重算卡头收币。',
    okText: '修正',
  });
  if (!ok) return;
  const old = btn.textContent;
  btn.disabled = true;
  btn.textContent = '修正中…';
  try {
    const d = await api('/api/recon/crossday',
      { shop_id: S.shopId, day: S.day, kind: S.kind });
    toast('已按跨天修正：' + ((d.fetch && d.fetch.rows) || 0) + ' 个卡头');
    await loadRecon();
  } catch (e) {
    toast(String(e.message || e), 'bad');
  } finally {
    btn.disabled = false;
    btn.textContent = old;
  }
}

function renderRecon() {
  const d = S.recon;
  // 手机只填数据，不给导出入口
  if ($('btnExport')) $('btnExport').hidden = isPhone();
  if ($('btnCrossday')) {
    // 跨天修正只给「一天一填」的日子：周填的卡头是整段合计，单天重取会把合计拆坏
    $('btnCrossday').hidden = isPhone()
      || (S.provider || 'baodian') !== 'baodian'
      || !!(d && d.crossday_ok === false);
  }
  if (!d) return;
  const s = d.summary || {};
  const span = !!d.span;
  const UNFILLED = span ? '区间内还没填' : '今天还没填';
  const manual = S.provider === 'manual';
  const rawN = manual ? (d.rows || []).filter(hasRaw).length : 0;
  $('reconLede').textContent = dayLabel(d) + ' · '
    + (manual ? '只抄表，不做对比'
      : (S.kind === 'pachinko' ? '卡头投币 对比 码表投币' : '卡头收币 减 码表收币'))
    + (span ? '（区间合计）' : '');
  if (span && s && d.rows && d.rows.some((r) => (r.win_from || '') < d.from)) {
    // 周填那一笔跨到区间外了：说清实际覆盖到哪天，别让人以为正好是自然日
    $('reconLede').textContent += ' · 含跨天填报整段计入';
  }
  if ($('fDiffK')) $('fDiffK').textContent = span ? '区间误差合计 · 可核对行' : '误差合计 · 可核对行';
  $('fDiff').textContent = fmt1(s.diff_ok);
  $('fDiff').dataset.tone = Math.abs(s.diff_ok) >= 1000 ? 'bad' : '';
  // 结论条和「台可核对」用同一份计数：都按页面上的 status 来，不再另判一套「填没填」
  const cnt = reconCounts(d.rows, diffTol());
  // 「可核对 / 没法比」分开写：没有投币项的机台填了也谈不上可比，别让「0 台可核对」看着像没数据
  const metaBits = [];
  if (cnt.ok + cnt.bad) metaBits.push(`${cnt.ok + cnt.bad} 台可核对`);
  if (cnt.na) metaBits.push(`${cnt.na} 台没法比`);
  metaBits.push(`含异常合计 ${fmt1(s.diff_all)}`);
  metaBits.push(`误差超千 ${s.big} 台`);
  if (cnt.miss) metaBits.push(`未填 ${cnt.miss} 台`);
  if (s.fetch_failed) metaBits.push(`${s.fetch_failed} 台卡头没取到`);
  $('fMeta').textContent = manual
    ? `${rawN} 台已填 · 共 ${d.rows.length} 台 · 只抄表，不计算误差`
    : metaBits.join(' · ');

  // 返奖率：全店一个数（100% − 下票合计÷上币合计），只在推币机出现
  const payWrap = $('fPayWrap');
  if (payWrap) {
    const pv = s.payout;
    const has = pv !== null && pv !== undefined;
    payWrap.hidden = S.kind === 'pachinko';
    if (!payWrap.hidden) {
      const bad = has && payoutBad(pv);
      const badN = s.payout_bad || 0;      // 单台超区间的台数：全店正常不代表每台都正常
      const [lo, hi] = payoutBand();
      $('fPay').textContent = has ? (pv * 100).toFixed(1) + '%' : '-';
      $('fPay').dataset.tone = bad ? 'bad' : '';
      $('fPayMeta').textContent = !has ? ''
        : (bad ? '不正常' : (badN ? badN + ' 台异常' : '正常'));
      $('fPayMeta').dataset.tone = (bad || badN) ? 'bad' : '';
      $('fPayMeta').title = '正常区间 ' + (lo * 100).toFixed(0) + '%~' + (hi * 100).toFixed(0) + '%';
    }
  }

  // 隔几天才填的店：每行算到哪一天不一样，要说清楚（区间合计时每行都是同一个区间，不用重复）
  if (!span && (d.rows || []).some((r) => (r.win_days || 1) > 1)) {
    $('reconLede').textContent += ' · 每行按各自区间';
  }

  // 结论条：一致 / 有误差 / 没填 / 不可比 四段（口径见 reconCounts）
  (function () {
    var seg = { ok: cnt.ok, bad: cnt.bad, warn: cnt.miss, na: cnt.na };
    var tot = seg.ok + seg.bad + seg.warn + seg.na || 1;
    var bar = $('reconBar');
    if (bar) {
      ['ok', 'bad', 'warn', 'na'].forEach(function (k) {
        var i = bar.querySelector('[data-t="' + k + '"]');
        if (i) i.style.width = (seg[k] / tot * 100) + '%';
      });
    }
    [['nOk', seg.ok], ['nBad', seg.bad], ['nWarn', seg.warn], ['nNa', seg.na]]
      .forEach(function (x) {
        var n = $(x[0]); if (n) n.textContent = String(x[1]);
      });
    // 没有「不可比」的行就不摆这一段，别让图例多出一个 0
    var na = document.querySelector('#reconLegend [data-t="na"]');
    if (na) na.hidden = !seg.na;
  })();

  const pach = S.kind === 'pachinko';
  // 空壳机台（没卡头也没读数）不进核对表——历史拆分留下的残骸
  d.rows = d.rows.filter((r) => (r.comms || []).length || r.in_r !== null || r.out_r !== null
    || r.meter !== null || hasRaw(r) || manual);
  // 分组键：多卡头弹珠机按机台（一台机一组），只有 1 个卡头的弹珠机按品牌，推币机按机台
  const baseOf = (r) => baseName(r.name) || r.name;
  const size = {};
  d.rows.forEach((r) => { const b = baseOf(r); size[b] = (size[b] || 0) + 1; });
  const isMulti = (r) => pach && (size[baseOf(r)] > 1 || (r.comms || []).length > 1);
  const keyOf = (r) => (isMulti(r) ? 'A\t' + baseOf(r)
    : (pach ? 'B\t' + (r.brand || '未分品牌') : 'K\t' + baseOf(r)));
  d.rows.sort((a, b) => String(keyOf(a)).localeCompare(String(keyOf(b)), 'zh-Hans')
    || pNum((a.poss || [])[0]) - pNum((b.poss || [])[0])
    || String(a.name).localeCompare(String(b.name), 'zh-Hans'));
  document.querySelectorAll('#reconKind .seg__b').forEach((b) => {
    b.setAttribute('aria-selected', b.dataset.kind === S.kind ? 'true' : 'false');
  });

  const head = $('reconHead');
  head.innerHTML = '';
  const hr = el('tr');
  const cols = reconColumns(d.rows, pach);
  cols.forEach((c) => {
    const th = el('th', c.cls, c.label);
    th.scope = 'col';
    if (c.hint) th.title = c.hint;
    hr.appendChild(th);
  });
  head.appendChild(hr);

  // 一台机一组：组头写机台名（单卡头弹珠机写品牌），组里一行一个卡头；合并的只有一行
  // 同一个卡头在组里只留一行：优先保留有照片 / 有读数 / 有宝点数的那行（拆分合并留下的空壳会被挤掉）
  const weight = (r) => ((r.photos || 0) ? 4 : 0)
    + ((r.in_r !== null && r.in_r !== undefined) || (r.out_r !== null && r.out_r !== undefined) ? 2 : 0)
    + (r.meter !== null && r.meter !== undefined ? 1 : 0);
  {
    const groups = new Map();
    d.rows.forEach((r) => {
      const k = keyOf(r);
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(r);
    });
    const out = [];
    groups.forEach((list) => {
      list.sort((a, b) => weight(b) - weight(a)
        || pNum((a.poss || [])[0]) - pNum((b.poss || [])[0]));
      const seen = new Set();
      list.forEach((r) => {
        const cs = (r.comms || []).map(String);
        if (cs.length && cs.every((c) => seen.has(c))) return;   // 这个卡头已经有更完整的一行
        cs.forEach((c) => seen.add(c));
        out.push(r);
      });
    });
    d.rows = out;
  }
  const counts = {};
  d.rows.forEach((r) => {
    const k = keyOf(r);
    counts[k] = (counts[k] || 0) + (pach ? 1 : ((r.comms || []).length || 1));
  });
  // 共用码表：这台机只抄一份数、几个卡头喂一块表，组头挂个标（和设置页一致）
  const sharedGroup = new Set();
  d.rows.forEach((r) => {
    if (r.shared && (r.comms || []).length > 1 && counts[keyOf(r)] === (r.comms || []).length) {
      sharedGroup.add(keyOf(r));
    }
  });
  // 区间里有几天没取到数：不出数、不参与合计，状态直接写清楚（下次提交会自动补）
  d.rows.forEach((r) => {
    if (r.win_missing > 0) {
      r._gap = r.win_missing;
      r.up = null;
      r.head = null;
      r.diff = null;
      r.status = '缺数';
    }
  });

  // 本次填了 / 没填分开看：没填不等于漏填，周填月填的会显示上次哪天
  const emptyRows = d.rows.filter((r) => r.status === UNFILLED);
  const filledRows = d.rows.filter((r) => r.status !== UNFILLED);
  // 默认看「本次已填」，但一次都没填时直接展示未填，否则整页空着像坏了
  let f = S.reconFilter || 'filled';
  if (f === 'filled' && !filledRows.length && emptyRows.length) f = 'empty';
  const nF = $('nFilled'), nE = $('nEmpty'), nA = $('nAll');
  if (nF) nF.textContent = filledRows.length;
  if (nE) nE.textContent = emptyRows.length;
  if (nA) nA.textContent = d.rows.length;
  // 手机上标签用短名，否则「本次已填 + 数字」会被挤成两行
  const segName = { filled: '已填', empty: '未填', all: '全部' };
  const segLong = { filled: span ? '区间已填' : '本次已填', empty: '未填', all: '全部' };
  document.querySelectorAll('#reconFilter .seg__b').forEach((b) => {
    b.setAttribute('aria-selected', b.dataset.f === f ? 'true' : 'false');
    const txt = isPhone() ? segName[b.dataset.f] : segLong[b.dataset.f];
    if (txt && b.firstChild && b.firstChild.nodeType === 3) {
      b.firstChild.nodeValue = txt + ' ';
    }
  });

  const body = $('reconBody');
  body.innerHTML = '';

  const paint = (list) => {
    S._painted = list;
    let lastGroup = null;
    list.forEach((r) => {
    const g = keyOf(r);
    if (g !== lastGroup) {
      const gtr = el('tr', 'recon-group');
      const gtd = el('td');
      gtd.colSpan = Math.max(1, cols.length);
      if (isMulti(r)) {
        gtd.appendChild(el('span', 'recon-group__name', baseOf(r)));
        if (r.brand) gtd.appendChild(el('span', 'recon-group__tag machine__tag', r.brand));
        gtd.appendChild(el('span', 'recon-group__n', counts[g] + ' 个卡头'));
      } else if (pach) {
        gtd.appendChild(el('span', 'recon-group__name', r.brand || '未分品牌'));
        gtd.appendChild(el('span', 'recon-group__n', counts[g] + ' 台'));
      } else {
        gtd.appendChild(el('span', 'recon-group__name', baseOf(r)));
        gtd.appendChild(el('span', 'recon-group__n', counts[g] + ' 个卡头'));
      }
      if (sharedGroup.has(g)) {
        gtd.appendChild(el('span', 'recon-group__tag machine__tag machine__tag--shared', '共用码表'));
      }
      gtr.appendChild(gtd);
      body.appendChild(gtr);
      lastGroup = g;
    }

    const tr = el('tr');
    tr.__row = r;                     // 只有真正的数据行才有，分段标题行没有
    tr.dataset.uid = String(r.unit_id);
    // 今天还没填的行：手机上只留「机台 + 状态」，四行破折号不占地方
    tr.dataset.empty = r.status === UNFILLED ? 'true' : 'false';
    S._rowByUid = S._rowByUid || {};
    S._rowByUid[String(r.unit_id)] = r;
    cols.forEach((c) => {
      if (c.key === 'name') {
        const tdName = el('td', 'name');
        // 组头已经有名字了，卡上写「P位：通讯ID」（合并的写 P1–P4）
        // 多卡头的组里机台名已经在组头，卡上不再重复
        if (pach && !isMulti(r)) tdName.appendChild(el('span', 'tbl__mach', baseName(r.name) + ' '));
        const ps = (r.poss || []).filter(Boolean);
        const one = ps.length === 1;
        const nm2 = /^(.*?)\s+(\d{5,})$/.exec(r.name || '');
        const comms = (r.comms || []);
        tdName.appendChild(el('span', 'tbl__pos',
          one ? ps[0] : (posLabel(r) || '')));
        const cid = one ? (comms[0] || (nm2 ? nm2[2] : '')) : '';
        if (cid) tdName.appendChild(el('span', 'tbl__comm', '：' + cid));
        if (!ps.length && !cid) {
          tdName.textContent = baseName(r.name) || r.name;
        }
        if (span) {
          // 区间合计：只在「这台机有几天没填」时提一句，每行都写一遍区间反而更乱
          const cover = r.days_covered;
          const total = r.win_days || 1;
          if (cover !== null && cover !== undefined && cover < total) {
            tdName.appendChild(el('span', 'recon-win recon-win--mute',
              '覆盖 ' + cover + ' / ' + total + ' 天'));
          }
        } else if (r.win_days && r.win_days > 1) {
          tdName.appendChild(el('span', 'recon-win',
            '区间 ' + md(r.win_from) + '~' + md(d.day) + '（' + r.win_days + ' 天）'));
        }
        if (r._gap) {
          tdName.appendChild(el('span', 'recon-win recon-win--bad',
            '窗口内 ' + r._gap + ' 天没取到数'));
        }
        // 没填的机台：把上次哪天填的写出来，周填/月填的一看就知道不是漏
        if (r.status === UNFILLED) {
          tdName.appendChild(el('span', 'recon-win recon-win--mute',
            r.last_fill ? '上次 ' + md(r.last_fill) + '（' + r.last_days + ' 天前）' : '还没填过'));
        }
        // 照片：有就点开看，没有就提示（核对页也能翻这一天的照片）
        const n = r.photos || 0;
        const ex = !!r.photos_expired;
        const chip = el('button', 'pic-chip', n ? (ex ? '照片已过期' : ('照片 ' + n)) : '无照片');
        chip.type = 'button';
        chip.dataset.has = n && !ex ? 'true' : 'false';
        if (span && n && !ex) {
          // 区间下照片是整段张数，点开先看这台的逐日表，再从那天翻照片
          chip.addEventListener('click', () => toggleReconDetail(tr));
        } else if (n && !ex) {
          chip.addEventListener('click', () => openDayPhotos(r));
        } else {
          chip.disabled = true;
        }
        tdName.appendChild(chip);
        tr.appendChild(tdName);
        return;
      }
      if (c.key === 'status') {
        const st = el('td');
        // 状态和「看明细」放一个 flex 里，按钮贴这一列的右边：各行的按钮就对齐了
        const wrap = el('div', 'st-wrap');
        wrap.appendChild(statusTag(r.status));
        // 码表倍数不是 1 的机台，行尾标一下，免得下次又有人问为什么对得上
        const mf = Number(r.meter_factor || 1);
        if (mf && mf !== 1) {
          const tag = el('span', 'mfTag');
          tag.textContent = mf >= 1 ? '×' + mf : '÷' + Math.round(1 / mf);
          tag.title = '码表读数 × ' + mf + ' = 币';
          wrap.appendChild(tag);
        }
        // 看明细：展开这台机这一段的每一笔（上币/下分/卡头/码表/误差）
        const det = el('button', 'rowbtn recon-det', '看明细');
        det.type = 'button';
        det.setAttribute('aria-expanded', 'false');
        wrap.appendChild(det);
        st.appendChild(wrap);
        tr.appendChild(st);
        return;
      }
      if (c.key === 'reason') {
        tr.appendChild(reasonCell(r));
        return;
      }
      const v = c.text(r);
      const td = el('td', c.cls);
      if (v === null || v === undefined) {
        td.textContent = '-';
      } else if (c.raw) {
        td.textContent = String(v);
      } else if (c.cls && c.cls.split(' ').indexOf('num') >= 0) {
        td.textContent = nf.format(v);
      } else {
        td.textContent = String(v);
      }
      // 列可以自带 tone：误差用红（bad），返奖率只是偏向、用黄（warn）
      if (c.bad && c.bad(r)) td.dataset.tone = c.tone || 'bad';
      if (c.flag && c.bad && c.bad(r)) td.appendChild(el('span', 'tbl__flag', c.flag));
      if (c.title) td.title = c.title(r);
      tr.appendChild(td);
    });
    // 手机上每行变卡片，用 data-label 显示列名；data-k 给手机布局定位用
    [...tr.children].forEach((td, i) => {
      if (cols[i]) {
        td.dataset.label = cols[i].label;
        td.dataset.k = cols[i].key;
      }
    });
      body.appendChild(tr);
    });
  };

  if (f !== 'empty') paint(filledRows);
  if (f !== 'filled' && emptyRows.length) {
    const sep = el('tr', 'recon-sep');
    const std = el('td');
    std.colSpan = Math.max(1, cols.length);
    std.textContent = '未填 · ' + emptyRows.length + ' 台';
    sep.appendChild(std);
    body.appendChild(sep);
    paint(emptyRows);
  }
  const shown = (f === 'empty' ? 0 : filledRows.length)
    + (f === 'filled' ? 0 : emptyRows.length);
  $('reconEmpty').hidden = shown > 0;
  if (!shown) {
    const t = $('reconEmpty').querySelector('.empty__t');
    const dsc = $('reconEmpty').querySelector('.empty__d');
    // 这家店压根没有这一类机台：别说「还没填」，会让人以为漏抄了
    const noKind = !(S.units || []).some((u) => (u.kind || 'pusher') === S.kind);
    if (t) {
      t.textContent = noKind ? ('这家店没有' + (S.kind === 'pachinko' ? '弹珠机' : '推币机'))
        : (f === 'filled' ? '这次还没有填的机台'
          : (f === 'empty' ? '没有未填的机台'
            : (span ? '这段时间还没有核对结果' : '这一天还没有核对结果')));
    }
    if (dsc) dsc.hidden = noKind;
  }
}

// P 位：连着的一组写成 P1–P4，其它情况用斜杠拼
function posLabel(r) {
  const arr = (r.poss || []).filter(Boolean);
  if (!arr.length) return null;
  const m = arr.map((x) => /^P(\d+)$/.exec(String(x).trim()));
  if (m.every(Boolean)) {
    const ns = m.map((x) => Number(x[1])).sort((a, b) => a - b);
    const seq = ns.every((n, i) => i === 0 || n === ns[i - 1] + 1);
    if (seq && ns.length > 1) return 'P' + ns[0] + '–P' + ns[ns.length - 1];
    if (seq) return 'P' + ns[0];
  }
  return arr.join(' / ');
}

// 核对表的列定义：页面和导出共用这一份，避免两边各写一套导致文件对不上页面
// mode='page' 页面（推币机只留 卡头收币/码表收币/误差/状态/原因）
// mode='file' 导出（多带 卡头ID 和 上/下币，明细能复盘）
function reconColumns(rows, pach, mode = 'page') {
  const file = mode === 'file';
  const uni = {};
  (rows || []).forEach((r) => (r.fields || []).forEach((f) => { uni[f] = 1; }));
  const hasF = (k) => !!uni[k];
  const num = (v) => (v === null || v === undefined || v === '' ? null : Math.round(v));
  // 比率列自己带 %，不再走 nf.format（那会把 "8.3%" 当数字）
  const pct = (v) => (v === null || v === undefined ? null : (v * 100).toFixed(1) + '%');
  const pm = (r) => r.p || {};
  const cols = [
    {
      key: 'name', label: '机台',
      // 导出的机台名不带尾部通讯ID（卡头ID 单独一列）；页面沿用 名字+ID 的写法
      text: file
        ? (r) => String(r.name || '').replace(/\s+\d{5,}$/, '')
        : (r) => r.name,
    },
  ];
  if (file) {
    cols.push({
      key: 'comms', label: '卡头ID', cls: 'comm',
      text: (r) => ((r.comms && r.comms.length) ? r.comms.join(' / ') : null),
    });
    cols.push({ key: 'poss', label: '卡头P位', cls: 'comm', text: posLabel });
    // 周填/隔几天填：这一行算的是哪一段，导出时标出来，不然没法复盘
    cols.push({
      key: 'win_from', label: '起始日', cls: 'comm', raw: true,
      text: (r) => ((r.win_days || 1) > 1 ? (r.win_from || '') : null),
    });
    cols.push({
      key: 'win_days', label: '天数', cls: 'num', raw: true,
      text: (r) => (r.win_days || 1),
    });
  }
  // 页面上的 P 位写在机台格子里（P2：733670），不再单占一列
  if (pach) {
    // 码表投币：只有玩法里真有投币的品牌才出这一列（勾了「不显示投币数」的不出）
    if (hasF('in_r')) {
      cols.push({ key: 'meter_in', label: '码表投币', cls: 'num', text: (r) => num(r.meter_in) });
    }
    // 卡头投币：机器上没有投币框，卡头照样记着上了多少币，这一列不能跟着砍掉
    if (hasF('in_r') || (rows || []).some((r) => num(r.up) !== null)) {
      cols.push({ key: 'up', label: '卡头投币', cls: 'num', text: (r) => num(r.up) });
    }
    if (hasF('p_tokens')) {
      cols.push({ key: 'tokens', label: '码表投珠', cls: 'num', text: (r) => num(r.raw_tokens != null ? r.raw_tokens : pm(r).tokens) });
    }
    // 中奖出珠：含首出珠的机器 = 总出珠 − 投币×一币几珠；只计中奖的机器 = 总出珠
    if (hasF('p_out')) {
      cols.push({ key: 'win', label: '中奖出珠', cls: 'num', text: (r) => num(pm(r).win) });
    }
    // 返珠率 = 中奖出珠 ÷ 码表投珠；没有投珠（老四字段外的玩法）就不出这一列
    if (hasF('p_tokens') && hasF('p_out')) {
      cols.push({
        key: 'return_rate', label: '返珠率', cls: 'num', raw: true,
        text: (r) => pct(pm(r).rate),
      });
    }
    if (hasF('p_cards')) {
      cols.push({ key: 'cards', label: '码表出卡', cls: 'num', text: (r) => num(r.raw_cards != null ? r.raw_cards : pm(r).cards) });
    }
    // 没有投币数的机台（投珠出珠玩法 / 品牌不显示投币）：收币误差不适用，整列不出现
    if ((rows || []).some((r) => r.meter != null || r.meter_in != null)) {
      cols.push({
        key: 'diff', label: '收币误差', cls: 'num lead', text: (r) => num(r.diff),
        bad: (r) => r.diff !== null && Math.abs(r.diff) >= diffTol(),
      });
    }
    if (hasF('p_cards') && hasF('p_out')) {
      cols.push({
        key: 'card_rate', label: '出卡率', cls: 'num', raw: true,
        text: (r) => pct(pm(r).card_rate),
        bad: (r) => pm(r).card_rate !== null && pm(r).card_rate > 1,
      });
      cols.push({
        key: 'cost_rate', label: '成本率', cls: 'num', raw: true,
        text: (r) => pct(pm(r).cost_rate),
      });
    }
  } else {
    if (file) {
      cols.push({ key: 'up', label: '卡头上币', cls: 'num', text: (r) => num(r.up) });
      cols.push({ key: 'down', label: '卡头下币', cls: 'num', text: (r) => num(r.down) });
      // 三路下分明细：蓝票/红票是原始张数，币是原始数量；合计在「卡头下币」
      cols.push({ key: 'down_blue', label: '蓝票', cls: 'num', text: (r) => num(r.down_blue) });
      cols.push({ key: 'down_red', label: '红票', cls: 'num', text: (r) => num(r.down_red) });
      cols.push({ key: 'down_coin', label: '币', cls: 'num', text: (r) => num(r.down_coin) });
    }
    cols.push({ key: 'head', label: '卡头收币', cls: 'num', text: (r) => num(r.head) });
    if (file) {
      cols.push({ key: 'meter_in', label: '码表上币', cls: 'num', text: (r) => num(r.meter_in) });
      cols.push({ key: 'meter_out', label: '码表下币', cls: 'num', text: (r) => num(r.meter_out) });
    }
    cols.push({ key: 'meter', label: '码表收币', cls: 'num', text: (r) => num(r.meter) });
    cols.push({
      key: 'diff', label: '误差', cls: 'num lead', text: (r) => num(r.diff),
      bad: (r) => r.diff !== null && Math.abs(r.diff) >= diffTol(),
    });
    // 返奖率 = 100% − 下票折币÷上币；负数是出奖超过投币。低于 4% 或高于 40% 标「不正常」
    cols.push({
      key: 'payout', label: '返奖率', cls: 'num', raw: true, tone: 'warn',
      hint: '100% − 下票折币÷上币（负数为出奖超过投币）',
      text: (r) => pct(r.payout),
      bad: (r) => payoutBad(r.payout),
      title: (r) => '返奖率 ' + pct(r.payout) + '，正常区间 '
        + (payoutBand()[0] * 100).toFixed(0) + '%~' + (payoutBand()[1] * 100).toFixed(0) + '%',
    });
  }
  cols.push({ key: 'status', label: '状态', text: (r) => r.status });
  // 原因列只在真有人要填/已填时出现：全是「正常」时它整列空着，白占一大块
  const needReason = (rows || []).some((r) => r.reason
    || (r.diff !== null && r.diff !== undefined && Math.abs(r.diff) >= diffTol()));
  if (needReason) {
    cols.push({
      key: 'reason', label: '原因', cls: 'reason',
      text: (r) => [r.reason, r.reason_note].filter(Boolean).join(' ') || null,
    });
  }
  return cols;
}

// 「码表清零 / 换码表」这两个原因会改变当天的算法：码表取今天读数，不减上次。
// 与 server.py 的 RESET_REASONS 保持一致。
const RESET_REASONS = ['码表清零', '换码表'];
const REASONS = ['码表清零', '换码表', '机器故障没走系统', '未下完分断电',
  '人为抄错已改', '其他'];

function reasonCell(r) {
  const td = el('td', 'reason');
  const hasDiff = r.diff !== null && r.diff !== undefined && Math.abs(r.diff) >= diffTol();
  if (r.reason) {
    const b = el('button', 'reason__chip', r.reason);
    b.type = 'button';
    b.addEventListener('click', () => reasonDialog(r));
    td.appendChild(b);
    if (r.reason_note) {
      td.appendChild(document.createTextNode(' '));
      td.appendChild(el('span', 'reason__note', r.reason_note));
    }
  } else if (hasDiff) {
    const b = el('button', 'reason__add', '填原因');
    b.type = 'button';
    b.addEventListener('click', () => reasonDialog(r));
    td.appendChild(b);
  }
  return td;
}

function reasonDialog(r) {
  const scrim = el('div', 'scrim');
  const dlg = el('div', 'dlg');
  dlg.setAttribute('role', 'dialog');
  dlg.setAttribute('aria-modal', 'true');
  dlg.appendChild(el('h2', 'dlg__t', r.name));
  const sub = el('p', 'dlg__d');
  sub.textContent = '误差 ' + fmt(r.diff) + '，说明一下原因';
  dlg.appendChild(sub);

  const hint = el('p', 'dlg__hint');
  hint.hidden = true;
  const paintHint = () => {
    hint.hidden = RESET_REASONS.indexOf(picked) < 0;
    hint.textContent = '码表从 0 重新计：这一天按今天的读数算，不减上次。';
  };

  const list = el('div', 'reason-list');
  let picked = r.reason || '';
  // 老数据里存的原因（如「换码表或归零重计」）已不在选项里，但在改这行时得能保留
  const opts = REASONS.slice();
  if (picked && opts.indexOf(picked) < 0) opts.unshift(picked);
  const btns = [];
  opts.forEach((txt) => {
    const b = el('button', 'reason-opt', txt);
    b.type = 'button';
    b.setAttribute('aria-pressed', txt === picked ? 'true' : 'false');
    b.addEventListener('click', () => {
      picked = txt;
      btns.forEach((x) => x.setAttribute('aria-pressed', x === b ? 'true' : 'false'));
      paintHint();
      note.focus();
    });
    btns.push(b);
    list.appendChild(b);
  });
  dlg.appendChild(list);
  dlg.appendChild(hint);
  paintHint();

  const lab = el('label', 'reason-label', '补充说明（可选，不填也行）');
  const note = el('input', 'input');
  note.type = 'text';
  note.placeholder = '比如：换了 3 号码表';
  note.value = r.reason_note || '';
  lab.setAttribute('for', 'reasonNote');
  note.id = 'reasonNote';
  dlg.appendChild(lab);
  dlg.appendChild(note);

  const acts = el('div', 'dlg__acts');
  const cancel = el('button', 'btn btn--quiet', '取消');
  cancel.type = 'button';
  const closeAll = () => {
    untrackDlg(closeAll);
    scrim.remove();
  };
  cancel.addEventListener('click', closeAll);
  const save = el('button', 'btn btn--primary', '保存');
  save.type = 'button';
  save.addEventListener('click', async () => {
    if (!picked) { toast('先选一个原因', 'bad'); return; }
    save.disabled = true;
    try {
      await api('/api/recon/note', {
        shop_id: S.shopId, day: S.day, unit_id: r.unit_id,
        reason: picked, note: note.value.trim(),
      });
      r.reason = picked;
      r.reason_note = note.value.trim();
      untrackDlg(closeAll);
      scrim.remove();
      // 选「码表清零/换码表」会改变这一天的算法，必须重新取数，不能只重画旧结果
      await loadRecon();
      toast('已记录');
    } catch (e) {
      toast(String(e.message || e), 'bad');
      save.disabled = false;
    }
  });
  acts.appendChild(cancel);
  acts.appendChild(save);
  dlg.appendChild(acts);
  scrim.appendChild(dlg);
  document.body.appendChild(scrim);
  trackDlg(closeAll);
  save.focus();
}

function exportDialog() {
  const scrim = el('div', 'scrim');
  const dlg = el('div', 'dlg');
  dlg.setAttribute('role', 'dialog');
  dlg.setAttribute('aria-modal', 'true');
  dlg.appendChild(el('h2', 'dlg__t', '导出核对表'));
  dlg.appendChild(el('p', 'dlg__d', '选一个区间，导出这期间每天的核对结果'));

  const row = el('div', 'exp-row');
  row.appendChild(el('span', 'exp-label', '区间'));
  const wrap = el('div', 'pick');
  const btn = el('button', 'pick__btn');
  btn.type = 'button';
  btn.setAttribute('aria-haspopup', 'dialog');
  btn.setAttribute('aria-expanded', 'false');
  const valEl = el('span', 'pick__val mono');
  btn.appendChild(valEl);
  wrap.appendChild(btn);
  row.appendChild(wrap);
  dlg.appendChild(row);

  const pops = [];
  const pop = el('div', 'dp__pop');
  pop.hidden = true;
  pop.style.position = 'fixed';
  pop.style.zIndex = '80';
  document.body.appendChild(pop);
  btn.addEventListener('click', () => {
    const r = btn.getBoundingClientRect();
    const w = 300;
    pop.style.top = Math.round(r.bottom + 4) + 'px';
    pop.style.left = Math.round(Math.min(r.left, window.innerWidth - w - 8)) + 'px';
  });

  let range = { from: S.day, to: S.day };
  const rp = UI.dateRangePicker({
    btn, pop, valueEl: valEl, from: S.day, to: S.day, max: S.editDay,
    onChange: (a, b) => { range = { from: a, to: b }; },
  });
  pops.push(pop);

  const acts = el('div', 'dlg__acts');
  const cancel = el('button', 'btn btn--quiet', '取消');
  cancel.type = 'button';
  const closeAll = () => {
    untrackDlg(closeAll);
    pops.forEach((p) => p.remove());
    scrim.remove();
  };
  cancel.addEventListener('click', closeAll);
  const go = el('button', 'btn btn--primary', '导出');
  go.type = 'button';
  go.addEventListener('click', async () => {
    go.disabled = true;
    go.textContent = '生成中';
    try {
      await doExport(range.from, range.to);
      closeAll();
    } catch (e) {
      toast(String(e.message || e), 'bad');
      go.disabled = false;
      go.textContent = '导出';
    }
  });
  acts.appendChild(cancel);
  acts.appendChild(go);
  dlg.appendChild(acts);
  scrim.appendChild(dlg);
  document.body.appendChild(scrim);
  go.focus();
}

async function doExport(fromDay, toDay) {
  const pach = S.kind === 'pachinko';
  const d = await api('/api/recon/range?shop_id=' + encodeURIComponent(S.shopId)
    + '&kind=' + encodeURIComponent(S.kind)
    + '&from=' + encodeURIComponent(fromDay) + '&to=' + encodeURIComponent(toDay));
  if (!d.rows.length) throw new Error('这段时间没有数据');

  const text = buildReconCsv(d, pach);
  const shop = (S.shops.find((x) => x.id === S.shopId) || {}).name || '门店';
  const blob = new Blob(['\ufeff' + text], { type: 'text/csv;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = '核对_' + shop + '_' + d.from + '_' + d.to + (pach ? '_弹珠机' : '_推币机') + '.csv';
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  toast('已导出 ' + d.rows.length + ' 行');
}

// 导出内容用核对页同一份列定义（导出模式多带卡头ID 与上/下币），列名和取整不会两边走样
function buildReconCsv(d, pach) {
  const cols = reconColumns(d.rows, pach, 'file');
  const head = ['日期'].concat(cols.map((c) => c.label));
  const cell = (v) => {
    if (v === null || v === undefined) return '';
    const t = String(v);
    return /[",\n\r]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t;
  };
  const lines = [head.map(cell).join(',')];
  d.rows.forEach((r) => {
    const row = [r.day];
    cols.forEach((c) => {
      const v = c.text(r);
      row.push(v === null || v === undefined ? '' : v);
    });
    lines.push(row.map(cell).join(','));
  });
  return lines.join('\r\n');
}

/* ------------------------------------------------------------ 全链 */
async function loadOverview() {
  const paint = (d, dy) => {
    const rows = d.rows || [];
    const yMap = {};
    ((dy && dy.rows) || []).forEach((r) => { yMap[r.shop_id] = r; });

    // 指标条
    // 已填报 = 这家店今天填过数（不是「可核对」：宝点没取到卡头也算填了）
    const filled = rows.filter((r) => (r.filled || 0) > 0).length;
    const bad = rows.filter((r) => Math.abs(r.diff_ok || 0) >= 500).length;
    const miss = rows.filter((r) => (r.unfilled || 0) > 0).length;
    const unfilledUnits = rows.reduce((t, r) => t + (r.unfilled || 0), 0);
    const sum = rows.reduce((t, r) => t + (r.diff_ok || 0), 0);
    const stats = $('ovStats');
    if (stats) {
      stats.innerHTML = '';
      const mk = (k, v, tone) => {
        const c = el('div', 'ov-stat');
        c.appendChild(el('span', 'ov-stat__k', k));
        const val = el('span', 'ov-stat__v', v);
        if (tone) val.dataset.tone = tone;
        c.appendChild(val);
        stats.appendChild(c);
      };
      mk('已填报', filled + ' / ' + rows.length);
      mk('还没填完', String(miss), miss ? 'warn' : '');
      mk('有差异', String(bad), bad ? 'bad' : '');
      mk('差异合计', fmt1(sum), Math.abs(sum) >= 500 ? 'bad' : '');
    }

    $('ovTitle').textContent = '今天 ' + rows.length + ' 家店';
    $('ovLede').textContent = d.day + ' · 已填报 ' + filled + ' 家 · 还没填完 ' + miss
      + ' 家（共 ' + unfilledUnits + ' 台没填）';

    // 矩阵
    const body = $('ovBody');
    body.innerHTML = '';
    $('ovEmpty').hidden = rows.length > 0;
    const cmp = (r) => (r.ok > 0 ? r.diff_ok : null);
    const none = (r) => (r.filled || 0) === 0;   // 一台都没填
    // 填了但算不出误差：说清是哪一种，别一律写「等卡头」
    const waitWhy = (r) => {
      if (r.manual && r.manual >= (r.filled || 0)) return '只抄表';
      if (r.nocards) return '等卡头';
      if (r.back) return '读数倒退';
      if (r.first) return '第一次填';
      return '待核对';
    };
    rows.slice().sort((x, y) => Math.abs(cmp(y) || 0) - Math.abs(cmp(x) || 0)).forEach((r) => {
      const tr = el('tr');
      tr.dataset.shop = r.shop_id;
      tr.appendChild(el('td', 'name', r.shop));
      const cell = (v, isToday) => {
        const td = el('td', 'num');
        if (v === null) { td.textContent = '未填'; td.dataset.tone = 'mute'; return td; }
        td.textContent = (v > 0 ? '+' : '') + fmt1(v);
        if (Math.abs(v) >= 500) td.dataset.tone = 'bad';
        else if (v !== 0) td.dataset.tone = 'warn';
        else td.dataset.tone = 'ok';
        return td;
      };
      const tdToday = none(r) ? (() => {
        const td = el('td', 'num');
        td.textContent = '未填';
        td.dataset.tone = 'mute';
        return td;
      })() : (cmp(r) === null ? (() => {
        const td = el('td', 'num');
        td.textContent = '已填 · ' + waitWhy(r);
        td.dataset.tone = 'mute';
        return td;
      })() : cell(cmp(r), true));
      tr.appendChild(tdToday);
      const y = yMap[r.shop_id];
      tr.appendChild(cell(y && y.ok > 0 ? y.diff_ok : null));
      const td7 = el('td', 'num');
      td7.textContent = '—';
      td7.dataset.tone = 'mute';
      tr.appendChild(td7);
      const tdM = el('td', 'num');
      const missN = r.unfilled || 0;
      tdM.textContent = missN ? missN + ' 台' : '—';
      if (missN) tdM.dataset.tone = 'mute';
      tr.appendChild(tdM);
      body.appendChild(tr);
    });

    // 今天要处理
    const tasks = $('ovTasks');
    tasks.innerHTML = '';
    const list = [];
    rows.forEach((r) => {
      if (r.ok > 0 && Math.abs(r.diff_ok) >= 1) {
        list.push({ shop: r.shop, id: r.shop_id, v: r.diff_ok, kind: 'bad' });
      } else if ((r.filled || 0) > 0 && (r.unfilled || 0) > 0) {
        list.push({ shop: r.shop, id: r.shop_id, v: null, kind: 'partial',
          n: r.unfilled, filled: r.filled });
      } else if (!(r.filled > 0)) {
        list.push({ shop: r.shop, id: r.shop_id, v: null, kind: 'miss', n: r.unfilled });
      }
    });
    list.sort((x, y) => Math.abs(y.v || 1e9) - Math.abs(x.v || 1e9));
    $('ovTaskN').textContent = list.length + ' 件';
    list.forEach((t) => {
      const b = el('button', 'ov-task');
      b.type = 'button';
      b.dataset.shop = t.id;
      b.dataset.act = 'openShop';
      const dot = el('i', 'dot');
      dot.dataset.tone = t.kind === 'miss' ? 'warn' : 'bad';
      b.appendChild(dot);
      const box = el('span', 'ov-task__b');
      box.appendChild(el('span', 'ov-task__n', t.shop));
      box.appendChild(el('span', 'ov-task__d',
        t.kind === 'miss' ? (t.n || 0) + ' 台还没填'
          : t.kind === 'partial' ? '填了 ' + t.filled + ' 台，还有 ' + (t.n || 0) + ' 台没填'
            : '差异 ' + fmt1(t.v)));
      b.appendChild(box);
      const val = el('span', 'ov-task__v');
      val.textContent = t.kind === 'miss' ? '未填'
        : t.kind === 'partial' ? '未填完' : fmt1(t.v);
      val.dataset.tone = t.kind === 'bad' ? 'bad' : 'warn';
      b.appendChild(val);
      tasks.appendChild(b);
    });
    if (!list.length) {
      tasks.appendChild(el('p', 'hint', '今天没有要处理的店'));
    }
  };

  try {
    const d = await api(`/api/overview?day=${S.day}`);
    let dy = null;
    try {
      const yDay = new Date(S.day + 'T00:00:00');
      yDay.setDate(yDay.getDate() - 1);
      const ys = yDay.toISOString().slice(0, 10);
      dy = await api(`/api/overview?day=${ys}`);
    } catch (_) {}
    paint(d, dy);
  } catch (e) {
    toast(String(e.message || e), 'bad');
  }
}

/* ------------------------------------------------------------ 各店核对（总部） */
// 核对页在总部先出「各店核对」：哪家有问题、差多少，点进店再看这台那台。
const hqNeed = (r) => (r.neg || 0) + (r.pos || 0) > 0 || (r.abn || 0) > 0;
// 异常币占「正常币」的比例：正常币 = 下分折币合计 − 异常币（下分里没串卡的那部分）
const abnRatio = (abn, down) => {
  const a = Number(abn) || 0;
  const normal = (Number(down) || 0) - a;
  if (!(a > 0) || !(normal > 0)) return null;
  return a / normal;
};
const hqTodo = (r) => (r.unfilled || 0) > 0;

function hqStatus(r, span) {
  const none = span ? '这段没填' : '今天没填';
  if (!(r.filled > 0)) return { tone: 'warn', text: none, act: 'nudge' };
  if ((r.neg || 0) > 0) return { tone: 'bad', text: r.neg + ' 台有误差', act: 'open' };
  if ((r.pos || 0) > 0) return { tone: 'warn', text: r.pos + ' 台差得多', act: 'open' };
  if ((r.abn || 0) > 0) {
    const ap = abnRatio(r.abn, r.down_sum);
    return { tone: 'warn', text: '异常币 ' + (ap !== null ? (ap * 100).toFixed(1) + '%' : '—'), act: 'open' };
  }
  if ((r.unfilled || 0) > 0) return { tone: 'warn', text: r.unfilled + ' 台没填', act: 'open' };
  return { tone: 'ok', text: '全部对上', act: 'open' };
}

function setHqLoading(on, text) {
  const box = $('hqLoading');
  if (!box) return;
  box.hidden = !on;
  if (text) {
    const t = $('hqLoadingT');
    if (t) t.textContent = text;
  }
  const wrap = $('view-hq');
  if (wrap) wrap.setAttribute('aria-busy', on ? 'true' : 'false');
  const body = $('hqBody');
  const cards = $('hqCards');
  if (body) body.style.opacity = on ? '0.35' : '';
  if (cards) cards.style.opacity = on ? '0.35' : '';
}

async function loadHqList() {
  const rg = rangeOf();
  setHqLoading(true, rg
    ? '正在算 ' + rg.from.slice(5) + ' ~ ' + rg.to.slice(5) + ' 这 ' +
      ((Date.parse(rg.to) - Date.parse(rg.from)) / 86400000 + 1) + ' 天的核对结果…'
    : '正在算今天各店的核对结果…');
  try {
    const q = rg
      ? ('?from=' + encodeURIComponent(rg.from) + '&to=' + encodeURIComponent(rg.to))
      : ('?day=' + encodeURIComponent(S.day));
    const d = await api('/api/overview' + q);
    paintHq(d);
  } catch (e) {
    toast(String(e.message || e), 'bad');
  } finally {
    setHqLoading(false);
  }
}

function paintHq(d) {
  const rows = (d.rows || []).slice();
  S.hqRows = rows;
  S.hqDay = d.day;
  const tol = diffTol();
  const bad = rows.filter(hqNeed);
  const todo = rows.filter(hqTodo);
  const filledN = rows.filter((r) => (r.filled || 0) > 0).length;
  const sum = rows.reduce((t, r) => t + (r.diff_ok || 0), 0);
  const sumDiff = rows.reduce((t, r) => t + (r.diff_all || 0), 0);

  const span = !!d.span;
  S.hqSpan = span;
  S.hqRange = span ? { from: d.from, to: d.to } : null;
  $('hqSub').textContent = (span ? d.from + ' ~ ' + d.to : d.day) + ' · ' + rows.length + ' 家店';
  // 「已核对 N / 15」只在 KPI 卡片里说一次，页头不再重复

  const kpi = $('hqKpi');
  kpi.innerHTML = '';
  const addKpi = (k, v, tone, note) => {
    const c = el('div', 'kpi');
    if (tone) c.dataset.tone = tone;
    c.appendChild(el('b', '', v));
    c.appendChild(el('span', '', k));
    if (note) c.appendChild(el('span', 'kpi__note', note));
    kpi.appendChild(c);
  };
  const posAll = rows.reduce((t, r) => t + (r.pos_sum || 0), 0);
  const negAll = rows.reduce((t, r) => t + (r.neg_sum || 0), 0);
  addKpi('差异净额（币）', fmt1(sum), Math.abs(sum) >= tol ? 'bad' : '',
    (posAll || negAll) ? '正 ' + signed(posAll) + ' · 负 ' + signed(negAll) : '');
  addKpi('有差异的店', String(bad.length), bad.length ? 'bad' : '');
  const abnAll = rows.reduce((t, r) => t + (r.abn || 0), 0);
  const abnN = rows.reduce((t, r) => t + (r.abn_n || 0), 0);
  const downAll = rows.reduce((t, r) => t + (r.down_sum || 0), 0);
  const abnPct = abnRatio(abnAll, downAll);
  addKpi('异常币占比', abnPct !== null ? (abnPct * 100).toFixed(1) + '%' : '—',
    abnPct !== null ? 'warn' : '',
    abnN ? abnN + ' 个卡头有异常' : '');
  addKpi('还没填完', String(todo.length), todo.length ? 'warn' : '');
  addKpi(span ? '区间内已核对' : '今天已核对', filledN + ' / ' + rows.length, '');

  $('hqNbad').textContent = String(bad.length);
  $('hqNtodo').textContent = String(todo.length);
  $('hqNall').textContent = String(rows.length);

  // 有数的排前面、差得多的排前面；一台没填的沉底
  rows.sort((a, b) => (Math.abs(b.max_diff || 0) - Math.abs(a.max_diff || 0))
    || ((b.filled || 0) - (a.filled || 0)));
  // 没手动选过就跟着数据走：先看有差异的，没有就看没填完的
  const filt = S.hqFilter || (bad.length ? 'bad' : todo.length ? 'todo' : 'all');
  const list = filt === 'bad' ? bad : filt === 'todo' ? todo : rows;
  document.querySelectorAll('#hqSeg .seg__b').forEach((b) => {
    b.setAttribute('aria-selected', String(b.dataset.hq === filt));
  });

  const body = $('hqBody');
  body.innerHTML = '';
  $('hqEmpty').hidden = list.length > 0;
  $('hqEmpty').textContent = filt === 'bad' ? (span ? '这段时间没有对不上的店' : '今天没有对不上的店') : (span ? '这段时间没有没填完的店' : '今天没有没填完的店');

  const dif = (v) => {
    const d2 = el('div', 'hq-dif');
    if (v === null || v === undefined) { d2.textContent = '—'; d2.dataset.s = 'none'; return d2; }
    d2.textContent = signed(v);
    d2.dataset.s = v < 0 ? 'neg' : v > 0 ? 'pos' : 'zero';
    return d2;
  };

  list.forEach((r, i) => {
    const st = hqStatus(r, span);
    const tr = el('tr');
    tr.dataset.shop = r.shop_id;
    const tdRank = el('td');
    tdRank.appendChild(el('span', 'rank__i', String(i + 1)));
    tr.appendChild(tdRank);
    const tdShop = el('td');
    const shopBtn = el('button', 'hq-shop hq-shop--btn');
    shopBtn.type = 'button';
    shopBtn.dataset.hqToggle = r.shop_id;
    shopBtn.setAttribute('aria-expanded', 'false');
    shopBtn.title = '展开看这家店哪台不对';
    shopBtn.appendChild(el('span', 'hq-shop__t', r.shop));
    shopBtn.appendChild(el('span', 'hq-shop__chev', '›'));
    tdShop.appendChild(shopBtn);
    tr.appendChild(tdShop);
    tr.appendChild(el('td', 'num', String(r.units || 0)));
    tr.appendChild(el('td', 'num', String(r.filled || 0)));
    const filledN = (r.filled || 0) > 0;
    const tdPos = el('td', 'num');
    tdPos.appendChild(dif(filledN && r.pos_sum ? r.pos_sum : null));
    tr.appendChild(tdPos);
    const tdNeg = el('td', 'num');
    tdNeg.appendChild(dif(filledN && r.neg_sum ? r.neg_sum : null));
    tr.appendChild(tdNeg);
    // 店级返奖率：跟核对页那一列同一个口径（100% − 下票折币 ÷ 上币）
    const tdPay = el('td', 'num');
    const pv = r.payout;
    if (pv !== null && pv !== undefined) {
      const dPay = el('div', 'hq-pay', (pv * 100).toFixed(1) + '%');
      const lo = d.pay_lo != null ? d.pay_lo : 0.04;
      const hi = d.pay_hi != null ? d.pay_hi : 0.40;
      if (pv < lo || pv > hi) dPay.dataset.tone = 'bad';
      dPay.title = '正常区间 ' + (lo * 100).toFixed(0) + '%~' + (hi * 100).toFixed(0) + '%';
      tdPay.appendChild(dPay);
    } else {
      tdPay.appendChild(dif(null));
    }
    tr.appendChild(tdPay);
    const tdAbn = el('td', 'num');
    if (r.abn) {                    // 异常币只看卡头流水，跟码表填没填无关
      const p = abnRatio(r.abn, r.down_sum);
      const dAbn = el('div', 'hq-abn', p !== null ? (p * 100).toFixed(1) + '%' : '—');
      dAbn.title = fmt1(r.abn) + ' 币 · ' + (r.abn_n || 0) + ' 个卡头有异常'
        + (p !== null ? '，占正常币 ' + (p * 100).toFixed(1) + '%' : '');
      tdAbn.appendChild(dAbn);
    } else {
      tdAbn.appendChild(dif(null));
    }
    tr.appendChild(tdAbn);
    const tdSt = el('td');
    const sp = el('span', 'st');
    sp.dataset.tone = st.tone;
    sp.appendChild(el('span', 'st__dot'));
    sp.appendChild(el('span', '', st.text));
    tdSt.appendChild(sp);
    tr.appendChild(tdSt);
    const tdAct = el('td');
    const btn = el('button', 'rowbtn', '进店');
    btn.type = 'button';
    btn.dataset.shop = r.shop_id;
    btn.dataset.hqAct = 'open';
    tdAct.appendChild(btn);
    tr.appendChild(tdAct);
    // 整行可点：点行里任何空白处都能展开；进店 / 名单这些按钮自己处理
    tr.addEventListener('click', (e) => {
      if (e.target.closest('button, a')) return;
      shopBtn.click();
    });
    body.appendChild(tr);
  });

  // 手机卡片
  const cards = $('hqCards');
  cards.innerHTML = '';
  list.forEach((r) => {
    const st = hqStatus(r, span);
    const card = el('article', 'hq-card');
    card.dataset.shop = r.shop_id;
    const top = el('div', 'hq-card__top');
    top.appendChild(el('span', 'hq-card__n', r.shop));
    top.appendChild(el('span', 'hq-card__c', (r.units || 0) + ' 台'));
    card.appendChild(top);
    // 今天没填的店没有数可看：不再摆两个「—」的空框，一张卡只留状态和动作
    if ((r.filled || 0) > 0) {
      const grid = el('div', 'hq-card__grid');
      const cell = (k, v) => {
        const c = el('div', 'hq-card__cell');
        c.appendChild(el('span', '', k));
        c.appendChild(el('b', '', v));
        grid.appendChild(c);
      };
      cell('正差', r.pos_sum ? signed(r.pos_sum) : '—');
      cell('负差', r.neg_sum ? signed(r.neg_sum) : '—');
      cell('返奖率', r.payout !== null && r.payout !== undefined
        ? (r.payout * 100).toFixed(1) + '%' : '—');
      cell('异常币', r.abn && abnRatio(r.abn, r.down_sum) !== null
        ? (abnRatio(r.abn, r.down_sum) * 100).toFixed(1) + '%' : '—');
      card.appendChild(grid);
    }
    const bot = el('div', 'hq-card__bot');
    const tag = el('span', 'm-tag', st.text);
    tag.dataset.t = st.tone;
    bot.appendChild(tag);
    const go = el('button', 'hq-card__go', '进店');
    go.type = 'button';
    go.dataset.shop = r.shop_id;
    go.dataset.hqAct = 'open';
    bot.appendChild(go);
    card.appendChild(bot);
    cards.appendChild(card);
  });

  // 没问题的那批折起来
  const clean = rows.filter((r) => !hqNeed(r) && !hqTodo(r) && (r.filled || 0) > 0);
  const fold = $('hqFold');
  const more = $('hqMore');
  fold.hidden = !clean.length || filt === 'all';
  more.hidden = true;
  delete fold.dataset.open;
  more.innerHTML = '';
  if (clean.length) {
    $('hqFoldT').textContent = clean.length + ' 家没问题，点开看全部 ' + rows.length + ' 家';
    clean.forEach((r) => {
      const row = el('div', 'fm-row');
      row.appendChild(el('span', '', r.shop));
      row.appendChild(el('span', '', (r.units || 0) + ' 台 · 全部对上'));
      row.appendChild(el('b', '', '0'));
      more.appendChild(row);
    });
  }

  // 手机上原本还有一行「今天 N 家要对，差异合计 X」，和上面的 KPI 重复，去掉
}

function hqOpenShop(id) {
  if (!id) return;
  S.shopId = id;
  const sh = (S.shops || []).find((x) => x.id === id);
  if (sh && typeof shopPicker !== 'undefined' && shopPicker) shopPicker.set(sh.name);
  setView('recon');
}

// 各店列表点店名：就地列出这家店哪几台不对，不用先进店（2026-12-09）
const hqRowIssue = (r) => {
  if (!r) return false;
  if (r.status === '今天还没填' || r.status === '区间内还没填') return false;
  if (r.status === '有误差' || r.status === '返奖率异常' || r.status === '码表比昨天小') return true;
  if ((r.abn || 0) > 0) return true;
  return r.diff !== null && r.diff !== undefined && Math.abs(r.diff) >= diffTol();
};

// 机台名去掉尾部「 P2/P3…」：幸运财神 + P2+P3+P4 是同一台机
const baseMachine = (n) => String(n || '').replace(/\s*P\d+\s*$/, '').trim() || String(n || '');

// 展开列表按机台合并：误差相加，返奖率用合计重算，状态取最严重的那个
function mergeRowsByMachine(rows, kind) {
  const g = new Map();
  (rows || []).forEach((r) => {
    const key = baseMachine(r.name);
    let m = g.get(key);
    if (!m) {
      m = { name: key, kind, pn: 0, diff: null, up: 0, down: 0, abn: 0, list: [], filled: 0 };
      g.set(key, m);
    }
    m.pn += 1;
    if (r.diff !== null && r.diff !== undefined) m.diff = (m.diff || 0) + r.diff;
    m.up += r.up || 0;
    m.down += r.down || 0;
    m.abn += r.abn || 0;
    m.list.push(r.status);
    if (r.status !== '今天还没填' && r.status !== '区间内还没填') m.filled += 1;
  });
  const out = [];
  g.forEach((m) => {
    const bad = (s) => s && s !== '正常' && s !== '有误差';
    let status = '正常';
    if (!m.filled) status = S.hqSpan ? '区间内还没填' : '今天还没填';
    else if (m.list.indexOf('码表比昨天小') >= 0) status = '码表比昨天小';
    else if (m.list.indexOf('返奖率异常') >= 0) status = '返奖率异常';
    else if (m.diff !== null && Math.abs(m.diff) >= diffTol()) status = '有误差';
    else {
      const other = m.list.filter(bad)[0];
      if (other) status = other;
    }
    m.status = status;
    m.payout = (kind !== 'pachinko' && m.up > 0 && m.down > 0)
      ? 1 - m.down / m.up : null;
    out.push(m);
  });
  return out;
}

async function hqShopIssues(shopId) {
  const rg = S.hqRange || null;      // 总部页的区间，别跟核对页的 S.range 串
  const day = S.hqDay || S.day;
  const out = [];
  for (const [kind, label] of [['pusher', '推币机'], ['pachinko', '弹珠机']]) {
    const q = rg
      ? `/api/recon/span?shop_id=${encodeURIComponent(shopId)}&kind=${kind}`
        + `&from=${encodeURIComponent(rg.from)}&to=${encodeURIComponent(rg.to)}`
      : `/api/recon?shop_id=${encodeURIComponent(shopId)}&kind=${kind}`
        + `&day=${encodeURIComponent(day)}`;
    let dd = null;
    try {
      dd = await api(q);
    } catch (e) {
      out.push({ label, err: String(e.message || e) });
      continue;
    }
    // 一台机 4 个 P 位：先按机台合并，再看这台机有没有问题
    mergeRowsByMachine(dd.rows || [], kind).forEach((r) => {
      if (hqRowIssue(r)) out.push({ label, row: r });
    });
  }
  out.sort((a, b) => Math.abs((b.row && b.row.diff) || 0) - Math.abs((a.row && a.row.diff) || 0));
  return out;
}

async function toggleHqIssues(btn) {
  const tr = btn.closest('tr');
  if (!tr) return;
  const prev = tr.nextElementSibling;
  if (prev && prev.classList.contains('hq-detail')) {      // 已经展开：收起
    prev.remove();
    tr.removeAttribute('data-open');
    btn.setAttribute('aria-expanded', 'false');
    return;
  }
  const det = el('tr', 'hq-detail');
  const cell = el('td');
  cell.colSpan = 9;
  const panel = el('div', 'hqIss');
  const wait = el('p', 'hqIss__wait', '正在看是哪台…');
  panel.appendChild(wait);
  cell.appendChild(panel);
  det.appendChild(cell);
  tr.after(det);
  tr.setAttribute('data-open', 'true');
  btn.setAttribute('aria-expanded', 'true');

  const rg = S.hqRange || null;
  const key = btn.dataset.hqToggle + '|'
    + (rg ? rg.from + '~' + rg.to : (S.hqDay || S.day));
  S.hqIssueCache = S.hqIssueCache || {};
  let items = S.hqIssueCache[key];
  if (!items) {
    items = await hqShopIssues(btn.dataset.hqToggle);
    S.hqIssueCache[key] = items;
  }
  if (!det.isConnected) return;               // 等回来时已经被收起
  wait.remove();

  const errs = items.filter((x) => x.err);
  const bad = items.filter((x) => x.row);
  if (errs.length) panel.appendChild(el('p', 'hqIss__err', errs[0].err));
  if (!bad.length) {
    if (!errs.length) panel.appendChild(el('p', 'hqIss__none', '这家店没有差的机台'));
  } else {
    const list = el('div', 'hqIss__list');
    bad.slice(0, 30).forEach((it) => {
      const r = it.row;
      const row = el('div', 'hqIss__row');
      row.appendChild(el('span', 'hqIss__k', it.label));
      row.appendChild(el('span', 'hqIss__n', r.name || ''));
      // 三个数值格固定占位，缺的那格留空，右边缘才对得齐
      const vd = el('span', 'hqIss__v', '误差 ' + (signed(r.diff) || '—'));
      if (r.diff !== null && r.diff !== undefined && Math.abs(r.diff) >= diffTol()) {
        vd.dataset.tone = 'bad';
      }
      row.appendChild(vd);
      const hasPay = (r.kind || 'pusher') !== 'pachinko'
        && r.payout !== null && r.payout !== undefined;
      const vp = el('span', 'hqIss__v', hasPay ? '返奖率 ' + (r.payout * 100).toFixed(1) + '%' : '');
      if (hasPay && payoutBad(r.payout)) vp.dataset.tone = 'bad';
      row.appendChild(vp);
      const ap = r.abn ? abnRatio(r.abn, r.down) : null;
      const vA = el('span', 'hqIss__v hqIss__abn',
        r.abn ? '异常币 ' + (ap !== null ? (ap * 100).toFixed(1) + '%' : '—') : '');
      if (r.abn) vA.title = fmt1(r.abn) + ' 币';
      row.appendChild(vA);
      const stTag = statusTag(r.status || '');
      stTag.classList.add('hqIss__st');
      row.appendChild(stTag);
      list.appendChild(row);
    });
    panel.appendChild(list);
    if (bad.length > 30) {
      panel.appendChild(el('p', 'hqIss__none',
        '还有 ' + (bad.length - 30) + ' 台，进店看全部'));
    }
  }
  // 异常币名单：按 A/B/C 分层，点开看是哪几段、谁出的
  const shopRow = (S.hqRows || []).find((x) => x.shop_id === btn.dataset.hqToggle) || {};
  if (shopRow.abn) {
    const more = el('button', 'abnLink', '异常币名单 · 按分层看');
    more.type = 'button';
    more.addEventListener('click', () => openAbnList(btn.dataset.hqToggle, shopRow.shop || ''));
    panel.appendChild(more);
  }
}

const ABN_TIER = {
  A: '全店没投过币',
  B: '只在别的机台投过',
  C: '本机台此前投过',
};

async function openAbnList(shopId, shopName) {
  const rg = S.hqRange || null;
  const q = rg
    ? `&from=${encodeURIComponent(rg.from)}&to=${encodeURIComponent(rg.to)}`
    : `&day=${encodeURIComponent(S.hqDay || S.day)}`;
  let d = null;
  try {
    d = await api(`/api/recon/abn?shop_id=${encodeURIComponent(shopId)}${q}`);
  } catch (e) {
    toast(String(e.message || e), 'bad');
    return;
  }
  const scrim = el('div', 'scrim');
  const dlg = el('div', 'dlg abnDlg');
  dlg.setAttribute('role', 'dialog');
  dlg.setAttribute('aria-modal', 'true');
  dlg.setAttribute('aria-label', '异常币名单');
  dlg.appendChild(el('h2', 'dlg__t', '异常币名单'));
  dlg.appendChild(el('p', 'dlg__d', shopName + ' · ' + d.from + (d.to !== d.from ? ' ~ ' + d.to : '')
    + ' · 共 ' + d.total.segs + ' 段 / ' + fmt1(d.total.amount) + ' 币'));

  const tabs = el('div', 'seg abnTabs');
  const body = el('div', 'abnBody');
  const order = ['all', 'A', 'B', 'C'];
  const label = (k) => {
    if (k === 'all') return '全部 ' + d.total.segs;
    const t = d.tiers[k];
    return k + ' ' + (ABN_TIER[k]) + ' ' + t.segs;
  };
  let cur = d.total.segs && d.tiers.A.segs ? 'A' : 'all';
  const paint = () => {
    tabs.querySelectorAll('.seg__b').forEach((b) => {
      b.setAttribute('aria-selected', String(b.dataset.k === cur));
    });
    body.innerHTML = '';
    const rows = (d.rows || []).filter((x) => cur === 'all' || x.tier === cur);
    if (!rows.length) {
      body.appendChild(el('p', 'abnEmpty', '这一类没有记录'));
      return;
    }
    const tbl = el('table', 'abnTbl');
    const hd = el('tr');
    ['会员', '机台', '时间', '金额（币）'].forEach((t) => {
      const th = el('th', '', t);
      th.setAttribute('scope', 'col');
      hd.appendChild(th);
    });
    const thead = el('thead');
    thead.appendChild(hd);
    tbl.appendChild(thead);
    const tb = el('tbody');
    rows.forEach((x) => {
      const tr = el('tr');
      tr.appendChild(el('td', 'abnTierCell', x.member || '—'));
      const tdName = el('td', '', x.name || '');
      const nP = Math.max(x.units || 0, x.comms || 0);
      if (nP > 1) {
        tdName.appendChild(el('span', 'abnComms', ' · 合了 ' + nP + ' 个 P 位'));
      }
      tr.appendChild(tdName);
      const t1 = String(x.ts || '').replace('T', ' ').slice(5, 16);
      const t2 = x.ts_to && x.ts_to !== x.ts
        ? String(x.ts_to).replace('T', ' ').slice(5, 16) : '';
      tr.appendChild(el('td', 'abnTime', t1 + (t2 ? ' ~ ' + t2 : '')));
      tr.appendChild(el('td', 'abnAmt', fmt1(x.amount)));
      tb.appendChild(tr);
    });
    tbl.appendChild(tb);
    body.appendChild(tbl);
    if (cur !== 'all') {
      const t = d.tiers[cur];
      body.appendChild(el('p', 'abnSum',
        ABN_TIER[cur] + ' · ' + t.segs + ' 段 · ' + t.members + ' 个会员 · 合计 '
        + fmt1(t.amount) + ' 币'));
    }
  };
  order.forEach((k) => {
    const b = el('button', 'seg__b', label(k));
    b.type = 'button';
    b.dataset.k = k;
    b.addEventListener('click', () => { cur = k; paint(); });
    tabs.appendChild(b);
  });
  dlg.appendChild(tabs);
  dlg.appendChild(body);
  const acts = el('div', 'dlg__acts');
  const close = el('button', 'btn', '关闭');
  close.type = 'button';
  close.addEventListener('click', () => scrim.remove());
  acts.appendChild(close);
  dlg.appendChild(acts);
  scrim.appendChild(dlg);
  scrim.addEventListener('click', (e) => { if (e.target === scrim) scrim.remove(); });
  document.body.appendChild(scrim);
  paint();
  close.focus();
}

function hqExport() {
  const cols = ['门店', '机台', '已填', '正差', '负差', '返奖率', '异常币', '异常占比', '状态'];
  const cell = (v) => {
    const t = String(v === null || v === undefined ? '' : v);
    return /[",\n\r]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t;
  };
  const lines = [cols.join(',')];
  const span = !!S.hqSpan;
  (S.hqRows || []).forEach((r) => {
    lines.push([
      r.shop, r.units, r.filled,
      (r.filled || 0) > 0 && r.pos_sum ? signed(r.pos_sum) : '',
      (r.filled || 0) > 0 && r.neg_sum ? signed(r.neg_sum) : '',
      r.payout !== null && r.payout !== undefined ? (r.payout * 100).toFixed(1) + '%' : '',
      (r.filled || 0) > 0 && r.abn ? fmt1(r.abn) : '',
      abnRatio(r.abn, r.down_sum) !== null
        ? (abnRatio(r.abn, r.down_sum) * 100).toFixed(1) + '%' : '',
      hqStatus(r, span).text,
    ].map(cell).join(','));
  });
  const blob = new Blob(['\ufeff' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  const rg = S.hqRange;
  a.download = '各店核对_' + (rg ? rg.from + '_' + rg.to : S.day) + '.csv';
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  toast('已导出 ' + (S.hqRows || []).length + ' 家');
}

function pollJob(done) {
  setTimeout(async () => {
    try {
      const j = await api('/api/job');
      $('jobStatus').textContent = `${j.done}/${j.total} ${j.msg || ''}${j.err ? ' · ' + j.err : ''}`;
      if (j.running) pollJob(done);
      else if (done) done();
    } catch (_) { pollJob(done); }
  }, 1500);
}

/* ------------------------------------------------------------ 设置 */
let MSHOP = null;
let MUNIT = null;
let MGROUP = null;

async function loadSettings() {
  // 门店身份：跳过门店列表，直接进自己的机台
  if (S.role === 'store') {
    const me = S.shops.find((x) => x.id === S.shopId);
    if (me) { await openShop(me); return; }
  }

  MSHOP = null;
  if ($('btnBdSync')) $('btnBdSync').hidden = true;
  if ($('btnJjSync')) $('btnJjSync').hidden = true;
  $('shopPane').hidden = false;
  $('unitPane').hidden = true;

  const d = await api('/api/manage/shops');
  SHOPROWS = d.rows || [];
  renderShopList();
}

let SHOPROWS = [];

// 门店列表：按集团分组，一行一家；不画表格线，靠留白和 hover 分
function renderShopList() {
  const box = $('shopList');
  if (!box) return;
  const q = String(($('shopSearch') && $('shopSearch').value) || '').trim().toLowerCase();
  const rows = SHOPROWS.filter((r) => !q
    || String(r.name || '').toLowerCase().includes(q)
    || String(r.group_name || '').toLowerCase().includes(q));
  const total = $('shopTotal');
  if (total) {
    total.textContent = q
      ? rows.length + ' / ' + SHOPROWS.length + ' 家'
      : '共 ' + SHOPROWS.length + ' 家';
  }

  box.innerHTML = '';
  if (!rows.length) {
    box.appendChild(el('p', 'shop-empty', q ? '没有匹配的门店' : '还没有门店'));
    return;
  }

  // 接口已按 group_name, name 排好，这里只做相邻分组合并；未分组沉到最后
  const groups = [];
  rows.forEach((r) => {
    const g = r.group_name || '未分组';
    const last = groups[groups.length - 1];
    if (last && last.name === g) last.rows.push(r);
    else groups.push({ name: g, rows: [r] });
  });
  const loose = groups.findIndex((g) => g.name === '未分组');
  if (loose >= 0 && loose < groups.length - 1) groups.push(groups.splice(loose, 1)[0]);

  groups.forEach((g) => {
    const head = el('div', 'sgroup');
    head.appendChild(el('b', '', g.name));
    head.appendChild(el('span', '', g.rows.length + ' 家'));
    box.appendChild(head);

    const list = el('div', 'slist');
    g.rows.forEach((r) => {
      const row = el('div', 'srow');
      row.dataset.shop = r.id;
      const nm = el('span', 'srow__n', r.name);
      nm.title = r.name;
      row.appendChild(nm);
      row.appendChild(el('span', 'srow__u', (r.units || 0) + ' 台'));

      // 取数方式：宝点 / 鲸舰 / 世软 / 纯手工
      const sel = el('select', 'srow__sel');
      [['baodian', '宝点'], ['jingjian', '鲸舰'], ['shiruan', '世软'], ['manual', '纯手工']].forEach(([v, t]) => {
        const o = el('option', null, t);
        o.value = v;
        if ((r.provider || 'baodian') === v) o.selected = true;
        sel.appendChild(o);
      });
      sel.setAttribute('aria-label', r.name + ' 的取数方式');
      sel.addEventListener('change', async () => {
        try {
          await api('/api/manage/shop/provider', { shop_id: r.id, provider: sel.value });
          toast('已改为' + sel.options[sel.selectedIndex].text);
          loadSettings();
        } catch (e) {
          toast(String(e.message || e), 'bad');
          sel.value = r.provider || 'baodian';
        }
      });
      row.appendChild(sel);

      const go = el('button', 'srow__go', '机台 →');
      go.type = 'button';
      go.setAttribute('aria-label', '进 ' + r.name + ' 的机台');
      go.addEventListener('click', () => openShop(r));
      row.appendChild(go);

      const del = el('button', 'srow__del', '删除');
      del.type = 'button';
      del.setAttribute('aria-label', '删除 ' + r.name);
      del.addEventListener('click', async () => {
        const ok = await UI.confirm({
          title: '删除门店',
          body: '「' + r.name + '」的机台和读数会一起删掉，不能恢复。',
          okText: '删除',
          danger: true,
        });
        if (!ok) return;
        try {
          await api('/api/manage/shop/remove', { id: r.id });
          toast('已删除');
          loadSettings();
        } catch (e) { toast(String(e.message || e), 'bad'); }
      });
      row.appendChild(del);
      list.appendChild(row);
    });
    box.appendChild(list);
  });
}

async function openShop(shop) {
  MSHOP = shop;
  BRANDS = null;
  MUNIT = null;
  MGROUP = null;
  EDIT_KEY = null;
  $('shopPane').hidden = true;
  $('unitPane').hidden = false;
  $('unitTitle').textContent = shop.name;
  $('btnBackShops').hidden = S.role === 'store';
  if ($('btnBdSync')) $('btnBdSync').hidden = ['manual'].includes(shop.provider || 'baodian');
  if ($('btnJjSync')) $('btnJjSync').hidden = true;   // 已并入「从后台同步机台信息」
  await renderUnits();
}

let EDIT_KEY = null;

/* 从鲸舰同步卡头：把每台机的 P位 + 通讯ID 补进来（只补卡头，不改机台名） */
async function syncJjComms(btn) {
  if (!MSHOP) return;
  const old = btn.textContent;
  btn.disabled = true;
  btn.textContent = '同步中…';
  try {
    const r = await api('/api/manage/jj-comms/sync', { shop_id: MSHOP.id, days: 7 });
    toast('卡头已同步：' + r.machines + ' 台，新增 ' + r.comms_added + ' 个卡头'
      + ((r.missed || []).length ? '；名字对不上的 ' + r.missed.length + ' 台' : ''));
    await renderUnits();
  } catch (e) {
    toast(String(e.message || e), 'bad');
  } finally {
    btn.disabled = false;
    btn.textContent = old;
  }
}

/* 从后台同步机台信息：拉清单 → 勾选 → 写入（名称/类型/卡头/P位 以后台为准） */
async function openBdSync(btn) {
  const oldLabel = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = '拉取中…'; }
  let job;
  try {
    job = await api('/api/manage/bd-sync/start', { shop_id: MSHOP.id, days: 14 });
  } catch (e) {
    toast(String(e.message || e), 'bad');
    if (btn) { btn.disabled = false; btn.textContent = oldLabel; }
    return;
  }

  const root = el('div');
  root.style.cssText = 'position:fixed;inset:0;z-index:80;display:flex;align-items:center;'
    + 'justify-content:center;background:rgba(0,0,0,.45);padding:16px';
  let timer = null;
  const close = () => {
    if (timer) clearInterval(timer);
    document.removeEventListener('keydown', onKey);
    document.body.style.overflow = '';
    root.remove();
    if (btn) { btn.disabled = false; btn.textContent = oldLabel; }
  };
  const onKey = (e) => { if (e.key === 'Escape') { e.preventDefault(); close(); } };
  document.addEventListener('keydown', onKey);
  document.body.style.overflow = 'hidden';
  root.addEventListener('click', (e) => { if (e.target === root) close(); });

  const box = el('div');
  box.style.cssText = 'width:min(1080px,96vw);max-height:86vh;overflow:auto;padding:20px;'
    + 'background:#fff;color:#1a1a1a;border-radius:12px;box-shadow:0 20px 60px rgba(0,0,0,.35)';
  const head = el('div');
  head.style.cssText = 'display:flex;align-items:flex-start;justify-content:space-between;gap:12px';
  const title = el('h2', 'dlg__t', '从后台同步机台信息');
  title.style.cssText = 'margin:0;font-size:20px;font-weight:600';
  head.appendChild(title);
  const x = el('button', 'btn btn--quiet', '关闭');
  x.type = 'button';
  x.addEventListener('click', close);
  head.appendChild(x);
  box.appendChild(head);

  const desc = el('p', 'dlg__d', '正在拉取… 0 台');
  box.appendChild(desc);

  const wrapTbl = el('div');
  box.appendChild(wrapTbl);

  const acts = el('div', 'dlg__acts');
  const cancel = el('button', 'btn btn--quiet', '取消');
  cancel.type = 'button';
  cancel.addEventListener('click', close);
  const ok = el('button', 'btn btn--primary', '同步');
  ok.type = 'button';
  ok.disabled = true;
  acts.appendChild(cancel);
  acts.appendChild(ok);
  box.appendChild(acts);
  root.appendChild(box);
  document.body.appendChild(root);

  let items = [];

  function renderTable(rows, orphan) {
    wrapTbl.innerHTML = '';
    const tbl = el('table');
    tbl.style.cssText = 'width:100%;border-collapse:collapse;font-size:14px;table-layout:fixed';
    // 三列按内容分宽：卡头ID 最长（弹珠机 12 个号），P位 必须整列看得见（2026-12-02）
    const cg = el('colgroup');
    [['34px'], ['18%'], ['52%'], ['30%']].forEach(([w]) => {
      const col = el('col');
      col.style.width = w;
      cg.appendChild(col);
    });
    tbl.appendChild(cg);
    const thead = el('thead');
    const htr = el('tr');
    htr.appendChild(el('th'));
    ['机台', '卡头ID', 'P位'].forEach((t) => htr.appendChild(el('th', null, t)));
    const master = document.createElement('input');
    master.type = 'checkbox';
    master.title = '全选 / 全不选';
    master.setAttribute('aria-label', '全选');
    htr.firstChild.appendChild(master);
    thead.appendChild(htr);
    tbl.appendChild(thead);
    const tbody = el('tbody');
    items = [];

    const addRow = (r) => {
      const tr = el('tr');
      const td0 = el('td');
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.checked = r.status !== 'same';
      cb.setAttribute('aria-label', '同步 ' + r.name);
      td0.appendChild(cb);
      items.push({ cb, r });
      tr.appendChild(td0);
      tr.appendChild(el('td', null, r.name));
      tr.appendChild(el('td', 'comm', r.comms.join(' / ')));
      tr.appendChild(el('td', 'comm', (r.pos || []).filter(Boolean).join(' / ') || '未标'));
      tbody.appendChild(tr);
    };
    [['pusher', '推币机'], ['pachinko', '弹珠机']].forEach(([kind, label]) => {
      const list = rows.filter((r) => (r.kind || 'pusher') === kind);
      if (!list.length) return;
      const gr = el('tr', 'bd-sync__grp');
      const th = el('th', 'bd-sync__grp-t', label + ' · ' + list.length + ' 台');
      th.colSpan = 4;
      th.scope = 'colgroup';
      gr.appendChild(th);
      tbody.appendChild(gr);
      list.forEach(addRow);
    });
    tbl.appendChild(tbody);
    const refreshMaster = () => {
      const on = items.filter((z) => z.cb.checked).length;
      master.checked = items.length > 0 && on === items.length;
      master.indeterminate = on > 0 && on < items.length;
    };
    master.addEventListener('change', () => {
      items.forEach((z) => { z.cb.checked = master.checked; });
      refreshMaster();
    });
    items.forEach((z) => z.cb.addEventListener('change', refreshMaster));
    refreshMaster();
    [].forEach.call(tbl.querySelectorAll('th,td'), (c) => {
      c.style.padding = '7px 8px';
      c.style.borderBottom = '1px solid #eee';
      c.style.verticalAlign = 'middle';
      // 卡头ID 最长可以 12 个号，允许在「 / 」处折行，别压到 P位 那一列（2026-12-02）
      const isComm = c.classList.contains('comm');
      c.style.whiteSpace = isComm ? 'normal' : 'nowrap';
      if (isComm) c.style.overflowWrap = 'anywhere';
    });
    wrapTbl.appendChild(tbl);
    if ((orphan || []).length) {
      wrapTbl.appendChild(el('p', 'dlg__d', '后台没有这些本机机台（不会自动停用）：'
        + orphan.map((o) => o.name).join('、')));
    }
    ok.disabled = items.length === 0;
  }

  ok.addEventListener('click', async () => {
    const picked = items.filter((z) => z.cb.checked).map((z) => ({
      unit_id: z.r.local ? z.r.local.unit_id : null,
      name: z.r.name, kind: z.r.kind, comms: z.r.comms, pos: z.r.pos,
    }));
    if (!picked.length) { toast('一台都没选', 'bad'); return; }
    ok.disabled = true;
    ok.textContent = '同步中…';
    try {
      const res = await api('/api/manage/bd-sync/apply', { shop_id: MSHOP.id, items: picked });
      toast('同步完成：新建 ' + res.created + ' 台、更新 ' + res.updated
        + ' 台、写入P位 ' + res.pos + (res.merged ? '、停用 ' + res.merged : ''));
      close();
      await renderUnits();
    } catch (e) {
      toast(String(e.message || e), 'bad');
      ok.disabled = false;
      ok.textContent = '同步';
    }
  });

  const tick = async () => {
    let p;
    try {
      p = await api('/api/manage/bd-sync/progress?job_id=' + encodeURIComponent(job.job_id));
    } catch (e) {
      desc.textContent = '拉取失败：' + String(e.message || e);
      if (timer) clearInterval(timer);
      return;
    }
    if (p.state === 'running') {
      desc.textContent = '正在拉取… ' + p.done + '/' + (p.total || '?') + ' 台'
        + '（已拿到 ' + p.pos + ' 个 P 位）';
      return;
    }
    if (timer) clearInterval(timer);
    if (p.state === 'error') {
      desc.textContent = '拉取失败：' + p.error;
      return;
    }
    desc.textContent = '后台共 ' + p.devices + ' 台要写码表 · P位取到 ' + p.pos_have
      + ' 个卡头（近 ' + p.days + ' 天，缺的往前补到 180 天）· 没勾的不会动';
    renderTable(p.rows || [], p.orphan || []);
  };
  tick();
  timer = setInterval(tick, 900);
}

async function renderUnits() {
  // 先把这家店每台机的码表倍数装进缓存：列表一渲染就能显示，不用点开弹窗才加载
  try {
    const uu = await api('/api/units?shop_id=' + encodeURIComponent(MSHOP.id));
    window.__MF = {};
    (uu.units || []).forEach((x) => {
      if (x.machine_id) window.__MF[x.machine_id] = Number(x.meter_factor || 1);
    });
  } catch (e) { /* 取不到就退回旧缓存 */ }

  const d = await api('/api/manage/machines?shop_id=' + encodeURIComponent(MSHOP.id));
  const wrap = $('unitList');
  wrap.innerHTML = '';

  if (!d.rows.length) {
    if (ADD_KIND) {
      wrap.appendChild(addMachineForm(ADD_KIND, null));
      return;
    }
    const empty = el('div', 'empty');
    empty.appendChild(el('p', 'empty__t', '还没有机台'));
    const isManual = (MSHOP.provider || MSHOP.provider === undefined) === 'manual'
      || (S.shops.find((x) => x.id === MSHOP.id) || {}).provider === 'manual';
    empty.appendChild(el('p', 'empty__d',
      isManual ? '这家店是纯手工店，直接新增一台' : '从后台同步，或者手动新增一台'));
    const addOne = el('button', 'btn btn--sm btn--primary', '+ 新增一台');
    addOne.type = 'button';
    addOne.setAttribute('aria-label', '新增一台');
    addOne.style.marginTop = '10px';
    addOne.addEventListener('click', () => {
      ADD_KIND = ADD_KIND || 'pusher';
      renderUnits();
    });
    empty.appendChild(addOne);
    wrap.appendChild(empty);
    return;
  }

  // ---------- 一张表：大类头（含新增）+ 列头 + 每台机一行 ----------
  const makeTable = (title, rows, kind) => {
    const sec = el('section', 'etbl-wrap mtbl-wrap');
    const tbl = el('table', 'etbl mtbl');
    const cg = document.createElement('colgroup');
    [250, 0, 620].forEach((w) => {
      const c = document.createElement('col');
      if (w) c.style.width = w + 'px';
      cg.appendChild(c);
    });
    tbl.appendChild(cg);

    const thead = el('thead');
    const hr = el('tr', 'mtbl__kind');
    const th = el('th');
    th.colSpan = 3;
    const bar = el('span', 'mtbl__bar');
    bar.appendChild(el('b', null, title));
    bar.appendChild(el('span', 'etbl__cnt', rows.length + ' 台'));
    const add = el('button', 'btn btn--sm btn--quiet mtbl__add', '+ 新增');
    add.type = 'button';
    add.setAttribute('aria-label', '新增一台' + title);
    add.addEventListener('click', () => {
      const same = ADD_KIND === kind;
      ADD_KIND = same ? null : kind;
      ADD_BRAND = null;
      renderUnits();
    });
    bar.appendChild(add);
    th.appendChild(bar);
    hr.appendChild(th);
    thead.appendChild(hr);

    const hr2 = el('tr');
    ['机台', '卡头通讯 ID', '操作'].forEach((h) => {
      const t = el('th', null, h);
      t.scope = 'col';
      hr2.appendChild(t);
    });
    thead.appendChild(hr2);
    tbl.appendChild(thead);

    const tb = el('tbody');
    if (ADD_KIND === kind) {
      const tr = el('tr');
      const td = el('td');
      td.colSpan = 3;
      td.appendChild(addMachineForm(kind, kind === 'pachinko' ? ADD_BRAND : null));
      tr.appendChild(td);
      tb.appendChild(tr);
    }
    rows.forEach((g) => tb.appendChild(machineRow(g)));
    tbl.appendChild(tb);
    sec.appendChild(tbl);
    return sec;
  };

  const machineRow = (g) => {
    const tr = el('tr', 'mtr');
    tr.dataset.key = g.key;
    if (g.active === false) tr.dataset.off = 'true';

    if (EDIT_KEY === g.key) {
      const td = el('td');
      td.colSpan = 3;
      const box = el('div', 'mform');
      td.appendChild(box);
      tr.appendChild(td);
      renderMachineEdit(box, g);
      return tr;
    }

    const tdN = el('td', 'mtr__name');
    tdN.appendChild(el('span', 'etbl__name', g.key));
    const meta = [];
    if (g.active === false) meta.push('已停用');
    meta.push(g.heads + ' 个卡头');
    if (g.merged) meta.push('共用码表');
    if (g.brand) meta.push(g.brand);
    tdN.appendChild(el('span', 'etbl__meta', meta.join(' · ')));
    tr.appendChild(tdN);

    const tdC = el('td', 'mtr__comms');
    (g.pcomms || []).forEach((x) => {
      tdC.appendChild(el('span', 'mchip', (x.p || '未标') + '：' + x.comm));
    });
    tr.appendChild(tdC);

    tr.appendChild(machineActs(g));
    return tr;
  };

  const machineActs = (g) => {
    const td = el('td', 'mtr__acts');
    const box = el('div', 'acts');
    const isOff = g.active === false;

    const edit = el('button', 'btn btn--sm act-edit', '编辑');
    edit.type = 'button';
    edit.setAttribute('aria-label', '编辑机台 ' + g.key);
    edit.addEventListener('click', () => { EDIT_KEY = g.key; renderUnits(); });
    box.appendChild(edit);

    const mid = g.machine_id || (g.units && g.units[0] && g.units[0].machine_id);
    if (!isOff && mid) {
      const cached = window.__MF && window.__MF[mid];
      const rawF = cached !== undefined ? cached
        : (g.meter_factor || (g.units && g.units[0] && g.units[0].meter_factor) || null);
      const cur = rawF ? Number(rawF) : null;
      const bf = el('button', 'btn btn--sm btn--quiet act-factor',
        '码表倍数' + (cur ? (cur >= 1 ? ' ×' + cur : ' ÷' + Math.round(1 / cur)) : ''));
      bf.type = 'button';
      bf.title = '码表读数 × 倍数 = 币；按分计的机器填 0.01';
      bf.addEventListener('click', () => openFactorDialog(mid, cur));
      box.appendChild(bf);
    }

    if (!isOff && !g.merged && g.heads > 1) {
      const b = el('button', 'btn btn--sm btn--quiet act-share', '合并成一台');
      b.type = 'button';
      b.setAttribute('aria-label', '把 ' + g.key + ' 的 ' + g.heads + ' 个卡头合并成一台');
      b.addEventListener('click', () => mergeMachine(g));
      box.appendChild(b);
    }
    if (!isOff && g.merged) {
      const sp = el('button', 'btn btn--sm btn--quiet act-share', '拆分');
      sp.type = 'button';
      sp.setAttribute('aria-label', '把 ' + g.key + ' 拆回每个卡头一个码表');
      sp.addEventListener('click', async () => {
        const ok = await UI.confirm({
          title: '拆分这台机',
          body: '「' + g.key + '」会拆回 ' + g.comms.length + ' 个卡头，每个卡头各自一个码表。',
          okText: '拆分',
        });
        if (!ok) return;
        try {
          await api('/api/units', { shop_id: MSHOP.id, unit_id: g.units[0].id, shared: 0 });
          toast('已拆开：每个卡头一个码表');
          renderUnits();
        } catch (e) { toast(String(e.message || e), 'bad'); }
      });
      box.appendChild(sp);
    }

    const ret = el('button', 'btn btn--sm btn--quiet act-on', isOff ? '启用' : '停用');
    ret.type = 'button';
    ret.setAttribute('aria-label', (isOff ? '启用' : '停用') + '机台 ' + g.key);
    ret.addEventListener('click', async () => {
      const ok = await UI.confirm({
        title: (isOff ? '启用' : '停用') + '「' + g.key + '」？',
        body: isOff
          ? '启用后核对页会重新要求填写这台机。'
          : '停用后核对页不再要求填写，历史读数保留；设置页里会灰着显示，随时可启用。',
        okText: isOff ? '启用' : '停用',
      });
      if (!ok) return;
      try {
        const mid2 = (g.units && g.units[0] && g.units[0].machine_id) || g.machine_id;
        if (!mid2) { toast('这台机还没归到机台，先编辑保存一次', 'bad'); return; }
        // retire=1 停用 / 0 启用。以前这里发的是 on，写反了：点「停用」整台机没反应。
        const wantRetire = !isOff;
        await api('/api/manage/machine/retire',
          { shop_id: MSHOP.id, machine_id: mid2, retire: wantRetire ? 1 : 0 });
        toast(wantRetire ? '已停用' : '已启用');
        renderUnits();
      } catch (e) { toast(String(e.message || e), 'bad'); }
    });
    box.appendChild(ret);

    if (S.role !== 'store') {
      const del = el('button', 'btn btn--sm btn--danger-ghost act-del', '删除');
      del.type = 'button';
      del.setAttribute('aria-label', '删除机台 ' + g.key);
      del.addEventListener('click', async () => {
        const hint = await api('/api/manage/delete-hint').catch(() => ({ hint: true }));
        if (hint.hint) {
          const r = await UI.confirm({
            title: '删除「' + g.key + '」？',
            warn: '这台机的历史数据会全部消失，删了不能恢复。',
            body: '读数、照片、核对记录会一起删掉。',
            okText: '删除',
            danger: true,
            extraCheckbox: '以后不再提醒',
          });
          if (!r) return;
          if (r && r.checked) await api('/api/manage/delete-hint', { enabled: false }).catch(() => {});
        }
        try {
          const res = await api('/api/manage/machine/delete',
            { shop_id: MSHOP.id,
              machine_id: (g.units && g.units[0] && g.units[0].machine_id) || g.machine_id });
          toast('已删除「' + (res.name || g.key) + '」（读数 ' + (res.readings || 0)
            + ' 条、照片 ' + (res.photos || 0) + ' 张）');
          renderUnits();
        } catch (e) { toast(String(e.message || e), 'bad'); }
      });
      box.appendChild(del);
    }

    td.appendChild(box);
    return td;
  };

  // ---------- 推币机 ----------
  const pushers = d.rows.filter((g) => (g.kind || 'pusher') === 'pusher');
  if (pushers.length) {
    wrap.appendChild(makeTable('推币机', pushers, 'pusher'));
  }

  // ---------- 弹珠机：表前放品牌配置，表按品牌排序 ----------
  const pachs = d.rows.filter((g) => g.kind === 'pachinko');
  if (pachs.length) {
    const cfgNode = await brandCfg();
    wrap.appendChild(cfgNode);
    const order = {};
    pachs.forEach((g) => { const b = g.brand || '未分品牌'; order[b] = (order[b] || 0) + 1; });
    pachs.sort((a, b) => (order[b.brand || '未分品牌'] - order[a.brand || '未分品牌'])
      || String(a.brand || '').localeCompare(String(b.brand || ''), 'zh-Hans')
      || String(a.key).localeCompare(String(b.key), 'zh-Hans'));
    wrap.appendChild(makeTable('弹珠机', pachs, 'pachinko'));
  }

  if (EDIT_KEY) {
    const f = wrap.querySelector('.machine__name-edit');
    if (f) { f.focus(); f.select(); }
  }
}
let ADD_KIND = null;
let ADD_BRAND = null;


function closeAddPanel() {
  untrackDlg(closeAddPanel);
  ADD_KIND = null;
  ADD_BRAND = null;
  renderUnits();
}

function addMachineForm(kind) {
  const box = el('div', 'add-panel');
  trackDlg(closeAddPanel);

  // ---------- 品牌 ----------
  let getBrand = () => undefined;
  let brandWrap = null;
  let newIn = null;
  let sel = null;
  if (kind === 'pachinko') {
    brandWrap = el('div', 'add-panel__brand');
    brandWrap.appendChild(el('span', 'add-panel__k', '品牌'));
    sel = el('select', 'input add-panel__sel');
    (BRANDS || []).forEach((b) => {
      const o = el('option', null, b.brand);
      o.value = b.brand;
      sel.appendChild(o);
    });
    sel.appendChild(el('option', null, '＋ 新品牌')).value = '__new__';
    brandWrap.appendChild(sel);

    newIn = el('input', 'input add-panel__newbrand');
    newIn.type = 'text';
    newIn.autocomplete = 'off';
    newIn.placeholder = '新品牌名';
    newIn.setAttribute('aria-label', '新品牌名称');
    newIn.hidden = true;
    brandWrap.appendChild(newIn);

    sel.addEventListener('change', () => {
      newIn.hidden = sel.value !== '__new__';
      if (newIn && !newIn.hidden) newIn.focus();
    });
    box.appendChild(brandWrap);
    getBrand = () => (sel.value === '__new__' ? newIn.value.trim() : sel.value);
  }

  // ---------- 机台列表 ----------
  const bar = el('div', 'add-panel__bar');
  // 纯手工店没有后台可拉，直接用手工录入那一段
  const isManual = (MSHOP && MSHOP.provider === 'manual');
  if (isManual) bar.hidden = true;
  bar.appendChild(el('span', 'add-panel__k', '从后台选择'));
  const countTip = el('span', 'add-panel__count', '');
  bar.appendChild(countTip);
  const pull = el('button', 'btn btn--sm btn--quiet', '重新拉取');
  pull.type = 'button';
  bar.appendChild(pull);
  box.appendChild(bar);

  const listBox = el('div', 'add-panel__list');
  box.appendChild(listBox);

  const foot = el('div', 'add-panel__foot');
  const addSel = el('button', 'btn btn btn--primary', '添加选中');
  addSel.type = 'button';
  addSel.disabled = true;
  const closeBtn = el('button', 'btn btn--quiet', '取消');
  closeBtn.type = 'button';
  closeBtn.addEventListener('click', closeAddPanel);
  foot.appendChild(addSel);
  foot.appendChild(closeBtn);
  box.appendChild(foot);

  let cbs = [];
  const sync = () => {
    const n = cbs.filter((c) => c.checked).length;
    addSel.disabled = n === 0;
    addSel.textContent = n ? ('添加选中 ' + n + ' 台') : '添加选中';
    cbs.forEach((c) => { c.closest('tr').dataset.on = c.checked ? 'true' : 'false'; });
  };

  const load = async () => {
    // 纯手工店没有后台可拉，直接用手工录入
    if ((MSHOP || {}).provider === 'manual') {
      listBox.innerHTML = '';
      return;
    }
    pull.disabled = true;
    listBox.innerHTML = '';
    listBox.appendChild(el('p', 'add-panel__hint', '正在从宝点取最近三天的机台…'));
    try {
      const d = await api('/api/manage/devices?shop_id=' + encodeURIComponent(MSHOP.id));
      const mine = (d.rows || []).filter((x) => x.kind === kind);
      const todo = mine.filter((x) => !x.added);
      const done = mine.filter((x) => x.added);
      listBox.innerHTML = '';
      cbs = [];

      if (!mine.length) {
        countTip.textContent = '';
        listBox.appendChild(el('p', 'add-panel__hint', '宝点最近三天没有这类机台'));
        sync();
        return;
      }
      countTip.textContent = '未添加 ' + todo.length + ' / 共 ' + mine.length;

      if (!todo.length) {
        listBox.appendChild(el('p', 'add-panel__hint', '宝点里的这类机台都已经在系统里了'));
      }

      const tb = el('table', 'tbl add-tbl');
      const body = el('tbody');
      todo.forEach((x) => {
        const tr = el('tr');
        const td0 = el('td', 'add-tbl__cb');
        const cb = el('input');
        cb.type = 'checkbox';
        cb.value = x.comm;
        cb.dataset.name = x.name;
        cb.setAttribute('aria-label', '选择 ' + x.name + ' ' + x.comm);
        cbs.push(cb);
        td0.appendChild(cb);
        tr.appendChild(td0);
        tr.appendChild(el('td', 'name', x.name));
        tr.appendChild(el('td', 'add-tbl__comm', x.comm));
        body.appendChild(tr);
        tb.appendChild(body);
      });
      if (todo.length) {
        tb.appendChild(body);
        listBox.appendChild(tb);
        cbs.forEach((c) => c.addEventListener('change', sync));
      }

      if (done.length) {
        const more = el('details', 'add-panel__done');
        more.appendChild(el('summary', '', '已添加的 ' + done.length + ' 台'));
        const dl = el('ul', 'add-panel__donelist');
        done.forEach((x) => {
          const li = el('li');
          li.appendChild(el('span', null, x.name));
          li.appendChild(el('span', 'add-panel__comm', x.comm));
          dl.appendChild(li);
        });
        more.appendChild(dl);
        listBox.appendChild(more);
      }
      sync();
    } catch (e) {
      listBox.innerHTML = '';
      listBox.appendChild(el('p', 'add-panel__hint', String(e.message || e)));
    } finally {
      pull.disabled = false;
    }
  };

  pull.addEventListener('click', load);

  addSel.onclick = async () => {
    const picked = cbs.filter((c) => c.checked);
    if (!picked.length) return;
    const br = getBrand();
    if (kind === 'pachinko' && !br) { toast('先选品牌', 'bad'); return; }
    addSel.disabled = true;
    addSel.textContent = '添加中…';
    let ok = 0;
    for (const cb of picked) {
      try {
        await api('/api/manage/unit/save', {
          shop_id: MSHOP.id,
          name: cb.dataset.name + ' ' + cb.value,
          comms: cb.value,
          kind,
          brand: kind === 'pachinko' ? br : undefined,
          shared: false,
        });
        ok += 1;
      } catch (e) { /* 单台失败不影响其他 */ }
    }
    toast('已添加 ' + ok + ' 台');
    untrackDlg(closeAddPanel);
    ADD_KIND = null;
    ADD_BRAND = null;
    BRANDS = null;
    await renderUnits();
  };

  // ---------- 手工添加 ----------
  const manual = el('details', 'add-panel__manual');
  if ((MSHOP || {}).provider === 'manual') manual.open = true;
  manual.appendChild(el('summary', '', '后台里没有，手工录'));
  const form = el('div', 'add-form');

  const f1 = el('label', 'field');
  f1.appendChild(el('span', 'field__label', '机台名'));
  const name = el('input', 'input');
  name.type = 'text';
  name.autocomplete = 'off';
  name.placeholder = kind === 'pachinko' ? '塔兰弹珠机-017' : '凤凰城';
  f1.appendChild(name);
  form.appendChild(f1);

  // 卡头：P1 / P2 / … 一行一个。填了才跟后台比对；留空就是只抄表的机台
  const f2 = el('div', 'field');
  f2.appendChild(el('span', 'field__label', '卡头通讯ID（留空＝只抄表，不比对）'));
  const ul = el('ul', 'mf__chips');
  ul.setAttribute('aria-label', '卡头通讯ID');
  f2.appendChild(ul);

  const XSvg = '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M3 3l6 6M9 3l-6 6" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>';

  function renumber() {
    [...ul.querySelectorAll('.chip--edit')].forEach((li, i) => {
      const b = li.querySelector('.chip__p');
      if (b) b.textContent = 'P' + (i + 1);
    });
  }

  function addChip(val) {
    const li = el('li', 'chip chip--edit');
    li.appendChild(el('b', 'chip__p', 'P1'));
    const inp = el('input', 'chip__in');
    inp.type = 'text';
    inp.inputMode = 'numeric';
    inp.autocomplete = 'off';
    inp.value = val || '';
    inp.placeholder = '通讯ID';
    inp.size = Math.max(6, (val || '').length);
    inp.setAttribute('aria-label', '卡头通讯ID');
    inp.addEventListener('input', () => { inp.size = Math.max(6, inp.value.length); });
    inp.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); save.click(); }
    });
    li.appendChild(inp);
    const x = el('button', 'chip__x');
    x.type = 'button';
    x.setAttribute('aria-label', '删掉这个卡头');
    x.innerHTML = XSvg;
    x.addEventListener('click', () => {
      li.remove();
      renumber();
      const first = ul.querySelector('.chip__in');
      if (first) first.focus();
    });
    li.appendChild(x);
    ul.appendChild(li);
    renumber();
    return inp;
  }

  addChip('');

  const addLi = el('li', 'chip chip--add');
  const addBtn = el('button', 'chip__add');
  addBtn.type = 'button';
  addBtn.setAttribute('aria-label', '加一个卡头');
  addBtn.innerHTML = '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 2.5v7M2.5 6h7" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>';
  addBtn.addEventListener('click', () => {
    const inp = addChip('');
    if (inp) inp.focus();
  });
  addLi.appendChild(addBtn);
  ul.appendChild(addLi);
  form.appendChild(f2);

  const mActs = el('div', 'add-form__acts');
  const save = el('button', 'btn btn--sm btn--primary', '保存');
  save.type = 'button';
  mActs.appendChild(save);
  form.appendChild(mActs);
  manual.appendChild(form);
  box.appendChild(manual);

  save.addEventListener('click', async () => {
    const nm = name.value.trim();
    const parts = [...ul.querySelectorAll('.chip__in')].map((i) => i.value.trim()).filter(Boolean);
    if (!nm) { toast('填机台名', 'bad'); if (name) name.focus(); return; }
    // 卡头可以留空：这家店里可能既有取数比对的机台，也有纯抄表的
    // （嘻哈卡卡 20 台带卡头 + 36 台双胞胎，2026-12-12）
    if (new Set(parts).size !== parts.length) { toast('卡头有重复', 'bad'); return; }
    const br = getBrand();
    if (kind === 'pachinko' && !br) { toast('先选品牌', 'bad'); return; }
    save.disabled = true;
    try {
      await api('/api/manage/unit/save', {
        shop_id: MSHOP.id, name: nm, comms: parts.join(','), kind,
        brand: kind === 'pachinko' ? br : undefined,
        shared: parts.length > 1, strict: true,
      });
      toast('已新增');
      untrackDlg(closeAddPanel);
      ADD_KIND = null;
      ADD_BRAND = null;
      BRANDS = null;
      await renderUnits();
    } catch (e) {
      toast(String(e.message || e), 'bad');
      save.disabled = false;
    }
  });

  load();
  return box;
}

let BRANDS = null;
let BRANDS_SHOP = null;
let BRANDS_SHOP_DATA = null;

// 门店参数：珠值 / 卡值 / 一币几珠 —— 价格按店走，不跟品牌走
function shopParamsBlock() {
  const v = BRANDS_SHOP_DATA || {};
  const box = el('div', 'brand-cfg__params');
  const mk = (label, key, val, hint) => {
    const f = el('label', 'machine-cfg__f');
    f.appendChild(el('span', 'machine-cfg__k', label));
    const i = el('input', 'input machine-cfg__in');
    i.type = 'text';
    i.inputMode = 'decimal';
    i.value = (val === null || val === undefined) ? '' : String(val);
    i.placeholder = hint;
    i.setAttribute('aria-label', label);
    f.appendChild(i);
    box.appendChild(f);
    return i;
  };
  const iBead = mk('珠值（元/珠）', 'bead_value', v.bead_value, '留空');
  const iCard = mk('卡值（元/张）', 'card_value', v.card_value, '留空');
  const iPer = mk('一币几珠', 'beads_per_coin', v.beads_per_coin, '默认 1');
  const b = el('button', 'btn btn--sm btn--primary', '保存参数');
  b.type = 'button';
  b.addEventListener('click', async () => {
    b.disabled = true;
    try {
      const r = await api('/api/manage/shop/values', {
        shop_id: MSHOP.id,
        bead_value: iBead.value.trim(),
        card_value: iCard.value.trim(),
        beads_per_coin: iPer.value.trim(),
      });
      BRANDS_SHOP_DATA = { ...(BRANDS_SHOP_DATA || {}), ...r };
      toast('已保存');
      if (S.view === 'recon') await loadRecon();
    } catch (e) {
      toast(String(e.message || e), 'bad');
    }
    b.disabled = false;
  });
  box.appendChild(b);
  return box;
}

function fillBrandOptions() {
  let dl = $('brandOptions');
  if (!dl) {
    dl = el('datalist');
    dl.id = 'brandOptions';
    document.body.appendChild(dl);
  }
  dl.innerHTML = '';
  (BRANDS || []).forEach((b) => {
    const o = el('option');
    o.value = b.brand;
    o.label = b.label || b.brand;
    dl.appendChild(o);
  });
}

async function brandCfg() {
  const box = el('div', 'brand-cfg');
  const head = el('div', 'brand-cfg__head');
  head.appendChild(el('span', 'brand-cfg__t', '机台品牌'));
  box.appendChild(head);

  if (!BRANDS || BRANDS_SHOP !== MSHOP.id) {
    box.appendChild(el('p', 'brand-cfg__sub', '读取中'));
    try {
      const d = await api('/api/brand/list?shop_id=' + encodeURIComponent(MSHOP.id));
      BRANDS = d.rows;
      BRANDS_SHOP = MSHOP.id;
      BRANDS_SHOP_DATA = d.shop || null;
      fillBrandOptions();
    } catch (e) {
      box.appendChild(el('p', 'brand-cfg__sub', String(e.message || e)));
      return box;
    }
    box.innerHTML = '';
    box.appendChild(head);
  }

  if (BRANDS_SHOP_DATA) box.appendChild(shopParamsBlock());

  const tb = el('table', 'tbl tbl--tight brand-tbl');
  const thead = el('thead');
  const hr = el('tr');
  ['品牌', '台数', '玩法', '总出珠计法', '投币数', '操作'].forEach((t, i) => {
    const th = el('th', i === 1 ? 'num' : '', t);
    th.scope = 'col';
    hr.appendChild(th);
  });
  thead.appendChild(hr);
  tb.appendChild(thead);

  const body = el('tbody');
  BRANDS.forEach((b) => {
    const tr = el('tr');
    const bName = el('td', 'name', b.label || b.brand);
    bName.dataset.label = '品牌';
    tr.appendChild(bName);
    const bUnits = el('td', 'num', String(b.units));
    bUnits.dataset.label = '台数';
    tr.appendChild(bUnits);
    const modeName = ({ swipe_bead_card: '刷卡出珠出卡', swipe_card: '刷卡出卡',
      bead_card: '投珠出卡', bead_out_card: '投珠出珠出卡' })[b.mode] || b.mode;
    const bMode = el('td', '', modeName + ' · ' + ((b.fields || []).length || 0) + ' 个数');
    bMode.dataset.label = '玩法';
    tr.appendChild(bMode);
    const bIncl = el('td', '', b.out_incl === false ? '总出珠不含投币出珠' : '总出珠含投币出珠');
    bIncl.dataset.label = '总出珠计法';
    tr.appendChild(bIncl);
    const bIn = el('td', '', b.hide_in ? '不显示' : '显示');
    bIn.dataset.label = '投币数';
    tr.appendChild(bIn);
    const td = el('td');
    const b2 = el('button', 'btn btn--sm brand-edit', '编辑');
    b2.type = 'button';
    b2.setAttribute('aria-label', '编辑品牌 ' + (b.label || b.brand));
    b2.addEventListener('click', () => brandDialog(b));
    td.appendChild(b2);
    tr.appendChild(td);
    body.appendChild(tr);
  });
  tb.appendChild(body);
  box.appendChild(tb);
  return box;
}

function brandDialog(b) {
  const scrim = el('div', 'scrim');
  const dlg = el('div', 'dlg');
  dlg.setAttribute('role', 'dialog');
  dlg.setAttribute('aria-modal', 'true');
  dlg.appendChild(el('h2', 'dlg__t', '品牌设置'));

  const nameWrap = el('label', 'machine-cfg__f');
  nameWrap.appendChild(el('span', 'machine-cfg__k', '名称'));
  const nameIn = el('input', 'input');
  nameIn.type = 'text';
  nameIn.value = b.label || b.brand;
  nameIn.setAttribute('aria-label', '品牌名称');
  nameWrap.appendChild(nameIn);
  dlg.appendChild(nameWrap);

  const MODES = [
    ['swipe_bead_card', '刷卡出珠出卡'],
    ['swipe_card', '刷卡出卡'],
    ['bead_card', '投珠出卡'],
    ['bead_out_card', '投珠出珠出卡'],
  ];
  let mode = b.mode;
  let outIncl = b.out_incl === false ? '0' : '1';
  // 每种玩法下面补一行「机器怎么走」：光看名称看不出刷完卡以后是取珠还是直接出卡
  const MODE_FIELDS = {
    swipe_bead_card: ['in_r', 'p_tokens', 'p_out', 'p_cards'],
    swipe_card: ['in_r', 'p_cards'],
    bead_card: ['p_tokens', 'p_cards'],
    bead_out_card: ['p_tokens', 'p_out', 'p_cards'],
  };
  const MODE_FLOW = {
    swipe_bead_card: ['刷卡取珠', '投珠', '出珠、出卡'],
    swipe_card: ['刷卡', '出卡'],
    bead_card: ['投珠', '出卡'],
    bead_out_card: ['投珠', '出珠', '出卡'],
  };
  let hideIn = !!b.hide_in;
  const modeSub = (k) => {
    const parts = (MODE_FLOW[k] || []).filter((p) => !(hideIn && p.indexOf('刷卡') === 0));
    const fs = (MODE_FIELDS[k] || []).filter((f) => !(hideIn && f === 'in_r'));
    return parts.join(' → ') + '（' + fs.length + ' 个）';
  };
  const subNodes = [];

  const mkGroup = (label, opts, cur, onPick, subFn) => {
    dlg.appendChild(el('p', 'brand-cfg__sub', label));
    const list = el('div', 'mode-list mode-list--row');
    const rs = [];
    opts.forEach(([k, text]) => {
      const f = el('label', 'mode');
      const r = el('input');
      r.type = 'radio';
      r.name = label;
      r.value = k;
      r.checked = k === cur;
      rs.push(r);
      f.appendChild(r);
      const txt = el('span', 'mode__txt');
      txt.appendChild(el('b', null, text));
      if (subFn) {
        const d = el('span', 'mode__d', subFn(k));
        txt.appendChild(d);
        subNodes.push({ k, d });
      }
      f.appendChild(txt);
      if (k === cur) f.dataset.on = 'true';
      r.addEventListener('change', () => {
        list.querySelectorAll('.mode').forEach((x) => { delete x.dataset.on; });
        if (r.checked) f.dataset.on = 'true';
        onPick(k);
      });
      list.appendChild(f);
    });
    dlg.appendChild(list);
    return rs;
  };

  mkGroup('玩法', MODES, mode, (v) => { mode = v; }, modeSub);
  mkGroup('总出珠怎么算', [['1', '含投币出珠'], ['0', '不含投币出珠']], outIncl,
    (v) => { outIncl = v; });
  dlg.appendChild(el('p', 'brand-cfg__sub',
    '含投币出珠：机器上显示的总出珠，把投币换出来的珠也算进去了。'
    + '不含投币出珠：总出珠里只有中奖出的珠，投币换的不算。'));

  // 有些机器的码表上看不到「投币数」：勾上之后，玩法里就算有这一项也不显示
  dlg.appendChild(el('p', 'brand-cfg__sub', '码表'));
  const hideWrap = el('label', 'mode');
  const hideCb = el('input');
  hideCb.type = 'checkbox';
  hideCb.checked = hideIn;
  hideCb.addEventListener('change', () => {
    hideIn = hideCb.checked;
    hideWrap.dataset.on = hideIn ? 'true' : 'false';
    subNodes.forEach((s) => { s.d.textContent = modeSub(s.k); });
  });
  if (hideIn) hideWrap.dataset.on = 'true';
  hideWrap.appendChild(hideCb);
  const hideTxt = el('span', 'mode__txt');
  hideTxt.appendChild(el('b', null, '不显示投币数'));
  hideTxt.appendChild(el('span', null, '勾上后抄表只填投珠、出珠、出卡'));
  hideWrap.appendChild(hideTxt);
  dlg.appendChild(hideWrap);

  const acts = el('div', 'dlg__acts');
  const cancel = el('button', 'btn btn--quiet', '取消');
  cancel.type = 'button';
  const closeBrand = () => { untrackDlg(closeBrand); scrim.remove(); };
  cancel.addEventListener('click', closeBrand);
  const save = el('button', 'btn btn--primary', '保存');
  save.type = 'button';
  save.addEventListener('click', async () => {
    save.disabled = true;
    try {
      await api('/api/manage/brand/flags',
        { brand: b.brand, label: nameIn.value.trim() || b.brand, mode,
          out_incl: outIncl, hide_in: hideIn ? 1 : 0 });
      BRANDS = null;
      closeBrand();
      await renderUnits();
      await loadEntry();
      if (S.view === 'recon') await loadRecon();
      toast('已保存');
    } catch (e) {
      toast(String(e.message || e), 'bad');
      save.disabled = false;
    }
  });
  acts.appendChild(cancel);
  acts.appendChild(save);
  dlg.appendChild(acts);
  scrim.appendChild(dlg);
  document.body.appendChild(scrim);
  trackDlg(closeBrand);
  save.focus();
}

function renderMachineView(card, g) {
  const isOff = g.active === false;
  if (isOff) card.classList.add('machine--off');
  card.setAttribute('aria-labelledby', 'm-' + slug(g.key));

  const head = el('header', 'machine__head');
  const h = el('h3', 'machine__name', g.key);
  h.id = 'm-' + slug(g.key);
  head.appendChild(h);
  if (g.kind === 'pachinko') head.appendChild(el('span', 'machine__tag', '弹珠'));
  if (isOff) head.appendChild(el('span', 'machine__tag machine__tag--off', '已停用'));
  head.appendChild(el('span', 'machine__meta',
    g.heads + ' 个卡头'));
  if (g.merged) head.appendChild(el('span', 'machine__tag machine__tag--shared', '共用码表'));
  card.appendChild(head);

  const ul = el('ul', 'machine__comms');
  ul.setAttribute('aria-label', g.key + ' 的卡头');
  (g.pcomms || []).forEach((x) => {
    const li = el('li', 'chip chip--pos');
    li.appendChild(el('b', null, (x.p || '未标') + '：'));
    li.appendChild(el('span', null, x.comm));
    ul.appendChild(li);
  });
  card.appendChild(ul);

  const foot = el('footer', 'machine__foot');

  const edit = el('button', 'btn btn--sm', '编辑');
  edit.type = 'button';
  edit.setAttribute('aria-label', '编辑机台 ' + g.key);
  edit.addEventListener('click', () => { EDIT_KEY = g.key; renderUnits(); });
  foot.appendChild(edit);

  // 码表倍数：币 = 码表读数 × 倍数。按币计填 1，按分计填 0.01，翻倍填 2
  const mid = g.machine_id || (g.units && g.units[0] && g.units[0].machine_id);
  if (!isOff && mid) {
    const cached = window.__MF && window.__MF[mid];
    const rawF = cached !== undefined ? cached
      : (g.meter_factor
        || (g.units && g.units[0] && g.units[0].meter_factor) || null);
    const cur = rawF ? Number(rawF) : null;
    const bf = el('button', 'btn btn--sm btn--quiet',
      '码表倍数' + (cur ? (cur >= 1 ? ' ×' + cur : ' ÷' + Math.round(1 / cur)) : ''));
    bf.type = 'button';
    bf.title = '码表读数 × 倍数 = 币；按分计的机器填 0.01';
    bf.addEventListener('click', () => openFactorDialog(mid, cur));
    foot.appendChild(bf);
  }

  if (!isOff && !g.merged && g.heads > 1) {
    const b = el('button', 'btn btn--sm btn--quiet', '合并成一台');
    b.type = 'button';
    b.setAttribute('aria-label', '把 ' + g.key + ' 的 ' + g.heads + ' 个卡头合并成一台');
    b.addEventListener('click', () => mergeMachine(g));
    foot.appendChild(b);
  }

  if (!isOff && g.merged) {
    const sp = el('button', 'btn btn--sm btn--quiet', '拆分');
    sp.type = 'button';
    sp.setAttribute('aria-label', '把 ' + g.key + ' 拆回每个卡头一个码表');
    sp.addEventListener('click', async () => {
      const ok = await UI.confirm({
        title: '拆分这台机',
        body: '「' + g.key + '」会拆回 ' + g.comms.length + ' 个卡头，每个卡头各自一个码表。',
        okText: '拆分',
      });
      if (!ok) return;
      try {
        await api('/api/units', {
          shop_id: MSHOP.id,
          unit_id: g.units[0].id,
          shared: 0,
        });
        toast('已拆开：每个卡头一个码表');
        renderUnits();
      } catch (e) { toast(String(e.message || e), 'bad'); }
    });
    foot.appendChild(sp);
  }

  const ret = el('button', 'btn btn--sm btn--quiet', isOff ? '启用' : '停用');
  ret.type = 'button';
  ret.setAttribute('aria-label', (isOff ? '启用' : '停用') + '机台 ' + g.key);
  ret.addEventListener('click', async () => {
    const ok = await UI.confirm({
      title: (isOff ? '启用' : '停用') + '「' + g.key + '」？',
      body: isOff
        ? '启用后核对页会重新要求填写这台机。'
        : '停用后核对页不再要求填写，历史读数保留；设置页里会灰着显示，随时可启用。',
      okText: isOff ? '启用' : '停用',
    });
    if (!ok) return;
    try {
      const mid = (g.units && g.units[0] && g.units[0].machine_id) || g.machine_id;
      if (!mid) { toast('这台机还没归到机台，先编辑保存一次', 'bad'); return; }
      // retire=1 停用 / 0 启用
      const wantRetire = !isOff;
      await api('/api/manage/machine/retire',
        { shop_id: MSHOP.id, machine_id: mid, retire: wantRetire ? 1 : 0 });
      toast(wantRetire ? '已停用' : '已启用');
      renderUnits();
    } catch (e) { toast(String(e.message || e), 'bad'); }
  });
  foot.appendChild(ret);

  const del = el('button', 'btn btn--sm btn--danger-ghost', '删除');
  del.type = 'button';
  del.setAttribute('aria-label', '删除机台 ' + g.key);
  del.addEventListener('click', async () => {
    const hint = await api('/api/manage/delete-hint').catch(() => ({ hint: true }));
    if (hint.hint) {
      const r = await UI.confirm({
        title: '删除「' + g.key + '」？',
        warn: '这台机的历史数据会全部消失，删了不能恢复。',
        body: '读数、照片、核对记录会一起删掉。',
        okText: '删除',
        danger: true,
        extraCheckbox: '以后不再提醒',
      });
      if (!r) return;
      if (r && r.checked) await api('/api/manage/delete-hint', { enabled: false }).catch(() => {});
    }
    try {
      const res = await api('/api/manage/machine/delete',
        { shop_id: MSHOP.id,
          machine_id: (g.units && g.units[0] && g.units[0].machine_id) || g.machine_id });
      toast('已删除「' + (res.name || g.key) + '」（读数 ' + (res.readings || 0)
        + ' 条、照片 ' + (res.photos || 0) + ' 张）');
      renderUnits();
    } catch (e) { toast(String(e.message || e), 'bad'); }
  });
  if (S.role !== 'store') foot.appendChild(del);   // 门店不能删机台


  card.appendChild(foot);
}

function slug(t) {
  return String(t).replace(/[^\w\u4e00-\u9fa5]+/g, '-');
}

function renderMachineEdit(card, g) {
  card.dataset.editing = 'true';
  card.setAttribute('aria-label', '编辑机台 ' + g.key);

  const rowN = el('div', 'mf__row');
  rowN.appendChild(el('span', 'mf__k', '名称'));
  const nameIn = el('input', 'input mf__name');
  nameIn.type = 'text';
  nameIn.autocomplete = 'off';
  nameIn.value = g.key;
  nameIn.setAttribute('aria-label', '机台名');
  rowN.appendChild(nameIn);
  card.appendChild(rowN);

  // 品牌（只对弹珠机）：跟在名称右边，就一个正常大小的下拉，不占一整行
  let brandVal = g.brand || '';
  if ((g.kind || 'pusher') === 'pachinko') {
    rowN.appendChild(el('span', 'mf__k mf__k--inline', '品牌'));
    const wrap = el('div', 'pick mf__brand');
    const btn = el('button', 'pick__btn');
    btn.type = 'button';
    btn.setAttribute('aria-haspopup', 'listbox');
    btn.setAttribute('aria-expanded', 'false');
    btn.setAttribute('aria-label', '机台品牌');
    const valEl = el('span', 'pick__val');
    btn.appendChild(valEl);
    btn.insertAdjacentHTML('beforeend', UI.CHEV);
    const pop = el('ul', 'pick__pop');
    pop.hidden = true;
    pop.setAttribute('role', 'listbox');
    wrap.appendChild(btn);
    wrap.appendChild(pop);
    rowN.appendChild(wrap);

    const picker = UI.picker({
      btn, pop, valueEl: valEl,
      getItems: () => (BRANDS || []).map((b) => ({
        label: b.label || b.brand,
        value: b.brand,
        selected: b.brand === brandVal,
      })),
      onPick: (it) => { brandVal = it.value; picker.set(it.label); },
    });
    picker.set(brandVal || '选择品牌');
  }

  // 卡头
  const rowC = el('div', 'mf__row mf__row--top');
  rowC.appendChild(el('span', 'mf__k', '卡头'));
  const ul = el('ul', 'mf__chips');
  ul.setAttribute('aria-label', '通讯ID');
  rowC.appendChild(ul);
  card.appendChild(rowC);

  const XSvg = '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M3 3l6 6M9 3l-6 6" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>';

  function addChip(val, p) {
    const li = el('li', 'chip chip--edit');
    // 每个卡头记住自己占哪个 P 位：删掉上面一行不会让下面的往上顶
    const hasPos = /^P\d+$/.test(String(p || ''));
    if (hasPos) li.dataset.pos = String(p).slice(1);
    li.appendChild(el('b', 'chip__p', hasPos ? p : '新'));
    const inp = el('input', 'chip__in');
    inp.type = 'text';
    inp.inputMode = 'numeric';
    inp.autocomplete = 'off';
    inp.value = val || '';
    inp.size = Math.max(4, (val || '').length);
    inp.setAttribute('aria-label', '通讯ID');
    inp.addEventListener('input', () => { inp.size = Math.max(4, inp.value.length); });
    inp.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); saveBtn.click(); }
    });
    li.appendChild(inp);
    const x = el('button', 'chip__x');
    x.type = 'button';
    x.setAttribute('aria-label', '删除这个卡头');
    x.innerHTML = XSvg;
    x.addEventListener('click', () => {
      li.remove();
      renumber();
      refreshMeta();
      const first = ul.querySelector('.chip__in');
      if (first) first.focus();
    });
    li.appendChild(x);
    ul.appendChild(li);
    return inp;
  }

  const posOf = {};
  (g.pcomms || []).forEach((x) => { posOf[String(x.comm)] = x.p; });
  g.comms.forEach((c) => addChip(c, posOf[String(c)] || ''));

  const addLi = el('li', 'chip chip--add');
  const addBtn = el('button', 'chip__add');
  addBtn.type = 'button';
  addBtn.setAttribute('aria-label', '加一个卡头');
  addBtn.innerHTML = '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 2.5v7M2.5 6h7" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>';
  addBtn.addEventListener('click', () => {
    const inp = addChip('', '');
    renumber();
    refreshMeta();
    inp.focus();
  });
  addLi.appendChild(addBtn);
  ul.appendChild(addLi);

  function renumber() {
    // 老卡头保留原 P 位（删一行不影响别人），新加的显示「新」，保存时补空出来的格子
    [...ul.querySelectorAll('.chip--edit')].forEach((li) => {
      const b = li.querySelector('.chip__p');
      if (!b) return;
      b.textContent = li.dataset.pos ? 'P' + li.dataset.pos : '新';
    });
  }

  function refreshMeta() {
    const n = ul.querySelectorAll('.chip__in').length;
    $('machineLive').textContent = '现在 ' + n + ' 个卡头';
  }

  const foot = el('footer', 'mf__acts');

  const cancel = el('button', 'btn btn--sm btn--quiet', '取消');
  cancel.type = 'button';
  cancel.addEventListener('click', () => { EDIT_KEY = null; renderUnits(); });
  foot.appendChild(cancel);

  const saveBtn = el('button', 'btn btn--sm btn--primary', '保存');
  saveBtn.type = 'button';
  saveBtn.addEventListener('click', async () => {
    const nm = nameIn.value.trim();
    const chips = [...ul.querySelectorAll('.chip--edit')];
    const cm = chips.map((li) => li.querySelector('.chip__in').value.trim()).filter(Boolean);
    // 连「这一行是 P 几」一起提交：行内换 ID 不动位置，删行也不让后面的上移
    const slots = chips.map((li) => {
      const v = li.querySelector('.chip__in').value.trim();
      return v ? ((li.dataset.pos || 0) + ':' + v) : '';
    }).filter(Boolean).join(',');
    if (!nm) { toast('填机台名', 'bad'); nameIn.focus(); return; }
    if (!cm.length) { toast('至少留一个通讯ID', 'bad'); return; }
    saveBtn.disabled = true;
    saveBtn.dataset.loading = 'true';
    card.dataset.saving = 'true';
    try {
      const brand = (g.kind || 'pusher') === 'pachinko' ? (brandVal || '').trim() : undefined;
      if (g.units.length > 1) {
        await api('/api/manage/machine/save', {
          shop_id: MSHOP.id, ids: g.units.map((u) => u.id),
          name: nm, comms: cm.join(','), slots, shared: cm.length > 1, brand,
        });
      } else {
        await api('/api/manage/unit/save', {
          id: g.units[0].id, shop_id: MSHOP.id,
          name: nm, comms: cm.join(','), slots, shared: cm.length > 1, brand,
        });
      }
      BRANDS = null;
      toast('已保存');
      EDIT_KEY = null;
      await renderUnits();
    } catch (e) {
      toast(String(e.message || e), 'bad');
    } finally {
      saveBtn.disabled = false;
      saveBtn.dataset.loading = 'false';
      card.dataset.saving = 'false';
    }
  });
  foot.appendChild(saveBtn);

  card.appendChild(foot);

  card.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { EDIT_KEY = null; renderUnits(); }
  });
  nameIn.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); saveBtn.click(); }
  });
}

async function mergeMachine(g) {
  const ok = await UI.confirm({
    title: '合并成一台',
    body: '「' + g.key + '」的 ' + g.comms.length + ' 个卡头算一台机，只有一块码表，以后只填一个读数；卡头不动，随时能拆开。',
    okText: '合并',
  });
  if (!ok) return;
  try {
    await api('/api/units', {
      shop_id: MSHOP.id,
      unit_id: g.units[0].id,
      shared: 1,
    });
    toast('已合并：' + g.key + '（' + g.comms.length + ' 个卡头，填 1 个数）');
    await renderUnits();
  } catch (e) {
    toast(String(e.message || e), 'bad');
  }
}

/* ------------------------------------------------------------ 启动 */
let shopPicker = null;
var dayPicker = null;   // var 是为了让 loadEntry 在初始化前调用时能安全判空

// 没登录不在应用里停：直接去任务平台登录，登录完回到当前这一页
function showGate() {
  const key = 'meter_sso_at';
  const last = Number(sessionStorage.getItem(key) || 0);
  if (Date.now() - last < 15000) {
    showBlocked('登录成功了，但码表没认出你的账号，请联系总部');
    return;
  }
  sessionStorage.setItem(key, String(Date.now()));
  const next = ssoNext();
  location.replace(ssoLoginUrl(next) || ('/cwsj/?next=' + encodeURIComponent(next)));
}

/* 单点登录：没登录就跳任务平台登录页，登录完回到当前这一页（含 ?c= 和 #视图） */
function ssoNext() {
  return location.pathname + location.search + location.hash;
}

function ssoLoginUrl(next) {
  try {
    const u = new URL(CFG.login_path || '../', location.href);
    if (next) u.searchParams.set('next', next);
    return u.href;
  } catch (_) {
    return '';
  }
}

function ssoRedirect() {
  // 刚跳回来又要跳，说明登录了但码表不认这个账号，别死循环
  const key = 'meter_sso_at';
  const last = Number(sessionStorage.getItem(key) || 0);
  if (Date.now() - last < 15000) {
    showBlocked('登录成功了，但码表没认出你的账号，请联系总部');
    return;
  }
  sessionStorage.setItem(key, String(Date.now()));
  location.replace(ssoLoginUrl(ssoNext()));
}

function showSsoBar() {
  if (SSO_BAR || !CFG.sso || !S.me || document.getElementById('ssoBar')) return;
  const bar = document.createElement('div');
  bar.id = 'ssoBar';
  bar.setAttribute('role', 'alert');
  bar.style.cssText = 'position:fixed;left:0;right:0;bottom:0;z-index:9999;display:flex;'
    + 'gap:14px;align-items:center;justify-content:center;padding:10px 16px;'
    + 'background:#fef3f2;border-top:1px solid #fecdca;color:#b42318;'
    + 'font:14px/1.5 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif';
  const t = document.createElement('span');
  t.textContent = '登录已过期，这次保存没有成功';
  const a = document.createElement('a');
  a.textContent = '去登录';
  a.href = ssoLoginUrl(ssoNext());
  a.style.cssText = 'color:#b42318;font-weight:600;text-decoration:underline';
  a.addEventListener('click', () => sessionStorage.removeItem('meter_sso_at'));
  bar.appendChild(t);
  bar.appendChild(a);
  document.body.appendChild(bar);
  SSO_BAR = bar;
}

/* 不用码表登录页时的提示页（账号没绑定、登录后仍认不出） */
function showBlocked(msg) {
  $('gate').hidden = false;
  document.querySelector('.app').hidden = true;
  document.body.dataset.gate = '1';
  const box = $('gateBlock');
  if (box) {
    box.hidden = false;
    $('gateBlockMsg').textContent = msg;
    const a = $('gateBlockLink');
    if (a) {
      // 单点登录：回任务平台重新登录；口令模式：也一样回任务平台，别把登录表单和错误混在一张卡里
      a.href = CFG.sso
        ? (ssoLoginUrl(location.pathname) || '#')
        : ('/cwsj/?next=' + encodeURIComponent(location.href.split('?')[0].split('#')[0]));
    }
  }
}

async function boot() {
  try { CFG = await api('/api/public/config'); } catch (_) { /* 老服务没有这个接口 */ }
  if (CFG.sso && !getToken()) { ssoRedirect(); return; }
  let me = null;
  try {
    me = await api('/api/me');
  } catch (e) {
    localStorage.removeItem(TOKEN_KEY);
    if (CFG.sso && e.status === 401) { ssoRedirect(); return; }
    if (e.status === 401) { showGate(); return; }
    // 不是没登录，是服务不通：给提示卡，别把人往登录页甩
    showBlocked('连不上服务（' + String(e.message || e) + '），刷新重试；反复出现请联系总部');
    return;
  }
  S.me = me;
  S.role = (me.type === 'store' || me.isStore) ? 'store' : 'hq';
  $('gate').hidden = true;
  const box = $('gateBlock');
  if (box) box.hidden = true;
  document.querySelector('.app').hidden = false;
  delete document.body.dataset.gate;

  if ((me.type === 'store' || me.isStore) && !me.bound) {
    const m = '任务平台里你的门店是「' + (me.cwsj_name || '?')
      + '」，还没和码表系统对上，请联系总部';
    // 已经登录过了，只是门店没对上：只给一张提示卡，别再摆账号密码
    showBlocked(m);
    return;
  }


  const b = await api('/api/bootstrap');
  S.shopId = b.shop_id;
  S.shops = b.shops;
  S.provider = ((b.shops || []).find((x) => x.id === S.shopId) || {}).provider || 'baodian';
  S.maxDay = b.max_day || S.editDay;
  S.units = b.units;
  fitKind();
  S.bdOk = b.baodian_ok;
  S.day = b.edit_day || b.today;
  S.editDay = b.edit_day || b.today;
  // 门店日期的上界就是今天：以前这个值没赋值，日历能把未来几天也点出来
  S.today = b.today || S.editDay;
  S.brand = b.brand || null;
  S.brandFlags = b.brand_flags || { mode: 'swipe_bead_card' };
  S.pachFields = (b.brand_flags && b.brand_flags.fields)
    || ['in_r', 'p_tokens', 'p_out', 'p_cards'];
  S.meterUnit = (b.brand_flags && b.brand_flags.unit) || 'coin';

  const conn = $('conn');
  conn.dataset.state = S.bdOk ? 'ok' : 'bad';
  $('connText').textContent = (S.provider || 'baodian') === 'baodian'
    ? (S.bdOk ? '宝点已连接' : '宝点登录')
    : provLabel() + '取数';

  const shop = S.shops.find((s) => s.id === S.shopId);
  shopPicker = UI.picker({
    btn: $('shopBtn'),
    pop: $('shopPop'),
    valueEl: $('shopVal'),
    getItems: () => {
      if (S.role === 'store') {
        const me = S.shops.find((x) => x.id === S.shopId);
        return me ? [{ label: me.name, value: me.id, selected: true }] : [];
      }
      return S.shops.map((s) => ({
        label: s.name,
        value: s.id,
        group: s.group_name || '未分组',
        selected: s.id === S.shopId,
      }));
    },
    onPick: async (it) => {
      S.shopId = it.value;
      S.provider = ((S.shops || []).find((x) => x.id === S.shopId) || {}).provider || 'baodian';
      shopPicker.set(it.label);
      await api('/api/shops', { name: it.label }).catch(() => {});
      const bb = await api('/api/bootstrap');
      S.units = bb.units;
      fitKind();
      // 设置页正停在某家店的机台里：换店要退回门店列表，否则还按上一家店操作
      if (S.view === 'settings') {
        MSHOP = null;
        MUNIT = null;
        MGROUP = null;
        EDIT_KEY = null;
        const up = $('unitPane');
        const sp = $('shopPane');
        if (up) up.hidden = true;
        if (sp) sp.hidden = false;
        await loadSettings();
      }
await loadEntry();
      if (S.view === 'recon') loadRecon();
      if (S.view === 'overview') loadOverview();
      refreshBdState();
    },
  });
  shopPicker.set(shop ? shop.name : '未选门店');

  dayPicker = UI.dayBar({
    btn: $('dayBtn'),
    pop: $('dayPop'),
    valueEl: $('dayVal'),
    prevBtn: $('dayPrev'),
    nextBtn: $('dayNext'),
    value: S.day,
    // 核对页（含总部各店列表）按区间看，其余页面还是单日
    rangeMode: rangeView,
    rangeFrom: rangeOf() ? rangeOf().from : '',
    rangeTo: rangeOf() ? rangeOf().to : '',
    // 门店：填写页只能昨天/今天；核对页可以往前翻任意历史
    min: () => '',  // 门店也能往前翻：更早的日期只读，改不了（服务端 can_edit 兜底）
    max: () => (S.role === 'store' ? S.today : (S.maxDay || S.editDay)),
    // 「能改」的边界和「能看」的边界不是一回事：总部哪一天都能改，不用提示
    hint: () => (S.role === 'store' ? '只有今天和昨天能改' : ''),
    onChange: async (v) => {
      S.day = v;
      S.range = null;
      if (S.view === 'entry') await loadEntry();
      else if (S.view === 'recon') await loadRecon();
      else if (S.view === 'hq') await loadHqList();
      else if (S.view === 'overview') await loadOverview();
    },
    // 区间落定：同一天就是单日，等价于点两下选单日
    onRange: async (a, b) => {
      S.day = b || a;
      S.range = (a && b && a !== b) ? { from: a, to: b } : null;
      if (S.view === 'recon') await loadRecon();
      else if (S.view === 'hq') await loadHqList();
    },
  });

  applyRole();

  // 上次点了宝点登录跳去微信，回来后接着等结果
  try {
    const pending = sessionStorage.getItem('bdSid');
    if (pending) {
      sessionStorage.removeItem('bdSid');
      const poll = setInterval(async () => {
        try {
          const st = await api('/api/bd/login/poll', { sid: pending, shop_id: S.shopId });
          if (st.state === 'ok' && st.ok) {
            clearInterval(poll);
            toast('宝点已登录');
            await refreshBdState();
          } else if (st.state === 'fail' || st.state === 'expired') {
            clearInterval(poll);
          }
        } catch (e) { clearInterval(poll); }
      }, 2000);
      setTimeout(() => clearInterval(poll), 120000);
    }
  } catch (e) { /* 忽略 */ }
  if (!b.units_confirmed && !isPhone() && S.shopId && S.view !== 'settings')
    welcomeDialog(b);

  // 刷新回原页：地址栏里的 #view 优先
  let startView = viewFromHash() || 'entry';

  // 手机上不提供设置页：地址栏带着 #settings 也直接回填写页
  if (startView === 'settings' && isPhone()) startView = 'entry';
  // 操作日志只给电脑上的总部
  if (startView === 'logs' && (isPhone() || S.role === 'store')) startView = 'entry';
  initHistory(startView);
  setView(startView, { silent: true });
  await loadEntry();

}

async function refreshBdState() {
  const btn = $('conn');
  if (!btn) return;
  // 宝点店才有扫码登录；世软/鲸舰/纯手工由后台配置，不显示宝点状态，免得误报
  const prov = S.provider || 'baodian';
  if (prov !== 'baodian') {
    btn.dataset.state = 'ok';
    btn.disabled = true;
    $('connText').textContent = provLabel() + '取数';
    btn.title = '这家店的取数走' + provLabel();
    btn.setAttribute('aria-label', '这家店的取数走' + provLabel());
    return;
  }
  btn.disabled = false;
  try {
    const st = await api('/api/bd/status?shop_id=' + encodeURIComponent(S.shopId || ''));
    const ok = !!st.alive;
    const own = st.source === 'shop';
    btn.dataset.state = ok ? 'ok' : 'bad';
    btn.title = ok
      ? ('宝点已连接' + (own ? '（本店）' : '（总部账号）') + (st.exp_text ? '，有效到 ' + st.exp_text : ''))
      : (st.exp_text ? '宝点登录已过期（' + st.exp_text + '），点这里扫码' : '宝点未登录，点这里扫码');
    $('connText').textContent = ok
      ? '宝点已连接'
      : '宝点登录';
    btn.setAttribute('aria-label', ok ? '宝点已连接' : '点击扫码登录宝点');
  } catch (e) { /* 忽略 */ }
}

async function bdLoginClick() {
  const btn = $('conn');
  // 已连接时也给一个重新扫码的入口：不然“有效到 xx 但宝点已经踢了”这种情况没有出路
  if (btn.dataset.state === 'ok') {
    const tip = btn.title || '宝点已连接';
    const again = await UI.confirm({
      title: '宝点已连接',
      body: tip + '。要重新扫码吗？',
      okText: '扫码',
    });
    if (!again) { refreshBdState(); return; }
  }
  btn.disabled = true;
  const old = $('connText').textContent;
  $('connText').textContent = '…';
  try {
    const r = await api('/api/bd/login/start', { shop_id: S.shopId });
    bdQrDialog(r);
  } catch (e) {
    toast(String(e.message || e), 'bad');
  } finally {
    btn.disabled = false;
    $('connText').textContent = old;
  }
}

function bdQrDialog(pre) {
  const scrim = el('div', 'scrim');
  const dlg = el('div', 'dlg bd-dlg');
  dlg.setAttribute('role', 'dialog');
  dlg.setAttribute('aria-modal', 'true');
  dlg.appendChild(el('h2', 'dlg__t', '扫码登录宝点'));
  const inWx = /MicroMessenger/i.test(navigator.userAgent);
  const tip = el('p', 'bd-dlg__tip', inWx
    ? '长按下面的二维码 →「识别图中二维码」→ 确认登录'
    : '用手机微信扫这个码，扫完这里会自动完成');
  dlg.appendChild(tip);
  const box = el('div', 'bd-dlg__qr');
  box.appendChild(el('p', 'bd-dlg__wait', '正在生成…'));
  dlg.appendChild(box);
  const acts = el('div', 'dlg__acts');
  const saveImg = el('button', 'btn btn--quiet', '保存二维码');
  saveImg.type = 'button';
  saveImg.hidden = true;
  acts.appendChild(saveImg);
  const cancel = el('button', 'btn btn--quiet', '关闭');
  cancel.type = 'button';
  acts.appendChild(cancel);
  dlg.appendChild(acts);
  scrim.appendChild(dlg);
  document.body.appendChild(scrim);

  let timer = null;
  let sid = null;
  const stop = () => { if (timer) clearInterval(timer); timer = null; };
  const close = () => { stop(); untrackDlg(close); scrim.remove(); };
  trackDlg(close);

  cancel.addEventListener('click', close);

  (async () => {
    try {
      const r = pre || await api('/api/bd/login/start', {});
      sid = r.sid;
      box.innerHTML = '';
      const img = el('img', 'bd-dlg__img');
      img.alt = '宝点登录二维码';
      img.src = /^data:/.test(r.png) ? r.png : ('data:image/png;base64,' + r.png);
      box.appendChild(img);
      saveImg.hidden = false;
      saveImg.addEventListener('click', () => {
        const a = document.createElement('a');
        a.href = img.src;
        a.download = '宝点登录二维码.png';
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        toast('已保存，用宝点 App 扫一扫 → 相册');
      });
      timer = setInterval(async () => {
        if (!sid) return;
        try {
          const st = await api('/api/bd/login/poll', { sid, shop_id: S.shopId });
          if (st.state === 'ok' && st.ok) {
            stop();
            box.innerHTML = '';
            box.appendChild(el('p', 'bd-dlg__done', '登录成功'));
            await refreshBdState();
            setTimeout(close, 800);
          } else if (st.error) {
            tip.textContent = String(st.error).slice(0, 80);
          }
        } catch (e) { /* 轮询失败不打断 */ }
      }, 2000);
    } catch (e) {
      box.innerHTML = '';
      box.appendChild(el('p', 'bd-dlg__err', String(e.message || e)));
    }
  })();

  return { close };
}

function showBootErr(msg) {
  const box = $('bootErr');
  if (!box) { alert(msg); return; }
  box.hidden = false;
  box.textContent = String(msg);
}

window.addEventListener('error', (e) => {
  showBootErr('脚本出错：' + (e.message || '') + '\n' + (e.filename || '') + ':' + (e.lineno || ''));
});
window.addEventListener('unhandledrejection', (e) => {
  showBootErr('未处理的异常：' + ((e.reason && (e.reason.message || e.reason)) || ''));
});

function applyRole() {
  const store = S.role === 'store';
  document.body.dataset.role = store ? 'store' : 'hq';
  $('tools').hidden = false;
  // 总部看的是「概览 / 门店」，门店自己看的是「设置」
  const navSet = $('navSettings');
  if (navSet) navSet.textContent = store ? '设置' : '门店';
  const navOv = document.querySelector('.nav__item[data-view="overview"]');
  if (navOv) navOv.hidden = true;   // 概览并进「核对」：核对页就是各店总览
  const navLogs = $('navLogs');
  if (navLogs) navLogs.hidden = store;   // 操作日志只给总部
  const shopPick = $('shopPick');
  if (shopPick) shopPick.hidden = store;   // 门店只有一家店，不用选
  $('shopBtn').disabled = store;
  $('shopBtn').setAttribute('aria-label', store ? '当前门店' : '选择门店');
  if (store && (S.view === 'overview' || S.view === 'hq')) setView('entry');
}

document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.nav__item').forEach((b) => {
    b.addEventListener('click', () => {
      // 总部的「核对」先进各店列表，再点进店
      const v = (b.dataset.view === 'recon' && S.role !== 'store') ? 'hq' : b.dataset.view;
      setView(v);
    });
  });
  document.querySelectorAll('.tabbar__b').forEach((b) => {
    b.addEventListener('click', () => {
      const v = (b.dataset.view === 'recon' && S.role !== 'store') ? 'hq' : b.dataset.view;
      setView(v);
    });
  });
  $('btnSave').addEventListener('click', () => saveDraft($('btnSave')));
  $('btnSubmit').addEventListener('click', () => submitDay($('btnSubmit')));
  $('btnToRecon').addEventListener('click', () => setView('recon'));

  // 各店核对：筛选、进店/催填、折叠、导出
  const hqPane = $('view-hq');
  if (hqPane) {
    hqPane.addEventListener('click', (e) => {
      const tog = e.target.closest('[data-hq-toggle]');
      if (tog) {
        toggleHqIssues(tog);
        return;
      }
      const act = e.target.closest('[data-hq-act]');
      if (act) {
        hqOpenShop(act.dataset.shop);
        return;
      }
      const seg = e.target.closest('#hqSeg .seg__b');
      if (seg) {
        S.hqFilter = seg.dataset.hq;
        paintHq({ day: S.hqDay, rows: S.hqRows || [] });
      }
    });
  }
  if ($('hqExport')) $('hqExport').addEventListener('click', hqExport);
  if ($('hqFold')) {
    $('hqFold').addEventListener('click', () => {
      const more = $('hqMore');
      const open = more.hidden;
      more.hidden = !open;
      $('hqFold').dataset.open = String(open);
    });
  }
  if ($('btnHqBack')) $('btnHqBack').addEventListener('click', () => setView('hq'));

  $('btnExport').addEventListener('click', exportDialog);
  if ($('btnCrossday')) $('btnCrossday').addEventListener('click', crossdayFix);
  $('conn').addEventListener('click', bdLoginClick);
  document.querySelectorAll('#reconKind .seg__b').forEach((b) => {
    b.addEventListener('click', async () => {
      if (S.kind === b.dataset.kind) return;
      S.kind = b.dataset.kind;
      await loadRecon();
    });
  });
  const rf = $('reconFilter');
  if (rf) {
    rf.addEventListener('click', (e) => {
      const b = e.target.closest('.seg__b');
      if (!b || !b.dataset.f) return;
      S.reconFilter = b.dataset.f;
      renderRecon();
    });
  }
  $('btnConfirm').addEventListener('click', confirmUnits);
  if ($('btnBdSync')) $('btnBdSync').addEventListener('click', () => openBdSync($('btnBdSync')));
  if ($('btnJjSync')) $('btnJjSync').addEventListener('click', () => syncJjComms($('btnJjSync')));
  $('btnBackShops').addEventListener('click', loadSettings);
  if ($('shopSearch')) $('shopSearch').addEventListener('input', renderShopList);
  $('btnLogout').addEventListener('click', () => {
    // 退出 = 连任务平台的登录态一起退掉
    localStorage.removeItem('meter_logout');
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(CWSJ_KEY);
    sessionStorage.removeItem('meter_sso_at');
    if (CFG.sso) {
      location.href = ssoLoginUrl(location.pathname);
      return;
    }
    const back = location.href.split('?')[0].split('#')[0];
    location.href = '/cwsj/?next=' + encodeURIComponent(back);
  });

  boot().catch((e) => toast(String(e.message || e), 'bad'));
});


/* ══════════════════════════════════════════════════════════════════════
   核对页「看明细」：按设计稿三栏 —— 码表读数对比 / 照片 / 为什么+去修改
   ══════════════════════════════════════════════════════════════════════ */
function reconRowDetail(r) {
  const wrap = el('div', 'detBox');
  const money = (v) => (v === null || v === undefined ? '—' : nf.format(Math.round(v)));
  const sg = (v) => (v === null || v === undefined ? '—'
    : (v > 0 ? '+' : '') + nf.format(Math.round(v)));
  const mmdd = (d) => (d ? String(d).slice(5) : '—');

  // 左：码表读数对比
  const col = el('div', 'detCol');
  const head = el('div', 'detCol__h', '码表读数对比');
  const win = el('span', 'detCol__w');
  win.textContent = (r.win_days || 1) > 1
    ? '这一段 ' + mmdd(r.win_from) + ' 至 ' + mmdd(S.day) + '（' + r.win_days + ' 天）'
    : mmdd(S.day) + ' 一天';
  head.appendChild(win);
  col.appendChild(head);

  // 没有投币项的机型（投珠玩法 / 品牌勾了「不显示投币数」）：抄的是投珠/出珠/出卡，
  // 这里就摆这三项，别让「上币/下币」整列都是破折号（2026-12-09）
  const noCoin = r.kind === 'pachinko' && (r.fields || []).indexOf('in_r') < 0;
  const metrics = noCoin
    ? [['投珠', 'p_tokens', 'prev_tokens'], ['中奖出珠', 'p_out', 'prev_out_total'],
      ['出卡', 'p_cards', 'prev_cards']]
    : [['上币', 'in_r', 'prev_in'], ['下币', 'out_r', 'prev_out']];

  const tbl = el('table', 'detTbl');
  const thead = el('thead');
  const hr = el('tr');
  const thDate = el('th');
  thDate.setAttribute('scope', 'col');
  thDate.appendChild(el('span', 'sr-only', '日期'));
  hr.appendChild(thDate);
  metrics.forEach((m) => {
    const th = el('th', '', m[0]);
    th.setAttribute('scope', 'col');
    hr.appendChild(th);
  });
  thead.appendChild(hr);
  tbl.appendChild(thead);
  const tbody = el('tbody');
  // 每行第一格是行标题（日期/差），读屏时能对上「上次 11-23 的投珠是多少」
  const line = (label, cells, cls) => {
    const tr = el('tr', cls || '');
    const th = el('th', '', label);
    th.setAttribute('scope', 'row');
    tr.appendChild(th);
    cells.forEach((v) => tr.appendChild(el('td', '', v)));
    tbody.appendChild(tr);
  };
  line('上次 ' + mmdd(r.last_fill), metrics.map((m) => money(r[m[2]])));
  line('今天 ' + mmdd(S.day), metrics.map((m) => money(r[m[1]])), 'now');
  const difTr = el('tr', 'dif');
  const thDif = el('th', '', '差');
  thDif.setAttribute('scope', 'row');
  difTr.appendChild(thDif);
  metrics.forEach((m) => {
    const today = r[m[1]];
    const prev = r[m[2]];
    // 码表清零这天「差」就是今天的读数；其余照旧 today − 上次
    const dd = (today === null || today === undefined) ? null
      : (r.reset ? today
        : ((prev === null || prev === undefined) ? null : today - prev));
    difTr.appendChild(el('td', dd !== null && dd < 0 ? 'bad' : 'ok', sg(dd)));
  });
  tbody.appendChild(difTr);
  tbl.appendChild(tbody);
  col.appendChild(tbl);
  if (r.reset) col.appendChild(el('p', 'detNote', '这一天标了码表清零：按今天读数算，不减上次'));
  wrap.appendChild(col);

  // 中：照片（上次 / 今天各取一张）
  const pics = el('div', 'detPics');
  pics.appendChild(el('p', 'detPics__note', '正在取照片…'));
  wrap.appendChild(pics);
  loadDetailPhotos(r, pics);

  // 右：为什么 + 去修改
  const why = el('div', 'detWhy');
  const b = el('b');
  const p = el('p');
  const tol = diffTol();
  if (!hasReading(r)) {
    b.textContent = '这台 ' + mmdd(S.day) + ' 还没填';
    p.textContent = '去填写页把这台码表的读数抄进来，回来就能对上。';
  } else if (r.diff === null || r.diff === undefined) {
    // 填了但没有可比的数：没有投币项的机型本来就不算收币误差，卡头没取到数则要重取
    if (noCoin) {
      b.textContent = '没有投币项，不做收币对比';
      p.textContent = '这台只抄投珠 / 中奖出珠 / 出卡，左边的数字就是这一天抄的。';
    } else {
      b.textContent = '卡头这边还没数';
      p.textContent = '这天卡头没取到数，点「跨天修正」重取一次再看。';
    }
  } else if (Math.abs(r.diff) >= tol) {
    b.textContent = '卡头收币 ' + money(r.head) + '，码表收币 ' + money(r.meter)
      + '，差 ' + sg(r.diff);
    p.textContent = '先看照片对不对得上，多半是抄错了位。';
  } else {
    b.textContent = '两边对得上';
    p.textContent = '差 ' + sg(r.diff || 0) + '，不用处理。';
  }
  why.appendChild(b);
  why.appendChild(p);
  const go = el('button', 'btn btn--primary btn--sm', '去修改这台');
  go.type = 'button';
  go.addEventListener('click', () => {
    S.kind = r.kind || S.kind;
    setView('entry');
    setTimeout(() => focusUnit(r.unit_id), 420);
  });
  why.appendChild(go);
  wrap.appendChild(why);

  return wrap;
}

async function loadDetailPhotos(r, box) {
  const days = [];
  if (r.last_fill && r.last_fill !== S.day) days.push({ day: r.last_fill, cap: '上次 ' + String(r.last_fill).slice(5) });
  days.push({ day: S.day, cap: '今天 ' + String(S.day).slice(5) });
  const got = [];
  for (const d of days) {
    try {
      const res = await api('/api/photos?shop_id=' + encodeURIComponent(S.shopId)
        + '&day=' + encodeURIComponent(d.day) + '&unit_id=' + encodeURIComponent(r.unit_id));
      const one = (res.photos || [])[0];
      if (one) got.push({ cap: d.cap, id: one.id, day: d.day });
    } catch (_) { /* 一天取不到不影响另一天 */ }
  }
  box.innerHTML = '';
  if (!got.length) {
    // 没照片也占住位置，写「无照片」，别让中间空一块
    const fig = el('figure', 'detPic detPic--none');
    const ph = el('div', 'detPic__none', '无照片');
    fig.appendChild(ph);
    box.appendChild(fig);
    return;
  }
  got.forEach((g) => {
    const fig = el('figure', 'detPic');
    const img = el('img');
    img.alt = g.cap + ' 的码表照片';
    img.tabIndex = 0;
    img.setAttribute('role', 'button');
    img.setAttribute('aria-label', '查看' + g.cap + '的照片大图');
    loadPhoto(g.id, true).then((u) => { if (u) img.src = u; }).catch(() => {});
    const zoom = async () => {
      try {
        const res = await api('/api/photos?shop_id=' + encodeURIComponent(S.shopId)
          + '&day=' + encodeURIComponent(g.day) + '&unit_id=' + encodeURIComponent(r.unit_id));
        const list = res.photos || [];
        const idx = Math.max(0, list.findIndex((p) => p.id === g.id));
        openViewer(list, idx, r.name, () => loadRecon());
      } catch (_) { /* 打不开就保持缩略图 */ }
    };
    img.addEventListener('click', zoom);
    img.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); zoom(); }
    });
    fig.appendChild(img);
    fig.appendChild(el('figcaption', '', g.cap));
    box.appendChild(fig);
  });
  if (got.length === 1) {
    box.appendChild(el('p', 'detPics__note', '只传了 1 张照片，两天都用这张'));
  }
}

function toggleReconDetail(tr) {
  if (!tr || tr.classList.contains('recon-group') || tr.classList.contains('recon-detail')) return;
  const btn = tr.querySelector('.recon-det');
  const next = tr.nextElementSibling;
  if (next && next.classList.contains('recon-detail')) {
    next.remove();
    tr.removeAttribute('data-open');
    if (btn) { btn.textContent = '看明细'; btn.setAttribute('aria-expanded', 'false'); }
    return;
  }
  document.querySelectorAll('#reconBody .recon-detail').forEach((x) => x.remove());
  document.querySelectorAll('#reconBody tr[data-open]').forEach((x) => {
    x.removeAttribute('data-open');
    const b = x.querySelector('.recon-det');
    if (b) { b.textContent = '看明细'; b.setAttribute('aria-expanded', 'false'); }
  });

  // 分段标题（未填·N 台）不是数据行，靠 __row 区分，别按序号猜
  const r = tr.__row;
  if (!r) return;
  if (S.range && rangeView()) { spanDetail(tr, r); return; }
  const det = el('tr', 'recon-detail');
  const cell = el('td');
  const head = document.querySelectorAll('#reconHead th').length || 1;
  cell.colSpan = Math.max(1, head);
  cell.appendChild(reconRowDetail(r));
  det.appendChild(cell);
  tr.after(det);
  tr.setAttribute('data-open', 'true');
  if (btn) { btn.textContent = '收起'; btn.setAttribute('aria-expanded', 'true'); }
}

// 区间模式下的「看明细」：这台机在区间里每天各是多少，点一天就切到那天的单日核对
async function spanDetail(tr, r) {
  const btn = tr.querySelector('.recon-det');
  const head = document.querySelectorAll('#reconHead th').length || 1;
  const det = el('tr', 'recon-detail');
  const cell = el('td');
  cell.colSpan = Math.max(1, head);
  const box = el('div', 'span-det');
  const wait = el('p', 'detPics__note', '正在按天拆开…');
  box.appendChild(wait);
  cell.appendChild(box);
  det.appendChild(cell);
  tr.after(det);
  tr.setAttribute('data-open', 'true');
  if (btn) { btn.textContent = '收起'; btn.setAttribute('aria-expanded', 'true'); }

  const rg = rangeOf();
  let d = null;
  try {
    d = await api('/api/recon/range?shop_id=' + encodeURIComponent(S.shopId)
      + '&kind=' + encodeURIComponent(S.kind)
      + '&from=' + encodeURIComponent(rg.from) + '&to=' + encodeURIComponent(rg.to));
  } catch (e) {
    wait.textContent = String(e.message || e);
    return;
  }
  if (!det.isConnected) return;              // 等回来时已经被收起
  wait.remove();
  const days = (d.rows || [])
    .filter((x) => String(x.unit_id) === String(r.unit_id))
    .sort((a, b) => String(a.day).localeCompare(String(b.day)));
  const money = (v) => (v === null || v === undefined ? '—' : nf.format(Math.round(v)));
  const mm = (v) => String(v || '').slice(5);
  const headOf = (x) => (x.head !== null && x.head !== undefined ? x.head : x.up);
  const isGap = (x) => (x.meter == null && headOf(x) == null)
    && /还没填/.test(x.status || '');

  // 连续没填的日子并成一行：区间里 8 天没填就写一行，不铺 8 行破折号
  const groups = [];
  let gap = null;
  days.forEach((x) => {
    if (isGap(x)) {
      if (!gap) { gap = { from: x.day, to: x.day, n: 0 }; groups.push(gap); }
      gap.to = x.day;
      gap.n += 1;
    } else {
      gap = null;
      groups.push({ day: x });
    }
  });

  const totalDays = r.win_days || days.length;
  box.innerHTML = '';
  const hd = el('div', 'spanDet__hd');
  hd.appendChild(el('span', 'spanDet__t', '区间逐日'));
  hd.appendChild(el('span', 'spanDet__range',
    mm(r.span_from || r.win_from) + ' – ' + mm(r.span_to || S.day) + ' · ' + totalDays + ' 天'));
  box.appendChild(hd);

  const meta = el('p', 'spanDet__meta');
  const addStat = (k, v, cls) => {
    meta.appendChild(el('span', 'k', k + ' '));
    meta.appendChild(el('b', cls || '', v));
  };
  meta.appendChild(el('span', 'k', '合计 '));
  addStat('码表', money(r.meter));
  meta.appendChild(el('span', 'k', ' · '));
  addStat('卡头', money(headOf(r)));
  meta.appendChild(el('span', 'k', ' · '));
  addStat('误差', signed(r.diff) || '—',
    Math.abs(r.diff || 0) >= diffTol() ? 'isBad' : '');
  const cov = r.days_covered;
  if (cov !== null && cov !== undefined && cov < totalDays) {
    meta.appendChild(el('span', 'spanDet__cov', ' · 覆盖 ' + cov + ' / ' + totalDays + ' 天'));
  }
  box.appendChild(meta);

  const openDay = (day) => {
    S.range = null;
    S.day = day;
    if (dayPicker) dayPicker.set(day);
    loadRecon();
  };

  const tbl = el('table', 'spanDet__tbl');
  tbl.appendChild(el('caption', 'sr-only',
    '区间逐日：' + (r.name || '机台') + ' 每天的码表收币与卡头收币'));
  const thead = el('thead');
  const hr = el('tr');
  (S.kind === 'pachinko'
    ? ['日期', '码表投币', '卡头投币', '误差', '状态', '']
    : ['日期', '码表收币', '卡头收币', '误差', '状态', '']).forEach((t) => {
    const th = el('th', '', t);
    th.setAttribute('scope', 'col');
    hr.appendChild(th);
  });
  thead.appendChild(hr);
  tbl.appendChild(thead);

  const tb = el('tbody');
  if (!groups.length) {
    const tr0 = el('tr');
    const td0 = el('td', 'spanEmpty', '这段时间这台没有抄表记录');
    td0.colSpan = 6;
    tr0.appendChild(td0);
    tb.appendChild(tr0);
  }
  groups.forEach((g) => {
    const trx = el('tr');
    if (g.n) {                                  // 一段连续没填：一行说明，不给按钮
      trx.className = 'spanGapRow';
      const td = el('td', 'spanGap');
      td.colSpan = 6;
      td.textContent = mm(g.from) + (g.n > 1 ? ' – ' + mm(g.to) : '')
        + ' · 未填 ' + g.n + ' 天';
      trx.appendChild(td);
      tb.appendChild(trx);
      return;
    }
    const x = g.day;
    trx.className = 'spanDayRow';
    trx.dataset.day = x.day;
    trx.tabIndex = 0;
    trx.addEventListener('click', (e) => {
      if (e.target.closest('button')) return;
      openDay(x.day);
    });
    trx.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openDay(x.day); }
    });
    const th = el('th', 'spanDay', mm(x.day));
    th.setAttribute('scope', 'row');
    trx.appendChild(th);
    const labIn = S.kind === 'pachinko' ? '码表投币' : '码表收币';
    const labUp = S.kind === 'pachinko' ? '卡头投币' : '卡头收币';
    const numCell = (label, value, cls) => {
      const td = el('td', 'num' + (cls ? ' ' + cls : ''));
      td.appendChild(el('span', 'spanLbl', label));
      td.appendChild(document.createTextNode(value));
      return td;
    };
    trx.appendChild(numCell(labIn, money(x.meter)));
    // 推币机的「卡头收币」是 head（上币−下分折币），弹珠机 head 就等于上币
    trx.appendChild(numCell(labUp, money(headOf(x))));
    const tdD = numCell('误差', signed(x.diff) || '—');
    if (x.diff !== null && x.diff !== undefined) {
      if (Math.abs(x.diff) >= diffTol()) tdD.dataset.tone = 'bad';
      else if (!x.diff) tdD.classList.add('isZero');
    }
    trx.appendChild(tdD);
    const st = el('td', 'spanSt');
    st.appendChild(statusTag(x.status || ''));
    trx.appendChild(st);
    const tdA = el('td', 'spanGo');
    const go = el('button', 'spanGo__b', '看这天');
    go.type = 'button';
    go.setAttribute('aria-label', '看 ' + x.day + ' 的单日核对');
    go.addEventListener('click', () => openDay(x.day));
    tdA.appendChild(go);
    trx.appendChild(tdA);
    tb.appendChild(trx);
  });
  tbl.appendChild(tb);
  box.appendChild(tbl);
}

document.addEventListener('click', (e) => {
  // 有「看明细」按钮：电脑和手机都点它；手机上另外保留整行点击
  const btn = e.target.closest('#reconBody .recon-det');
  if (btn) {
    toggleReconDetail(btn.closest('tr'));
    return;
  }
  if (!isPhone()) return;
  const td = e.target.closest('#reconBody td');
  if (!td) return;
  if (e.target.closest('button, a, input, label, .pic-chip')) return;
  toggleReconDetail(td.parentElement);
});


/* 概览：点一行/一条任务 → 切到那家店的对账 */
document.addEventListener('click', (e) => {
  if (!document.getElementById('view-overview')
      || document.getElementById('view-overview').hidden) return;
  const tr = e.target.closest('#ovBody tr');
  const task = e.target.closest('.ov-task');
  const target = tr || task;
  if (!target) return;
  const id = target.dataset.shop;
  if (!id) return;
  S.shopId = id;
  const sh = (S.shops || []).find((x) => x.id === id);
  if (sh && typeof shopPicker !== 'undefined' && shopPicker) shopPicker.set(sh.name);
  setView('recon');
});


/* ══════════════════════════════════════════════════════════════════════
   操作记录抽屉：这家店的改动一条条列出来（谁、哪天、哪台机、改了什么）
   ══════════════════════════════════════════════════════════════════════ */
function fmtTs(ts) {
  if (!ts) return '';
  return String(ts).replace('T', ' ').slice(5, 16);
}


/* 操作记录里的字段名：库里存的是列名，页面上给人看中文 */
const FIELD_CN = {
  in_r: '入币读数',
  out_r: '出币读数',
  p_tokens: '投珠数',
  p_out: '出珠数',
  p_cards: '出卡数',
  machine_delete: '删除机台',
  machine_add: '新增机台',
  machine_rename: '改名',
  shared: '共用码表',
  photo: '照片',
};

function fieldName(k) {
  return FIELD_CN[k] || k;
}

async function openAuditDrawer() {
  if (!MSHOP) { toast('先选一家门店', 'bad'); return; }
  let d;
  try {
    d = await api('/api/audit?shop_id=' + encodeURIComponent(MSHOP.id));
  } catch (e) {
    toast(String(e.message || e), 'bad');
    return;
  }

  const scrim = el('div', 'scrim scrim--drawer');
  const drawer = el('aside', 'drawer');
  drawer.setAttribute('role', 'dialog');
  drawer.setAttribute('aria-modal', 'true');
  drawer.setAttribute('aria-label', '操作记录');

  const head = el('header', 'drawer__head');
  const hb = el('div', 'drawer__hb');
  hb.appendChild(el('h2', 'drawer__t', '操作记录'));
  hb.appendChild(el('p', 'drawer__sub',
    MSHOP.name + ' · ' + (d.rows || []).length + ' 条'));
  head.appendChild(hb);
  const close = el('button', 'btn btn--sm btn--quiet', '关闭');
  close.type = 'button';
  head.appendChild(close);
  drawer.appendChild(head);

  const body = el('div', 'drawer__body');
  const rows = d.rows || [];
  if (!rows.length) {
    const em = el('div', 'empty');
    em.appendChild(el('p', 'empty__t', '还没有记录'));
    em.appendChild(el('p', 'empty__d', '改机台、改读数都会记在这里'));
    body.appendChild(em);
  } else {
    const list = el('ul', 'alist');
    rows.forEach((r) => {
      const li = el('li', 'alist__i');
      const top = el('div', 'alist__top');
      top.appendChild(el('span', 'alist__t', fmtTs(r.ts)));
      top.appendChild(el('span', 'alist__who', r.actor || r.by || ''));
      li.appendChild(top);
      const what = el('div', 'alist__what');
      what.appendChild(el('span', 'alist__mach', r.name || (r.unit_id ? '机台 ' + r.unit_id : '门店')));
      if (r.day) what.appendChild(el('span', 'alist__day', r.day));
      li.appendChild(what);
      if (r.field) {
        const ch = el('div', 'alist__chg');
        ch.appendChild(el('span', 'alist__k', fieldName(r.field)));
        const num = (v) => (v === null || v === undefined || typeof v !== 'number'
          || !isFinite(v)) ? null : nf.format(Math.round(v));
        const before = num(r.old_v);
        const after = num(r.new_v);
        if (before !== null || after !== null) {
          ch.appendChild(el('span', 'alist__v', before === null ? '—' : before));
          ch.appendChild(el('span', 'alist__arrow', '→'));
          ch.appendChild(el('span', 'alist__v alist__v--new', after === null ? '—' : after));
        }
        li.appendChild(ch);
      }
      if (r.note) li.appendChild(el('p', 'alist__note', r.note));
      list.appendChild(li);
    });
    body.appendChild(list);
  }
  drawer.appendChild(body);

  const closeAll = () => {
    untrackDlg(closeAll);
    drawer.remove();
    scrim.remove();
  };
  close.addEventListener('click', closeAll);
  scrim.addEventListener('click', closeAll);
  trackDlg(closeAll);

  document.body.appendChild(scrim);
  document.body.appendChild(drawer);
  requestAnimationFrame(() => drawer.dataset.open = 'true');
  close.focus();
}

document.addEventListener('click', (e) => {
  if (e.target.closest('#btnAudit')) openAuditDrawer();
});


/* ══════════════════════════════════════════════════════════════════════
   操作日志（2026-12-14）：谁、哪家店、什么时候、干了什么
   ══════════════════════════════════════════════════════════════════════ */
const LOG = { page: 1, size: 50, total: 0, rows: [], ready: false, actors: '' };

function logYmd(d) {
  const p = (n) => String(n).padStart(2, '0');
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
}

function logInitFilter() {
  if (LOG.ready) return;
  LOG.ready = true;
  const to = S.today || logYmd(new Date());
  const d = new Date(to + 'T00:00:00');
  d.setDate(d.getDate() - 6);
  $('logFrom').value = logYmd(d);
  $('logTo').value = to;
  $('logFrom').max = to;
  $('logTo').max = to;
}

function logFillActors(list) {
  const sel = $('logWho');
  const sig = (list || []).join('|');
  if (sel.dataset.sig === sig) return;
  sel.dataset.sig = sig;
  const cur = sel.value;
  sel.innerHTML = '';
  sel.appendChild(new Option('全部', ''));
  (list || []).forEach((n) => sel.appendChild(new Option(n, n)));
  sel.value = (list || []).indexOf(cur) >= 0 ? cur : '';
}

async function loadLogs() {
  logInitFilter();
  const from = $('logFrom').value || '';
  const to = $('logTo').value || '';
  if (from && to && from > to) {
    toast('开始日期不能晚于结束日期', 'bad');
    return;
  }
  const who = $('logWho').value || '';
  const q = $('logQ').value.trim();
  const qs = new URLSearchParams({
    from, to, actor: who, q, page: String(LOG.page), size: String(LOG.size),
  });
  const body = $('logBody');
  body.innerHTML = '';
  const tr = el('tr');
  const td = el('td', '', '加载中…');
  td.colSpan = 4;
  tr.appendChild(td);
  body.appendChild(tr);
  $('logEmpty').hidden = true;
  try {
    const d = await api('/api/oplog?' + qs.toString());
    LOG.total = d.total || 0;
    LOG.rows = d.rows || [];
    LOG.page = d.page || 1;
    LOG.size = d.size || LOG.size;
    logFillActors(d.actors || []);
    renderLogs();
  } catch (e) {
    body.innerHTML = '';
    $('logEmpty').hidden = false;
    $('logEmpty').querySelector('.empty__t').textContent = '日志没取到';
    $('logEmpty').querySelector('.empty__d').textContent = String(e.message || e);
    toast(String(e.message || e), 'bad');
  }
}

function renderLogs() {
  const body = $('logBody');
  body.innerHTML = '';
  const pages = Math.max(1, Math.ceil(LOG.total / LOG.size));
  if (LOG.page > pages) LOG.page = pages;
  $('logTotal').textContent = '共 ' + nf.format(LOG.total) + ' 条';
  $('logPageN').textContent = pages > 1 ? '第 ' + LOG.page + ' / ' + pages + ' 页' : '';
  $('logPrev').disabled = LOG.page <= 1;
  $('logNext').disabled = LOG.page >= pages;
  $('logFoot').hidden = pages <= 1;
  $('logEmpty').hidden = LOG.rows.length > 0;
  if (!LOG.rows.length) {
    const em = $('logEmpty');
    em.querySelector('.empty__t').textContent = '这段时间没有操作记录';
    em.querySelector('.empty__d').textContent = '换个时间范围，或清空操作人和内容筛选';
  }

  LOG.rows.forEach((r) => {
    const tr = el('tr');
    tr.appendChild(el('td', 'c-time', r.ts || ''));
    const who = el('td', 'c-who');
    who.title = r.actor || '';
    who.appendChild(el('span', 'log-who', r.actor || '—'));
    if (r.role) who.appendChild(el('span', 'log-role', '· ' + r.role));
    tr.appendChild(who);
    const shopCell = el('td', 'c-shop', r.shop_name || '—');
    if (r.shop_name) shopCell.title = r.shop_name;
    tr.appendChild(shopCell);
    const what = el('td', 'c-what');
    if (r.group) what.appendChild(el('span', 'log-tag', r.group));
    what.appendChild(document.createTextNode(r.detail || ''));
    tr.appendChild(what);
    body.appendChild(tr);
  });
}

function logQuick(days) {
  const to = S.today || logYmd(new Date());
  const d = new Date(to + 'T00:00:00');
  d.setDate(d.getDate() - Number(days || 0));
  $('logFrom').value = logYmd(d);
  $('logTo').value = to;
  LOG.page = 1;
  loadLogs();
}

document.addEventListener('click', (e) => {
  if (e.target.closest('#logQuery')) {
    LOG.page = 1;
    loadLogs();
    return;
  }
  if (e.target.closest('#logReset')) {
    $('logQ').value = '';
    $('logWho').value = '';
    LOG.page = 1;
    logQuick(6);
    return;
  }
  const quick = e.target.closest('.logbar__q');
  if (quick) { logQuick(quick.dataset.days); return; }
  if (e.target.closest('#logPrev')) {
    if (LOG.page > 1) { LOG.page -= 1; loadLogs(); }
    return;
  }
  if (e.target.closest('#logNext')) {
    LOG.page += 1;
    loadLogs();
  }
});

document.addEventListener('keydown', (e) => {
  if (e.key !== 'Enter') return;
  if (e.target && e.target.id === 'logQ') {
    e.preventDefault();
    LOG.page = 1;
    loadLogs();
  }
});


/* ============================================================================
   填写页 v2（2026-12-01）
   推币机 + 弹珠机合并成一张台账；同名函数追加在这里，覆盖上面的旧实现。
   旧实现原样保留，回退时删掉本段即可。
   ========================================================================== */

const ENTRY_PREV = {
  in_r: 'prev_in', out_r: 'prev_out', p_tokens: 'prev_tokens',
  p_out: 'prev_out_total', p_cards: 'prev_cards',
};

function entryFieldLabel(r, f) {
  if (r.kind !== 'pachinko') return f === 'in_r' ? '入' : '出';
  if (f === 'in_r') return r.unit === 'bead' ? '投珠' : '投币';
  return { p_tokens: '投珠', p_out: '出珠', p_cards: '出卡' }[f] || f;
}

function entryFields(r) {
  if (r.kind !== 'pachinko') return ['in_r', 'out_r'];
  const f = (r.fields && r.fields.length) ? r.fields : (S.pachFields || []);
  return f.filter((k) => ENTRY_PREV[k]);
}

// 码表收币 =（今天入 − 上次入）−（今天出 − 上次出），和核对页的「码表收币」同口径。
// 弹珠机没有出币，就是投币增量（核对页叫「码表投币」）。
// 这天标了「码表清零/换码表」：读数从 0 重新计，直接取今天读数，不减上次（2026-12-11）。
function entryRowDiff(r) {
  if (r.kind !== 'pachinko') {
    if (r.in_r == null || r.out_r == null) return null;
    if (r.reset) return r.in_r - r.out_r;
    if (r.prev_in == null || r.prev_out == null) return null;
    return (r.in_r - r.prev_in) - (r.out_r - r.prev_out);
  }
  const f = entryFields(r)[0];
  const now = r[f];
  if (now === null || now === undefined) return null;
  if (r.reset) return now;
  const pv = r[ENTRY_PREV[f]];
  if (pv === null || pv === undefined) return null;
  return now - pv;
}

// 读数比上次小：抄错位 / 换表归零，和核对页的「码表比昨天小」同一个判据
function entryReadingBack(r) {
  return entryFields(r).some((f) => r[f] != null && r[ENTRY_PREV[f]] != null
    && r[f] < r[ENTRY_PREV[f]]);
}

function entryRowState(r) {
  if (S.canEdit === false) return { k: 'none', t: '只读' };
  if (!hasReading(r)) return { k: 'warn', t: '待填' };
  // 标了码表清零的这天，读数变小是预期的，不用再让人确认
  if (entryReadingBack(r) && !r.reset) return { k: 'bad', t: '要确认' };
  return { k: 'ok', t: '已保存' };
}

async function loadEntry() {
  if (!S.day || (S.today && S.day > S.today)) {
    S.day = S.editDay;
    if (dayPicker) dayPicker.set(S.day);
  }
  refreshBdState();
  bindEntryChips();

  const q = (kind) => api(`/api/entry?shop_id=${encodeURIComponent(S.shopId)}`
    + `&day=${S.day}&kind=${kind}`);
  const [dp, dk] = await Promise.all([q('pusher'), q('pachinko')]);

  S.canEdit = dp.can_edit !== false && dk.can_edit !== false;
  const tag = (d, kind) => (d.rows || []).map((r) => Object.assign({}, r, {
    kind: r.kind || kind, comm_count: (r.comms || []).length,
  }));
  S.allRows = groupByName(tag(dp, 'pusher'), false)
    .concat(groupByName(tag(dk, 'pachinko'), true));
  S.confirmed = !!dp.confirmed && !!dk.confirmed;
  S.entry = S.allRows.filter((r) => r.active !== false);

  $('confirmPanel').hidden = true;
  setEntryHidden(false);

  const nP = S.entry.filter((r) => r.kind !== 'pachinko').length;
  const nK = S.entry.length - nP;
  const bits = [];
  if (nP) bits.push('推币机 ' + nP + ' 台');
  if (nK) bits.push('弹珠机 ' + nK + ' 台');
  $('entryLede').textContent = bits.join(' · ')
    + (S.canEdit === false ? ' · 只能看，不能改' : '');

  if (!S.allRows.length) {
    renderEntry();
    $('entryLede').textContent = isPhone()
      ? '这家店还没有机台，让总部在电脑上把机台加进来'
      : '这家店没有参与核对的机台，去设置里加';
    return;
  }
  if (!S.confirmed) {
    $('confirmPanel').hidden = false;
    setEntryHidden(true);
    renderConfirm();
  } else {
    renderEntry();
  }
}

let entryChipsBound = false;
function bindEntryChips() {
  if (entryChipsBound) return;
  entryChipsBound = true;
  const wrap = $('entryChips');
  if (!wrap) return;
  wrap.addEventListener('click', (e) => {
    const b = e.target.closest('.fchip');
    if (!b) return;
    S.entryFilter = b.dataset.f;
    wrap.querySelectorAll('.fchip').forEach((x) => {
      x.setAttribute('aria-pressed', String(x === b));
    });
    renderEntry();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' || !e.target.classList.contains('input--num')) return;
    if (!e.target.closest('#entryTables, #entryCards')) return;
    e.preventDefault();
    const all = [...document.querySelectorAll('#entryTables .input--num, #entryCards .input--num')];
    const i = all.indexOf(e.target);
    if (i >= 0 && i < all.length - 1) { all[i + 1].focus(); all[i + 1].select(); }
    else $('btnSave').focus();
  });
}

function entryRowEl(r, multi) {
  const ro = S.canEdit === false;
  const li = el('li', 'lrow');
  li.dataset.unit = String(r.unit_id);
  li.dataset.kind = r.kind || 'pusher';

  const nm = /^(.*?)\s+(\d{5,})$/.exec(r.name || '');
  const pc = (r.pcomms || []).filter((x) => x && x.comm);

  // 机台
  const idBox = el('div', 'lrow__id');
  if (!multi) idBox.appendChild(el('span', 'lrow__name', baseName(r.name) || r.name));
  if (multi && pc.length && pc[0].p) idBox.appendChild(el('span', 'pos', String(pc[0].p)));
  if (multi && r.brand) idBox.appendChild(el('span', 'lrow__tag', r.brand));
  li.appendChild(idBox);

  // 卡头：单卡头显示号码（店长要对着看）；共用码表显示「N 个卡头」，不然 4 个号码把行撑成 4 行
  const comm = el('div', 'lrow__comm');
  if (pc.length > 1) {
    comm.textContent = pc.length + ' 个卡头';
    comm.title = pc.map((x) => (x.p ? x.p + '：' : '') + x.comm).join('  ');
  } else if (pc.length === 1) {
    comm.textContent = pc[0].comm;
  } else if (nm) {
    comm.textContent = nm[2];
  } else {
    comm.textContent = r.shared ? '共用一块码表' : '没有卡头';
  }
  li.appendChild(comm);

  // 上次
  const prev = el('div', 'lrow__prev');
  const fields = entryFields(r);
  const hasPrev = fields.some((f) => r[ENTRY_PREV[f]] !== null && r[ENTRY_PREV[f]] !== undefined);
  if (!hasPrev) {
    prev.appendChild(el('span', 'pv pv--none', '第一次填'));
  } else {
    fields.forEach((f) => {
      const pv = r[ENTRY_PREV[f]];
      const one = el('span', 'pv');
      one.appendChild(el('i', 'pv__k', entryFieldLabel(r, f)));
      one.appendChild(el('span', 'pv__v' + (pv === 0 ? ' pv__v--0' : ''), fmt(pv)));
      prev.appendChild(one);
    });
  }
  li.appendChild(prev);

  // 今天
  const today = el('div', 'lrow__today');
  entryFields(r).forEach((f) => {
    const lab = el('label', 'fld');
    lab.appendChild(el('span', 'fld__k', entryFieldLabel(r, f)));
    const input = el('input', 'input input--num');
    input.type = 'text';
    input.inputMode = 'numeric';
    input.autocomplete = 'off';
    input.setAttribute('aria-label', r.name + ' 今日' + entryFieldLabel(r, f));
    if (r[f] !== null && r[f] !== undefined) input.value = String(r[f]);
    else if (!ro) input.dataset.todo = 'true';
    input.placeholder = ro ? '' : '填累计';
    if (ro) input.readOnly = true;
    lab.appendChild(input);
    today.appendChild(lab);

    input.addEventListener('input', () => {
      const raw = String(input.value || '').replace(/[,\s]/g, '');
      const v = raw === '' ? null : Number(raw);
      input.setAttribute('aria-invalid', raw !== '' && !isFinite(v) ? 'true' : 'false');
      r[f] = raw !== '' && isFinite(v) ? v : null;
      delete input.dataset.todo;
      paintRow(r, li);
      updateProgress();
    });
    input.addEventListener('focus', () => { if (!ro) input.select(); });
  });
  li.appendChild(today);

  // 差
  li.appendChild(el('div', 'lrow__dif'));
  // 照片
  const photo = el('div', 'lrow__photo');
  photo.appendChild(photoBox(r, S.shopId, S.day, shopName(), ro));
  li.appendChild(photo);
  // 状态
  li.appendChild(el('div', 'lrow__st'));

  paintRow(r, li);
  return li;
}

function paintRow(r, li) {
  const d = entryRowDiff(r);
  const dif = li.querySelector('.lrow__dif');
  if (dif) {
    if (d === null) { dif.textContent = ''; delete dif.dataset.s; }
    else {
      dif.textContent = signed(d);
      dif.dataset.s = d > 0 ? 'pos' : (d < 0 ? 'neg' : 'zero');
      if (d < 0) dif.appendChild(el('small', '', '比上次小'));
    }
  }
  const st = entryRowState(r);
  // 手机上差值不单独占格，挂在「上次」那行的末尾
  const prevBox = li.querySelector('.lrow__prev');
  if (prevBox) {
    if (d === null) delete prevBox.dataset.dif;
    else prevBox.dataset.dif = signed(d);
  }
  const box = li.querySelector('.lrow__st');
  if (box) {
    box.innerHTML = '';
    const sp = el('span', 'st');
    if (st.k !== 'none') sp.dataset.tone = st.k;
    sp.appendChild(el('span', 'st__dot'));
    sp.appendChild(el('span', '', st.t));
    box.appendChild(sp);
  }
  const today = li.querySelector('.lrow__today');
  if (today) today.classList.toggle('has-val', hasReading(r));
}

function renderEntry() {
  renderEntryBoard();
}

function updateProgress() {
  const all = S.entry || [];
  const total = all.length;
  const filled = all.filter(hasReading).length;
  const bar = $('progBar');
  const box = $('entryProgress');
  if (box) {
    box.hidden = total === 0;
    box.setAttribute('role', 'progressbar');
    box.setAttribute('aria-valuemin', '0');
    box.setAttribute('aria-valuemax', String(total));
    box.setAttribute('aria-valuenow', String(filled));
    box.setAttribute('aria-label', '本次已填台数');
  }
  if (bar) bar.style.width = (total ? (filled / total) * 100 : 0) + '%';
  const pn = $('entryPbarN');
  if (pn) pn.textContent = '已填 ' + filled + ' / ' + total;

  const meta = $('entryMeta');
  if (meta) meta.innerHTML = '已填 <b>' + filled + '</b> / ' + total;

  const nP = all.filter((r) => r.kind !== 'pachinko').length;
  const setN = (id, v) => { const n = $(id); if (n) n.textContent = String(v); };
  setN('nkAll', total);
  setN('nkPush', nP);
  setN('nkPach', total - nP);
  setN('nkTodo', all.filter((r) => !hasReading(r)).length);

  const save = $('btnSave');
  if (save) save.disabled = filled === 0 || S.canEdit === false;
  const sub = $('btnSubmit');
  if (sub) {
    sub.disabled = filled === 0 || S.canEdit === false;
    sub.textContent = filled ? '提交 ' + filled + ' 台' : '提交';
  }
  const toRecon = $('btnToRecon');
  if (toRecon) toRecon.hidden = filled === 0;

  const hint = $('saveHint');
  if (hint) {
    if (S.canEdit === false) hint.textContent = '这一天只能看，不能改；要补数据请找总部';
    else if (filled === 0) hint.textContent = '先填至少一台';
    else {
      const noPic = all.filter((r) => hasReading(r)
        && !(r.photos && r.photos.length)).length;
      hint.textContent = '已填 ' + filled + ' / ' + total + ' 台'
        + (filled < total ? '，还差 ' + (total - filled) + ' 台' : '')
        + (noPic ? ' · 还差 ' + noPic + ' 台没拍照' : '');
    }
  }
}





/* 码表倍数弹窗：讲清「币 = 码表读数 × 倍数」，并用这台机的真实数字预览 */
async function openFactorDialog(mid, cur, onSaved) {
  // 顶栏选的门店和设置页里进的门店可能不是同一家，所以按机台号全局找
  window.__MF = window.__MF || {};
  async function askOne(sid) {
    try {
      const u = await api('/api/units?shop_id=' + encodeURIComponent(sid));
      const list = (u && u.units) || [];
      list.forEach((x) => {
        if (x.machine_id) window.__MF[x.machine_id] = Number(x.meter_factor || 1);
      });
      const hit = list.find((x) => String(x.machine_id) === String(mid));
      return hit ? Number(hit.meter_factor || 1) : undefined;
    } catch (e) {
      return undefined;
    }
  }
  let got = window.__MF[mid];
  if (got === undefined) got = await askOne(S.shopId);
  if (got === undefined && Array.isArray(S.shops)) {
    for (const sh of S.shops) {
      if (!sh || !sh.id || sh.id === S.shopId) continue;
      got = await askOne(sh.id);
      if (got !== undefined) break;
    }
  }
  if (got !== undefined) cur = got;
  // 取这台机今天的码表 / 卡头，做实时预览；取不到就不显示预览块
  let sample = null;
  try {
    const d = await api('/api/recon?shop_id=' + encodeURIComponent(S.shopId)
      + '&day=' + encodeURIComponent(S.day || S.editDay || '') + '&kind=pusher');
    const row = (d.rows || []).find((r) => String(r.machine_id) === String(mid));
    if (row && row.meter_in !== null && row.meter_in !== undefined) {
      sample = { meter: Number(row.meter_in), head: Number(row.head), name: row.name };
    }
  } catch (e) { /* 取不到真实数据就用示例 */ }
  if (!sample) {
    // 示例：码表 10,000 按分计 ÷100 = 100，正好等于卡头 100
    sample = { meter: 10000, head: 100, demo: true };
  }

  const scrim = el('div', 'scrim');
  const dlg = el('div', 'dlg dlg--factor');
  dlg.setAttribute('role', 'dialog');
  dlg.setAttribute('aria-modal', 'true');
  dlg.setAttribute('aria-label', '码表倍数');

  dlg.appendChild(el('h2', 'dlg__t', '码表倍数'));

  const d = el('p', 'dlg__d');
  d.innerHTML = '码表读数和卡头收币对不上时，用这个倍数把码表读数换算成币：<br><b>币 = 码表读数 × 倍数</b>';
  dlg.appendChild(d);

  const inp = el('input', 'input mfInput');
  inp.type = 'text';
  inp.inputMode = 'decimal';
  inp.value = cur ? String(cur) : '';
  inp.placeholder = '按币计填 1，按分计填 0.01';
  inp.setAttribute('aria-label', '码表倍数');
  dlg.appendChild(inp);

  const presets = el('div', 'mfPresets');
  [['1', '×1 按币计'], ['2', '×2 读数翻倍'], ['0.01', '÷100 按分计']].forEach(([v, t]) => {
    const b = el('button', 'mfPreset', t);
    b.type = 'button';
    b.dataset.v = v;
    b.addEventListener('click', () => { inp.value = v; paint(); });
    presets.appendChild(b);
  });
  dlg.appendChild(presets);

  const pv = el('div', 'mfPreview');
  dlg.appendChild(pv);

  const err = el('p', 'dlg__err');
  err.hidden = true;
  dlg.appendChild(err);

  const acts = el('div', 'dlg__acts');
  const cancel = el('button', 'btn', '取消');
  cancel.type = 'button';
  const ok = el('button', 'btn btn--primary', '保存');
  ok.type = 'button';
  acts.appendChild(cancel);
  acts.appendChild(ok);
  dlg.appendChild(acts);

  scrim.appendChild(dlg);
  document.body.appendChild(scrim);

  function factor() {
    const raw = String(inp.value || '').replace(/[×÷\s]/g, '');
    const f = Number(raw);
    return (raw !== '' && isFinite(f) && f > 0) ? f : null;
  }

  function paint() {
    const f = factor();
    presets.querySelectorAll('.mfPreset').forEach((b) => {
      b.dataset.on = String(f !== null && Number(b.dataset.v) === f);
    });
    err.hidden = true;
    ok.disabled = f === null;
    pv.innerHTML = '';
    if (f === null) { pv.hidden = true; return; }
    pv.hidden = false;
    const got = Math.round(sample.meter * f * 100) / 100;
    const same = Math.abs(got - sample.head) < 0.5;
    pv.appendChild(el('div', 'mfPreview__t',
      sample.demo ? '示例（这台机今天还没抄表）' : '这台机今天的实际数字'));
    const r1 = el('div', 'mfPreview__line');
    r1.innerHTML = '<span>现在的码表读数</span><b>' + fmt(sample.meter) + '</b>';
    const r2 = el('div', 'mfPreview__line mfPreview__line--hi');
    // 倍数写成 ×2 / ÷100，别写「（× 0.01）」：手机弹窗里那串会折行
    const fstr = f >= 1 ? '×' + f : '÷' + Math.round(1 / f);
    r2.innerHTML = '<span>换算成币 ' + fstr + '</span><b>' + fmt(got) + '</b>';
    const r3 = el('div', 'mfPreview__line');
    r3.innerHTML = '<span>卡头收币</span><b>' + fmt(sample.head) + '</b>'
      + '<em class="mfPreview__ok" data-on="' + (same ? '1' : '0') + '">'
      + (same ? '对得上' : '还对不上') + '</em>';
    pv.appendChild(r1);
    pv.appendChild(r2);
    pv.appendChild(r3);
  }

  inp.addEventListener('input', paint);
  cancel.addEventListener('click', () => scrim.remove());
  scrim.addEventListener('click', (e) => { if (e.target === scrim) scrim.remove(); });
  document.addEventListener('keydown', function esc(e) {
    if (e.key === 'Escape') { scrim.remove(); document.removeEventListener('keydown', esc); }
  });

  ok.addEventListener('click', async () => {
    const f = factor();
    if (f === null) { err.hidden = false; err.textContent = '倍数要大于 0'; return; }
    ok.disabled = true;
    ok.textContent = '保存中…';
    try {
      await api('/api/machine/factor', { shop_id: S.shopId, machine_id: mid, factor: f });
      scrim.remove();
      if (typeof onSaved === 'function') onSaved(f);
      else renderUnits();
    } catch (e) {
      ok.disabled = false;
      ok.textContent = '保存';
      err.hidden = false;
      err.textContent = '没存上：' + (e.message || e);
    }
  });

  paint();
  inp.focus();
  inp.select();
}


/* ================= 填写页 v3：桌面两张表 + 手机卡片 ================= */

function setEntryHidden(h) {
  const a = $('entryTables');
  const b = $('entryCards');
  if (a) a.hidden = h;
  if (b) b.hidden = h;
}

var PACH_COLS = [
  { k: 'in_r', label: '投币' },
  { k: 'p_tokens', label: '投珠' },
  { k: 'p_out', label: '出珠' },
  { k: 'p_cards', label: '出卡' },
];

function entryMachName(r) {
  return baseName(r.name) || r.name || '未命名';
}

function entryRowsSorted(list) {
  return list.slice().sort(function (a, b) {
    return String(entryMachName(a)).localeCompare(String(entryMachName(b)), 'zh-Hans')
      || pNum(((a.pcomms || [])[0] || {}).p) - pNum(((b.pcomms || [])[0] || {}).p)
      || String(a.name).localeCompare(String(b.name), 'zh-Hans');
  });
}

function pvText(v) {
  return (v === null || v === undefined) ? '—' : fmt(v);
}

function bindNum(r, f, input) {
  const ro = S.canEdit === false;
  input.type = 'text';
  input.inputMode = 'numeric';
  input.autocomplete = 'off';
  input.className = 'input input--num';
  input.setAttribute('aria-label', (r.name || '') + ' 今日' + entryFieldLabel(r, f));
  if (r[f] !== null && r[f] !== undefined) input.value = String(r[f]);
  else if (!ro) input.dataset.todo = 'true';
  input.placeholder = ro ? '' : '累计';
  if (ro) input.readOnly = true;
  input.addEventListener('input', function () {
    const raw = String(input.value || '').replace(/[,\s]/g, '');
    const v = raw === '' ? null : Number(raw);
    input.setAttribute('aria-invalid', raw !== '' && !isFinite(v) ? 'true' : 'false');
    r[f] = raw !== '' && isFinite(v) ? v : null;
    delete input.dataset.todo;
    paintEntryRow(r, input.closest('.etbl__row, .mcard'));
    updateProgress();
  });
  input.addEventListener('focus', function () { if (!ro) input.select(); });
  return input;
}

function paintEntryRow(r, holder) {
  if (!holder) return;
  const d = entryRowDiff(r);
  const dif = holder.querySelector('.js-dif');
  if (dif) {
    if (d === null) { dif.textContent = ''; delete dif.dataset.s; }
    else {
      // 手机上这格没有表头，补个「收币 / 投币」，不然只有一个数
      const lab = dif.classList.contains('mcard__dif')
        ? (r.kind === 'pachinko' ? '投币 ' : '收币 ') : '';
      dif.textContent = lab + signed(d);
      dif.dataset.s = d > 0 ? 'pos' : (d < 0 ? 'neg' : 'zero');
      // 这天的差是从 0 起算的，标一下，免得对着「上次」那列以为算错了
      if (r.reset) dif.appendChild(el('small', '', ' 码表清零'));
    }
  }
  const stBox = holder.querySelector('.js-st');
  if (stBox) {
    stBox.innerHTML = '';
    const st = entryRowState(r);
    const sp = el('span', 'st');
    if (st.k !== 'none') sp.dataset.tone = st.k;
    sp.appendChild(el('span', 'st__dot'));
    sp.appendChild(el('span', '', st.t));
    stBox.appendChild(sp);
  }
  const prev = holder.querySelector('.js-prev');
  if (prev && r.kind !== 'pachinko') {
    prev.textContent = '昨 ' + pvText(r.prev_in) + ' / ' + pvText(r.prev_out);
  }
}

function entryTableRowEl(r, opts) {
  const tr = el('tr', 'etbl__row');
  tr.dataset.unit = String(r.unit_id);
  tr.dataset.kind = r.kind;

  if (opts.rowspan) {
    const mtl = el('td', 'etbl__mtl');
    mtl.rowSpan = opts.rowspan;
    mtl.appendChild(el('span', 'etbl__name', entryMachName(r)));
    if (opts.meta) mtl.appendChild(el('span', 'etbl__meta', opts.meta));
    tr.appendChild(mtl);
  }

  const pc = (r.pcomms || []).filter(function (x) { return x && x.comm; });
  const comm = el('td', 'etbl__comm');
  if (pc.length === 1) {
    if (pc[0].p) comm.appendChild(el('span', 'pchip', String(pc[0].p)));
    comm.appendChild(el('span', 'pcomm', ': ' + pc[0].comm));
  } else if (pc.length > 1) {
    comm.appendChild(el('span', 'pcomm', pc.length + ' 个卡头'));
  } else {
    comm.appendChild(el('span', 'pcomm', r.shared ? '共用一块码表' : '没卡头'));
  }
  tr.appendChild(comm);

  if (opts.pach) {
    PACH_COLS.forEach(function (c) {
      const td = el('td', 'etbl__in');
      if ((r.fields || []).indexOf(c.k) >= 0) {
        const input = document.createElement('input');
        bindNum(r, c.k, input);
        td.appendChild(input);
      }
      tr.appendChild(td);
    });
  } else {
    tr.appendChild(el('td', 'num etbl__prev', pvText(r.prev_in)));
    tr.appendChild(el('td', 'num etbl__prev', pvText(r.prev_out)));
    ['in_r', 'out_r'].forEach(function (f) {
      const td = el('td', 'etbl__in' + (f === 'in_r' ? ' etbl__in--first' : ''));
      const input = document.createElement('input');
      bindNum(r, f, input);
      td.appendChild(input);
      tr.appendChild(td);
    });
  }

  tr.appendChild(el('td', 'num etbl__dif js-dif'));
  const photo = el('td', 'etbl__photo');
  photo.appendChild(photoBox(r, S.shopId, S.day, shopName(), S.canEdit === false));
  tr.appendChild(photo);
  tr.appendChild(el('td', 'etbl__st js-st'));

  paintEntryRow(r, tr);
  return tr;
}

function entryTableEl(kind, list) {
  const isPach = kind === 'pachinko';
  const sec = el('section', 'etbl-wrap');
  const tbl = el('table', 'etbl');
  // 表格要有名字，读屏才知道这是哪张表
  tbl.appendChild(el('caption', 'sr-only', (isPach ? '弹珠机' : '推币机') + '码表'));

  const cg = document.createElement('colgroup');
  const ws = isPach ? [150, 150, 110, 110, 110, 110, 104, 110, 100]
    : [150, 150, 110, 110, 120, 120, 104, 110, 100];
  ws.forEach(function (w) {
    const c = document.createElement('col');
    c.style.width = w + 'px';
    cg.appendChild(c);
  });
  tbl.appendChild(cg);

  const thead = el('thead');
  const hr = el('tr');
  const th0 = el('th', 'etbl__kind');
  th0.rowSpan = 2;
  th0.scope = 'colgroup';
  th0.appendChild(el('b', '', isPach ? '弹珠机' : '推币机'));
  th0.appendChild(el('span', 'etbl__cnt', list.length + ' 台'));
  hr.appendChild(th0);

  const thComm = el('th', '', '卡头');
  thComm.rowSpan = 2;
  thComm.scope = 'col';
  hr.appendChild(thComm);

  // 上次 | 今天 用合并表头分开：四列读数不再靠猜哪两列是今天的
  const grp = (label, span, now) => {
    const th = el('th', 'etbl__grp' + (now ? ' etbl__grp--new' : ''));
    th.colSpan = span;
    th.scope = 'colgroup';
    th.appendChild(el('span', 'etbl__tag' + (now ? ' etbl__tag--now' : ''), label));
    return th;
  };
  if (isPach) {
    hr.appendChild(grp('今天', 4, true));
  } else {
    hr.appendChild(grp('上次', 2, false));
    hr.appendChild(grp('今天', 2, true));
  }

  const thDif = el('th', 'num etbl__difh');
  thDif.rowSpan = 2;
  thDif.scope = 'col';
  thDif.title = isPach
    ? '码表投币 = 今天投币 − 上次投币'
    : '码表收币 =（今天入 − 上次入）−（今天出 − 上次出）';
  thDif.appendChild(el('span', '', isPach ? '码表投币' : '码表收币'));
  hr.appendChild(thDif);

  ['照片', '状态'].forEach(function (h) {
    const th = el('th', h === '照片' ? 'etbl__photoh' : '', h);
    th.rowSpan = 2;
    th.scope = 'col';
    hr.appendChild(th);
  });
  thead.appendChild(hr);

  const hr2 = el('tr');
  const subs = isPach ? PACH_COLS.map(function (c) { return c.label; }) : ['入', '出', '入', '出'];
  subs.forEach(function (h) {
    const th = el('th', '', h);
    th.scope = 'col';
    hr2.appendChild(th);
  });
  thead.appendChild(hr2);
  tbl.appendChild(thead);

  const tbody = el('tbody');
  let i = 0;
  while (i < list.length) {
    const base = entryMachName(list[i]);
    let j = i + 1;
    while (j < list.length && entryMachName(list[j]) === base) j++;
    const n = j - i;
    for (let k = i; k < j; k++) {
      tbody.appendChild(entryTableRowEl(list[k], {
        pach: isPach,
        rowspan: k === i ? n : 0,
        meta: n > 1 ? n + ' 个卡头' : '',
      }));
    }
    i = j;
  }
  tbl.appendChild(tbody);
  sec.appendChild(tbl);
  return sec;
}

function entryCardEl(r) {
  const card = el('div', 'mcard');
  card.dataset.unit = String(r.unit_id);
  card.dataset.kind = r.kind;

  const top = el('div', 'mcard__top');
  top.appendChild(el('span', 'mcard__name', entryMachName(r)));
  const pc = (r.pcomms || []).filter(function (x) { return x && x.comm; });
  if (pc.length === 1) {
    if (pc[0].p) top.appendChild(el('span', 'pchip', String(pc[0].p)));
    top.appendChild(el('span', 'mcard__cid', ': ' + pc[0].comm));
  } else if (pc.length > 1) {
    top.appendChild(el('span', 'mcard__cid', pc.length + ' 个卡头'));
  }
  card.appendChild(top);

  const grid = el('div', 'mcard__grid');
  entryFields(r).forEach(function (f) {
    const lab = el('label', 'mfield');
    lab.appendChild(el('span', 'mfield__k', entryFieldLabel(r, f)));
    const input = document.createElement('input');
    bindNum(r, f, input);
    lab.appendChild(input);
    grid.appendChild(lab);
  });
  card.appendChild(grid);

  if (r.kind !== 'pachinko') {
    card.appendChild(el('div', 'mcard__prev js-prev', '昨 ' + pvText(r.prev_in) + ' / ' + pvText(r.prev_out)));
  }

  const foot = el('div', 'mcard__foot');
  foot.appendChild(el('span', 'mcard__dif js-dif'));
  const ph = el('span', 'mcard__ph');
  ph.appendChild(photoBox(r, S.shopId, S.day, shopName(), S.canEdit === false));
  foot.appendChild(ph);
  foot.appendChild(el('span', 'mcard__st js-st'));

  // 码表倍数：手机上也能改（设置页在手机上不提供）。币 = 码表读数 × 倍数。
  if (r.machine_id) {
    const facText = (n) => {
      const v = Number(n) || 1;
      return '倍数 ' + (v >= 1 ? '×' + v : '÷' + Math.round(1 / v));
    };
    const bf = el('button', 'mcard__fac', facText(r.meter_factor));
    bf.type = 'button';
    bf.setAttribute('aria-label', entryMachName(r) + ' 码表倍数');
    bf.addEventListener('click', () => openFactorDialog(r.machine_id, Number(r.meter_factor || 1),
      (f) => { r.meter_factor = f; bf.textContent = facText(f); toast('码表倍数已改为 ' + facText(f).replace('倍数 ', '')); }));
    foot.appendChild(bf);
  }
  card.appendChild(foot);

  paintEntryRow(r, card);
  return card;
}

function renderEntryBoard() {
  const box = $('entryTables');
  const cards = $('entryCards');
  if (!box || !cards) return;
  box.innerHTML = '';
  cards.innerHTML = '';
  const rowsAll = (S.entry || []).slice();
  const filt = S.entryFilter || 'all';
  const isPach = function (r) { return r.kind === 'pachinko'; };
  const show = rowsAll.filter(function (r) {
    if (filt === 'pusher') return !isPach(r);
    if (filt === 'pachinko') return isPach(r);
    if (filt === 'todo') return !hasReading(r);
    return true;
  });

  ['pusher', 'pachinko'].forEach(function (kind) {
    const list = entryRowsSorted(show.filter(function (r) { return isPach(r) === (kind === 'pachinko'); }));
    if (!list.length) return;
    box.appendChild(entryTableEl(kind, list));
    cards.appendChild(el('div', 'mgroup', (kind === 'pachinko' ? '弹珠机' : '推币机') + ' ' + list.length + ' 台'));
    list.forEach(function (r) { cards.appendChild(entryCardEl(r)); });
  });

  updateProgress();
  refreshNote();
}


