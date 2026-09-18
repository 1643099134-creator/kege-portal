// kege-portal 前端兼容层
//
// 说明：
//   1) 不修改原 HTML 一行
//   2) 把硬编码的 5 处 + localStorage 全部替换为后端 API
//   3) 用法：把本脚本作为 <script src=...> 放在原 HTML 的 </body> 之前即可
//
// 挂载点（需要找到原 HTML 中对应选择器位置后插入本脚本）：
//   - Hero 3 卡：.hero-stats (或 #hero-stats，取决于原 HTML)
//   - 系统清单：.sys-items (分组容器)
//   - KPI：四个 id 为 kpi-compute / kpi-model / kpi-app / kpi-revenue 的元素
//   - 任务看板：容器 .track-board / .kanban-board
//   - 问卷提交：localStorage('dx_questionnaire_data') 的 saveFile / 提交
//
// 本脚本只做"接管 + 替换"，保留原 HTML 全部样式。
(function () {
  'use strict';

  const API = (window.KEGE_API || (location.origin + '/api/v1'));
  const TOKEN_KEY = 'kege_admin_token';
  const BizNotFound = 40401;  // 后端业务码：资源不存在

  // -------- 通用工具 --------
  async function jget(url) {
    const r = await fetch(API + url, { headers: { 'Accept': 'application/json' } });
    const j = await r.json();
    if (j.code !== 0) throw new Error(j.msg || 'API ' + url + ' failed');
    return j.data;
  }
  async function jpost(url, body, needAuth) {
    const headers = { 'Content-Type': 'application/json' };
    if (needAuth) {
      const t = localStorage.getItem(TOKEN_KEY);
      if (t) headers['Authorization'] = 'Bearer ' + t;
    }
    const r = await fetch(API + url, {
      method: 'POST', headers, body: JSON.stringify(body || {}),
    });
    const j = await r.json();
    if (j.code !== 0) throw new Error(j.msg || 'API ' + url + ' failed');
    return j.data;
  }
  async function jpatch(url, body) {
    const t = localStorage.getItem(TOKEN_KEY);
    const r = await fetch(API + url, {
      method: 'PATCH',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': t ? 'Bearer ' + t : '',
      },
      body: JSON.stringify(body || {}),
    });
    const j = await r.json();
    if (j.code !== 0) throw new Error(j.msg || 'API ' + url + ' failed');
    return j.data;
  }

  // （注：本文件不拼接 HTML，全部 DOM 写入走 textContent，故无 escapeHtml —— 原 dead code 已移除）

  // -------- 1. 接管 LINKS + 系统清单 --------
  async function takeoverSystems(groups) {
    // 把 LINKS 表替换为后端返回的 url（同名优先用后端）
    const LINKS = window.LINKS || {};
    const items = document.querySelectorAll('.sys-item');
    items.forEach(el => {
      if (el.classList.contains('empty')) return;
      const name = (el.querySelector('.sys-item-name') || {}).textContent || '';
      let url = '';
      for (const g of groups) {
        for (const it of g.items || []) {
          if (it.name === name && it.is_active) { url = it.url; break; }
        }
        if (url) break;
      }
      if (!url) url = LINKS[name] || '';
      el.style.cursor = url ? 'pointer' : 'default';
      el.onclick = url ? (e) => {
        // 阻止原有跳转
        e.preventDefault(); e.stopPropagation();
        window.open(url, '_blank', 'noopener,noreferrer');
      } : null;
    });
  }

  // -------- 2. 接管 Hero 3 卡 --------
  function takeoverHero(stats) {
    // 找 .hero-stats / .stats / .kpi-tile 等
    const candidates = document.querySelectorAll('[data-hero-stat], .hero-stat-value, .stats-item-value');
    if (candidates.length) {
      candidates.forEach(el => {
        const k = el.getAttribute('data-hero-stat');
        if (k === 'systems') el.textContent = stats.systems_total;
        if (k === 'industries') el.textContent = stats.industries_total;
        if (k === 'new') el.textContent = stats.new_this_month;
      });
      return;
    }
    // 兜底：原 HTML 里的 "66+" 文字
    document.querySelectorAll('*').forEach(el => {
      if (el.children.length) return;
      const t = el.textContent.trim();
      if (t === '66+') el.textContent = stats.systems_total + '+';
      else if (t === '6') el.textContent = stats.industries_total;
      else if (/^5.{0,3}10$/.test(t)) el.textContent = stats.new_this_month + '–' + (stats.new_this_month + 5);
    });
  }

  // -------- 3. 接管 KPI 数字动画 --------
  function takeoverKpis(kpis) {
    if (!kpis || !kpis.length) return;
    const map = {};
    kpis.forEach(k => map[k.code] = k);
    const targets = [
      { sel: '#kpi-compute, [data-kpi="compute"]', code: 'compute' },
      { sel: '#kpi-model,   [data-kpi="model"]',   code: 'model' },
      { sel: '#kpi-app,     [data-kpi="app"]',     code: 'app' },
      { sel: '#kpi-revenue, [data-kpi="revenue"]', code: 'revenue' },
    ];
    targets.forEach(t => {
      const el = document.querySelector(t.sel);
      const v = map[t.code] && map[t.code].value;
      if (el && typeof v === 'number') animateKPI(el, 0, v, 2000);
    });
  }

  function animateKPI(el, start, end, duration) {
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduce) { el.textContent = end.toLocaleString(); return; }
    const t0 = performance.now();
    function step(now) {
      const p = Math.min(1, (now - t0) / duration);
      const v = Math.floor(start + (end - start) * (1 - Math.pow(1 - p, 3)));
      el.textContent = v.toLocaleString();
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  // -------- 4. 接管任务看板（点击切状态 → 调后端）--------
  function takeoverKanban(tasks) {
    // 把后端 tasks 注入全局（兼容原 JS 里的 tasks 数组）
    window.tasks = tasks;
    // 给所有 .task 卡片加 data-id（若原 HTML 没有）
    const cards = document.querySelectorAll('.task-card, [data-task]');
    cards.forEach((card, i) => {
      if (!card.dataset.id && tasks[i]) card.dataset.id = tasks[i].id;
    });
    // 拦截 confirmStatus（原 JS 的状态切换函数）
    const orig = window.confirmStatus;
    window.confirmStatus = async function (id) {
      try {
        const t = (window.tasks || []).find(x => x.id === id);
        if (!t) return;
        const next = prompt('切换到 (pending/progress/done/risk)：', t.status);
        if (!next) return;
        await jpatch('/admin/tasks/' + id, { status: next, version: t.version });
        // 更新本地
        t.status = next;
        t.version += 1;
        if (typeof orig === 'function') orig(id);
        else if (typeof window.saveTasks === 'function') window.saveTasks();
        if (typeof window.renderKanban === 'function') window.renderKanban();
      } catch (e) {
        alert('更新失败：' + e.message);
      }
    };
  }

  // -------- 5. 接管问卷提交（localStorage → 后端）--------
  function takeoverSurvey() {
    // 页面内有两套问卷（桌面版/手机版），字段 id 相同：
    //   dept/name/phone/date + A1..F4；localStorage 键分别为
    //   dx_questionnaire_data（桌面）/ dx_questionnaire_mobile（手机）
    // 注意：页面脚本第二段因 const fields 重复声明不会执行，
    // collectForm 并不存在——此处自行收集，不依赖页面函数。
    const LS_KEYS = ['dx_questionnaire_data', 'dx_questionnaire_mobile'];
    const FIELD_IDS = ['dept','name','phone','date','A1','A2','A3','A4',
      'B1','B2','B3','B4','B5','B6','C1','C2','C3','C4',
      'D1','D2','D3','D4','E1','E2','E3','F1','F2','F3','F4'];

    function collectSurvey() {
      const raw = {};
      // 1) DOM 当前值优先（用户正在填的）
      FIELD_IDS.forEach(id => {
        const el = document.getElementById(id);
        if (el && el.value && String(el.value).trim()) raw[id] = el.value;
      });
      // 2) localStorage 草稿兜底
      LS_KEYS.forEach(k => {
        try {
          const saved = JSON.parse(localStorage.getItem(k) || '{}');
          Object.keys(saved).forEach(id => {
            if (saved[id] && String(saved[id]).trim() && !raw[id]) raw[id] = saved[id];
          });
        } catch (e) { /* 草稿损坏则跳过 */ }
      });
      // 3) 映射为后端 SurveyIn 字段：date→submit_date，题号转小写
      const out = {};
      Object.keys(raw).forEach(k => {
        const key = (k === 'date') ? 'submit_date' : k.toLowerCase();
        out[key] = String(raw[k]).slice(0, 4000);
      });
      return out;
    }

    const origSave = window.saveFile;
    window.saveFile = async function () {
      try {
        const data = collectSurvey();
        await jpost('/admin/surveys', data, false);
        alert('问卷已提交到服务器，感谢反馈！');
        if (typeof origSave === 'function') origSave();
      } catch (e) {
        alert('提交失败：' + e.message + '，已保留本地草稿');
      }
    };
  }

  // -------- 入口 --------
  async function bootstrap() {
    try {
      const bundle = await jget('/dashboard/bundle');
      takeoverHero(bundle.stats);
      takeoverSystems(bundle.systems.groups);
      takeoverKpis(bundle.kpis.current);
      takeoverKanban(bundle.tasks);
      takeoverSurvey();
      console.log('[kege-portal] 数据已接管：',
        bundle.stats.systems_total, '系统 /',
        bundle.tasks.length, '任务 /',
        bundle.kpis.current.length, 'KPI');
    } catch (e) {
      console.warn('[kege-portal] 接管失败（保持原 HTML 静态显示）：', e.message);
      // 修复(2026-09)：后端不可用时给出可见横幅，
      // 避免用户/运维把静态假数据（66+ 等）误认为实时数据
      try {
        const b = document.createElement('div');
        b.id = 'kege-offline-banner';
        b.style.cssText = 'position:sticky;top:0;z-index:9998;background:#C0392B;color:#fff;text-align:center;padding:6px 12px;font-size:13px';
        b.textContent = '数据服务暂不可用，当前显示缓存内容';
        const host = document.body || document.documentElement;
        host.insertBefore(b, host.firstChild);
      } catch (_) { /* ignore */ }
    }
    // 资料看板库同步（独立于面板接管，失败不影响页面）
    takeoverMaterials();
  }

  // -------- 6. 资料看板库双向同步（IndexedDB "ziliao-kanban" ↔ 后端）--------
  // 说明：页面把资料元数据存 IndexedDB(store: materials，key "__all__")、
  // 文件 Blob 存 store: blobs。本桥不做的事：改页面任何一行。
  //   拉：服务器资料 → 写入本地（记录带 url 字段，页面会直接用 url 预览/下载）
  //   推：管理员设备（JWT）或持有操作口令的设备（X-Upload-Passcode）→ 本地导入上传服务器；
  //       两者都没有的设备仅本地保存（不占用服务器存储）
  //   删：只有检测到页面"已从资料库删除/看板已删除"提示并经快照对比确认的显式删除
  //       才入待删队列同步到服务器；绝不因"本地缺席"推断删除（防存储丢失导致误删全库）。
  //       删除鉴权：管理员设备走 JWT；访客设备走删除口令（kege_del_code_saved → X-Delete-Passcode）
  //   注：内置演示资料(origin==="sample")不同步。
  function takeoverMaterials() {
    const DB = 'ziliao-kanban';
    const LS_PUSHED = 'kege_mat_pushed';     // 已上传的本地资料 id 集合
    const LS_MAP = 'kege_mat_map';           // 本地资料 id -> 服务器 id（用于删除同步）
    const LS_TRACKED = 'kege_mat_srv';       // 已拉取的服务器资料 id 集合
    const LS_PENDING = 'kege_mat_pending';   // 待同步删除的本地资料 id 队列（显式删除才入队）
    const LS_B_PENDING = 'kege_board_pending'; // 待同步删除的本地看板 id 队列
    const LS_RELOAD = 'kege_mat_reloaded';   // 防刷新死循环
    const KIND_COLOR = { pdf:'#E2574C', ppt:'#E8803B', excel:'#3E9F6C', word:'#3B6FD4',
      html:'#7A4FD4', image:'#3BA7D4', video:'#C0392B', audio:'#8E44AD', text:'#6B7A90', other:'#6B7A90' };

    function idbOpen() {
      return new Promise((res, rej) => {
        const r = indexedDB.open(DB, 1);
        r.onsuccess = () => res(r.result);
        r.onerror = () => rej(r.error);
      });
    }
    function idbReq(store, mode, fn) {
      return idbOpen().then(db => new Promise((res, rej) => {
        const t = db.transaction(store, mode);
        const q = fn(t.objectStore(store));
        t.oncomplete = () => res(q && q.result);
        t.onerror = () => rej(t.error);
        t.onabort = () => rej(t.error || new Error('idb abort'));
      }));
    }
    const idbGet = (st, k) => idbReq(st, 'readonly', s => s.get(k));
    const idbGetAll = (st) => idbReq(st, 'readonly', s => s.getAll());
    const idbPut = (st, k, v) => idbReq(st, 'readwrite', s => s.put(v, k));
    const idbDel = (st, k) => idbReq(st, 'readwrite', s => s.delete(k));
    const lsJSON = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) || d; } catch (e) { return d; } };
    const token = () => localStorage.getItem(TOKEN_KEY);

    function coverSvg(name, kind) {
      const color = KIND_COLOR[kind] || KIND_COLOR.other;
      const ext = (name.split('.').pop() || 'FILE').toUpperCase().slice(0, 5);
      const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="160">' +
        '<rect width="120" height="160" rx="8" fill="' + color + '" opacity="0.14"/>' +
        '<rect x="26" y="34" width="68" height="92" rx="6" fill="' + color + '"/>' +
        '<text x="60" y="86" font-family="sans-serif" font-size="15" font-weight="700" fill="#fff" text-anchor="middle">' + ext + '</text></svg>';
      return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
    }
    function srvToLocal(m) {
      let u = m.url;
      if (!u.includes('preview=1')) u += (u.includes('?') ? '&' : '?') + 'preview=1';
      return { id: m.id, name: m.name, ext: m.ext, kind: m.kind, size: m.size,
        category: m.category || '其他', addedAt: m.addedAt || Date.now(),
        cover: coverSvg(m.name, m.kind), hasBlob: true, origin: 'server', url: u };   // inline 预览（附件式响应会被浏览器转下载）
    }

    // 显式删除检测基线：上次同步完成后的本地 id 快照（资料/看板各一份）。
    // 快照只用于"删除 toast 出现后"的差集确认，绝不作为删除依据单独使用。
    let lastSnapshot = null;        // Set<materialId>
    let lastBoardSnapshot = null;   // Set<boardId>

    async function syncOnce() {
      const data = await jget('/materials/bundle');
      const srvMats = data.materials || [];
      const local = (await idbGet('materials', '__all__')) || [];
      const pushed = new Set(lsJSON(LS_PUSHED, []));
      const idMap = lsJSON(LS_MAP, {});
      const tracked = lsJSON(LS_TRACKED, {});
      let changed = false;
      const tk = token();

      // -- 推：本地导入(origin==="local") 未上传 → 上传
      // 2026-09c：双轨——管理员设备带 JWT 上传；访客设备带操作口令（X-Upload-Passcode）上传；
      // 两者都没有 → 仅本地保存（未授权设备不占用服务器存储）
      const srvKey = new Set(srvMats.map(m => m.name + '::' + m.size));
      const upCode = String(localStorage.getItem('kege_del_code_saved') ?? '');
      const upHeaders = tk
        ? { Authorization: 'Bearer ' + tk }
        : (upCode ? { 'X-Upload-Passcode': upCode } : null);
      for (const m of local) {
        if (m.origin !== 'local' || pushed.has(m.id)) continue;
        if (!upHeaders) break;   // 未登录且无操作口令：仅本地保存
        let blob = null;
        try { blob = await idbGet('blobs', m.id); } catch (e) { /* ignore */ }
        if (!blob) { continue; }  // 无实体文件（异常记录）跳过
        // 查重：服务器已有同名同大小文件 → 不再上传，仅记录映射
        if (srvKey.has(m.name + '::' + m.size)) {
          pushed.add(m.id);
          localStorage.setItem(LS_PUSHED, JSON.stringify([...pushed]));
          continue;
        }
        const fd = new FormData();
        fd.append('file', new File([blob], m.name, { type: 'application/octet-stream' }));
        fd.append('category', m.category || '其他');
        const r = await fetch(API + '/materials/upload', {
          method: 'POST',
          headers: upHeaders,
          body: fd,
        });
        const j = await r.json();
        if (j.code === 0) {
          pushed.add(m.id);
          idMap[m.id] = j.data.id;   // 记录映射，供显式删除后同步删服务器
          changed = true;
          console.log('[kege-portal] 资料已上传：', m.name);
        } else if (r.status === 401) {
          console.warn('[kege-portal] 上传被拒（登录已过期），本轮跳过上推');
          break;
        } else if (r.status === 403) {
          // 口令错误/未启用：清除已存口令，本轮停止上推；文件保留在本机
          localStorage.removeItem('kege_del_code_saved');
          toastMsg('操作口令不正确，文件仅保存在本机（可重新输入口令后自动上传）');
          console.warn('[kege-portal] 上传被拒（口令错误）');
          break;
        } else if (r.status === 429) {
          toastMsg(j.msg || '上传过于频繁，稍后自动重试');
          break;
        }
      }

      // -- 推：显式删除队列 → 删服务器
      // 修复(2026-09)：废除"本地缺席即推断删除"的旧逻辑——该逻辑下 IndexedDB 被清理/
      // 存储被浏览器回收/记账损坏时，会把服务器文件整批误删（自我毁灭循环，已发生过一次）。
      // 现在只有 detectLocalDeletes() 经快照对比确认的用户显式删除才进入 LS_PENDING 队列。
      // 2026-09b：删除鉴权双轨——管理员设备带 JWT；访客设备带删除口令 X-Delete-Passcode
      //（口令由页面首次删除时询问并保存于 kege_del_code_saved）
      const pending = lsJSON(LS_PENDING, []);
      if (pending.length) {
        const stillPending = [];
        const delCode = String(localStorage.getItem('kege_del_code_saved') ?? '');
        const delHeaders = tk
          ? { Authorization: 'Bearer ' + tk }
          : (delCode ? { 'X-Delete-Passcode': delCode } : null);
        for (const pid of pending) {
          const sid = tracked[pid] ? pid : idMap[pid];
          if (!sid) continue;   // 非同步对象（内置演示/从未上传），直接出队
          let done = false;
          if (delHeaders) {
            try {
              const r = await fetch(API + '/materials/' + sid, { method: 'DELETE', headers: delHeaders });
              const j = await r.json();
              if (j.code === 0) { done = true; console.log('[kege-portal] 服务器资料已删除：', sid); }
              else if (j.code === BizNotFound) { done = true; }  // 服务器已无此记录，视为完成
              else if (r.status === 403) {
                // 口令错误/未启用：清除已存口令并出队；本地副本会由下轮拉取恢复，下次删除重新询问
                localStorage.removeItem('kege_del_code_saved');
                done = true;
                toastMsg('删除口令不正确，删除未生效（文件将恢复，请重试）');
                console.warn('[kege-portal] 删除被拒（口令错误）：', sid);
              }
            } catch (e) { /* 网络失败，保留队列下轮重试 */ }
          } else if (!tk && !delCode) {
            console.debug('[kege-portal] 本地删除待同步（需登录或输入删除口令）：', pid);
          }
          if (done) {
            delete tracked[sid];
            for (const [lid, s2] of Object.entries(idMap)) { if (s2 === sid) delete idMap[lid]; }
            changed = true;
          } else {
            stillPending.push(pid);   // 无凭证或网络失败：保留待下轮
          }
        }
        localStorage.setItem(LS_PENDING, JSON.stringify(stillPending));
      }

      // -- 拉：服务器清单 → 本地 upsert + 缺失移除
      const srvById = {};
      for (const sm of srvMats) {
        srvById[sm.id] = sm;
        tracked[sm.id] = 1;
        const idx = local.findIndex(m => m.id === sm.id);
        if (idx >= 0) {
          if (local[idx].origin === 'server') {
            const up = srvToLocal(sm);
            if (local[idx].category !== up.category || local[idx].name !== up.name || local[idx].url !== up.url) { local[idx] = up; changed = true; }
          }
        } else {
          local.unshift(srvToLocal(sm));
          changed = true;
        }
      }
      for (let i = local.length - 1; i >= 0; i--) {
        const m = local[i];
        if (m.origin === 'server' && !srvById[m.id]) { local.splice(i, 1); changed = true; }
      }
      // 去重：本地上传副本与服务器同名同大小副本并存时，移除本地副本（服务器为准，含 PDF 转档预览）
      // 修复(2026-09)：去重合并 ≠ 用户删除，必须同步清掉 idMap 映射，
      // 否则下一轮删除检查会误判"本地已删"而自动删掉服务器副本（自我毁灭循环）
      for (let i = local.length - 1; i >= 0; i--) {
        const m = local[i];
        if (m.origin === 'local' && srvKey.has(m.name + '::' + m.size)) {
          delete idMap[m.id];
          local.splice(i, 1); changed = true;
        }
      }

      localStorage.setItem(LS_PUSHED, JSON.stringify([...pushed]));
      localStorage.setItem(LS_MAP, JSON.stringify(idMap));
      localStorage.setItem(LS_TRACKED, JSON.stringify(tracked));
      if (changed) await idbPut('materials', '__all__', local);
      lastSnapshot = new Set(local.map(m => m.id));   // 更新删除检测基线

      // -- 看板(boards)同步：新建推送（沿用本地 id，免映射）；成员做并集；删除双向
      const LS_B_SRV = 'kege_board_srv';      // 服务器看板 id 集合
      const LS_B_PUSHED = 'kege_board_pushed';// 已推送的本地看板 id 集合
      const srvBoards = data.boards || [];
      const localBoards = (await idbGet('boards', '__all__')) || [];
      const bSrv = lsJSON(LS_B_SRV, {});
      const bPushed = new Set(lsJSON(LS_B_PUSHED, []));
      let bChanged = false;

      // 推：本地新建的看板 → 服务器（材料引用换算成服务器 id，内置/未上传的丢弃）
      const srvMatIds = new Set(srvMats.map(m => m.id));
      for (const b of localBoards) {
        if (bPushed.has(b.id)) continue;
        const mappedIds = (b.materialIds || [])
          .map(lid => idMap[lid] || (srvMatIds.has(lid) ? lid : null))
          .filter(Boolean);
        if (!tk) break;  // 无 token 暂缓，下轮重试
        try {
          const r = await fetch(API + '/materials/boards', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + tk },
            body: JSON.stringify({ id: b.id, name: b.name, client: b.client || '', note: b.note || '', materialIds: mappedIds }),
          });
          const j = await r.json();
          if (j.code === 0) { bPushed.add(b.id); bChanged = true; console.log('[kege-portal] 看板已上传：', b.name); }
        } catch (e) { /* 下轮重试 */ }
      }

      // 删：显式删除队列（看板）→ 删服务器（必须在拉取之前，否则会被拉取复活）
      // 修复(2026-09)：与资料删除同理，废除"本地缺席即推断删除"，防存储丢失后整批误删
      const bPending = lsJSON(LS_B_PENDING, []);
      if (bPending.length) {
        const stillPending = [];
        for (const bid of bPending) {
          let done = false;
          if (tk) {
            try {
              const r = await fetch(API + '/materials/boards/' + bid, { method: 'DELETE', headers: { Authorization: 'Bearer ' + tk } });
              const j = await r.json();
              if (j.code === 0 || j.code === BizNotFound) { done = true; console.log('[kege-portal] 服务器看板已删除：', bid); }
            } catch (e) { /* 下轮重试 */ }
          }
          if (done) { delete bSrv[bid]; bChanged = true; }
          else stillPending.push(bid);
        }
        localStorage.setItem(LS_B_PENDING, JSON.stringify(stillPending));
      }

      // 拉：服务器看板 → 本地 upsert（成员并集，本地优先）
      const srvBoardIds = new Set(srvBoards.map(b => b.id));
      for (const sb of srvBoards) {
        bSrv[sb.id] = 1;
        const idx = localBoards.findIndex(b => b.id === sb.id);
        if (idx >= 0) {
          const merged = [...(localBoards[idx].materialIds || [])];
          for (const mid of (sb.materialIds || [])) if (!merged.includes(mid)) merged.push(mid);
          if (merged.length !== (localBoards[idx].materialIds || []).length) {
            localBoards[idx] = { ...localBoards[idx], materialIds: merged };
            bChanged = true;
          }
        } else {
          localBoards.unshift({
            id: sb.id, name: sb.name, client: sb.client || '', note: sb.note || '',
            createdAt: sb.createdAt || Date.now(), materialIds: sb.materialIds || [],
          });
          bChanged = true;
        }
      }
      // 服务器已删的看板 → 移除本地
      for (let i = localBoards.length - 1; i >= 0; i--) {
        if (bSrv[localBoards[i].id] && !srvBoardIds.has(localBoards[i].id)) {
          localBoards.splice(i, 1); bChanged = true;  // 服务器已删
        }
      }

      localStorage.setItem(LS_B_SRV, JSON.stringify(bSrv));
      localStorage.setItem(LS_B_PUSHED, JSON.stringify([...bPushed]));
      if (bChanged) await idbPut('boards', '__all__', localBoards);
      lastBoardSnapshot = new Set(localBoards.map(b => b.id));   // 更新删除检测基线

      return changed || bChanged;
    }

    // 单飞守卫：12s 轮询 / 启动 / MutationObserver 三路触发可能并发执行 syncOnce，
    // 并发会互相覆盖 localStorage/IndexedDB 记账（丢更新 → 重复上传/误删）
    let syncing = false;
    let lastErrToast = 0;
    async function syncLoop() {
      if (syncing) return;
      // 修复(2026-09)：后台标签页暂停轮询（可见时再补一轮），
      // 避免挂机标签页把 Functions/D1 免费配额耗光
      if (document.hidden) return;
      syncing = true;
      try {
        const changed = await syncOnce();
        if (changed && !sessionStorage.getItem(LS_RELOAD)) {
          sessionStorage.setItem(LS_RELOAD, '1');
          location.reload();
          return;
        }
        if (!changed) sessionStorage.removeItem(LS_RELOAD);
        else toastMsg('资料库已更新，刷新页面后生效');
      } catch (e) {
        console.warn('[kege-portal] 资料同步失败（离线可用，本地数据不受影响）：', e.message);
        // 修复(2026-09)：同步失败给出可见提示（限频 5 分钟一次，避免反复打扰）
        const now = Date.now();
        if (now - lastErrToast > 5 * 60 * 1000) {
          lastErrToast = now;
          toastMsg('资料同步暂不可用，当前显示本地缓存数据');
        }
      } finally {
        syncing = false;
      }
    }

    // 显式删除检测：页面出现删除提示后，对比"上次同步快照 ↔ 当前 IndexedDB"差集，
    // 差集即用户删除的资料/看板 id，入待删队列等待下轮 syncOnce 同步到服务器。
    // 失败方向是安全的：检测不到 → 删除不同步（文件留在服务器），绝不会误删。
    async function detectLocalDeletes() {
      try {
        const localNow = (await idbGet('materials', '__all__')) || [];
        const nowIds = new Set(localNow.map(m => m.id));
        if (lastSnapshot) {
          const pend = lsJSON(LS_PENDING, []);
          let added = false;
          for (const id of lastSnapshot) {
            if (!nowIds.has(id) && !pend.includes(id)) { pend.push(id); added = true; }
          }
          if (added) {
            localStorage.setItem(LS_PENDING, JSON.stringify(pend));
            console.log('[kege-portal] 检测到本地删除，待同步到服务器：', pend.length, '项');
          }
        }
        lastSnapshot = nowIds;
        const bNow = (await idbGet('boards', '__all__')) || [];
        const bIds = new Set(bNow.map(b => b.id));
        if (lastBoardSnapshot) {
          const bp = lsJSON(LS_B_PENDING, []);
          let bAdded = false;
          for (const id of lastBoardSnapshot) {
            if (!bIds.has(id) && !bp.includes(id)) { bp.push(id); bAdded = true; }
          }
          if (bAdded) {
            localStorage.setItem(LS_B_PENDING, JSON.stringify(bp));
            console.log('[kege-portal] 检测到看板删除，待同步到服务器：', bp.length, '项');
          }
        }
        lastBoardSnapshot = bIds;
      } catch (e) { /* 快照失败时绝不推断删除 */ }
    }

    // 修复(2026-09)：一次性清理老版本遗留的 idMap 误删映射。
    // 老代码在"去重移除本地副本"时未清映射，留下大量 指向存活服务器文件的僵尸映射；
    // 一旦该设备拿到 admin token，这些映射会立刻触发对正常文件的误删。
    if (!lsJSON('kege_map_fixed', false)) {
      localStorage.setItem(LS_MAP, JSON.stringify({}));
      localStorage.setItem(LS_PENDING, JSON.stringify([]));
      localStorage.setItem(LS_B_PENDING, JSON.stringify([]));
      localStorage.setItem('kege_map_fixed', '1');
      console.log('[kege-portal] 已清理历史遗留删除映射（防误删修复）');
    }
    function toastMsg(msg) {
      let el = document.getElementById('kege-sync-toast');
      if (!el) {
        el = document.createElement('div');
        el.id = 'kege-sync-toast';
        el.style.cssText = 'position:fixed;bottom:24px;left:50%;transform:translateX(-50%);background:#0C1D3A;color:#fff;padding:9px 20px;border-radius:20px;font-size:13px;z-index:9999;opacity:0;transition:.3s;pointer-events:none';
        document.body.appendChild(el);
      }
      el.textContent = msg;
      requestAnimationFrame(() => { el.style.opacity = '.95'; });
      setTimeout(() => { el.style.opacity = '0'; }, 2600);
    }

    // 页面挂载后稍等一拍再首次同步（避开应用初始化读写高峰）
    setTimeout(syncLoop, 1500);
    setInterval(syncLoop, 12000);
    // 修复(2026-09)：标签页重新可见时立即补一轮同步
    document.addEventListener('visibilitychange', () => { if (!document.hidden) syncLoop(); });

    // 监听页面提示条：用户导入/删除资料后立即触发同步（不必等 12 秒轮询）
    // 修复(2026-09)：回调只做 debounce 调度，DOM 文本读取移入 debounce 内——
    // 旧实现在每次 DOM 突变时同步读 document.body.innerText，
    // KPI 动画每帧都会触发强制整页布局（主线程抖动、掉帧）
    const mo = new MutationObserver(() => {
      clearTimeout(mo._t);
      mo._t = setTimeout(async () => {
        let txt = '';
        try { txt = document.body.innerText || ''; } catch (e) { return; }
        const isDel = txt.indexOf('已从资料库删除') !== -1 || txt.indexOf('看板已删除') !== -1;
        const isImp = txt.indexOf('已导入') !== -1;
        if (!isDel && !isImp) return;
        if (isDel) await detectLocalDeletes();   // 先确认显式删除并入队，再触发同步
        syncLoop();
      }, 2000);  // 等 IndexedDB 写入完成
    });
    mo.observe(document.body, { childList: true, subtree: true });

    console.log('[kege-portal] 资料库同步桥已启动（拉取/上传/删除双向）');
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bootstrap);
  } else {
    bootstrap();
  }
})();
