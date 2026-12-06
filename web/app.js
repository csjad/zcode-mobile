/* ZCode 手机端 —— 前端逻辑 */
(function () {
  "use strict";

  const S = {
    sessions: [],
    running: 0,
    filter: "all",
    query: "",
    current: null,
    detail: null,
    partEls: new Map(),
    msgEls: new Map(),
    es: null,
    esGlobal: null,
    live: false,
    autoScroll: true,
    todos: [],
    sending: false,
    retry: 0,
  };

  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));

  // 演示模式（?demo=1）：不连桥接，全部走 web/demo-data.js 的虚构数据
  const DEMO = !!(window.ZCM_DEMO && window.ZCM_DEMO.enabled);

  /* ------------------------------------------------------------------ */
  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function md(src) {
    let text = String(src == null ? "" : src);
    const blocks = [];
    text = text.replace(/```([\w-]*)\n?([\s\S]*?)```/g, (m, lang, code) => {
      blocks.push('<pre class="code"><code>' + esc(code) + "</code></pre>");
      return "\u0000B" + (blocks.length - 1) + "\u0000";
    });
    let html = esc(text);
    html = html.replace(/`([^`\n]+)`/g, "<code>$1</code>");
    html = html.replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>");
    html = html.replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g,
      '<a href="$2" target="_blank" rel="noopener">$1</a>');
    html = html.replace(/\n/g, "<br>");
    html = html.replace(/\u0000B(\d+)\u0000/g, (m, i) => blocks[+i] || "");
    return html;
  }

  function relTime(ms) {
    if (!ms) return "";
    const d = Date.now() - ms;
    if (d < 60 * 1000) return "刚刚";
    if (d < 60 * 60 * 1000) return Math.floor(d / 60000) + " 分钟";
    if (d < 24 * 60 * 60 * 1000) return Math.floor(d / 3600000) + " 小时";
    if (d < 30 * 24 * 60 * 60 * 1000) return Math.floor(d / 86400000) + " 天";
    const t = new Date(ms);
    return (t.getMonth() + 1) + "/" + t.getDate();
  }

  function dur(ms) {
    if (ms < 1000) return "<1 秒";
    if (ms < 60000) return Math.round(ms / 1000) + " 秒";
    const m = Math.floor(ms / 60000);
    if (m < 60) return m + " 分 " + Math.round((ms % 60000) / 1000) + " 秒";
    return Math.floor(m / 60) + " 小时 " + (m % 60) + " 分";
  }

  const ICON = {
    folder: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
    chev: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M9 6l6 6-6 6"/></svg>',
    clock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/></svg>',
    term: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="3"/><path d="M7 9l3 3-3 3"/><path d="M13 15h4"/></svg>',
    file: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h8l4 4v14H6z"/><path d="M14 3v5h4"/></svg>',
    edit: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20l4-1 11-11-3-3L5 16z"/><path d="M14 5l3 3"/></svg>',
    search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="11" cy="11" r="6.5"/><path d="M20 20l-3.6-3.6"/></svg>',
    globe: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.2 2.4 3.3 5.3 3.3 8.5s-1.1 6.1-3.3 8.5c-2.2-2.4-3.3-5.3-3.3-8.5S9.8 5.9 12 3.5z"/></svg>',
    check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M5 12.5l4.5 4.5L19 7"/></svg>',
    dot: '<svg viewBox="0 0 24 24" fill="currentColor"><circle cx="12" cy="12" r="4"/></svg>',
defer: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M7 3h10v18l-5-3-5 3z"/></svg>',
    task: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="4" y="4" width="16" height="16" rx="4"/><path d="M8 12l3 3 5-6"/></svg>',
    lay: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/></svg>',
  };

  function toolIcon(name) {
    const n = String(name || "").toLowerCase();
    if (/bash|shell|terminal|exec|cmd|pwsh/.test(n)) return ICON.term;
    if (/edit|write|patch|multiedit/.test(n)) return ICON.edit;
    if (/read|view/.test(n)) return ICON.file;
    if (/grep|glob|search|find/.test(n)) return ICON.search;
    if (/webfetch|websearch|fetch|browser/.test(n)) return ICON.globe;
    if (/todowrite|todo/.test(n)) return ICON.task;
    if (/task|agent/.test(n)) return ICON.lay;
    return ICON.dot;
  }

  /* ------------------------------------------------------------------ */
  async function api(path, opts) {
    if (DEMO) return window.ZCM_DEMO.resolve(path, opts);
    const res = await fetch(path, Object.assign({ credentials: "same-origin" }, opts || {}));
    if (res.status === 401) {
      throw new Error("鉴权失败：请用带 ?k=令牌 的地址重新打开");
    }
    return res.json();
  }

  function setLive(kind, text) {
    const box = $("#live");
    box.classList.remove("on", "err");
    if (kind === "on") box.classList.add("on");
    if (kind === "err") box.classList.add("err");
    $("#liveText").textContent = text;
  }

  /* ------------------------------------------------------------------ */
  /* 列表 */
  function renderList() {
    const groups = $("#groups");
    const q = S.query.trim().toLowerCase();
    let list = S.sessions.filter((s) => {
      if (S.filter === "running" && !s.running) return false;
      if (S.filter === "error" && s.outcome !== "error") return false;
      if (S.filter === "all" && s.child) return false;
      if (q && !((s.title || "") + " " + (s.workspace || "")).toLowerCase().includes(q)) return false;
      return true;
    });

    $("#runCount").textContent = String(S.running || 0);
    groups.innerHTML = "";
    $("#empty").classList.toggle("hidden", list.length > 0);
    if (!list.length) return;

    const byWs = new Map();
    for (const s of list) {
      const key = s.workspace || "其他";
      if (!byWs.has(key)) byWs.set(key, []);
      byWs.get(key).push(s);
    }

    const frag = document.createDocumentFragment();
    for (const [ws, items] of byWs) {
      const g = document.createElement("div");
      g.className = "group";
      const head = document.createElement("div");
      head.className = "group-head";
      head.innerHTML =
        ICON.folder +
        '<span class="gname">' + esc(ws) + "</span>" +
        '<span class="gcount">' + items.length + "</span>";
      g.appendChild(head);

      for (const s of items) {
        const row = document.createElement("div");
        row.className = "task" + (s.running ? " running" : "");
        row.dataset.id = s.id;

        const state = document.createElement("span");
        state.className = "state " +
          (s.running ? "run" : s.outcome === "error" ? "err" : s.outcome === "completed" ? "ok" : "");
        row.appendChild(state);

        const body = document.createElement("div");
        body.className = "body";
        const name = document.createElement("div");
        name.className = "name";
        name.textContent = s.title || "未命名任务";
        const meta = document.createElement("div");
        meta.className = "meta";
        meta.innerHTML =
          "<span>" + relTime(s.updated) + "</span>" +
          (s.running ? '<span class="run">运行中</span>' : "") +
          (s.outcome === "error" ? '<span class="bad">失败</span>' : "") +
          ((s.add != null || s.del != null)
            ? '<span class="diff"><span class="a">+' + (s.add || 0) + '</span><span class="d">-' + (s.del || 0) + "</span></span>"
            : "");
        body.appendChild(name);
        body.appendChild(meta);
        row.appendChild(body);

        const chev = document.createElement("span");
        chev.className = "chev";
        chev.innerHTML = ICON.chev;
        row.appendChild(chev);

        row.addEventListener("click", () => openSession(s.id));
        g.appendChild(row);
      }
      frag.appendChild(g);
    }
    groups.appendChild(frag);
  }

  async function loadList() {
    try {
      const data = await api("/api/sessions");
      S.sessions = data.sessions || [];
      S.running = data.running || 0;
      renderList();
      setLive("on", "实时");
    } catch (e) {
      setLive("err", "离线");
      console.error(e);
    }
  }

  function connectGlobal() {
    if (DEMO) return;
    if (S.esGlobal) S.esGlobal.close();
    const es = new EventSource("/api/events");
    S.esGlobal = es;
    es.addEventListener("tasks", (ev) => {
      try {
        const data = JSON.parse(ev.data);
        S.sessions = data.sessions || [];
        S.running = data.running || 0;
        renderList();
        setLive("on", "实时");
      } catch (err) { /* ignore */ }
    });
    es.onerror = () => {
      setLive("err", "重连中");
      es.close();
      S.esGlobal = null;
      setTimeout(connectGlobal, 3000);
    };
  }

  /* ------------------------------------------------------------------ */
  /* 详情 */
  function statusChipHtml(s) {
    if (s.running) return '<span class="live-dot" style="background:var(--accent)"></span><span>运行中</span>';
    if (s.outcome === "error") return "<span>失败</span>";
    if (s.outcome === "completed") return "<span>已完成</span>";
    return "<span>空闲</span>";
  }

  function renderTaskbar(sess) {
    const bar = $("#taskbar");
    bar.innerHTML = "";
    const ws = document.createElement("span");
    ws.className = "chip";
    ws.innerHTML = ICON.folder + "<span>" + esc(sess.workspace || "工作区") + "</span>";
    bar.appendChild(ws);

    const st = document.createElement("span");
    st.className = "chip" + (sess.running ? " run" : "");
    st.id = "statusChip";
    st.innerHTML = statusChipHtml(sess);
    bar.appendChild(st);

    if (sess.add != null || sess.del != null) {
      const d = document.createElement("span");
      d.className = "chip diff";
      d.innerHTML = '<span class="a">+' + (sess.add || 0) + '</span><span class="d">-' + (sess.del || 0) + "</span>";
      bar.appendChild(d);
    }
    $("#pageTitle").textContent = sess.title || "任务";
    $("#kicker").textContent = sess.dir || "ZCode";
  }

  function msgContainer(mid, role) {
    let box = S.msgEls.get(mid);
    if (box) return box;
    box = document.createElement("div");
    box.className = "msg " + (role === "user" ? "user" : "assistant");
    box.dataset.mid = mid;
    S.msgEls.set(mid, box);
    return box;
  }

  function renderPartEl(p) {
    const wrap = document.createElement("div");
    wrap.dataset.pid = p.id;
    wrap.dataset.seq = p.seq == null ? 0 : p.seq;

    if (p.type === "text") {
      const d = document.createElement("div");
      d.className = "bubble-text";
      d.innerHTML = md(trimText(p.text));
      wrap.appendChild(d);
      return wrap;
    }

    if (p.type === "reasoning") {
      const det = document.createElement("details");
      det.className = "think";
      const sum = document.createElement("summary");
      sum.innerHTML = '<span class="dot"></span><span>思考过程</span>';
      const body = document.createElement("div");
      body.className = "think-body";
      body.innerHTML = md(trimText(p.text));
      det.appendChild(sum);
      det.appendChild(body);
      wrap.appendChild(det);
      return wrap;
    }

    if (p.type === "tool") {
      const det = document.createElement("details");
      det.className = "tool";
      const sum = document.createElement("summary");
      const title = p.title || toolSummary(p);
      const showTitle = title && title !== p.tool ? title : "";
      sum.innerHTML =
        '<span class="ticon">' + toolIcon(p.tool) + "</span>" +
        '<span class="tname">' + esc(p.tool) + "</span>" +
        '<span class="ttitle">' + esc(showTitle) + "</span>" +
        '<span class="tstatus ' + esc(p.status || "pending") + '">' +
        (p.status === "running" ? "运行中" : p.status === "completed" ? "完成" : p.status === "error" ? "失败" : "等待") +
        "</span>";
      det.appendChild(sum);

      const body = document.createElement("div");
      body.className = "tbody";
      if (p.input && (p.input.command || p.input.filePath || p.input.pattern || Object.keys(p.input).length)) {
        const l1 = document.createElement("div");
        l1.className = "tlabel";
        l1.textContent = "输入";
        body.appendChild(l1);
        const pre = document.createElement("pre");
        pre.textContent = fmtInput(p);
        body.appendChild(pre);
      }
      if (p.output) {
        const l2 = document.createElement("div");
        l2.className = "tlabel";
        l2.textContent = "输出";
        body.appendChild(l2);
        const pre2 = document.createElement("pre");
        pre2.className = "out";
        pre2.textContent = p.output;
        body.appendChild(pre2);
        if (/…（已截断/.test(p.output)) {
          const more = document.createElement("button");
          more.className = "more";
          more.textContent = "展开全部输出";
          more.addEventListener("click", async (e) => {
            e.preventDefault();
            try {
              const full = await api("/api/part/" + encodeURIComponent(p.id));
              pre2.textContent = full.output || p.output;
              more.remove();
            } catch (err) { more.textContent = "加载失败"; }
          });
          body.appendChild(more);
        }
      }
      if (!p.output && !p.input) {
        body.remove();
      }
      det.appendChild(body);
      wrap.appendChild(det);
      return wrap;
    }

    if (p.type === "file") {
      const d = document.createElement("div");
      d.className = "chip";
      d.style.margin = "6px 0";
      d.innerHTML = ICON.file + "<span>" + esc(p.filename || p.mime || "附件") + "</span>";
      wrap.appendChild(d);
      return wrap;
    }

    return null;
  }

  function trimText(s) {
    return String(s == null ? "" : s).replace(/^[\r\n\s]+|[\r\n\s]+$/g, "");
  }

  function fmtInput(p) {
    const i = p.input || {};
    if (typeof i.command === "string") return i.command;
    if (typeof i.filePath === "string") return i.filePath;
    if (typeof i.path === "string") return i.path;
    if (typeof i.pattern === "string") return i.pattern;
    try { return JSON.stringify(i, null, 2); } catch (e) { return String(i); }
  }

  function toolSummary(p) {
    const i = p.input || {};
    if (typeof i.description === "string") return i.description;
    if (typeof i.command === "string") return i.command.split("\n")[0].slice(0, 90);
    if (typeof i.filePath === "string") return i.filePath;
    if (typeof i.pattern === "string") return i.pattern;
    return "";
  }

  function sortParts(container) {
    const items = $$("[data-seq]", container);
    items.sort((a, b) => (+a.dataset.seq) - (+b.dataset.seq));
    items.forEach((el) => container.appendChild(el));
  }

  function renderMessageFull(m) {
    const box = msgContainer(m.id, m.role);
    box.innerHTML = "";
    if (m.role === "user") {
      const bubble = document.createElement("div");
      bubble.className = "bubble";
      let text = "";
      for (const p of m.parts || []) {
        if (p.type === "text") text += (text ? "\n" : "") + (p.text || "");
        if (p.type === "file") {
          const a = document.createElement("span");
          a.className = "attach";
          a.textContent = "📎 " + (p.filename || p.mime || "附件");
          bubble.appendChild(a);
        }
      }
      bubble.insertBefore(document.createTextNode(trimText(text)), bubble.firstChild);
      box.appendChild(bubble);
    } else {
      renderAssistantHead(box, m);
      const partsHost = document.createElement("div");
      partsHost.className = "parts";
      box.appendChild(partsHost);
      for (const p of m.parts || []) {
        const el = renderPartEl(p);
        if (el) { partsHost.appendChild(el); S.partEls.set(p.id, el); }
      }
      sortParts(partsHost);
      renderAssistantFooter(box, m);
    }
    return box;
  }

  function renderAssistantHead(box, m) {
    if (!box) return;
    let head = box.querySelector(".workmeta");
    if (!head) {
      head = document.createElement("div");
      head.className = "workmeta";
      box.insertBefore(head, box.firstChild);
    }
    const done = !!m.completed;
    const elapsed = (m.completed || Date.now()) - m.created;
    head.className = "workmeta" + (done ? "" : " live");
    head.innerHTML = ICON.clock + "<span>" + (done ? "已工作 " : "工作中 ") + dur(elapsed) + "</span>";
  }

  function renderAssistantFooter(box, m) {
    if (!box) return;
    let foot = box.querySelector(".footer-meta");
    if (!foot) {
      foot = document.createElement("div");
      foot.className = "footer-meta";
      box.appendChild(foot);
    }
    const tokens = (m.parts || []).filter((p) => p.type === "step-finish").map((p) => p.tokens).filter(Boolean);
    const last = tokens.length ? tokens[tokens.length - 1] : null;
    const bits = [];
    if (last && last.total) bits.push("tokens " + Number(last.total).toLocaleString());
    if (m.model) bits.push(esc(m.model));
    foot.innerHTML = bits.join(" · ");
    if (!bits.length) foot.remove();
  }

  function insertPart(m, p) {
    const box = msgContainer(m.id, m.role);
    if (m.role === "user") {
      let bubble = box.querySelector(".bubble");
      if (!bubble) {
        bubble = document.createElement("div");
        bubble.className = "bubble";
        box.appendChild(bubble);
      }
      if (p.type === "text") {
        bubble.textContent = (bubble.textContent ? bubble.textContent + "\n" : "") + trimText(p.text);
      } else if (p.type === "file") {
        const a = document.createElement("span");
        a.className = "attach";
        a.textContent = "📎 " + (p.filename || p.mime || "附件");
        bubble.appendChild(a);
      }
      scrollBottom(false);
      return;
    }
    let partsHost = box.querySelector(".parts");
    if (!partsHost) {
      partsHost = document.createElement("div");
      partsHost.className = "parts";
      box.appendChild(partsHost);
    }
    if (S.partEls.has(p.id)) {
      const old = S.partEls.get(p.id);
      const open = old.querySelector("details") ? old.querySelector("details").open : false;
      const el = renderPartEl(p);
      if (!el) return;
      if (open) { const d = el.querySelector("details"); if (d) d.open = true; }
      partsHost.replaceChild(el, old);
      S.partEls.set(p.id, el);
    } else {
      const el = renderPartEl(p);
      if (!el) return;
      partsHost.appendChild(el);
      S.partEls.set(p.id, el);
    }
    sortParts(partsHost);
    renderAssistantHead(box, m);
    renderAssistantFooter(box, m);
    markStreaming(m);
  }

  function markStreaming(m) {
    const box = S.msgEls.get(m.id);
    if (!box) return;
    $$(".bubble-text.streaming", box).forEach((e) => e.classList.remove("streaming"));
    $$(".think.streaming", box).forEach((e) => e.classList.remove("streaming"));
    if (!m.completed && m.role === "assistant") {
      const parts = $$("[data-pid]", box);
      const last = parts[parts.length - 1];
      if (last) {
        const t = last.querySelector(".bubble-text");
        if (t) t.classList.add("streaming");
        const th = last.querySelector(".think");
        if (th) th.classList.add("streaming");
      }
    }
    if (m.completed) {
      const head = box.querySelector(".workmeta");
      if (head) head.classList.remove("live");
    }
  }

  function renderTodos(items) {
    let card = $("#todoHost");
    if (card) card.remove();
    if (!items || !items.length) return;
    const done = items.filter((t) => t.status === "completed").length;
    card = document.createElement("div");
    card.className = "todo-card";
    card.id = "todoHost";
    card.innerHTML = "<h4>任务清单 " + done + "/" + items.length + "</h4>";
    const bar = document.createElement("div");
    bar.className = "todo-bar";
    const pct = items.length ? Math.round((done / items.length) * 100) : 0;
    bar.innerHTML = '<i style="width:' + pct + '%"></i>';
    card.appendChild(bar);
    for (const t of items) {
      const cls = t.status === "completed" ? "done" : t.status === "in_progress" ? "active" : "";
      const row = document.createElement("div");
      row.className = "todo-item " + cls;
      row.innerHTML = '<span class="box"></span><span class="txt">' + esc(t.content) + "</span>";
      card.appendChild(row);
    }
    $("#feed").appendChild(card);
  }

  function scrollBottom(force) {
    const feed = $("#feed");
    if (!force && !S.autoScroll) return;
    feed.scrollTop = feed.scrollHeight;
  }

  async function openSession(id) {
    S.current = id;
    try { history.pushState({ sid: id }, "", "#task"); } catch (e) { /* ignore */ }
    S.partEls = new Map();
    S.msgEls = new Map();
    S.todos = [];
    $("#listView").classList.add("hidden");
    $("#detailView").classList.remove("hidden");
    $("#backBtn").style.display = "flex";
    const app = $("#app");
    if (app) app.classList.add("detail-open");
    const fab = $("#newTaskFab");
    if (fab) fab.classList.add("hidden");
    renderQueue();
    const tb = $("#topbar");
    if (tb) tb.classList.add("detail");
    $("#feed").innerHTML = '<div class="empty">载入中…</div>';
    $("#taskbar").innerHTML = "";
    $("#pageTitle").textContent = "任务";
    setLive("on", "实时");

    try {
      const data = await api("/api/session/" + encodeURIComponent(id) + "?limit=24");
      S.detail = data;
      renderDetail(data, true);
      connectSession(id, maxPartTs(data));
    } catch (e) {
      setLive("err", "载入失败");
      $("#feed").innerHTML = '<div class="empty">' + esc(e.message) + "</div>";
    }
  }

  function maxPartTs(data) {
    let ts = data.serverTime || Date.now();
    for (const m of data.messages || []) {
      for (const p of m.parts || []) {
        if (p.mt && p.mt > ts) ts = p.mt;
      }
    }
    return ts;
  }

  function renderDetail(data, reset) {
    const feed = $("#feed");
    if (reset) {
      feed.innerHTML = "";
      S.msgEls = new Map();
      S.partEls = new Map();
    }
    if (data.page && data.page.hasMore) {
      const wrap = document.createElement("div");
      wrap.className = "loadmore";
      const btn = document.createElement("button");
      btn.textContent = "加载更早的消息";
      btn.addEventListener("click", () => loadOlder(data.page.before));
      wrap.appendChild(btn);
      feed.appendChild(wrap);
    }
    for (const m of data.messages || []) {
      const box = renderMessageFull(m);
      feed.appendChild(box);
    }
    renderTodos(data.todos);
    renderTaskbar(data.session);
    S.autoScroll = true;
    scrollBottom(true);
  }

  async function loadOlder(before) {
    if (!before) return;
    try {
      const data = await api("/api/session/" + encodeURIComponent(S.current) +
        "?limit=24&before=" + before);
      const feed = $("#feed");
      const btnWrap = feed.querySelector(".loadmore");
      if (btnWrap) btnWrap.remove();
      const frag = document.createDocumentFragment();
      if (data.page && data.page.hasMore) {
        const wrap = document.createElement("div");
        wrap.className = "loadmore";
        const btn = document.createElement("button");
        btn.textContent = "加载更早的消息";
        btn.addEventListener("click", () => loadOlder(data.page.before));
        wrap.appendChild(btn);
        frag.appendChild(wrap);
      }
      const prevHeight = feed.scrollHeight;
      for (const m of data.messages || []) {
        const box = renderMessageFull(m);
        frag.appendChild(box);
      }
      feed.insertBefore(frag, feed.firstChild);
      feed.scrollTop = feed.scrollHeight - prevHeight + feed.scrollTop;
    } catch (e) { console.error(e); }
  }

  function findMessage(id) {
    if (!S.detail) return null;
    return (S.detail.messages || []).find((m) => m.id === id) || null;
  }

  function ensureMessage(md) {
    let m = findMessage(md.id);
    if (m) return m;
    m = {
      id: md.id, role: md.role, created: md.created, updated: md.updated,
      completed: md.completed, model: md.model, parts: [],
    };
    S.detail.messages.push(m);
    S.detail.messages.sort((a, b) => a.created - b.created);
    const box = msgContainer(m.id, m.role);
    if (m.role === "user") {
      box.className = "msg user";
    } else {
      box.className = "msg assistant";
      renderAssistantHead(box, m);
      const host = document.createElement("div");
      host.className = "parts";
      box.appendChild(host);
    }
    const feed = $("#feed");
    const todo = $("#todoHost");
    if (todo) feed.insertBefore(box, todo); else feed.appendChild(box);
    return m;
  }

  function connectSession(id, since) {
    if (DEMO) return;
    if (S.es) S.es.close();
    const es = new EventSource("/api/events?session=" + encodeURIComponent(id) + "&since=" + since);
    S.es = es;

    es.addEventListener("part", (ev) => {
      try {
        const p = JSON.parse(ev.data);
        let m = findMessage(p.messageId);
        if (!m) {
          // part 先到、message 后到的兜底
          m = { id: p.messageId, role: "assistant", created: p.t || Date.now(), parts: [] };
          S.detail.messages.push(m);
          const box = msgContainer(m.id, "assistant");
          renderAssistantHead(box, m);
          const host = document.createElement("div");
          host.className = "parts";
          box.appendChild(host);
          $("#feed").appendChild(box);
        }
        const existing = m.parts.findIndex((x) => x.id === p.id);
        if (existing >= 0) m.parts[existing] = p; else m.parts.push(p);
        insertPart(m, p);
        scrollBottom(false);
      } catch (err) { console.error(err); }
    });

    es.addEventListener("message", (ev) => {
      try {
        const md = JSON.parse(ev.data);
        const m = ensureMessage(md);
        m.completed = md.completed;
        renderAssistantHead(S.msgEls.get(m.id) || $("[data-mid='" + m.id + "']"), m);
        markStreaming(m);
        scrollBottom(false);
      } catch (err) { console.error(err); }
    });

    es.addEventListener("session", (ev) => {
      try {
        const s = JSON.parse(ev.data);
        if (S.detail && S.detail.session) {
          Object.assign(S.detail.session, s);
          renderTaskbar(S.detail.session);
          const chip = $("#statusChip");
          if (chip) {
            chip.className = "chip" + (s.running ? " run" : "");
            chip.innerHTML = statusChipHtml(s);
          }
          if (!s.running) setTimeout(flushQueue, 400);
        }
      } catch (err) { console.error(err); }
    });

    es.addEventListener("todos", (ev) => {
      try { renderTodos(JSON.parse(ev.data)); } catch (err) { console.error(err); }
    });

    es.addEventListener("presence", (ev) => {
      try {
        const { running } = JSON.parse(ev.data);
        if (S.detail && S.detail.session) S.detail.session.running = running;
        setLive("on", running ? "运行中" : "实时");
        if (!running) setTimeout(flushQueue, 400);
      } catch (err) { console.error(err); }
    });

    es.onerror = () => {
      setLive("err", "重连中");
      if (S.es) { S.es.close(); S.es = null; }
      setTimeout(() => { if (S.current === id) connectSession(id, Date.now() - 1000); }, 2500);
    };
  }

  /* ------------------------------------------------------------------ */
  /* 下发模型 / 排队（任务运行中时先排队，停下来自动发送） */
  function currentModel() {
    try { return JSON.parse(localStorage.getItem("zcm.sendModel") || "null"); } catch (e) { return null; }
  }

  function renderModelPill() {
    const pill = $("#modelPill");
    if (!pill) return;
    const m = currentModel();
    pill.innerHTML = "<span>" + esc(m && m.modelId ? m.modelId : "默认模型") + "</span>";
    pill.title = m && m.modelId ? "本次下发使用 " + m.modelId : "使用桌面端默认模型";
  }

  function queueLoad() {
    try { return JSON.parse(localStorage.getItem("zcm.queue") || "{}") || {}; } catch (e) { return {}; }
  }

  function queueSave(q) {
    try { localStorage.setItem("zcm.queue", JSON.stringify(q)); } catch (e) { /* ignore */ }
  }

  function renderQueue() {
    const chip = $("#queueChip");
    if (!chip) return;
    const q = queueLoad();
    const text = S.current ? q[S.current] : "";
    if (!text) { chip.classList.add("hidden"); chip.innerHTML = ""; return; }
    chip.classList.remove("hidden");
    chip.innerHTML = '<span class="q">已排队：' + esc(text) + "</span><span class=\"go\">立即发送</span>";
  }

  function queueClear(sid) {
    const q = queueLoad();
    if (q[sid]) { delete q[sid]; queueSave(q); }
    renderQueue();
  }

  async function flushQueue() {
    if (!S.current || S.sending) return;
    const q = queueLoad();
    const text = q[S.current];
    if (!text) return;
    if (S.detail && S.detail.session && S.detail.session.running) return;
    $("#input").value = text;
    queueClear(S.current);
    send({ force: true });
  }

  /* ------------------------------------------------------------------ */
  async function send(opts) {
    if (S.sending) return;
    const text = $("#input").value.trim();
    if (!text || !S.current) return;
    S.sending = true;
    $("#sendBtn").disabled = true;
    const hint = $("#sendHint");
    hint.className = "sendhint";
    hint.textContent = "提交中…";
    const payload = { sessionId: S.current, text, model: currentModel() };
    if (opts && opts.force) payload.force = true;
    try {
      const res = await api("/api/send", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (res.ok) {
        $("#input").value = "";
        queueClear(S.current);
        hint.className = "sendhint ok";
        if (res.continuation) {
          hint.textContent = "已创建接续任务（带上原任务上下文）";
          if (res.newSessionId) {
            S.autoScroll = true;
            setTimeout(() => { openSession(res.newSessionId); }, 900);
          }
        } else {
          hint.textContent = "已提交（pid " + res.pid + "），Agent 开始后会实时出现";
        }
        S.autoScroll = true;
        setTimeout(() => { hint.textContent = ""; hint.className = "sendhint"; }, 6000);
      } else if (res.running) {
        const q = queueLoad();
        q[S.current] = text;
        queueSave(q);
        $("#input").value = "";
        renderQueue();
        hint.className = "sendhint";
        hint.textContent = "任务还在运行，已排队，停下来后自动发送";
      } else {
        hint.className = "sendhint err";
        hint.textContent = res.error || "发送失败";
      }
    } catch (e) {
      hint.className = "sendhint err";
      hint.textContent = e.message;
    } finally {
      S.sending = false;
      $("#sendBtn").disabled = false;
      autoGrow();
    }
  }

  function autoGrow() {
    const ta = $("#input");
    ta.style.height = "auto";
    ta.style.height = Math.min(ta.scrollHeight, 120) + "px";
  }

  function goHome() {
    if (S.es) { S.es.close(); S.es = null; }
    S.current = null;
    $("#detailView").classList.add("hidden");
    $("#listView").classList.remove("hidden");
    $("#backBtn").style.display = "none";
    const app = $("#app");
    if (app) app.classList.remove("detail-open");
    const fab = $("#newTaskFab");
    if (fab) fab.classList.remove("hidden");
    const tb = $("#topbar");
    if (tb) tb.classList.remove("detail");
    $("#pageTitle").textContent = "任务";
    $("#kicker").textContent = "ZCode · 手机端";
    setLive("on", "实时");
    renderQueue();
    loadList();
  }

  /* ------------------------------------------------------------------ */
  function bind() {
    $("#backBtn").addEventListener("click", goHome);    $("#searchInput").addEventListener("input", (e) => {
      S.query = e.target.value;
      renderList();
    });
    $("#tabs").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-f]");
      if (!b) return;
      S.filter = b.dataset.f;
      $$("#tabs button").forEach((x) => x.classList.toggle("on", x === b));
      renderList();
    });
    $("#sendBtn").addEventListener("click", () => send());
    $("#input").addEventListener("input", autoGrow);
    $("#input").addEventListener("keydown", (e) => {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(); }
    });
    const pill = $("#modelPill");
    if (pill) pill.addEventListener("click", () => {
      if (window.ZCMViews && window.ZCMViews.pickSendModel) window.ZCMViews.pickSendModel();
    });
    const qc = $("#queueChip");
    if (qc) qc.addEventListener("click", () => {
      const q = queueLoad();
      const text = S.current ? q[S.current] : "";
      if (!text) return;
      queueClear(S.current);
      $("#input").value = text;
      send({ force: true });
    });
    const nfab = $("#newTaskFab");
    if (nfab) nfab.addEventListener("click", () => {
      if (window.ZCMViews && window.ZCMViews.newTask) window.ZCMViews.newTask();
    });
    $("#feed").addEventListener("scroll", () => {
      const feed = $("#feed");
      S.autoScroll = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 70;
    });
    // 系统返回键等：hash 方式兜底
    window.addEventListener("popstate", () => { if (S.current) goHome(); });

    // 只有装在 APK 里才有原生设置入口（浏览器打开时不显示）
    try {
      const gear = $("#gearBtn");
      if (gear && window.ZCMNative && window.ZCMNative.openSettings) {
        gear.classList.add("show");
        gear.addEventListener("click", () => window.ZCMNative.openSettings());
      }
    } catch (e) {}
  }

  function boot() {
    bind();
    renderModelPill();
    renderQueue();
    if (DEMO) setLive("on", "实时");
    const fab = $("#newTaskFab");
    if (fab) fab.classList.remove("hidden");
    loadList();
    connectGlobal();
    setInterval(() => {
      if (S.detail && S.detail.session && S.detail.session.running) {
        $$(".workmeta.live").forEach((h) => {
          const mid = h.parentElement && h.parentElement.dataset.mid;
          const m = mid ? findMessage(mid) : null;
          if (m) renderAssistantHead(h.parentElement, m);
        });
      }
    }, 5000);
  }

  // 供 views.js（定时 / 模型 / 设置 页）复用
  window.ZCM = {
    S: S, api: api, esc: esc, md: md, relTime: relTime, dur: dur, ICON: ICON,
    setLive: setLive, loadList: loadList, openSession: openSession, goHome: goHome,
    send: send, currentModel: currentModel, renderModelPill: renderModelPill,
    queueLoad: queueLoad, queueSave: queueSave, renderQueue: renderQueue,
    demo: DEMO,
  };

  document.addEventListener("DOMContentLoaded", boot);
})();
