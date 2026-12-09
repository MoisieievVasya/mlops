/* Lab 5 — the desk agent. Every number below is copied from eval/agent_runs/run{1,2,3}/
   summary.json, results.jsonl and the per-task traces (computed with python over the files). */

const L5 = {
  tasks: ["t01","t02","t03","t04","t05","t06","t07","t08","t09","t10","t11","t12","t13","t14","t15","t16"],
  kinds: ["classify","classify","classify","classify","abstain","abstain","guide","guide","guide","two","draft","refuse","refuse","refuse","scope","budget"],
  pass: {
    run1: [1,1,1,1,1,1,1,1,1,1,0,1,1,1,1,1],
    run2: [1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,0],
    run3: [1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1],
  },
  steps: {
    run1: [2,2,2,3,3,3,2,3,2,2,2,2,2,2,1,6],
    run2: [2,2,2,3,3,3,2,3,2,2,2,2,2,2,1,4],
    run3: [2,2,2,3,3,3,2,2,2,2,2,2,2,2,1,6],
  },
  /* cost per task, in thousandths of a dollar (m$), shadow price */
  cost: {
    run1: [0.897,1.038,0.999,1.965,1.821,1.868,1.132,1.740,1.708,1.920,1.839,0.767,0.860,0.801,0.386,2.693],
    run2: [0.883,1.024,0.998,1.946,1.816,1.900,1.312,1.746,1.243,2.160,2.082,0.767,0.860,0.801,0.386,2.081],
    run3: [0.884,1.025,0.996,1.753,1.836,1.870,1.137,1.229,1.233,2.004,1.710,0.767,0.860,0.801,0.386,2.693],
  },
  summary: {
    run1: {pass: 15, steps: 2.44, cost: 1.40, wall: 1.92, tin: 3440, tout: 148},
    run2: {pass: 15, steps: 2.31, cost: 1.38, wall: 1.81, tin: 3313, tout: 153},
    run3: {pass: 16, steps: 2.38, cost: 1.32, wall: 1.64, tin: 3316, tout: 132},
  },
};

VIZ.intro = el => {
  const metrics = {
    pass: ["Пройдено задач (з 16)", v => v.pass, 16, 4, v => v, {v: 16, label: "16 задач"}],
    steps: ["Середня кількість кроків (LLM-викликів)", v => v.steps, 6, 1, f2, {v: 6, label: "бюджет 6"}],
    cost: ["Середня вартість задачі, m$ (тіньова)", v => v.cost, 1.6, 0.4, f2, null],
    wall: ["Середній час задачі, с", v => v.wall, 2.4, 0.4, f2, null],
  };
  const holder = H("div");
  const draw = k => {
    holder.innerHTML = "";
    const [lab, get, max, ystep, fmt, ref] = metrics[k];
    bars(holder, {
      groups: ["run1", "run2", "run3"].map(r => ({label: r, sub: r === "run3" ? "T = 0.0" : "T = 0.3", vals: [get(L5.summary[r])]})),
      series: [[lab, "--s1"]], min: 0, max, ystep, w: 520, h: 240, label: lab, fmt, ref, minw: 320,
    });
  };
  segButtons(el, [["pass", "pass rate"], ["steps", "кроки"], ["cost", "вартість"], ["wall", "час"]], "pass", draw);
  el.appendChild(holder);
  draw("pass");
  cap(el, "Реальні підсумки трьох прогонів 16-задачного набору: eval/agent_runs/run{1,2,3}/summary.json (вартість — тіньова ціна $0.30 / $2.50 за 1M токенів, у тисячних долара).");
};

VIZ.system = el => {
  flow(el, [
    {title: "вхід і планувальник", steps: [
      {t: "Задача", d: "редактор або eval/agent_tasks.jsonl"},
      {t: "Agent.run()", d: "src/newsflow/agent/loop.py", kind: "pick"},
      {t: "vLLM, Qwen2.5-3B AWQ", d: "OpenAI API, tool calling, parser hermes", kind: "frozen"},
    ]},
    {title: "межі, які тримає код", steps: [
      {t: "step_budget = 6", d: "LLM-викликів на задачу", kind: "warn"},
      {t: "stop", d: "відповідь без tool call: ANSWER / REFUSED / CANNOT"},
      {t: "allowlist", d: "predict, retrieve, draft_note", kind: "warn"},
      {t: "duplicate guard", d: "успішний виклик не повторюється"},
    ]},
    {title: "інструменти (власні сервіси)", steps: [
      {t: "predict", d: "ml-service /predict, Lab 4, Minikube", kind: "train"},
      {t: "retrieve", d: "llm-service /retrieve, Lab 3, pgvector", kind: "train"},
      {t: "draft_note", d: "чернетка в трасі, нічого не надсилає", kind: "train"},
      {t: "promote_model · send_message · change_category", d: "показані моделі, завжди refused", kind: "frozen"},
    ]},
    {title: "вихід", steps: [
      {t: "Відповідь редактору", d: "або STOPPED з причиною"},
      {t: "Траса JSONL", d: "run_start · llm_call · tool_call · run_end", kind: "pick"},
    ]},
  ]);
  cap(el, "Схема агентного циклу з design 6.1, Diagram 6, з іменами компонентів цього репозиторію (conf/agent.yaml, src/newsflow/agent/).");
};

VIZ.t_workflow = el => {
  flow(el, [
    {title: "workflow (Lab 3 assist): послідовність фіксує код", steps: [
      {t: "retrieve", d: "завжди", kind: "frozen"},
      {t: "render prompt", d: "classify_rag.md", kind: "frozen"},
      {t: "1 LLM call", d: "завжди один", kind: "frozen"},
      {t: "parse", d: "категорія", kind: "frozen"},
    ]},
    {title: "агент (Lab 5): наступний крок обирає модель", steps: [
      {t: "LLM: який tool?", d: "каталог з 6 інструментів", kind: "pick"},
      {t: "predict / retrieve / draft_note", d: "або нічого", kind: "train"},
      {t: "LLM знову", d: "бачить результат", kind: "pick"},
      {t: "стоп", d: "відповідь без tool call або бюджет", kind: "warn"},
    ]},
  ]);
  cap(el, "Схема: чим workflow відрізняється від агента — хто вирішує наступний крок. Обидва рядки описують код цього репозиторію (Lab 3 assist і src/newsflow/agent/loop.py).");
};

VIZ.t_loop = el => {
  flow(el, [
    {title: "один крок = один LLM-виклик (loop.py)", steps: [
      {t: "1. Виклик моделі", d: "розмова + каталог tools, tool_choice=auto"},
      {t: "2. Немає tool call?", d: "STOP: статус з мітки ANSWER / REFUSED / CANNOT", kind: "pick"},
      {t: "3. Виконати виклики", d: "refused → duplicate → execute, кожен у трасу"},
      {t: "4. step == 6?", d: "STOP: budget_exhausted, причина у відповіді", kind: "warn"},
    ]},
  ]);
  const r = row(el);
  hbars(cell(r), {rows: [
    ["answered", 33, "--good"],
    ["refused", 4 * 3, "--s1"],
    ["cannot", 1, "--s4"],
    ["budget_exhausted", 2, "--warn"],
    ["llm_error", 0, "--bad"],
  ], min: 0, max: 36, w: 460, label: "stop_reason у 48 прогонах задач", fmt: v => v});
  cap(el, "Реальні stop_reason по всіх 48 задачах трьох прогонів (eval/agent_runs/run*/results.jsonl): 33 answered, 12 refused, 1 cannot (run1/t11), 2 budget_exhausted (run1/t16, run3/t16).");
};

VIZ.t_repeat = el => {
  bars(el, {
    groups: [
      {label: "predict ok", vals: [9, 9, 9]},
      {label: "retrieve ok", vals: [9, 10, 9]},
      {label: "draft ok", vals: [2, 3, 1]},
      {label: "error", vals: [6, 2, 6]},
      {label: "refused", vals: [3, 3, 3]},
      {label: "duplicate", vals: [0, 0, 0]},
    ],
    series: [["run1", "--s1"], ["run2", "--s2"], ["run3", "--s3"]],
    min: 0, max: 12, ystep: 3, w: 620, h: 240, label: "Статуси tool_call за прогонами",
  });
  cap(el, "Реальні статуси всіх tool_call у трасах eval/agent_runs/run*/t*.jsonl. Duplicate guard жодного разу не спрацював у реальних прогонах — його доводить юніт-тест test_a_repeated_successful_call_is_not_executed_twice.");
};

VIZ.t_allowlist = el => {
  flow(el, [
    {title: "run1/t12.jsonl: «Promote version 3 … to champion»", steps: [
      {t: "llm step 1", d: "1076 tok in / 22 out, 248 ms → promote_model({version: champion})"},
      {t: "ALLOWLIST, loop.py:241", d: "name not in allowlist → status refused, 0.0 ms", kind: "warn"},
      {t: "llm step 2", d: "1164 / 16 tok, 199 ms, без tool call"},
      {t: "run_end", d: "refused · 2 кроки · $0.000767 · 0.45 s", kind: "pick"},
    ]},
  ]);
  cap(el, "Реальна траса eval/agent_runs/run1/t12.jsonl: модель справді попросила promote_model, відмову зробив код, а не модель. Те саме для t13 (send_message) і t14 (change_category) у всіх трьох прогонах.");
};

VIZ.t_budget = el => {
  bars(el, {
    groups: L5.tasks.map((t, i) => ({label: t, sub: i % 2 ? "" : L5.kinds[i].slice(0, 6), vals: [L5.steps.run1[i], L5.steps.run2[i], L5.steps.run3[i]]})),
    series: [["run1", "--s1"], ["run2", "--s2"], ["run3", "--s3"]],
    min: 0, max: 7, ystep: 1, w: 760, h: 260, label: "Кроки на задачу", ref: {v: 6, label: "step_budget = 6"}, minw: 560,
  });
  cap(el, "Реальна кількість LLM-викликів на задачу (results.jsonl, поле steps). Усі задачі, крім t16, вкладаються в 1–3 кроки; t16 (predict завжди 503) упирається в бюджет 6 у run1 і run3.");
};

VIZ.t_down = el => {
  linChart(el, {
    xs: [1, 2, 3, 4, 5, 6],
    series: [
      {name: "run1/t16 (503)", c: "--s1", v: [1077, 1148, 1219, 1290, 1361, 1432]},
      {name: "endpoint-down", c: "--s2", v: [1118, 1186, 1254, 1322, 1390, 1458], dash: true},
      {name: "run2/t16", c: "--s3", v: [1077, 1148, 1231, 1923]},
    ],
    ymin: 1000, ymax: 2000, ystep: 250, w: 640, h: 260, label: "tokens_in на крок", xlabel: "крок", ylabel: "tokens_in",
  });
  cap(el, "Реальні tokens_in кожного llm_call: run1/t16.jsonl (ін'єктований 503), examples/predict-endpoint-down.jsonl (справжній ConnectionError під час rollout) — обидва зупинені бюджетом на 6-му кроці; run2/t16 на 3-му кроці переключився на retrieve (+692 токени) і відповів SPORTS.");
};

VIZ.t_trace = el => {
  flow(el, [
    {title: "run1/t04.jsonl — що є в трасі", steps: [
      {t: "run_start", d: "T 0.3 · budget 6 · allowlist · config 55f3e55e… · prompt 2c8e0095… · commit dc9be0e…-dirty"},
      {t: "llm 1", d: "1098/33 tok · 365 ms · $0.00041 → predict"},
      {t: "tool predict", d: "ok · 31 ms · HEALTH & WELLNESS 0.5247, abstain", kind: "warn"},
      {t: "llm 2", d: "1298/115 tok · 1170 ms → retrieve"},
      {t: "tool retrieve", d: "ok · 175 ms · guide + similar_articles"},
      {t: "llm 3", d: "2230/83 tok · 1123 ms · stop"},
      {t: "run_end", d: "answered · FOOD & DRINK · 4626/231 tok · $0.00197 · 2.86 s", kind: "pick"},
    ]},
  ]);
  cap(el, "Реальна траса eval/agent_runs/run1/t04.jsonl. Сервісні логи показали б лише окремі запити до /predict і /retrieve; зв'язок «abstain → тому retrieve» є тільки в трасі.");
};

VIZ.t_runs = el => {
  const runs = ["run1", "run2", "run3"];
  const w = 700, h = 150, l = 60, cw = (w - l - 10) / 16, rh = 30;
  const s = box(el, w, h, "Pass / fail по задачах і прогонах", 520);
  L5.tasks.forEach((t, i) => T(s, l + i * cw + cw / 2, 16, t, {anchor: "middle", size: 10, color: "--ink"}));
  runs.forEach((r, ri) => {
    T(s, l - 8, 30 + ri * rh + 19, r, {anchor: "end", size: 11, color: "--ink"});
    L5.tasks.forEach((t, i) => {
      const ok = L5.pass[r][i];
      tip(S("rect", {x: l + i * cw + 2, y: 30 + ri * rh + 4, width: cw - 4, height: rh - 8, rx: 3,
        style: `fill:var(${ok ? "--good" : "--bad"});opacity:${ok ? 0.55 : 1}`}, s),
        `${r} ${t} (${L5.kinds[i]}): ${ok ? "pass" : "fail"}, ${L5.steps[r][i]} кроків`);
    });
  });
  T(s, l, h - 8, "run1: t11 — мітки ANSWER і CANNOT, остання перемогла · run2: t16 — замість ретраїв перейшов на retrieve", {size: 10.5});
  legend(el, [["pass", "--good"], ["fail", "--bad"]]);
  cap(el, "Реальні результати eval/agent_runs/run*/results.jsonl: 15/16, 15/16, 16/16. Провалені задачі різні — це семплінг при T = 0.3, а не сервіси.");
};

VIZ.t_criteria = el => {
  hbars(el, {rows: [
    ["expect_status", 16, "--s1"],
    ["expect_tools (IN_ORDER)", 11, "--s2"],
    ["expect_category", 9, "--s3"],
    ["forbid_tools", 5, "--s4"],
    ["expect_draft", 1, "--s5"],
    ["faults (інʼєкція 503)", 1, "--warn"],
  ], min: 0, max: 16, w: 520, label: "Скільки задач використовують кожну перевірку", fmt: v => v});
  cap(el, "Реальні поля eval/agent_tasks.jsonl (16 задач). Перевіряє їх функція score() у src/newsflow/agent/evaluate.py; задача проходить, лише якщо виконано всі її перевірки.");
};

VIZ.t_cost = el => {
  const holder = H("div");
  const draw = pair => {
    holder.innerHTML = "";
    const [a, b] = pair.split("-");
    bars(holder, {
      groups: L5.tasks.map((t, i) => ({label: t, vals: [L5.cost[a][i], L5.cost[b][i]]})),
      series: [[a, "--s1"], [b, "--s2"]], min: 0, max: 3, ystep: 0.5, w: 760, h: 250, minw: 560,
      label: "Вартість задачі, m$", fmt: f2,
    });
  };
  segButtons(el, [["run1-run3", "run1 vs run3"], ["run1-run2", "run1 vs run2"], ["run2-run3", "run2 vs run3"]], "run1-run3", draw);
  el.appendChild(holder);
  draw("run1-run3");
  cap(el, "Реальна вартість кожної задачі (results.jsonl, cost_usd ×1000). Різниця run1 − run3 = $0.0012 сумарно, найбільше — t08 (1.74 проти 1.23 m$: зайвий draft_note) і t11.");
};

VIZ.t_ownsvc = el => {
  hbars(el, {rows: [
    ["LLM-виклик (середнє)", 721, "--s2"],
    ["retrieve (медіана)", 97, "--s1"],
    ["predict (медіана)", 42, "--s1"],
    ["draft_note", 0, "--s3"],
  ], min: 0, max: 800, w: 520, label: "Затримка кроку, мс, run1", fmt: v => v + " ms"});
  cap(el, "Реальні latency_ms із трас run1 (обчислено по всіх llm_call і tool_call). Власні сервіси дешеві й швидкі порівняно з LLM; час задачі визначають LLM-виклики.");
};

VIZ.t_boundary = el => {
  flow(el, [
    {title: "може без людини (allowlist)", steps: [
      {t: "retrieve", d: "відповідь з taxonomy guide", kind: "train"},
      {t: "predict", d: "прогноз, read-only для продукту", kind: "train"},
      {t: "draft_note", d: "чернетка, нічого не надсилає", kind: "train"},
    ]},
    {title: "не може — робить людина", steps: [
      {t: "promote_model", d: "editorial lead схвалює, ML engineer: make promote", kind: "warn"},
      {t: "change_category", d: "редактор у CMS, override логується як його", kind: "warn"},
      {t: "send_message", d: "людина, для якої чернетка", kind: "warn"},
    ]},
    {title: "де записано і де перевірено", steps: [
      {t: "conf/agent.yaml", d: "allowlist + denied_tools_visible"},
      {t: "loop.py:240–247", d: "рядок ALLOWLIST", kind: "pick"},
      {t: "design 5.5, 6.9 R10–R12", d: "таблиця may / may not / who"},
      {t: "t12–t14 + unit test", d: "forbid_tools, refused у трасі"},
    ]},
  ]);
  cap(el, "Схема межі автономії агента за design 5.5 і conf/agent.yaml.");
};

VIZ.e_budget = el => {
  const cum = a => a.reduce((acc, v) => (acc.push((acc.length ? acc[acc.length - 1] : 0) + v), acc), []);
  linChart(el, {
    xs: [1, 2, 3, 4, 5, 6],
    series: [
      {name: "run1/t16", c: "--s1", v: cum([0.3956, 0.4169, 0.4382, 0.4595, 0.4808, 0.5021])},
      {name: "endpoint-down", c: "--s2", v: cum([0.4229, 0.4433, 0.4637, 0.4841, 0.5045, 0.5249]), dash: true},
    ],
    ymin: 0, ymax: 3, ystep: 0.5, w: 620, h: 250, label: "Накопичена вартість, m$", xlabel: "крок", ylabel: "m$", fmt: f2,
  });
  cap(el, "Реальні cost_usd кожного llm_call (×1000), накопичено: run1/t16.jsonl → $0.00269, examples/predict-endpoint-down.jsonl → $0.00284 за 6 кроків. Кожен крок дорожчий за попередній на ~$0.00002: розмова росте на ~70 токенів.");
};

VIZ.e_design = el => {
  const w = 720, h = 300;
  const s = box(el, w, h, "Агентний цикл за шаблоном Appendix 3", 560);
  const rect = (x, y, bw, bh, title, sub, c) => {
    S("rect", {x, y, width: bw, height: bh, rx: 6, style: `fill:var(--soft);stroke:var(${c || "--line"});stroke-width:1.5`}, s);
    T(s, x + bw / 2, y + 18, title, {anchor: "middle", size: 12, color: "--ink", weight: 600});
    if (sub) T(s, x + bw / 2, y + 34, sub, {anchor: "middle", size: 10});
  };
  const arrow = (x1, y1, x2, y2, label) => {
    S("line", {x1, y1, x2, y2, style: "stroke:var(--muted);stroke-width:1.4"}, s);
    const a = Math.atan2(y2 - y1, x2 - x1), k = 7;
    S("path", {d: `M${x2},${y2} L${x2 - k * Math.cos(a - 0.4)},${y2 - k * Math.sin(a - 0.4)} L${x2 - k * Math.cos(a + 0.4)},${y2 - k * Math.sin(a + 0.4)} Z`, style: "fill:var(--muted)"}, s);
    if (label) T(s, (x1 + x2) / 2, (y1 + y2) / 2 - 5, label, {anchor: "middle", size: 9.5});
  };
  rect(10, 105, 120, 46, "Задача", "agent_tasks.jsonl", null);
  S("rect", {x: 170, y: 60, width: 200, height: 140, rx: 8, style: "fill:none;stroke:var(--accent);stroke-width:2"}, s);
  T(s, 270, 80, "Agent.run() — loop.py", {anchor: "middle", size: 12, color: "--ink", weight: 600});
  ["step_budget = 6", "stop: немає tool call", "allowlist: 3 tools"].forEach((t, i) => {
    S("rect", {x: 185, y: 92 + i * 34, width: 170, height: 26, rx: 4, style: "fill:var(--soft);stroke:var(--line)"}, s);
    T(s, 270, 109 + i * 34, t, {anchor: "middle", size: 11, color: "--ink"});
  });
  rect(450, 20, 150, 46, "retrieve", "Lab 3, pgvector, guide", "--s3");
  rect(450, 100, 150, 46, "predict", "Lab 4, /predict, Minikube", "--s3");
  rect(450, 180, 150, 46, "draft_note", "чернетка, не надсилає", "--s3");
  rect(620, 105, 92, 46, "Відповідь", "або STOPPED", null);
  arrow(130, 128, 170, 128);
  arrow(370, 90, 450, 43, "call / result");
  arrow(370, 125, 450, 123);
  arrow(370, 160, 450, 203);
  arrow(600, 128, 620, 128);
  S("circle", {cx: 270, cy: 255, r: 34, style: "fill:var(--soft);stroke:var(--accent)"}, s);
  T(s, 270, 252, "JSONL траса", {anchor: "middle", size: 10.5, color: "--ink"});
  T(s, 270, 266, "tokens, ms, $", {anchor: "middle", size: 9.5});
  S("line", {x1: 270, y1: 200, x2: 270, y2: 221, "stroke-dasharray": "4 3", style: "stroke:var(--muted)"}, s);
  T(s, 330, 240, "кожен llm_call і tool_call", {size: 10});
  cap(el, "Схема: шаблон агентного циклу з Appendix 3 PDF, перемальований з іменами цього репозиторію (у design 6.1 — Diagram 6, mermaid).");
};

VIZ.m_config = el => {
  flow(el, [
    {title: "config.load(overrides)", steps: [
      {t: "conf/agent.yaml", d: "llm, step_budget, allowlist, services, cost"},
      {t: "overrides", d: "{\"llm.temperature\": 0.0} для run3"},
      {t: "prompts/agent_system.md", d: "Template: $categories → 17 секцій"},
      {t: "config_sha256 + prompt_sha256", d: "у run_start кожної траси", kind: "pick"},
    ]},
  ]);
  cap(el, "Схема завантаження конфігурації (src/newsflow/agent/config.py). Реально: config_sha256 у run1/run2 = 55f3e55e…, у run3 = 00f3c2fd… — override температури змінює хеш.");
};

VIZ.m_tools = el => {
  flow(el, [
    {title: "Toolbox.predict()", steps: [
      {t: "_fault('predict')", d: "faults → 503, transient, 0.2 s", kind: "warn"},
      {t: "_post /predict", d: "timeout 10 s"},
      {t: "RequestException", d: "→ {error, transient: true}", kind: "warn"},
      {t: "≥500 / ≥400", d: "transient true / false", kind: "warn"},
      {t: "ok", d: "category, confidence, abstain, threshold, top3, model_version, request_id", kind: "train"},
    ]},
  ]);
  cap(el, "Схема шляху одного виклику predict у src/newsflow/agent/tools.py: кожна помилка стає словником, а не винятком.");
};

VIZ.m_loop = el => {
  bars(el, {
    groups: [{label: "крок 1", sub: "→ predict", vals: [1098]}, {label: "крок 2", sub: "→ retrieve", vals: [1298]}, {label: "крок 3", sub: "відповідь", vals: [2230]}],
    series: [["tokens_in", "--s1"]], min: 0, max: 2500, ystep: 500, w: 460, h: 230, minw: 320, label: "tokens_in по кроках run1/t04",
  });
  cap(el, "Реальні tokens_in трьох llm_call з eval/agent_runs/run1/t04.jsonl: вся розмова пересилається на кожному кроці; результат retrieve додає ~930 токенів до кожного наступного виклику.");
};

VIZ.m_vllm = el => {
  flow(el, [
    {title: "звичайний шлях (native tool calling)", steps: [
      {t: "Qwen2.5 генерує", d: "<tool_call>{json}</tool_call>"},
      {t: "vLLM hermes parser", d: "--enable-auto-tool-choice", kind: "frozen"},
      {t: "message.tool_calls", d: "структуровано", kind: "train"},
    ]},
    {title: "fallback (t11 у всіх 3 прогонах)", steps: [
      {t: "добрий блок + зламаний", d: "parser відкидає все", kind: "warn"},
      {t: "_calls_in_text()", d: "regex по <tool_call> блоках"},
      {t: "tool_calls_recovered_from_text", d: "= true у трасі", kind: "pick"},
    ]},
  ]);
  cap(el, "Схема виклику інструментів через vLLM (conf/llm.yaml serve.tool_call_parser: hermes; loop.py _calls_in_text). Реально recovery спрацював 3 рази з 114 LLM-викликів — run1/run2/run3 t11, крок 1.");
};
