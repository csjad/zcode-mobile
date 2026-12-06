/* 演示模式：地址带 ?demo=1 时启用。
 *
 * 不请求桥接接口，全部用下面这份虚构数据渲染真实界面，用于：
 *   1. 生成不含任何个人信息的界面截图；
 *   2. 离线预览界面（改了样式不用先起桥接）。
 *
 * 所有任务名、路径、设备名、模型名均为虚构，改这份文件即可换演示内容。
 */
(function () {
  const now = Date.now();
  const MIN = 60000, HOUR = 3600000, DAY = 86400000;
  const WS = {
    projectId: "demo-project-0001",
    path: "D:\\Projects\\demo-workspace",
    name: "demo-workspace",
  };
  const MODEL = {
    providerId: "openai-compat",
    modelId: "gpt-4.1-mini",
    reasoningLevel: "medium",
    providerName: "OpenAI 兼容接口",
    valid: true,
  };

  /* ------------------------------ 任务列表 ------------------------------ */
  const sessions = [
    {
      id: "sess_demo_0001",
      title: "整理本周课程作业并生成复习提纲",
      dir: WS.path, workspace: WS.name,
      created: now - 14 * MIN, updated: now - 1 * MIN,
      running: true, outcome: null,
      add: null, del: null, files: null,
      type: "interactive", parent: null, child: false,
    },
    {
      id: "sess_demo_0002",
      title: "把 README 翻译成英文并校对术语",
      dir: WS.path, workspace: WS.name,
      created: now - 3 * HOUR, updated: now - 26 * MIN,
      running: false, outcome: "completed",
      add: 86, del: 41, files: null,
      type: "interactive", parent: null, child: false,
    },
    {
      id: "sess_demo_0003",
      title: "排查构建脚本在 Windows 下的路径问题",
      dir: WS.path, workspace: WS.name,
      created: now - 6 * HOUR, updated: now - 2 * HOUR,
      running: false, outcome: "completed",
      add: 42, del: 17, files: null,
      type: "interactive", parent: null, child: false,
    },
    {
      id: "sess_demo_0004",
      title: "重构日志模块并补充单元测试",
      dir: WS.path, workspace: WS.name,
      created: now - 9 * HOUR, updated: now - 5 * HOUR,
      running: false, outcome: "completed",
      add: 128, del: 64, files: null,
      type: "interactive", parent: null, child: false,
    },
    {
      id: "sess_demo_0005",
      title: "每日行业资讯汇总",
      dir: WS.path, workspace: WS.name,
      created: now - 30 * HOUR, updated: now - 26 * HOUR,
      running: false, outcome: "error",
      add: 0, del: 0, files: null,
      type: "interactive", parent: null, child: false,
    },
  ];

  /* ------------------------------ 会话详情 ------------------------------ */
  let seq = 0;
  const pid = () => "part_demo_" + String(++seq).padStart(4, "0");
  const part = (o) => Object.assign({ id: pid(), seq: seq, t: now - 10 * MIN, mt: now - 10 * MIN }, o);

  const messages = [
    {
      id: "msg_demo_0001", role: "user",
      created: now - 13 * MIN, updated: now - 13 * MIN, completed: now - 13 * MIN,
      model: "", parts: [part({ type: "text", text: "帮我把这周三门课的作业整理成一份复习提纲，按章节列出重点。" })],
    },
    {
      id: "msg_demo_0002", role: "assistant",
      created: now - 12 * MIN, updated: now - 11 * MIN, completed: now - 11 * MIN,
      model: MODEL.modelId,
      parts: [
        part({ type: "step-start", step: null }),
        part({ type: "reasoning", text: "先确认工作区里有哪些课程资料，再按章节归纳。目录结构清楚了才能给出可用的提纲。" }),
        part({ type: "text", text: "我先看一下工作区里有哪些课程资料。" }),
        part({
          type: "tool", tool: "Bash", callID: "call_demo_01", status: "completed",
          title: "列出课程目录",
          input: { command: "ls courses", description: "列出课程目录" },
          output: "linear-algebra\nprobability\noperating-systems\n",
        }),
        part({
          type: "tool", tool: "Read", callID: "call_demo_02", status: "completed",
          title: "读取作业清单",
          input: { filePath: "D:\\Projects\\demo-workspace\\courses\\README.md" },
          output: "# 本周作业\n\n- 线性代数：第 3 章习题 1–12\n- 概率论：第 2 章习题 5–9\n- 操作系统：进程调度实验报告\n",
        }),
        part({
          type: "text",
          text: "资料齐了。三门课分别整理如下：\n\n" +
            "**线性代数**\n- 特征值与特征向量的几何意义\n- 实对称矩阵对角化\n\n" +
            "**概率论**\n- 条件概率与全概率公式\n- 常见离散分布的期望与方差\n\n" +
            "**操作系统**\n- 先来先服务与最短作业优先的对比\n- 进程状态转换图\n\n" +
            "正在把第 2 章的习题答案补进提纲。",
        }),
        part({ type: "step-finish", reason: "tool-calls", tokens: { total: 18420, input: 17902, output: 518, reasoning: 412, cache: { read: 2048, write: 0 } }, cost: 0 }),
      ],
    },
    {
      id: "msg_demo_0003", role: "assistant",
      created: now - 2 * MIN, updated: now - 1 * MIN, completed: null,
      model: MODEL.modelId,
      parts: [
        part({ type: "step-start", step: null }),
        part({ type: "text", text: "正在生成 `docs/review-outline.md`…" }),
        part({
          type: "tool", tool: "Bash", callID: "call_demo_03", status: "running",
          title: "写入提纲文件",
          input: { command: "node scripts/write-outline.js", description: "写入提纲文件" },
          output: "",
        }),
      ],
    },
  ];

  const detail = {
    session: {
      id: "sess_demo_0001",
      title: sessions[0].title,
      dir: WS.path, workspace: WS.name,
      created: sessions[0].created, updated: sessions[0].updated,
      outcome: null, add: null, del: null, files: null,
      running: true,
      permission: JSON.stringify({ mode: "build" }),
      type: "interactive",
    },
    messages: messages,
    todos: [
      { content: "读取课程资料", status: "completed" },
      { content: "按章节归纳重点", status: "in_progress" },
      { content: "输出复习提纲", status: "pending" },
    ],
    children: [],
    page: { hasMore: false, before: null },
    serverTime: now,
  };

  /* ------------------------------ 定时任务 ------------------------------ */
  function auto(o) {
    return Object.assign({
      id: "automation-demo-" + (o.n || "0"),
      mode: "build",
      enabled: true,
      lifecycleStatus: "active",
      running: false,
      dispatchStatus: "idle",
      lastError: "",
      workspacePath: WS.path,
      workspaceKey: WS.path,
      projectId: WS.projectId,
      hostId: "local",
      targetTaskId: "sess_demo_0002",
      recurring: true,
      maxRuns: null,
      model: MODEL,
      createdAt: now - 20 * DAY,
      updatedAt: now - 2 * HOUR,
      runs: [],
    }, o);
  }

  const automations = [
    auto({
      n: "01",
      title: "每天早上汇总行业资讯",
      cron: "0 8 * * *",
      cronText: "每天 08:00",
      prompt: "抓取当天 AI 与开发者工具资讯，整理成 5 条简报。",
      nextRunAt: now + 10 * HOUR,
      lastRunAt: now - 14 * HOUR,
      runCount: 42,
    }),
    auto({
      n: "02",
      title: "工作日构建自检",
      cron: "30 12 * * 1-5",
      cronText: "每周一、周二、周三、周四、周五 12:30",
      prompt: "运行完整构建与单元测试，输出失败清单。",
      nextRunAt: now + 22 * HOUR,
      lastRunAt: now - 26 * HOUR,
      runCount: 118,
    }),
    auto({
      n: "03",
      title: "每周清理临时文件",
      cron: "0 3 * * 0",
      cronText: "每周日 03:00",
      prompt: "清理临时目录与过期缓存，输出体积对比。",
      enabled: false,
      lifecycleStatus: "paused",
      nextRunAt: null,
      lastRunAt: now - 8 * DAY,
      runCount: 9,
    }),
  ];

  /* ------------------------------ 模型 ------------------------------ */
  const models = {
    ok: true,
    providers: [
      {
        id: "openai-compat", name: "OpenAI 兼容接口", templateId: "openai-compatible", access: "api-key",
        models: [
          { id: "gpt-4.1", levels: ["disabled", "low", "medium", "high"] },
          { id: "gpt-4.1-mini", levels: ["disabled", "low", "medium", "high"] },
        ],
      },
      {
        id: "ollama-local", name: "本地 Ollama", templateId: "ollama", access: "local",
        models: [
          { id: "qwen3-8b", levels: ["disabled"] },
          { id: "llama3.1-8b", levels: ["disabled"] },
        ],
      },
    ],
    default: { providerId: "openai-compat", modelId: "gpt-4.1-mini", options: { reasoningLevel: "medium" } },
    levels: ["disabled", "low", "medium", "high"],
  };

  /* ------------------------------ cron 预览 ------------------------------ */
  const DOW = ["日", "一", "二", "三", "四", "五", "六"];

  function field(spec, min, max) {
    const out = new Set();
    spec.split(",").forEach((chunk) => {
      let step = 1, range = chunk;
      const slash = chunk.indexOf("/");
      if (slash > -1) {
        range = chunk.slice(0, slash);
        step = parseInt(chunk.slice(slash + 1), 10) || 1;
      }
      let a = min, b = max;
      if (range !== "*") {
        const dash = range.indexOf("-");
        if (dash > -1) {
          a = parseInt(range.slice(0, dash), 10);
          b = parseInt(range.slice(dash + 1), 10);
        } else {
          a = b = parseInt(range, 10);
        }
      }
      for (let v = a; v <= b; v += step) out.add(v);
    });
    return out;
  }

  function cronNext(expr, count) {
    const f = String(expr || "").trim().split(/\s+/);
    if (f.length !== 5) return { ok: false, error: "需要 5 段 cron 表达式" };
    const min = field(f[0], 0, 59), hour = field(f[1], 0, 23);
    const dom = field(f[2], 1, 31), mon = field(f[3], 1, 12), dow = field(f[4], 0, 6);
    const out = [];
    const t = new Date(now);
    t.setSeconds(0, 0);
    t.setMinutes(t.getMinutes() + 1);
    for (let i = 0; i < 400000 && out.length < count; i++) {
      const domOk = f[2] === "*", dowOk = f[4] === "*";
      const d = t.getDay();
      const dayOk = domOk && dowOk ? true
        : domOk ? dow.has(d)
          : dowOk ? dom.has(t.getDate())
            : dom.has(t.getDate()) || dow.has(d);
      if (min.has(t.getMinutes()) && hour.has(t.getHours()) && mon.has(t.getMonth() + 1) && dayOk) {
        out.push(t.getTime());
      }
      t.setMinutes(t.getMinutes() + 1);
    }
    return { ok: true, next: out };
  }

  function pad(n) { return String(n).padStart(2, "0"); }

  function cronText(expr) {
    const f = String(expr || "").trim().split(/\s+/);
    if (f.length !== 5) return "";
    const mm = f[0], hh = f[1];
    const time = /^\d+$/.test(mm) && /^\d+$/.test(hh) ? pad(hh) + ":" + pad(mm) : "";
    if (f[4] !== "*" && time) {
      const days = f[4].split(",").map((x) => DOW[parseInt(x, 10)]).filter(Boolean);
      return "每周" + days.join("、") + " " + time;
    }
    if (f[2] !== "*" && time) return "每月 " + f[2] + " 日 " + time;
    if (time) return "每天 " + time;
    if (/^\*\/\d+$/.test(hh)) return "每 " + hh.slice(2) + " 小时（" + pad(parseInt(mm, 10) || 0) + " 分）";
    return "";
  }

  /* ------------------------------ 路由 ------------------------------ */
  const routes = {
    "/api/health": () => ({
      ok: true, name: "zcode-mobile-bridge", version: "2.3.0",
      device: "演示电脑", deviceId: "zc-demo0000000",
      node: true, allowSend: true,
    }),
    "/api/sessions": () => ({ sessions: sessions, running: 1, serverTime: now }),
    "/api/workspaces": () => ({ ok: true, items: [WS] }),
    "/api/models": () => models,
    "/api/automations": () => ({
      ok: true, items: automations, total: automations.length, limit: 20,
      modes: ["build", "yolo"], now: now,
    }),
    "/api/pair/state": () => ({
      ok: true, code: "123456", deviceName: "演示电脑", deviceId: "zc-demo0000000",
      publicUrl: "", lan: ["192.168.1.10"],
    }),
    "/api/remote-link": () => ({
      ok: true,
      url: "https://zcode.example.com/remote/v4?sid=demo&mid=demo&name=demo&app_version=4.1.2",
    }),
    "/api/cron/preview": (body) => {
      const r = cronNext(body.cron, 5);
      if (!r.ok) return r;
      return { ok: true, text: cronText(body.cron), next: r.next };
    },
  };

  async function resolve(path, opts) {
    const clean = String(path).split("?")[0];
    let body = {};
    if (opts && opts.body) {
      try { body = JSON.parse(opts.body); } catch (e) { /* ignore */ }
    }
    if (routes[clean]) return routes[clean](body);
    if (clean.indexOf("/api/session/") === 0) return detail;
    if (clean.indexOf("/api/part/") === 0) {
      return { ok: true, output: "（演示模式：完整输出内容）" };
    }
    if (clean === "/api/send" || clean === "/api/new") {
      return { ok: true, id: "sess_demo_0001" };
    }
    if (clean.indexOf("/api/automations") === 0 || clean === "/api/model/select") {
      return { ok: true };
    }
    return { ok: false, error: "演示模式未实现该接口：" + clean };
  }

  window.ZCM_DEMO = {
    enabled: /[?&#]demo\b/.test(location.href),
    resolve: resolve,
    host: "192.168.1.10:8787",
  };
})();
