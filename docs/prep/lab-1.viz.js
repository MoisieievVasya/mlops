VIZ.intro = el => {
  flow(el, [
    {title: "п'ять кроків умови → артефакти тегу lab-1", steps: [
      {t: "1 · use case + дані", d: "варіант 1, чеклист §5.2"}, {t: "2 · design.md", d: "розділи 1–7.4, 931 рядок", kind: "train"},
      {t: "3 · три діаграми", d: "Mermaid у §6.1", kind: "train"}, {t: "4 · репозиторій", d: "uv, make, pre-commit, CI"},
      {t: "5 · тег lab-1", d: "661771b", kind: "pick"}]},
    {title: "що знімає бали (з PDF)", steps: [
      {t: "рядок NFR без числа", d: "неповний розділ", kind: "warn"}, {t: "діаграма ≠ §6.2", d: "«inconsistent»", kind: "warn"},
      {t: "worked example як є", d: "0 за діаграми", kind: "warn"}, {t: "план компенсації", d: "= виконаний пункт", kind: "pick"}]},
  ]);
  bars(el, {groups: [{label: "editor touches", sub: "на 100 статей", vals: [100, 40]}],
    series: [["сьогодні", "--s2"], ["ціль §3.1", "--s1"]], max: 100, ystep: 20, w: 420, h: 220, label: "Бізнес-ціль", fmt: v => v.toFixed(0)});
  cap(el, "Схема кроків умови; числа бізнес-цілі з docs/design.md §3.1 (100 дотиків сьогодні → ≤ 40 на 100 статей).");
};

VIZ.sysmap = el => {
  flow(el, [
    {title: "data flow на семи шарах (§6.1, Diagram 2)", steps: [
      {t: "1 ingestion", d: "Airflow ingest_month, місяць"}, {t: "MARK 1", d: "DVC version point", kind: "pick"},
      {t: "2 preprocessing", d: "42 → 17, без link"}, {t: "MARK 2", d: "quality gate", kind: "warn"},
      {t: "3 Feast", d: "offline | online", kind: "frozen"}, {t: "MARK 3", d: "шляхи розходяться", kind: "pick"}]},
    {title: "training path і serving path", steps: [
      {t: "offline Parquet", d: "as-of join", kind: "frozen"}, {t: "4 training", d: "12 rolling-origin фолдів", kind: "train"},
      {t: "5 MLflow", d: "@champion, rollback 10 хв"}, {t: "6 inference", d: "FastAPI p95 300 ms + batch"},
      {t: "7 monitoring", d: "M1–M13", kind: "warn"}, {t: "↺ retrain", d: "M8 на 5 % аудиті", kind: "train"}]},
    {title: "контекст (Diagram 1)", steps: [
      {t: "архів · CMS · Editorial Desk", d: "дані і мітки"}, {t: "newsflow", d: "одна коробка", kind: "pick"},
      {t: "Feed Placement · черга · dashboard", d: "споживачі"}, {t: "ML engineer · editorial lead", d: "алерти, recall-таблиця", kind: "warn"}]},
  ]);
  cap(el, "Схема за docs/design.md §6.1 (тег lab-1). Синя рамка — три обов'язкові позначки і система, пунктир — сховище ознак, зелена — те, що тренується.");
};

VIZ.t_prod = el => {
  flow(el, [
    {title: "research: результат — число у звіті", steps: [
      {t: "дані дано", d: "один раз"}, {t: "модель"}, {t: "метрика", d: "мітки є завжди"}, {t: "звіт", kind: "frozen"}]},
    {title: "production: результат — рішення для іншого сервісу", steps: [
      {t: "дані надходять", d: "місяць за місяцем"}, {t: "quality gate", d: "MARK 2", kind: "warn"},
      {t: "модель за alias", d: "rollback ≤ 10 хв", kind: "train"}, {t: "контракт", d: "p95 300 ms · 99.5 %", kind: "pick"},
      {t: "моніторинг", d: "~45 % мають мітку", kind: "warn"}]},
  ]);
  cap(el, "Схема. Числа з docs/design.md §4.2 і §6.8: три вимоги production, яких немає в research, і де кожна живе в дизайні.");
};

VIZ.t_ilities = el => {
  bars(el, {groups: [{label: "середнє", sub: "2 000/день", vals: [0.023]}, {label: "burst", sub: "синхр. фіду", vals: [10]},
    {label: "1 репліка", sub: "припущення", vals: [50]}, {label: "2 репліки", vals: [100]}],
    series: [["req/s", "--s1"]], max: 100, ystep: 20, w: 560, h: 240, label: "Запас пропускної здатності", fmt: v => v < 1 ? v.toFixed(3) : v.toFixed(0), ref: {v: 10, label: "burst 10 req/s"}});
  cap(el, "Числа з docs/design.md §6.3: 50 req/s на репліку — явне припущення, яке Lab 4 мала виміряти. Навіть після падіння однієї репліки запас над burst п'ятикратний.");
};

VIZ.t_conflict = el => {
  bars(el, {groups: [{label: "baseline", sub: "етапи без запасу", vals: [100]}, {label: "baseline + кандидат", sub: "≈120 ms, припущення", vals: [220]},
    {label: "LLM zero-shot (A1)", sub: "нижня межа 1–3 s", vals: [1000]}],
    series: [["p95, ms", "--s2"]], max: 1000, ystep: 200, w: 560, h: 250, label: "Latency проти бюджету", fmt: v => v.toFixed(0), ref: {v: 300, label: "бюджет p95 300 ms"}});
  cap(el, "Числа з docs/design.md §6.3 і §7.1 A1 (оцінки дизайну, не виміри). Кандидат вміщається в зарезервований запас; zero-shot LLM на весь трафік — ні, тому він лише асистент Lab 3.");
};

VIZ.t_crisp = el => {
  flow(el, [
    {title: "CRISP-DM → лаби курсу", steps: [
      {t: "Business Underst.", d: "Lab 1 · §1–4", kind: "pick"}, {t: "Data Underst.", d: "Lab 1 · §5.2", kind: "pick"},
      {t: "Data Preparation", d: "Lab 2"}, {t: "Modeling", d: "Lab 2 · Lab 3", kind: "train"},
      {t: "Evaluation", d: "Lab 2 · Lab 3"}, {t: "Deployment", d: "Lab 4"}]},
    {title: "чого в CRISP-DM немає", steps: [
      {t: "моніторинг", d: "шар 7, §6.6 — Lab 4", kind: "warn"}, {t: "retrain loop", d: "M8 → шар 4", kind: "warn"},
      {t: "агент над артефактами", d: "Lab 5", kind: "warn"}]},
  ]);
  cap(el, "Схема за docs/defense-notes.md (Q4). Синє — що покриває Lab 1.");
};

VIZ.t_optsat = el => {
  flow(el, [
    {title: "бізнес §3.1", steps: [{t: "auto-accept / touches", d: "≤ 40 на 100", kind: "pick"}, {t: "corrections", d: "≤ 3.0 на 100"}, {t: "час до розміщення", d: "≤ 5 хв"}]},
    {title: "модель §3.2", steps: [{t: "macro-F1", d: "≥ 0.70", kind: "pick"}, {t: "recall кожної", d: "≥ 0.45"}, {t: "ECE", d: "≤ 0.05"}, {t: "auto-accept", d: "≥ 0.60"}]},
    {title: "система §3.3 — усе satisficing", steps: [{t: "p95", d: "≤ 300 ms"}, {t: "доступність", d: "99.5 %"}, {t: "вік моделі", d: "≤ 35 днів"}]},
  ]);
  bars(el, {groups: [{label: "macro-F1", vals: [0.70, 0.4605]}, {label: "worst recall", sub: "HOME & LIVING", vals: [0.45, 0.0]}, {label: "ECE", vals: [0.05, 0.0414]}],
    series: [["поріг дизайну", "--s3"], ["Lab 2 hold-out", "--s1"]], max: 0.8, ystep: 0.2, w: 520, h: 230, label: "Пороги проти виміру", fmt: f2});
  cap(el, "Синя рамка — optimizing, решта — satisficing. Реальні числа Lab 2 з docs/design.md §7.2: ECE пройшов, recall floor — ні, тому модель не можна промоутити.");
};

VIZ.t_divergence = el => {
  flow(el, [
    {title: "Q6: бізнес ↑, macro-F1 рівний — діагноз", steps: [
      {t: "M7 auto-accept ↑", d: "симптом в обох", kind: "warn"}, {t: "tau у лозі змінився?", d: "так → (a) поріг"},
      {t: "M5 PSI > 0.20?", d: "так → (b) мікс трафіку"}, {t: "M6 ↑", d: "підтверджує (b)", kind: "pick"}]},
    {title: "Q7: offline ↑, бізнес ↓ — що мало зловити (§5.4)", steps: [
      {t: "1 offline gate", d: "+0.03, −0.05 recall, ECE, p95"}, {t: "2 shadow 14 днів", d: "живий трафік + аудит", kind: "pick"},
      {t: "3 alias + lead", d: "recall-таблиця"}, {t: "4 watch 7 днів", d: "авто-rollback", kind: "warn"}]},
  ]);
  cap(el, "Схема за docs/design.md §5.4 і §6.6 (тег lab-1). Причину «виграш на хвості, втрата на POLITICS» офлайн gate не бачить за побудовою — її бачить shadow.");
};

VIZ.t_split = el => {
  const rw = row(el), a = cell(rw), b = cell(rw);
  bars(a, {groups: [{label: "до 2018-05", sub: "≈ типово", vals: [2500]}, {label: "2018-05", vals: [1411]}, {label: "2018-06", vals: [143]}, {label: "далі", sub: "≈ на місяць", vals: [160]}],
    series: [["статей на місяць", "--s2"]], max: 3000, ystep: 500, w: 420, h: 240, label: "Злам обсягу архіву", fmt: v => v.toFixed(0)});
  cap(a, "Реальні обсяги, виміряні в Lab 2 (docs/design.md §5.2). Lab 1 припускала рівні ≈ 1 600 на місяць.");
  bars(b, {groups: [{label: "Lab 1 план", sub: "2022-01…09", vals: [14000]}, {label: "Lab 1 факт", sub: "той самий період", vals: [1398]}, {label: "Lab 2", sub: "2018-01…2022-09", vals: [17257]}],
    series: [["статей у hold-out", "--s1"]], max: 18000, ystep: 3000, w: 420, h: 240, label: "Розмір hold-out", fmt: v => v.toFixed(0)});
  cap(b, "Реальні числа з docs/design.md §5.4 і §7.2: спліт Lab 1 дав би 1 398 статей замість ≈ 14k, тому межі перенесли.");
};

VIZ.t_labels = el => {
  hbars(el, {rows: [["abstained, ~15 хв", 40, "--s1"], ["виправлені, ~2 дні", 3, "--s3"], ["аудит, 1 роб. день", 5, "--good"], ["ніколи", 52, "--bad"]],
    min: 0, max: 60, w: 560, label: "Частки статей за затримкою мітки", fmt: v => v + " %"});
  cap(el, "Числа з docs/design.md §5.2: 40 і 3 % — припущення, 5 % — за дизайном, 52 % — залишок. Незміщений лише зелений рядок, тому M8/M9 рахуються тільки на ньому.");
};

VIZ.t_stale = el => {
  flow(el, [
    {title: "три дні, та сама партиція — що бачить кожен сигнал", steps: [
      {t: "exit code", d: "3 зелені запуски", kind: "warn"}, {t: "row count", d: "та сама кількість", kind: "warn"},
      {t: "content hash", d: "= вчорашньому → M3 page", kind: "pick"}]},
    {title: "що тихо ламається без M3", steps: [
      {t: "M5 PSI", d: "«дрейфу немає»"}, {t: "M8 macro-F1", d: "на старих даних"}, {t: "retrain", d: "на тому ж місяці"},
      {t: "M12 вік моделі", d: "спрацює через тижні", kind: "warn"}]},
  ]);
  cap(el, "Схема за docs/design.md §6.6 (M3: щодня 09:00, немає нових рядків або хеш партиції дорівнює вчорашньому, page).");
};

VIZ.t_contract = el => {
  flow(el, [
    {title: "що обіцяє контракт §6.8", steps: [
      {t: "100 % статей", d: "миттєва відповідь"}, {t: "confidence ≥ τ", d: "auto-accept", kind: "pick"},
      {t: "confidence < τ", d: "abstain → черга", kind: "warn"}, {t: "сервіс + черга", d: "= повнота", kind: "train"}]},
  ]);
  bars(el, {groups: [{label: "auto-accept", vals: [60, 68.8]}, {label: "abstain", vals: [40, 31.2]}],
    series: [["дизайн §3.2", "--s3"], ["Lab 2, τ = 0.6", "--s1"]], max: 80, ystep: 20, w: 460, h: 220, label: "Частка abstain", fmt: v => v.toFixed(1) + "%"});
  cap(el, "Дизайн: ціль auto-accept ≥ 60 %. Реальне значення Lab 2 — 68.8 % при τ = 0.6 (docs/design.md §7.2); abstain = 100 − 68.8.");
};

VIZ.t_lifecycle = el => {
  flow(el, [
    {title: "від проблеми до моделі", steps: [
      {t: "проблема", d: "design.md", kind: "pick"}, {t: "дані", d: ".dvc + MinIO"}, {t: "перевірка", d: "запис gate"},
      {t: "ознаки", d: "Feast + taxonomy.yaml"}, {t: "експеримент", d: "MLflow run", kind: "train"}, {t: "вибір", d: "§7.2 фолди"}]},
    {title: "від реєстру до списання", steps: [
      {t: "реєстрація", d: "commit + data version"}, {t: "промоушен", d: "@champion + lead", kind: "pick"}, {t: "serving", d: "образ з commit"},
      {t: "спостереження", d: "serving log + Evidently"}, {t: "retrain", d: "M8", kind: "train"}, {t: "списання", d: "стара ціль alias", kind: "frozen"}]},
  ]);
  cap(el, "Схема за docs/defense-notes.md (Q12). У Lab 1 існує лише перший артефакт; решту додають Labs 2–4.");
};

VIZ.t_formats = el => {
  flow(el, [
    {title: "формат на кожному шарі", steps: [
      {t: "raw", d: "JSONL.gz як прийшло, DVC", kind: "frozen"}, {t: "clean", d: "Parquet по місяцях"},
      {t: "features offline", d: "Parquet, as-of join", kind: "train"}, {t: "features online", d: "PostgreSQL, 25 ms", kind: "pick"}]},
    {title: "відкинуто", steps: [{t: "CSV", d: "коми, лапки, переноси в заголовках", kind: "warn"}, {t: "Parquet online", d: "немає точкового lookup", kind: "warn"}]},
  ]);
  cap(el, "Схема за docs/defense-notes.md (Q13) і бюджетом Feast lookup 25 ms з docs/design.md §6.3.");
};

VIZ.t_versioning = el => {
  flow(el, [
    {title: "DVC (remote на MinIO)", steps: [{t: "raw JSONL"}, {t: "Parquet interim"}, {t: "feature sets"}, {t: "моделі"}, {t: "індекс Lab 3", kind: "train"}]},
    {title: "Git LFS", steps: [{t: "нічого", d: "діаграми — Mermaid-текст", kind: "frozen"}]},
    {title: "Git", steps: [{t: "код"}, {t: "taxonomy.yaml, params.yaml"}, {t: ".dvc, dvc.lock"}, {t: "uv.lock, CI"}, {t: "> 512 KB блок", d: "pre-commit", kind: "warn"}]},
  ]);
  cap(el, "Схема за docs/defense-notes.md (Q14); поріг 512 KB з .pre-commit-config.yaml тегу lab-1.");
};

VIZ.t_schema = el => {
  flow(el, [
    {title: "що відбувається при зміні схеми", steps: [
      {t: "1 ingestion"}, {t: "MARK 1", d: "версія все одно взята", kind: "pick"}, {t: "2 preprocessing"},
      {t: "MARK 2 FAIL", d: "схема · мапа міток · 3σ", kind: "warn"}, {t: "алерт → людина", d: "тріаж 1 роб. день"}]},
    {title: "нижче за течією — нічого", steps: [
      {t: "feature store", d: "не пишеться", kind: "frozen"}, {t: "training", d: "не запускається", kind: "frozen"},
      {t: "alias", d: "не рухається", kind: "frozen"}, {t: "serving", d: "остання добра версія", kind: "pick"}]},
  ]);
  hbars(el, {rows: [["passed", 117, "--good"], ["passed_with_waiver", 14, "--warn"], ["rejected", 31, "--bad"]], min: 0, max: 130, w: 520, label: "Результати quality gate у Lab 2", fmt: v => v.toFixed(0)});
  cap(el, "Схема за docs/design.md §6.1 і §6.8; реальні підсумки gate за всі запуски Lab 2 — docs/design.md §7.2 (з 31 відмови 4 — навмисні fault injection).");
};

VIZ.t_managed = el => {
  hbars(el, {rows: [["Composer 3", 400, "--bad"], ["Feature Store", 219, "--warn"], ["GKE", 115, "--s1"], ["Cloud SQL", 98, "--s1"],
    ["generative AI", 50, "--s2"], ["Networking", 40, "--s2"], ["Cloud Monitoring", 20, "--s2"], ["Model Monitoring", 10, "--s2"],
    ["Experiments+Registry", 5, "--s2"], ["Cloud Storage", 3, "--s2"], ["Artifact Registry", 1, "--s2"]],
    min: 0, max: 450, w: 600, label: "Оцінка GCP по рядках, $ на місяць", fmt: v => "$" + v});
  cap(el, "Оцінка дизайну з docs/design.md §6.7 (ставки зі сторонніх оглядів, не рахунок). Composer — ≈ 42 % суми $961 за ~60 коротких запусків на місяць; Feature Store — свідоме відхилення 2.");
};

VIZ.t_cost = el => {
  const rw = row(el), a = cell(rw), b = cell(rw);
  bars(a, {groups: [{label: "як у списку", vals: [961, 510]}, {label: "з відхиленнями", vals: [742, 306]}, {label: "оптимізовані", vals: [410, 306]}],
    series: [["GCP", "--s1"], ["Databricks", "--s2"]], max: 1000, ystep: 200, w: 440, h: 250, label: "GCP проти Databricks", fmt: v => "$" + v});
  cap(a, "Оцінки з docs/infra-variants.md (тег lab-1), $/міс. Databricks дешевший у всіх трьох порівняннях.");
  bars(b, {groups: [{label: "2 000/день", sub: "оцінка §6.7", vals: [961, 961]}, {label: "20 000/день", sub: "наївно ×10 / реалістично", vals: [9600, 2600]}],
    series: [["наївно", "--s3"], ["з фіксованою частиною", "--s1"]], max: 10000, ystep: 2000, w: 420, h: 250, label: "Чутливість до обсягу", fmt: v => "$" + v});
  cap(b, "З docs/design.md §6.7: ~$750 фіксовані, тому ×10 обсягу дає $2 100–2 600 (показано верхню межу), а не ×10 рахунку.");
};

VIZ.t_skew = el => {
  flow(el, [
    {title: "author_desk_prior — training", steps: [
      {t: "мітки до дати рядка"}, {t: "Feast offline", d: "Parquet, as-of join", kind: "frozen"}, {t: "тренування", kind: "train"}]},
    {title: "author_desk_prior — serving", steps: [
      {t: "вся історія", d: "до 24 год застаріла"}, {t: "Feast online", d: "PostgreSQL, 25 ms", kind: "pick"}, {t: "інференс"},
      {t: "skew?", d: "сіль хешу, default, пропущене оновлення", kind: "warn"}]},
  ]);
  bars(el, {groups: [{label: "з ознакою", vals: [0.4605]}, {label: "без ознаки", vals: [0.4246]}],
    series: [["hold-out macro-F1", "--s1"]], min: 0.35, max: 0.5, ystep: 0.05, w: 420, h: 220, label: "Тест R6", fmt: f4});
  cap(el, "Схема за docs/design.md §5.3; реальні числа R6 з §7.2: внесок ознаки +0.0359 — менше порогу 0.05, тож це не leakage.");
};

VIZ.t_rules = el => {
  bars(el, {groups: [{label: "trivial", sub: "мажоритарний", vals: [0.02, 0.02, 0.0009]}, {label: "rule", sub: "лексикон", vals: [0.25, 0.35, 0.2614]},
    {label: "TF-IDF → SVM", sub: "tier 1", vals: [0.62, 0.68, 0.4605]}],
    series: [["§5.3 нижня межа", "--s3"], ["§5.3 верхня межа", "--s4"], ["Lab 2 hold-out", "--s1"]],
    max: 0.8, ystep: 0.2, w: 620, h: 260, label: "Драбина baselines: очікування проти виміру", fmt: v => v < 0.01 ? v.toFixed(4) : v.toFixed(2), ref: {v: 0.70, label: "ціль macro-F1 0.70"}});
  cap(el, "Очікування з docs/design.md §5.3 (тег lab-1), реальні hold-out числа з §7.2. Розрив rule → tier 1 = 0.20, у 4 рази більше за поріг 0.05, тож правила лишаються лише fallback.");
};

VIZ.ex_checklist = el => {
  flow(el, [
    {title: "чеклист кроку 1 (§5.2)", steps: [
      {t: "часова вісь", d: "date за ~10 років", kind: "pick"}, {t: "історія для hold-out", d: "~128 міс.", kind: "pick"},
      {t: "затримка міток", d: "pass with a plan", kind: "warn"}, {t: "текстовий корпус", d: "архів + taxonomy guide", kind: "pick"}]},
    {title: "план для пункту 3", steps: [
      {t: "Lab 4 симулює затримку"}, {t: "5 % примусовий аудит", kind: "train"}, {t: "label-free алерти", d: "M5–M7, M10–M12", kind: "train"}]},
  ]);
  cap(el, "Схема за таблицею «Checklist justification» у docs/design.md §5.2 (тег lab-1). Жовте — пункт, який дані не проходять і який закрито записаним планом.");
};

VIZ.ex_budget = el => {
  hbars(el, {rows: [["мережа", 20, "--s2"], ["Feast lookup", 25, "--s2"], ["нормалізація", 10, "--s2"], ["TF-IDF", 35, "--s2"],
    ["модель + калібр.", 5, "--s2"], ["лог (async)", 5, "--s2"], ["запас під кандидата", 200, "--s1"]],
    min: 0, max: 220, w: 560, label: "Бюджет p95 300 ms по етапах", fmt: v => v + " ms"});
  cap(el, "Розподіл з docs/design.md §6.3 (план, не вимір): baseline займає 100 ms, 200 ms зарезервовано під трансформер-кандидата (припущення ≈ 120 ms).");
};

VIZ.m_design = el => {
  bars(el, {groups: [{label: "F-вимоги", vals: [8]}, {label: "NFR рядки", vals: [7]}, {label: "алерти", vals: [13]}, {label: "ризики", vals: [9]},
    {label: "альтернативи", vals: [6]}, {label: "компоненти", vals: [11]}, {label: "рубрики", vals: [17]}],
    series: [["кількість у design.md", "--s1"]], max: 20, ystep: 5, w: 640, h: 230, label: "Наповнення design.md", fmt: v => v.toFixed(0)});
  cap(el, "Реальні кількості з docs/design.md у тегу lab-1: F1–F8, 7 категорій NFR, M1–M13, R1–R9, A1–A6, 11 компонентів consistency rule, 17 serving-рубрик.");
};

VIZ.m_diagrams = el => {
  flow(el, [
    {title: "Diagram 1 · context", steps: [{t: "3 джерела"}, {t: "newsflow", kind: "pick"}, {t: "3 споживачі"}, {t: "2 отримувачі алертів", kind: "warn"}]},
    {title: "Diagram 2 · data flow", steps: [{t: "7 шарів"}, {t: "MARK 1 · 2 · 3", kind: "pick"}, {t: "петля retrain", kind: "train"}]},
    {title: "Diagram 3 · deployment", steps: [{t: "ноутбук 16 GB, Minikube 4 GB"}, {t: "4 групи + registry"}, {t: "↳ GCP біля кожного", kind: "pick"}]},
    {title: "consistency rule", steps: [{t: "11 компонентів"}, {t: "діаграми ⇄ §6.2", kind: "pick"}, {t: "розбіжність", d: "«inconsistent»", kind: "warn"}]},
  ]);
  cap(el, "Схема за docs/design.md §6.1 (тег lab-1) і правилами оцінювання з PDF.");
};

VIZ.m_repo = el => {
  flow(el, [
    {title: "одна перевірка в трьох місцях", steps: [
      {t: "свіжий клон"}, {t: "make setup", d: "uv sync --frozen", kind: "frozen"}, {t: "make lint", d: "ruff check + format --check", kind: "train"}, {t: "✓", kind: "pick"}]},
    {title: "pre-commit", steps: [{t: "git commit"}, {t: "uv run ruff", d: "версія з uv.lock", kind: "train"}, {t: "large files > 512 KB", kind: "warn"}]},
    {title: "CI lint.yml (push, PR)", steps: [{t: "checkout@v4"}, {t: "setup-uv@v5", d: "cache"}, {t: "make setup"}, {t: "make lint", kind: "pick"}]},
  ]);
  cap(el, "Схема за Makefile, .pre-commit-config.yaml і .github/workflows/lint.yml тегу lab-1; ruff 0.17.1 з uv.lock.");
};
