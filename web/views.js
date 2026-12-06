/* ZCode 手机端 · 定时任务 / 模型 / 设置 / 新建任务 */
(function () {
  "use strict";

  const Z = window.ZCM;
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  const esc = Z.esc;

  const V = {
    tab: "tasks",
    autos: null,
    autoMeta: null,
    models: null,
    workspaces: null,
    health: null,
    query: "",
    pair: null,
  };

  const ICON = Object.assign({}, Z.ICON, {
    plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
    play: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M7 5l12 7-12 7z"/></svg>',
    trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M9 7V4h6v3M7 7l1 13h8l1-13"/></svg>',
    x: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
    cpu: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="7" y="7" width="10" height="10" rx="2"/><path d="M10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4"/></svg>',
    phone: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="7" y="3" width="10" height="18" rx="2.5"/><path d="M11 18h2"/></svg>',
    link: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/></svg>',
    refresh: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 1 0-2.3 6.3"/><path d="M20 5v6h-6"/></svg>',
  });

  const MODE_LABEL = { yolo: "全自动", build: "构建", edit: "编辑", plan: "计划", guarded: "守护" };
  const LEVEL_LABEL = { disabled: "关闭", enabled: "开启", low: "低", medium: "中", high: "高", max: "最高" };

  const CRON_PRESETS = [
    { label: "每天 09:00", cron: "0 9 * * *" },
    { label: "每天 22:30", cron: "30 22 * * *" },
    { label: "每小时", cron: "0 * * * *" },
    { label: "每 2 小时", cron: "0 */2 * * *" },
    { label: "工作日 09:00", cron: "0 9 * * 1-5" },
    { label: "每周一 09:00", cron: "0 9 * * 1" },
    { label: "每月 1 号 09:00", cron: "0 9 1 * *" },
  ];

  /* ------------------------------------------------------------------ */
  function toast(msg, kind) {
    const host = $("#toasts");
    if (!host) return;
    const el = document.createElement("div");
    el.className = "toast" + (kind ? " " + kind : "");
    el.textContent = msg;
    host.appendChild(el);
    setTimeout(() => { el.remove(); }, 2600);
  }

  function pad(n) { return (n < 10 ? "0" : "") + n; }

  function fmtTime(ms) {
    if (!ms) return "—";
    const d = new Date(ms);
    return (d.getMonth() + 1) + "-" + pad(d.getDate()) + " " + pad(d.getHours()) + ":" + pad(d.getMinutes());
  }

  function relFuture(ms) {
    if (!ms) return "";
    const d = ms - Date.now();
    if (d <= 0) return "即将执行";
    if (d < 60000) return "不到 1 分钟";
    if (d < 3600000) return Math.round(d / 60000) + " 分钟后";
    if (d < 86400000) return Math.round(d / 3600000) + " 小时后";
    return Math.round(d / 86400000) + " 天后";
  }

  function baseName(p) {
    const s = String(p || "");
    const m = s.split(/[\\/]/).filter(Boolean);
    return m.length ? m[m.length - 1] : s;
  }

  async function post(path, body) {
    return Z.api(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
  }

  /* ------------------------------ 弹层 ------------------------------ */
  let sheetClose = null;

  function openSheet(title, bodyHtml, footHtml, onClose) {
    const host = $("#sheetHost");
    const sheet = $("#sheet");
    sheet.innerHTML =
      '<div class="sheet-head"><div class="h">' + esc(title) + "</div>" +
      '<button class="x" id="sheetX" aria-label="关闭">' + ICON.x + "</button></div>" +
      '<div class="sheet-body" id="sheetBody">' + bodyHtml + "</div>" +
      (footHtml ? '<div class="sheet-foot">' + footHtml + "</div>" : "");
    host.classList.remove("hidden");
    sheetClose = onClose || null;
    $("#sheetX").addEventListener("click", closeSheet);
    $("#sheetMask").addEventListener("click", closeSheet, { once: true });
    return sheet;
  }

  function closeSheet() {
    const host = $("#sheetHost");
    if (host.classList.contains("hidden")) return;
    host.classList.add("hidden");
    $("#sheet").innerHTML = "";
    const fn = sheetClose;
    sheetClose = null;
    if (fn) fn();
  }

  function confirmSheet(title, text, okLabel, onOk) {
    openSheet(title,
      '<div class="field"><div class="hint" style="font-size:13px;color:var(--text-dim)">' + esc(text) + "</div></div>",
      '<button class="btn ghost" id="cfNo"><span>取消</span></button><button class="btn danger" id="cfYes"><span>' + esc(okLabel) + "</span></button>");
    $("#cfNo").addEventListener("click", closeSheet);
    $("#cfYes").addEventListener("click", () => { closeSheet(); onOk(); });
  }

  /* ------------------------------ 标签页 ------------------------------ */
  const TAB_TITLE = { tasks: "任务", auto: "定时任务", model: "模型", settings: "设置" };

  function switchTab(tab) {
    V.tab = tab;
    $$("#tabbar button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
    ["tasks", "auto", "model", "settings"].forEach((t) => {
      const el = $("#" + t + "View");
      if (el) el.classList.toggle("hidden", t !== tab);
    });
    if (!Z.S.current) {
      $("#pageTitle").textContent = TAB_TITLE[tab] || "ZCode";
      $("#kicker").textContent = "ZCode · 手机端";
    }
    if (tab === "auto") loadAutos(false);
    if (tab === "model") loadModels(false);
    if (tab === "settings") renderSettings();
  }

  /* ------------------------------ 模型 ------------------------------ */
  async function loadModels(force) {
    const body = $("#modelBody");
    if (!V.models || force) body.innerHTML = '<div class="empty">载入中…</div>';
    try {
      const data = await Z.api("/api/models");
      V.models = data;
      renderModels();
    } catch (e) {
      body.innerHTML = '<div class="empty">' + esc(e.message) + "</div>";
    }
  }

  function findModel(providerId, modelId) {
    const provs = (V.models && V.models.providers) || [];
    const p = provs.find((x) => x.id === providerId);
    if (!p) return null;
    const m = p.models.find((x) => x.id === modelId);
    return m ? { provider: p, model: m } : null;
  }

  function modelLabel(sel) {
    if (!sel || !sel.modelId) return "跟随桌面端默认";
    const hit = findModel(sel.providerId, sel.modelId);
    const name = hit ? hit.provider.name : sel.providerName || sel.providerId;
    return sel.modelId + " · " + name;
  }

  function renderModels() {
    const body = $("#modelBody");
    const data = V.models || { providers: [] };
    const cur = data.default || null;
    const sendSel = Z.currentModel();
    const q = V.query.trim().toLowerCase();

    let html =
      '<div class="card model-current">' +
      '<div class="card-head">' + ICON.cpu + "<span>桌面端默认模型</span><span class=\"sp\"></span>" +
      (cur ? '<span class="tag accent"><span>' + esc(cur.modelId) + "</span></span>" : '<span class="tag"><span>未设置</span></span>') +
      "</div>" +
      '<div style="font-size:13px;color:var(--text-dim)">' +
      (cur ? esc(modelLabel(cur)) + (cur.options && cur.options.reasoningLevel ? " · 思考 " + esc(LEVEL_LABEL[cur.options.reasoningLevel] || cur.options.reasoningLevel) : "") : "桌面端还没有默认模型，点下面的模型即可设置") +
      "</div></div>";

    html +=
      '<div class="card">' +
      '<div class="card-head">' + ICON.phone + "<span>手机下发时使用</span><span class=\"sp\"></span></div>" +
      '<div class="picker-row" data-act="pick-send">' +
      '<span class="lab">' + esc(modelLabel(sendSel)) + "</span>" + ICON.chev + "</div>" +
      '<div class="hint" style="margin-top:8px;color:var(--text-faint);font-size:11px;line-height:1.5">' +
      "只影响手机上下发的指令；选「跟随桌面端默认」就不改动电脑上的设置。" +
      (sendSel ? ' <button class="btn ghost" data-act="clear-send" style="height:26px;padding:0 9px;margin-top:6px"><span>恢复跟随默认</span></button>' : "") +
      "</div></div>";

    html += '<div class="section-title"><b>全部模型</b><span class="sp"></span><span>' +
      ((data.providers || []).length) + " 个供应商</span></div>";

    html +=
      '<div class="searchwrap" style="margin:0 0 12px">' + ICON.search +
      '<input id="modelSearch" placeholder="搜索供应商或模型" autocomplete="off" value="' + esc(V.query) + '"></div>';

    const provs = (data.providers || []).filter((p) => {
      if (!q) return true;
      return (p.name + " " + p.models.map((m) => m.id).join(" ")).toLowerCase().includes(q);
    });

    if (!provs.length) {
      html += '<div class="empty">没有匹配的模型</div>';
    }

    for (const p of provs) {
      const open = q ? " open" : "";
      html += '<div class="prov' + open + '" data-prov="' + esc(p.id) + '">' +
        '<div class="prov-head"><div class="prov-name">' + esc(p.name) + "</div>" +
        '<div class="prov-count">' + p.models.length + " 个模型</div>" + ICON.chev + "</div>" +
        '<div class="prov-body">';
      for (const m of p.models) {
        const isCur = cur && cur.providerId === p.id && cur.modelId === m.id;
        const levels = m.levels && m.levels.length ? m.levels : [];
        html += '<div class="model-row' + (isCur ? " on" : "") + '" data-prov="' + esc(p.id) + '" data-model="' + esc(m.id) + '">' +
          '<span class="mname">' + esc(m.id) + "</span>" +
          '<span class="levels">' +
          levels.map((lv) => '<span class="lv' + (isCur && cur.options && cur.options.reasoningLevel === lv ? " on" : "") +
            '" data-prov="' + esc(p.id) + '" data-model="' + esc(m.id) + '" data-level="' + esc(lv) + '">' +
            "<span>" + esc(LEVEL_LABEL[lv] || lv) + "</span></span>").join("") +
          "</span></div>";
      }
      html += "</div></div>";
    }

    body.innerHTML = html;

    const search = $("#modelSearch");
    if (search) {
      search.addEventListener("input", (e) => {
        V.query = e.target.value;
        const pos = e.target.selectionStart;
        renderModels();
        const again = $("#modelSearch");
        if (again) { again.focus(); try { again.setSelectionRange(pos, pos); } catch (err) { /* ignore */ } }
      });
    }
  }

  async function setDefaultModel(sel) {
    try {
      const res = await post("/api/model/select", sel);
      if (res.ok) {
        toast("已设为桌面端默认模型：" + sel.modelId, "ok");
        await loadModels(true);
      } else {
        toast(res.error || "设置失败", "err");
      }
    } catch (e) {
      toast(e.message, "err");
    }
  }

  function pickModel(current, title, onPick) {
    const data = V.models || { providers: [] };
    const cur = current || {};
    let html = '<div class="searchwrap" style="margin:0 0 12px">' + ICON.search +
      '<input id="pkSearch" placeholder="搜索供应商或模型" autocomplete="off"></div><div id="pkList"></div>';

    openSheet(title || "选择模型", html);
    const listEl = $("#pkList");

    function draw(q) {
      const key = (q || "").trim().toLowerCase();
      const provs = (data.providers || []).filter((p) => {
        if (!key) return true;
        return (p.name + " " + p.models.map((m) => m.id).join(" ")).toLowerCase().includes(key);
      });
      let out = "";
      for (const p of provs) {
        out += '<div class="section-title"><b>' + esc(p.name) + '</b><span class="sp"></span><span>' + p.models.length + "</span></div>";
        for (const m of p.models) {
          const on = cur.providerId === p.id && cur.modelId === m.id;
          out += '<div class="model-row' + (on ? " on" : "") + '" data-prov="' + esc(p.id) + '" data-model="' + esc(m.id) + '">' +
            '<span class="mname">' + esc(m.id) + "</span>" +
            '<span class="levels">' + (m.levels || []).map((lv) =>
              '<span class="lv' + (on && cur.reasoningLevel === lv ? " on" : "") + '" data-prov="' + esc(p.id) +
              '" data-model="' + esc(m.id) + '" data-level="' + esc(lv) + '"><span>' + esc(LEVEL_LABEL[lv] || lv) + "</span></span>").join("") +
            "</span></div>";
        }
      }
      listEl.innerHTML = out || '<div class="empty">没有匹配的模型</div>';
    }

    draw("");
    $("#pkSearch").addEventListener("input", (e) => draw(e.target.value));
    listEl.addEventListener("click", (e) => {
      const lv = e.target.closest(".lv");
      const row = e.target.closest(".model-row");
      if (!row) return;
      const providerId = row.dataset.prov;
      const modelId = row.dataset.model;
      const level = lv ? lv.dataset.level : (cur.reasoningLevel || "");
      const prov = (data.providers || []).find((p) => p.id === providerId);
      const model = prov ? prov.models.find((m) => m.id === modelId) : null;
      let reasoningLevel = level;
      if (model && model.levels && model.levels.length && (!reasoningLevel || model.levels.indexOf(reasoningLevel) < 0)) {
        reasoningLevel = model.levels[0];
      }
      closeSheet();
      onPick({
        providerId: providerId,
        modelId: modelId,
        reasoningLevel: reasoningLevel || "",
        providerName: prov ? prov.name : "",
      });
    });
  }

  function pickSendModel() {
    if (!V.models) {
      Z.api("/api/models").then((d) => { V.models = d; pickSendModel(); }).catch((e) => toast(e.message, "err"));
      return;
    }
    pickModel(Z.currentModel(), "手机下发使用的模型", (sel) => {
      try { localStorage.setItem("zcm.sendModel", JSON.stringify(sel)); } catch (e) { /* ignore */ }
      Z.renderModelPill();
      if (V.tab === "model") renderModels();
      toast("本次下发使用：" + sel.modelId, "ok");
    });
  }

  /* ------------------------------ 定时任务 ------------------------------ */
  async function loadAutos(force) {
    const body = $("#autoBody");
    if (!V.autos || force) body.innerHTML = '<div class="empty">载入中…</div>';
    try {
      const data = await Z.api("/api/automations");
      V.autos = data.items || [];
      V.autoMeta = { total: data.total, limit: data.limit, modes: data.modes };
      renderAutos();
    } catch (e) {
      body.innerHTML = '<div class="empty">' + esc(e.message) + "</div>";
    }
  }

  function renderAutos() {
    const body = $("#autoBody");
    const items = V.autos || [];
    const meta = V.autoMeta || { total: items.length, limit: 20 };
    const on = items.filter((a) => a.enabled).length;
    const bad = items.filter((a) => a.lastError || (a.model && !a.model.valid)).length;
    const left = Math.max(0, (meta.limit || 20) - (meta.total || items.length));

    let html =
      '<div class="stat-row">' +
      '<div class="stat"><div class="num ok">' + on + '</div><div class="lab">已启用</div></div>' +
      '<div class="stat"><div class="num">' + (items.length - on) + '</div><div class="lab">已暂停</div></div>' +
      '<div class="stat"><div class="num' + (bad ? " bad" : "") + '">' + bad + '</div><div class="lab">有错误</div></div>' +
      '<div class="stat"><div class="num' + (left <= 2 ? " warn" : "") + '">' + left + '</div><div class="lab">剩余名额</div></div>' +
      "</div>";

    if (!items.length) {
      html += '<div class="empty">还没有定时任务，点右下角 + 新建</div>';
    }

    for (const a of items) {
      const modelBad = a.model && a.model.modelId && !a.model.valid;
      html +=
        '<div class="auto-card' + (a.enabled ? "" : " off") + (a.lastError || modelBad ? " err" : "") + '" data-id="' + esc(a.id) + '">' +
        '<div class="auto-top"><div class="auto-title">' + esc(a.title || "未命名定时任务") + "</div>" +
        '<div class="switch' + (a.enabled ? " on" : "") + '" data-act="toggle" role="switch" aria-checked="' + (a.enabled ? "true" : "false") + '"></div></div>' +
        '<div class="auto-meta">' +
        '<span class="tag accent">' + ICON.clock + "<span>" + esc(a.cronText || a.cron) + "</span></span>" +
        (a.enabled
          ? '<span class="tag"><span>下次 ' + esc(fmtTime(a.nextRunAt)) + (a.nextRunAt ? " · " + esc(relFuture(a.nextRunAt)) : "") + "</span></span>"
          : '<span class="tag"><span>已暂停</span></span>') +
        '<span class="tag' + (modelBad ? " bad" : "") + '"><span>' + esc(a.model && a.model.modelId ? a.model.modelId : "未选模型") + "</span></span>" +
        (a.mode ? '<span class="tag"><span>' + esc(MODE_LABEL[a.mode] || a.mode) + "</span></span>" : "") +
        '<span class="tag"><span>' + esc(baseName(a.workspacePath)) + "</span></span>" +
        '<span class="tag"><span>已跑 ' + (a.runCount || 0) + " 次</span></span>" +
        "</div>" +
        '<div class="auto-prompt">' + esc(a.prompt || "") + "</div>" +
        (a.lastError ? '<div class="auto-err">' + esc(a.lastError) + "</div>" : "") +
        (modelBad ? '<div class="auto-err">模型 ' + esc(a.model.providerId || "") + " / " + esc(a.model.modelId) + " 在这台电脑上已经不可用，点「编辑」重新选择模型</div>" : "") +
        '<div class="auto-actions">' +
        '<button class="btn" data-act="run">' + ICON.play + "<span>立即运行</span></button>" +
        '<button class="btn" data-act="edit">' + ICON.edit + "<span>编辑</span></button>" +
        '<span class="sp"></span>' +
        '<button class="btn danger" data-act="del">' + ICON.trash + "<span>删除</span></button>" +
        "</div></div>";
    }

    html += '<div class="set-note" style="text-align:center">定时任务由电脑上的 ZCode 调度器执行，电脑需要开机且 ZCode 在运行。总数上限 ' +
      (meta.limit || 20) + " 个。</div>";

    body.innerHTML = html;
  }

  async function toggleAuto(a) {
    try {
      const res = await post("/api/automations/update", { id: a.id, enabled: !a.enabled });
      if (res.ok) { toast(a.enabled ? "已暂停" : "已启用", "ok"); loadAutos(true); }
      else toast(res.error || "操作失败", "err");
    } catch (e) { toast(e.message, "err"); }
  }

  async function runAuto(a) {
    try {
      const res = await post("/api/automations/run", { id: a.id });
      if (res.ok) toast(res.message || "已提交", "ok");
      else toast(res.error || "提交失败", "err");
    } catch (e) { toast(e.message, "err"); }
  }

  function deleteAuto(a) {
    confirmSheet("删除定时任务", "确定删除「" + (a.title || "未命名") + "」吗？删除后无法恢复。", "删除", async () => {
      try {
        const res = await post("/api/automations/delete", { id: a.id });
        if (res.ok) { toast("已删除", "ok"); loadAutos(true); }
        else toast(res.error || "删除失败", "err");
      } catch (e) { toast(e.message, "err"); }
    });
  }

  async function ensureWorkspaces() {
    if (V.workspaces) return V.workspaces;
    try {
      const data = await Z.api("/api/workspaces");
      V.workspaces = data.items || [];
    } catch (e) {
      V.workspaces = [];
    }
    return V.workspaces;
  }

  async function openAutoEditor(a) {
    const ws = await ensureWorkspaces();
    if (!V.models) {
      try { V.models = await Z.api("/api/models"); } catch (e) { V.models = { providers: [] }; }
    }
    const form = {
      id: a ? a.id : "",
      title: a ? a.title : "",
      cron: a ? a.cron : "0 9 * * *",
      prompt: a ? a.prompt : "",
      workspacePath: a ? a.workspacePath : (ws[0] ? ws[0].path : ""),
      mode: a ? a.mode : "yolo",
      model: a && a.model && a.model.modelId
        ? { providerId: a.model.providerId, modelId: a.model.modelId, reasoningLevel: a.model.reasoningLevel, providerName: a.model.providerName }
        : null,
      enabled: a ? a.enabled : true,
    };
    if (!form.model) {
      const d = V.models && V.models.default;
      if (d) form.model = { providerId: d.providerId, modelId: d.modelId, reasoningLevel: (d.options || {}).reasoningLevel || "", providerName: "" };
    }

    const wsOptions = ws.map((w) => '<option value="' + esc(w.path) + '"' + (w.path === form.workspacePath ? " selected" : "") + ">" +
      esc(w.name + " — " + w.path) + "</option>").join("");
    const modeButtons = ["yolo", "build", "edit", "plan", "guarded"].map((m) =>
      '<button type="button" data-mode="' + m + '"' + (m === form.mode ? ' class="on"' : "") + "><span>" + esc(MODE_LABEL[m]) + "</span></button>").join("");
    const presets = CRON_PRESETS.map((p) =>
      '<button type="button" class="chip-btn" data-cron="' + esc(p.cron) + '"><span>' + esc(p.label) + "</span></button>").join("");

    const html =
      '<div class="field"><label>标题</label>' +
      '<input class="input" id="fTitle" placeholder="例如：每天早上检查闲鱼商品" value="' + esc(form.title) + '"></div>' +
      '<div class="field"><label>任务指令</label>' +
      '<textarea class="textarea" id="fPrompt" placeholder="到点后让 ZCode 做什么？">' + esc(form.prompt) + "</textarea></div>" +
      '<div class="field"><label>执行时间</label>' +
      '<div class="chips">' + presets + "</div>" +
      '<input class="input mono" id="fCron" placeholder="分 时 日 月 周，例如 30 9 * * *" value="' + esc(form.cron) + '">' +
      '<div class="hint" id="cronHint"></div><div class="nextlist" id="cronNext"></div></div>' +
      '<div class="field"><label>工作区</label>' +
      '<select class="select" id="fWs">' + wsOptions + "</select></div>" +
      '<div class="field"><label>运行模式</label><div class="seg" id="fMode">' + modeButtons + "</div></div>" +
      '<div class="field"><label>模型</label>' +
      '<div class="picker-row" id="fModel"><span class="lab" id="fModelLab"></span>' + ICON.chev + "</div>" +
      '<div class="hint">到点时用这个模型执行；模型不可用时任务会报错。</div></div>' +
      '<div class="field"><label>状态</label>' +
      '<div class="picker-row" id="fEnable"><span class="lab">启用</span><span class="switch' + (form.enabled ? " on" : "") + '" id="fEnableSw"></span></div></div>';

    openSheet(a ? "编辑定时任务" : "新建定时任务", html,
      '<button class="btn ghost" id="fCancel"><span>取消</span></button><button class="btn primary" id="fSave"><span>保存</span></button>');

    function paintModel() {
      $("#fModelLab").textContent = modelLabel(form.model);
      $("#fModelLab").className = "lab" + (form.model && form.model.modelId ? "" : " ph");
    }
    paintModel();

    let timer = null;
    async function preview() {
      const hint = $("#cronHint");
      const next = $("#cronNext");
      const expr = $("#fCron").value.trim();
      if (!expr) { hint.textContent = ""; next.innerHTML = ""; return; }
      try {
        const res = await post("/api/cron/preview", { cron: expr });
        if (res.ok) {
          hint.className = "hint ok";
          hint.textContent = res.text;
          next.innerHTML = (res.next || []).slice(0, 3).map((t, i) =>
            "<div><b>" + (i === 0 ? "下次" : "再下次") + "</b><span>" + esc(fmtTime(t)) + "</span><span>" + esc(relFuture(t)) + "</span></div>").join("");
        } else {
          hint.className = "hint bad";
          hint.textContent = res.error || "表达式不对";
          next.innerHTML = "";
        }
      } catch (e) {
        hint.className = "hint bad";
        hint.textContent = e.message;
      }
    }
    function schedulePreview() {
      clearTimeout(timer);
      timer = setTimeout(preview, 350);
    }
    $("#fCron").addEventListener("input", schedulePreview);
    $$("#sheet .chip-btn").forEach((b) => b.addEventListener("click", () => {
      $("#fCron").value = b.dataset.cron;
      $$("#sheet .chip-btn").forEach((x) => x.classList.toggle("on", x === b));
      preview();
    }));
    preview();

    $("#fMode").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-mode]");
      if (!b) return;
      form.mode = b.dataset.mode;
      $$("#fMode button").forEach((x) => x.classList.toggle("on", x === b));
    });
    $("#fModel").addEventListener("click", () => {
      pickModel(form.model, "定时任务使用的模型", (sel) => {
        form.model = sel;
        paintModel();
      });
    });
    $("#fEnable").addEventListener("click", () => {
      form.enabled = !form.enabled;
      $("#fEnableSw").classList.toggle("on", form.enabled);
    });
    $("#fCancel").addEventListener("click", closeSheet);

    $("#fSave").addEventListener("click", async () => {
      const payload = {
        title: $("#fTitle").value.trim(),
        cron: $("#fCron").value.trim(),
        prompt: $("#fPrompt").value.trim(),
        workspacePath: $("#fWs").value,
        mode: form.mode,
        enabled: form.enabled,
        model: form.model,
      };
      if (!payload.prompt) { toast("先写任务指令", "err"); return; }
      if (!payload.cron) { toast("先填执行时间", "err"); return; }
      if (!payload.workspacePath) { toast("先选工作区", "err"); return; }
      const btn = $("#fSave");
      btn.disabled = true;
      btn.innerHTML = "<span>保存中…</span>";
      try {
        const res = await post(form.id ? "/api/automations/update" : "/api/automations", form.id ? Object.assign({ id: form.id }, payload) : payload);
        if (res.ok) {
          closeSheet();
          toast(form.id ? "已保存" : "定时任务已创建", "ok");
          loadAutos(true);
        } else {
          toast(res.error || "保存失败", "err");
          btn.disabled = false;
          btn.innerHTML = "<span>保存</span>";
        }
      } catch (e) {
        toast(e.message, "err");
        btn.disabled = false;
        btn.innerHTML = "<span>保存</span>";
      }
    });
  }

  /* ------------------------------ 新建任务 ------------------------------ */
  async function newTask() {
    const ws = await ensureWorkspaces();
    if (!V.models) {
      try { V.models = await Z.api("/api/models"); } catch (e) { V.models = { providers: [] }; }
    }
    const sendSel = Z.currentModel() || (V.models.default ? {
      providerId: V.models.default.providerId,
      modelId: V.models.default.modelId,
      reasoningLevel: (V.models.default.options || {}).reasoningLevel || "",
      providerName: "",
    } : null);
    let model = sendSel;
    const wsOptions = ws.map((w) => '<option value="' + esc(w.path) + '">' + esc(w.name + " — " + w.path) + "</option>").join("");
    const modeButtons = ["yolo", "build", "edit", "plan", "guarded"].map((m) =>
      '<button type="button" data-mode="' + m + '"' + (m === "yolo" ? ' class="on"' : "") + "><span>" + esc(MODE_LABEL[m]) + "</span></button>").join("");

    const html =
      '<div class="field"><label>工作区</label><select class="select" id="nWs">' + wsOptions + "</select></div>" +
      '<div class="field"><label>要做什么</label>' +
      '<textarea class="textarea" id="nPrompt" placeholder="例如：帮我把 README 里的安装步骤补全"></textarea></div>' +
      '<div class="field"><label>运行模式</label><div class="seg" id="nMode">' + modeButtons + "</div></div>" +
      '<div class="field"><label>模型</label>' +
      '<div class="picker-row" id="nModel"><span class="lab" id="nModelLab"></span>' + ICON.chev + "</div></div>";

    openSheet("新建任务", html,
      '<button class="btn ghost" id="nCancel"><span>取消</span></button><button class="btn primary" id="nGo"><span>开始</span></button>');

    let mode = "yolo";
    function paint() {
      const lab = $("#nModelLab");
      lab.textContent = modelLabel(model);
      lab.className = "lab" + (model && model.modelId ? "" : " ph");
    }
    paint();

    $("#nMode").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-mode]");
      if (!b) return;
      mode = b.dataset.mode;
      $$("#nMode button").forEach((x) => x.classList.toggle("on", x === b));
    });
    $("#nModel").addEventListener("click", () => {
      pickModel(model, "这个任务使用的模型", (sel) => { model = sel; paint(); });
    });
    $("#nCancel").addEventListener("click", closeSheet);
    $("#nGo").addEventListener("click", async () => {
      const text = $("#nPrompt").value.trim();
      const cwd = $("#nWs").value;
      if (!text) { toast("先写要做什么", "err"); return; }
      if (!cwd) { toast("先选工作区", "err"); return; }
      const btn = $("#nGo");
      btn.disabled = true;
      btn.innerHTML = "<span>提交中…</span>";
      try {
        const res = await post("/api/new", { cwd: cwd, text: text, mode: mode, model: model });
        if (res.ok) {
          closeSheet();
          toast("任务已提交，稍后在列表里出现", "ok");
          switchTab("tasks");
          setTimeout(() => Z.loadList(), 1500);
        } else {
          toast(res.error || "提交失败", "err");
          btn.disabled = false;
          btn.innerHTML = "<span>开始</span>";
        }
      } catch (e) {
        toast(e.message, "err");
        btn.disabled = false;
        btn.innerHTML = "<span>开始</span>";
      }
    });
  }

  /* ------------------------------ 设置 ------------------------------ */
  async function renderSettings() {
    const body = $("#settingsBody");
    body.innerHTML = '<div class="empty">载入中…</div>';
    try {
      V.health = await Z.api("/api/health");
    } catch (e) {
      body.innerHTML = '<div class="empty">' + esc(e.message) + "</div>";
      return;
    }
    const h = V.health || {};
    const native = window.ZCMNative || null;
    let html = "";

    html += '<div class="section-title"><b>这台电脑</b><span class="sp"></span></div><div class="set-group">' +
      '<div class="set-row"><span class="lab">设备名</span><span class="val">' + esc(h.device || "—") + "</span></div>" +
      '<div class="set-row"><span class="lab">设备 ID</span><span class="val mono">' + esc(h.deviceId || "—") + "</span></div>" +
      '<div class="set-row"><span class="lab">桥接版本</span><span class="val mono">v' + esc(h.version || "—") + "</span></div>" +
      '<div class="set-row"><span class="lab">指令下发</span><span class="val">' + (h.allowSend ? "已开启" : "已关闭") + "</span></div>" +
      '<div class="set-row"><span class="lab">连接地址</span><span class="val mono">' + esc((Z.demo && window.ZCM_DEMO.host) || location.host) + "</span></div>" +
      "</div>";

    html += '<div class="section-title"><b>远程控制</b><span class="sp"></span></div><div class="set-group">' +
      '<div class="set-row tap" data-act="official"><span class="lab">ZCode 官方远程控制</span>' + ICON.chev + "</div>" +
      (native && native.openSettings
        ? '<div class="set-row tap" data-act="native"><span class="lab">连接设置（配对 / 地址）</span>' + ICON.chev + "</div>"
        : "") +
      '<div class="set-row tap" data-act="pair"><span class="lab">查看配对码</span><span class="val" id="pairVal">点击显示</span></div>' +
      "</div>" +
      '<div class="set-note">官方远程控制走 ZCode 自带的云端通道（需要登录 ZCode 账号）；' +
      "本页的定时任务、模型选择、任务列表走局域网桥接，两条通道可以同时用。</div>";

    html += '<div class="section-title"><b>关于</b><span class="sp"></span></div><div class="set-group">' +
      '<div class="set-row tap" data-act="reload"><span class="lab">重新载入界面</span>' + ICON.refresh + "</div>" +
      "</div>";

    html += '<div class="app-foot">' +
      '<div class="af-title">ZCODE · 手机端</div>' +
      '<div class="af-sub">界面 2.5 · 局域网桥接 v' + esc(h.version || "—") + "</div>" +
      '<div class="af-sub">电脑保持 ZCode 运行，即可远程查看进度、下发指令与改定时任务</div>' +
      "</div>";

    body.innerHTML = html;
  }

  async function showPair() {
    try {
      const data = await Z.api("/api/pair/state");
      const el = $("#pairVal");
      if (el) el.textContent = data.code || "—";
      toast("配对码 " + (data.code || "—"), "ok");
    } catch (e) {
      toast(e.message, "err");
    }
  }

  async function openOfficial() {
    const native = window.ZCMNative || null;
    if (native && native.openOfficial) { native.openOfficial(); return; }
    try {
      const data = await Z.api("/api/remote-link");
      if (data && data.url) window.open(data.url, "_blank");
      else toast((data && data.error) || "拿不到官方远程链接", "err");
    } catch (e) {
      toast(e.message, "err");
    }
  }

  /* ------------------------------ 事件 ------------------------------ */
  function bind() {
    const tabbar = $("#tabbar");
    if (tabbar) {
      tabbar.addEventListener("click", (e) => {
        const b = e.target.closest("button[data-tab]");
        if (!b) return;
        switchTab(b.dataset.tab);
      });
    }

    const fab = $("#autoFab");
    if (fab) fab.addEventListener("click", () => openAutoEditor(null));

    const autoBody = $("#autoBody");
    if (autoBody) {
      autoBody.addEventListener("click", (e) => {
        const card = e.target.closest(".auto-card");
        if (!card) return;
        const a = (V.autos || []).find((x) => x.id === card.dataset.id);
        if (!a) return;
        const actEl = e.target.closest("[data-act]");
        const act = actEl ? actEl.dataset.act : "";
        if (act === "toggle") toggleAuto(a);
        else if (act === "run") runAuto(a);
        else if (act === "edit") openAutoEditor(a);
        else if (act === "del") deleteAuto(a);
      });
    }

    const modelBody = $("#modelBody");
    if (modelBody) {
      modelBody.addEventListener("click", (e) => {
        const act = e.target.closest("[data-act]");
        if (act) {
          const a = act.dataset.act;
          if (a === "pick-send") pickSendModel();
          if (a === "clear-send") {
            try { localStorage.removeItem("zcm.sendModel"); } catch (err) { /* ignore */ }
            Z.renderModelPill();
            renderModels();
            toast("已恢复跟随桌面端默认", "ok");
          }
          return;
        }
        const head = e.target.closest(".prov-head");
        if (head) {
          head.parentElement.classList.toggle("open");
          return;
        }
        const lv = e.target.closest(".lv");
        const row = e.target.closest(".model-row");
        if (!row) return;
        const providerId = row.dataset.prov;
        const modelId = row.dataset.model;
        const hit = findModel(providerId, modelId);
        let level = lv ? lv.dataset.level : "";
        if (hit && hit.model.levels && hit.model.levels.length && (!level || hit.model.levels.indexOf(level) < 0)) {
          level = hit.model.levels[0];
        }
        setDefaultModel({ providerId: providerId, modelId: modelId, reasoningLevel: level });
      });
    }

    const settingsBody = $("#settingsBody");
    if (settingsBody) {
      settingsBody.addEventListener("click", (e) => {
        const row = e.target.closest("[data-act]");
        if (!row) return;
        const act = row.dataset.act;
        if (act === "official") openOfficial();
        else if (act === "native" && window.ZCMNative && window.ZCMNative.openSettings) window.ZCMNative.openSettings();
        else if (act === "pair") showPair();
        else if (act === "reload") location.reload();
      });
    }
  }

  function boot() {
    bind();
    const apply = () => {
      const hash = (location.hash || "").replace("#", "");
      if (hash === "auto" || hash === "model" || hash === "settings") switchTab(hash);
    };
    apply();
    window.addEventListener("hashchange", apply);
  }

  window.ZCMViews = {
    switchTab: switchTab,
    pickSendModel: pickSendModel,
    newTask: newTask,
    openAutoEditor: openAutoEditor,
    reload: function () { V.autos = null; V.models = null; V.workspaces = null; },
  };

  document.addEventListener("DOMContentLoaded", boot);
})();
