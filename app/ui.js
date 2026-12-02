'use strict';
/* 自绘控件：选择器 / 日期 / 确认框 / toast
   不用原生 select、原生 date、window.confirm：三者在各浏览器里长得都不一样。 */

const UI = (() => {
  const WEEK = ['一', '二', '三', '四', '五', '六', '日'];
  const pad = (n) => (n < 10 ? '0' + n : '' + n);
  const iso = (d) => d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }

  const CHEV = '<svg class="pick__chev" viewBox="0 0 20 20" aria-hidden="true"><path d="M5 7.5 10 12.5 15 7.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  /* ---------------------------------------------------------- 选择器 */
  function picker({ btn, pop, getItems, onPick, valueEl }) {
    let items = [];
    let active = -1;

    function close() {
      pop.hidden = true;
      btn.setAttribute('aria-expanded', 'false');
      document.removeEventListener('click', outside, true);
    }
    function outside(e) {
      if (!document.contains(e.target)) return;
      if (!pop.contains(e.target) && !btn.contains(e.target)) close();
    }
    function open() {
      items = getItems() || [];
      pop.innerHTML = '';
      let lastGroup = null;
      items.forEach((it, i) => {
        if (it.group && it.group !== lastGroup) {
          lastGroup = it.group;
          const gh = el('li', 'pick__group', it.group);
          gh.setAttribute('role', 'presentation');
          pop.appendChild(gh);
        }
        const li = el('li', 'pick__opt');
        li.id = pop.id + '-o' + i;
        li.setAttribute('role', 'option');
        li.setAttribute('aria-selected', it.selected ? 'true' : 'false');
        li.textContent = it.label;
        li.dataset.i = String(i);
        li.addEventListener('click', () => { close(); onPick(it); btn.focus(); });
        pop.appendChild(li);
      });
      active = Math.max(0, items.findIndex((i) => i.selected));
      pop.hidden = false;
      btn.setAttribute('aria-expanded', 'true');
      paint();
      setTimeout(() => document.addEventListener('click', outside, true), 0);
    }
    function paint() {
      [...pop.querySelectorAll('.pick__opt')].forEach((li) => li.classList.toggle('is-active', li.dataset.i === String(active)));
      const cur = pop.querySelector('.pick__opt[data-i="' + active + '"]');
      if (cur) {
        cur.scrollIntoView({ block: 'nearest' });
        pop.setAttribute('aria-activedescendant', cur.id);
      }
    }

    btn.addEventListener('click', () => (pop.hidden ? open() : close()));
    btn.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        if (pop.hidden) open();
      }
      if (e.key === 'Escape') close();
    });
    pop.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown') { e.preventDefault(); active = Math.min(items.length - 1, active + 1); paint(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); active = Math.max(0, active - 1); paint(); }
      else if (e.key === 'Home') { e.preventDefault(); active = 0; paint(); }
      else if (e.key === 'End') { e.preventDefault(); active = items.length - 1; paint(); }
      else if (e.key === 'Enter') { e.preventDefault(); if (items[active]) { close(); onPick(items[active]); btn.focus(); } }
      else if (e.key === 'Escape') { close(); btn.focus(); }
      else if (e.key.length === 1) {
        const hit = items.findIndex((it) => it.label.toLowerCase().startsWith(e.key.toLowerCase()));
        if (hit >= 0) { active = hit; paint(); }
      }
    });

    return {
      set(text) { if (valueEl) valueEl.textContent = text; },
      close,
    };
  }

  /* ---------------------------------------------------------- 日期 */
  function datePicker({ btn, pop, valueEl, value, onChange, max, min }) {
    let cur = value ? new Date(value + 'T00:00:00') : new Date();
    cur.setDate(1);
    let sel = value || '';

    function fmtLabel(v) {
      if (!v) return '选择日期';
      const d = new Date(v + 'T00:00:00');
      const wd = ' 周' + WEEK[(d.getDay() + 6) % 7];
      // 手机上顶栏窄，年份省掉
      const narrow = window.matchMedia('(max-width: 47.99em)').matches;
      return (narrow ? v.slice(5) : v) + wd;
    }

    function close() {
      pop.hidden = true;
      btn.setAttribute('aria-expanded', 'false');
      document.removeEventListener('click', outside, true);
    }
    function outside(e) {
      if (!pop.contains(e.target) && !btn.contains(e.target)) close();
    }

    function render() {
      // min/max 传函数就在每次渲染时求值（角色、门店切换后要跟着变）
      const lo = typeof min === 'function' ? min() : min;
      const hi = typeof max === 'function' ? max() : max;
      pop.innerHTML = '';
      const head = el('div', 'dp__head');
      const prev = el('button', 'dp__nav');
      prev.type = 'button';
      prev.setAttribute('aria-label', '上个月');
      prev.innerHTML = '<svg viewBox="0 0 20 20" width="14" height="14" aria-hidden="true"><path d="M12 5 7 10l5 5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
      prev.addEventListener('click', () => { cur.setMonth(cur.getMonth() - 1); render(); });
      const next = el('button', 'dp__nav');
      next.type = 'button';
      next.setAttribute('aria-label', '下个月');
      next.innerHTML = '<svg viewBox="0 0 20 20" width="14" height="14" aria-hidden="true"><path d="M8 5l5 5-5 5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
      next.addEventListener('click', () => { cur.setMonth(cur.getMonth() + 1); render(); });
      head.appendChild(prev);
      head.appendChild(el('span', 'dp__title', cur.getFullYear() + ' 年 ' + (cur.getMonth() + 1) + ' 月'));
      head.appendChild(next);
      pop.appendChild(head);

      const grid = el('div', 'dp__grid');
      WEEK.forEach((w) => grid.appendChild(el('span', 'dp__wd', w)));

      const first = new Date(cur.getFullYear(), cur.getMonth(), 1);
      const offset = (first.getDay() + 6) % 7;
      const days = new Date(cur.getFullYear(), cur.getMonth() + 1, 0).getDate();
      const todayIso = iso(new Date());

      for (let i = 0; i < offset; i++) grid.appendChild(el('span', 'dp__day', ''));

      for (let d = 1; d <= days; d++) {
        const dt = new Date(cur.getFullYear(), cur.getMonth(), d);
        const v = iso(dt);
        const b = el('button', 'dp__day', String(d));
        b.type = 'button';
        b.dataset.iso = v;
        if (v === sel) b.setAttribute('aria-selected', 'true');
        if (v === todayIso) b.dataset.today = 'true';
        if ((hi && v > hi) || (lo && v < lo)) {
          b.disabled = true;
          b.dataset.off = 'true';
          b.setAttribute('aria-disabled', 'true');
          grid.appendChild(b);
          continue;
        }
        b.addEventListener('click', () => {
          sel = v;
          valueEl.textContent = fmtLabel(v);
          close();
          onChange(v);
          btn.focus();
        });
        grid.appendChild(b);
      }
      pop.appendChild(grid);

      const foot = el('div', 'dp__foot');
      const jumpIso = hi || todayIso;
      const t = el('button', 'dp__today', hi ? '回到最近一天' : '回到今天');
      t.type = 'button';
      t.addEventListener('click', () => {
        sel = jumpIso;
        valueEl.textContent = fmtLabel(sel);
        close();
        onChange(sel);
        btn.focus();
      });
      foot.appendChild(t);
      pop.appendChild(foot);
    }

    function open() {
      if (sel) { cur = new Date(sel + 'T00:00:00'); cur.setDate(1); }
      render();
      pop.hidden = false;
      btn.setAttribute('aria-expanded', 'true');
      setTimeout(() => document.addEventListener('click', outside, true), 0);
      const focusDay = pop.querySelector('[aria-selected="true"]') || pop.querySelector('.dp__day[data-iso]');
      if (focusDay) focusDay.focus();
    }

    btn.addEventListener('click', () => (pop.hidden ? open() : close()));
    btn.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ') { e.preventDefault(); if (pop.hidden) open(); }
      if (e.key === 'Escape') close();
    });
    pop.addEventListener('keydown', (e) => {
      const days = [...pop.querySelectorAll('.dp__day[data-iso]')];
      const i = days.indexOf(document.activeElement);
      if (e.key === 'Escape') { close(); btn.focus(); return; }
      if (i < 0) return;
      if (e.key === 'ArrowRight') { e.preventDefault(); (days[i + 1] || days[i]).focus(); }
      if (e.key === 'ArrowLeft') { e.preventDefault(); (days[i - 1] || days[i]).focus(); }
      if (e.key === 'ArrowDown') { e.preventDefault(); (days[i + 7] || days[i]).focus(); }
      if (e.key === 'ArrowUp') { e.preventDefault(); (days[i - 7] || days[i]).focus(); }
      if (e.key === 'Enter') { e.preventDefault(); document.activeElement.click(); }
    });

    if (valueEl) valueEl.textContent = fmtLabel(value);
    return { set(v) { sel = v; valueEl.textContent = fmtLabel(v); } };
  }

  /* ------------------------------------------------ 顶栏日期条 + 月历 */
  // 填写/核对共用一个「营业日」：‹ 2026年12月2日 周三 ›，点日期出月历。
  // 能改哪几天由服务端 can_edit 决定（门店只有今天/昨天，总部不限），这里只管选。
  const WEEK_SUN = ['日', '一', '二', '三', '四', '五', '六'];

  function dayBar({ btn, pop, valueEl, prevBtn, nextBtn, value, onChange, max, min, hint }) {
    let sel = value || '';
    let view = sel ? new Date(sel + 'T00:00:00') : new Date();

    const isoOf = (d) => d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
    const parse = (v) => new Date(v + 'T00:00:00');
    const shift = (v, n) => { const d = parse(v); d.setDate(d.getDate() + n); return isoOf(d); };
    const longOf = (v) => {
      const d = parse(v);
      return d.getFullYear() + '年' + (d.getMonth() + 1) + '月' + d.getDate() + '日 周' + WEEK_SUN[d.getDay()];
    };
    const shortOf = (v) => v.slice(5) + ' 周' + WEEK_SUN[parse(v).getDay()];
    const bounds = () => ({
      lo: typeof min === 'function' ? min() : (min || ''),
      hi: typeof max === 'function' ? max() : (max || ''),
    });
    const hintText = () => (typeof hint === 'function' ? hint() : (hint || ''));

    function paint() {
      if (!sel) return;
      // 桌面读完整日期，手机只读 12-02 周三；屏幕阅读器只读长的那份
      valueEl.innerHTML = '<span class="d-long">' + longOf(sel) + '</span>'
        + '<span class="d-short" aria-hidden="true">' + shortOf(sel) + '</span>';
      btn.setAttribute('aria-label', '选择日期，当前 ' + longOf(sel));
      const b = bounds();
      if (prevBtn) prevBtn.disabled = !!b.lo && shift(sel, -1) < b.lo;
      if (nextBtn) nextBtn.disabled = !!b.hi && shift(sel, 1) > b.hi;
    }

    function close() {
      pop.hidden = true;
      btn.setAttribute('aria-expanded', 'false');
      document.removeEventListener('click', outside, true);
    }
    function outside(e) {
      if (pop.contains(e.target) || btn.contains(e.target)) return;
      if (prevBtn && prevBtn.contains(e.target)) return;
      if (nextBtn && nextBtn.contains(e.target)) return;
      close();
    }
    function choose(v) {
      const same = v === sel;
      sel = v;
      paint();
      close();
      btn.focus();
      if (!same) onChange(v);
    }
    function step(n) {
      const b = bounds();
      let v = shift(sel, n);
      if (b.lo && v < b.lo) v = b.lo;
      if (b.hi && v > b.hi) v = b.hi;
      if (v !== sel) {
        if (!pop.hidden) close();
        sel = v;
        paint();
        onChange(v);
      }
    }

    function render() {
      const b = bounds();
      const todayIso = isoOf(new Date());
      const y = view.getFullYear();
      const m = view.getMonth();
      pop.innerHTML = '';

      const head = el('div', 'cal__h');
      const nav = (k, text, label) => {
        const nb = el('button', 'cal__nav', text);
        nb.type = 'button';
        nb.setAttribute('aria-label', label);
        nb.addEventListener('click', () => {
          let y2 = view.getFullYear();
          let m2 = view.getMonth();
          if (k === 'm-1') m2 -= 1;
          if (k === 'm1') m2 += 1;
          if (k === 'y-1') y2 -= 1;
          if (k === 'y1') y2 += 1;
          if (m2 < 0) { m2 = 11; y2 -= 1; }
          if (m2 > 11) { m2 = 0; y2 += 1; }
          view = new Date(y2, m2, 1);
          render();
        });
        head.appendChild(nb);
      };
      nav('y-1', '«', '上一年');
      nav('m-1', '‹', '上一月');
      head.appendChild(el('span', 'cal__t2', y + '年' + (m + 1) + '月'));
      nav('m1', '›', '下一月');
      nav('y1', '»', '下一年');
      pop.appendChild(head);

      const grid = el('div', 'cal__g');
      WEEK_SUN.forEach((w) => grid.appendChild(el('span', 'cal__w', w)));
      const lead = new Date(y, m, 1).getDay();
      for (let i = 0; i < lead; i++) grid.appendChild(el('span', 'cal__blank', ''));
      const dim = new Date(y, m + 1, 0).getDate();
      for (let d = 1; d <= dim; d++) {
        const v = isoOf(new Date(y, m, d));
        const day = el('button', 'cal__d', String(d));
        day.type = 'button';
        day.dataset.iso = v;
        if (v === sel) { day.dataset.on = '1'; day.setAttribute('aria-current', 'date'); }
        if (v === todayIso) day.dataset.today = '1';
        if ((b.hi && v > b.hi) || (b.lo && v < b.lo)) {
          day.disabled = true;
          day.dataset.off = '1';
        } else {
          day.setAttribute('aria-label', longOf(v));
          day.addEventListener('click', () => choose(v));
        }
        grid.appendChild(day);
      }
      pop.appendChild(grid);

      const foot = el('div', 'cal__f');
      const jump = (b.hi && b.hi < todayIso) ? b.hi : todayIso;
      const back = el('button', 'cal__t', jump === todayIso ? '回到今天' : '回到最近一天');
      back.type = 'button';
      back.addEventListener('click', () => choose(jump));
      foot.appendChild(back);
      const h = hintText();
      if (h) foot.appendChild(el('span', 'cal__n', h));
      pop.appendChild(foot);
    }

    function open() {
      if (sel) {
        const d = parse(sel);
        view = new Date(d.getFullYear(), d.getMonth(), 1);
      }
      render();
      pop.hidden = false;
      btn.setAttribute('aria-expanded', 'true');
      setTimeout(() => document.addEventListener('click', outside, true), 0);
      const f = pop.querySelector('[data-on="1"]') || pop.querySelector('.cal__d:not([disabled])');
      if (f) f.focus();
    }

    btn.addEventListener('click', () => (pop.hidden ? open() : close()));
    btn.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ') { e.preventDefault(); if (pop.hidden) open(); }
      if (e.key === 'Escape') close();
    });
    pop.addEventListener('keydown', (e) => {
      const days = [...pop.querySelectorAll('.cal__d[data-iso]:not([disabled])')];
      const i = days.indexOf(document.activeElement);
      if (e.key === 'Escape') { close(); btn.focus(); return; }
      if (i < 0) return;
      if (e.key === 'ArrowRight') { e.preventDefault(); days[Math.min(days.length - 1, i + 1)].focus(); }
      if (e.key === 'ArrowLeft') { e.preventDefault(); days[Math.max(0, i - 1)].focus(); }
      if (e.key === 'ArrowDown') { e.preventDefault(); days[Math.min(days.length - 1, i + 7)].focus(); }
      if (e.key === 'ArrowUp') { e.preventDefault(); days[Math.max(0, i - 7)].focus(); }
    });
    if (prevBtn) prevBtn.addEventListener('click', () => step(-1));
    if (nextBtn) nextBtn.addEventListener('click', () => step(1));

    paint();
    return {
      set(v) { sel = v; paint(); },
      close,
    };
  }

  /* ---------------------------------------------------------- 确认框 */
  function confirm({ title, body, warn = null, okText = '确定', cancelText = '取消',
                    danger = false, extraCheckbox = null }) {
    return new Promise((resolve) => {
      const scrim = el('div', 'scrim');
      const dlg = el('div', 'dlg');
      dlg.setAttribute('role', 'dialog');
      dlg.setAttribute('aria-modal', 'true');
      dlg.setAttribute('aria-labelledby', 'dlgT');

      const t = el('h2', 'dlg__t', title);
      t.id = 'dlgT';
      dlg.appendChild(t);
      if (warn) dlg.appendChild(el('p', 'dlg__warn', warn));
      if (body) dlg.appendChild(el('p', 'dlg__d', body));
      let cb = null;
      if (extraCheckbox) {
        const lb = el('label', 'dlg__cb');
        cb = document.createElement('input');
        cb.type = 'checkbox';
        lb.appendChild(cb);
        lb.appendChild(el('span', null, extraCheckbox));
        dlg.appendChild(lb);
      }

      const acts = el('div', 'dlg__acts');
      const cancel = el('button', 'btn', cancelText);
      cancel.type = 'button';
      const ok = el('button', 'btn ' + (danger ? 'btn--danger' : 'btn--primary'), okText);
      ok.type = 'button';
      acts.appendChild(cancel);
      acts.appendChild(ok);
      dlg.appendChild(acts);
      scrim.appendChild(dlg);
      document.body.appendChild(scrim);
      ok.focus();

      function done(v) {
        document.removeEventListener('keydown', onKey);
        scrim.remove();
        resolve(v);
      }
      function onKey(e) {
        if (e.key === 'Escape') done(false);
        if (e.key === 'Tab') {
          const f = cb ? [cb, cancel, ok] : [cancel, ok];
          const i = f.indexOf(document.activeElement);
          e.preventDefault();
          f[(i + (e.shiftKey ? f.length - 1 : 1)) % f.length].focus();
        }
      }
      cancel.addEventListener('click', () => done(false));
      ok.addEventListener('click',
        () => done(cb ? { ok: true, checked: !!cb.checked } : true));
      scrim.addEventListener('click', (e) => { if (e.target === scrim) done(false); });
      document.addEventListener('keydown', onKey);
    });
  }

  /* ---------------------------------------------------------- toast */
  let timer = null;
  function toast(msg, tone) {
    let t = document.getElementById('toast');
    if (!t) {
      t = el('div', 'toast');
      t.id = 'toast';
      t.setAttribute('role', 'status');
      t.setAttribute('aria-live', 'polite');
      document.body.appendChild(t);
    }
    t.textContent = msg;
    if (tone) t.dataset.tone = tone; else delete t.dataset.tone;
    t.hidden = false;
    clearTimeout(timer);
    timer = setTimeout(() => { t.hidden = true; }, 4000);
  }

  function dateRangePicker({ btn, pop, valueEl, from, to, max, onChange }) {
    let cur = from ? new Date(from + 'T00:00:00') : new Date();
    cur.setDate(1);
    let start = from || '';
    let end = to || '';
    let phase = 'start';   // start = 还没选起点；end = 已选起点，等终点
    let hintEl = null;

    function label() {
      if (!start) return '选择区间';
      return end ? (start + ' ~ ' + end) : (start + ' ~ …');
    }

    function close() {
      pop.hidden = true;
      btn.setAttribute('aria-expanded', 'false');
      document.removeEventListener('click', outside, true);
    }
    function outside(e) {
      if (!document.contains(e.target)) return;
      if (!pop.contains(e.target) && !btn.contains(e.target)) close();
    }

    // 只改属性，不重建 DOM（重建会让被点的格子脱离文档，事件后续就乱套）
    function paint() {
      pop.querySelectorAll('.dp__day[data-iso]').forEach((b) => {
        const v = b.dataset.iso;
        b.removeAttribute('aria-selected');
        b.removeAttribute('data-edge');
        b.removeAttribute('data-in');
        if (v === start) b.setAttribute('aria-selected', 'true');
        if (v === end) b.dataset.edge = 'true';
        if (start && end && v > start && v < end) b.dataset.in = 'true';
      });
      if (hintEl) {
        hintEl.textContent = phase === 'end' ? '再点一天作为结束' : '点一天开始';
      }
    }

    function pick(v) {
      if (phase === 'start') {
        start = v;
        end = '';
        phase = 'end';
        valueEl.textContent = label();
        paint();
        return;
      }
      end = v;
      if (end < start) { const t = start; start = end; end = t; }
      phase = 'start';
      valueEl.textContent = label();
      paint();
      close();
      onChange(start, end);
      btn.focus();
    }

    function render() {
      pop.innerHTML = '';
      const head = el('div', 'dp__head');
      const prev = el('button', 'dp__nav');
      prev.type = 'button';
      prev.setAttribute('aria-label', '上个月');
      prev.innerHTML = '<svg viewBox="0 0 20 20" width="14" height="14" aria-hidden="true"><path d="M12 5 7 10l5 5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
      prev.addEventListener('click', () => { cur.setMonth(cur.getMonth() - 1); render(); });
      const next = el('button', 'dp__nav');
      next.type = 'button';
      next.setAttribute('aria-label', '下个月');
      next.innerHTML = '<svg viewBox="0 0 20 20" width="14" height="14" aria-hidden="true"><path d="M8 5l5 5-5 5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
      next.addEventListener('click', () => { cur.setMonth(cur.getMonth() + 1); render(); });
      head.appendChild(prev);
      head.appendChild(el('span', 'dp__title', cur.getFullYear() + ' 年 ' + (cur.getMonth() + 1) + ' 月'));
      head.appendChild(next);
      pop.appendChild(head);

      const grid = el('div', 'dp__grid');
      WEEK.forEach((w) => grid.appendChild(el('span', 'dp__wd', w)));
      const first = new Date(cur.getFullYear(), cur.getMonth(), 1);
      const offset = (first.getDay() + 6) % 7;
      const days = new Date(cur.getFullYear(), cur.getMonth() + 1, 0).getDate();
      for (let i = 0; i < offset; i++) grid.appendChild(el('span', 'dp__day', ''));

      for (let d = 1; d <= days; d++) {
        const v = iso(new Date(cur.getFullYear(), cur.getMonth(), d));
        const b = el('button', 'dp__day', String(d));
        b.type = 'button';
        b.dataset.iso = v;
        if (max && v > max) {
          b.disabled = true;
          b.dataset.off = 'true';
          b.setAttribute('aria-disabled', 'true');
          grid.appendChild(b);
          continue;
        }
        b.addEventListener('click', () => pick(v));
        grid.appendChild(b);
      }
      pop.appendChild(grid);

      const foot = el('div', 'dp__foot');
      hintEl = el('span', 'dp__hint', phase === 'end' ? '再点一天作为结束' : '点一天开始');
      foot.appendChild(hintEl);
      pop.appendChild(foot);

      paint();
    }

    function open() {
      if (start) { cur = new Date(start + 'T00:00:00'); cur.setDate(1); }
      phase = 'start';
      end = '';
      valueEl.textContent = label();
      render();
      pop.hidden = false;
      btn.setAttribute('aria-expanded', 'true');
      setTimeout(() => document.addEventListener('click', outside, true), 0);
    }

    btn.addEventListener('click', () => (pop.hidden ? open() : close()));
    btn.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ') { e.preventDefault(); if (pop.hidden) open(); }
      if (e.key === 'Escape') close();
    });

    valueEl.textContent = label();
    return { set(a, b) { start = a; end = b || ''; phase = 'start'; valueEl.textContent = label(); } };
  }

  return { picker, datePicker, dayBar, dateRangePicker, confirm, toast, el, iso, CHEV };
})();
