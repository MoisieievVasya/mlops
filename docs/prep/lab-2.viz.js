/* Lab 2 — one visual per section. Numbers are the repository's own (README, docs/design.md 7.2,
   docs/defense-notes.md); concept figures are labelled «схема» / «ілюстрація». */

const fmtInt = v => Math.round(v).toLocaleString("uk-UA");

VIZ.intro = el => {
  flow(el, [
    {title: "Кроки PDF → що здано", steps: [
      {t: "1 · Дизайн", d: "5.2–5.4, 6.1, 6.2, 7.2"},
      {t: "2 · DVC", d: "md5 bcd47919…", kind: "train"},
      {t: "3 · ETL", d: "ingest_month, 6 задач", kind: "train"},
      {t: "4 · Ознаки", d: "feature_version, Feast"},
      {t: "5 · Baseline", d: "0.2614 vs 0.4605"},
      {t: "6 · MLflow", d: "v2 @champion", kind: "pick"},
      {t: "7 · Scorecard", d: "5 рядків Lab 2"}
    ]}
  ]);
  cap(el, "Схема: сім кроків завдання і чим закрито кожен. Числа — README §2, §4, §5.");
};

VIZ.system_map = el => {
  flow(el, [
    {title: "Шари 1–3 · PostgreSQL 16", steps: [
      {t: "news_category_v3.json", d: "DVC · s3://newsflow-dvc", kind: "frozen"},
      {t: "raw.articles", d: "як доставлено"},
      {t: "dwh.articles", d: "типи, 17 категорій, без link"},
      {t: "MARK 2 · gate", d: "Q1–Q10", kind: "warn"},
      {t: "features.article_features", d: "feature_version", kind: "train"}
    ]},
    {title: "Шари 4–5 · тренування і реєстр", steps: [
      {t: "newsflow.train", d: "4 run-и"},
      {t: "MLflow 3.16.1", d: "PostgreSQL + s3://newsflow-mlflow"},
      {t: "newsflow-category-router", d: "v2 @champion", kind: "pick"},
      {t: "Inference · Monitoring", d: "Lab 4", kind: "frozen"}
    ]}
  ]);
  cap(el, "Схема системи з реальними іменами компонентів (docs/design.md §6.1, діаграма 2). Пунктир — ще не побудовано.");
};

VIZ.lifecycle = el => {
  flow(el, [
    {title: "Є артефакт", steps: [
      {t: "Збір", d: "fetch_raw.sh"}, {t: "Версія", d: ".dvc + ремоут"}, {t: "Інжест", d: "ingest_month"},
      {t: "Валідація", d: "quality_contract"}, {t: "Ознаки", d: "features.yaml"}, {t: "Тренування", d: "train.py"},
      {t: "Трекінг", d: "MLflow run-и"}, {t: "Реєстр", d: "@champion", kind: "pick"}, {t: "Відтворення", d: "make reproduce"}
    ]},
    {title: "Немає артефакту (serving-сторона)", steps: [
      {t: "Розгортання", d: "Lab 4", kind: "warn"}, {t: "Моніторинг", d: "лише дизайн 6.6", kind: "warn"},
      {t: "Виведення", d: "rollback не виконувався", kind: "warn"}
    ]}
  ]);
  cap(el, "Схема: стадії життєвого циклу і їхні артефакти в репозиторії (docs/defense-notes.md, Q1).");
};

VIZ.storage = el => {
  const s = box(el, 640, 200, "Формати шарів", 460);
  const cols = [["Raw", "raw.articles", "таблиця"], ["Clean", "dwh.articles", "таблиця + PK"], ["Features", "article_features", "таблиця, real[]"], ["Feast", "author_desk_state", "Parquet-експорт"]];
  cols.forEach(([h, n, f], i) => {
    const x = 20 + i * 155;
    S("rect", {x, y: 40, width: 140, height: 110, rx: 8, style: `fill:var(--soft);stroke:var(${i === 3 ? "--s2" : "--s1"})`}, s);
    T(s, x + 70, 30, h, {anchor: "middle", size: 13, color: "--ink", weight: 600});
    T(s, x + 70, 82, n, {anchor: "middle", size: 11.5, color: "--ink", mono: true});
    T(s, x + 70, 108, f, {anchor: "middle", size: 11.5});
    if (i < 3) T(s, x + 147, 98, "→", {anchor: "middle", size: 16});
  });
  T(s, 320, 185, "CSV — ніде: немає типів і різниці null / порожній дек (9.4 % архіву)", {anchor: "middle", size: 11.5, color: "--bad"});
  cap(el, "Схема: формат кожного шару (sql/001_schema.sql, src/newsflow/feast_demo.py).");
};

VIZ.dvc = el => {
  const r = row(el);
  flow(cell(r), [{title: "У Git (малі тексти)", steps: [
    {t: ".dvc-файл", d: "md5 bcd47919…, size 87 295 572"},
    {t: ".dvc/config", d: "bucket + endpoint, без ключів"},
    {t: ".dvcignore"}
  ]}]);
  flow(cell(r), [{title: "У ремоуті / поза Git", steps: [
    {t: "s3://newsflow-dvc", d: "83 MB за md5", kind: "train"},
    {t: ".env, config.local", d: "креденшели, gitignored", kind: "warn"},
    {t: "Публічне дзеркало", d: "fallback + той самий md5", kind: "frozen"}
  ]}]);
  cap(el, "Схема: що DVC тримає в Git і що в ремоуті. Розмір і md5 — data/raw/news_category_v3.json.dvc.");
};

VIZ.interval = el => {
  const s = box(el, 640, 190, "Інтервал проти now()", 460);
  const X = m => 40 + m * 140;
  ["2015-02", "2015-03", "2015-04", "2015-05"].forEach((m, i) => {
    S("line", {x1: X(i), x2: X(i), y1: 40, y2: 150, style: "stroke:var(--line)"}, s);
    T(s, X(i), 168, m + "-01", {anchor: "middle", size: 10.5, mono: true});
  });
  S("line", {x1: X(4), x2: X(4), y1: 40, y2: 150, style: "stroke:var(--line)"}, s);
  S("rect", {x: X(1), y: 52, width: 140, height: 30, rx: 4, style: "fill:var(--s3)"}, s);
  T(s, X(1) + 70, 72, "[03-01, 04-01)", {anchor: "middle", size: 11, color: "--accent-ink", weight: 600, mono: true});
  T(s, X(1) - 6, 72, "run володіє", {anchor: "end", size: 11, color: "--ink"});
  S("line", {x1: X(2), x2: X(2), y1: 40, y2: 92, "stroke-dasharray": "4 3", style: "stroke:var(--ink)"}, s);
  T(s, X(2) + 4, 36, "trigger 2015-04-01", {size: 10.5, color: "--ink"});
  S("rect", {x: X(3), y: 108, width: 140, height: 30, rx: 4, style: "fill:var(--bad);opacity:.85"}, s);
  T(s, X(3) + 70, 128, "вікно now()", {anchor: "middle", size: 11, color: "--accent-ink", weight: 600});
  T(s, X(3) - 6, 128, "backfill березня з now() бере", {anchor: "end", size: 11, color: "--bad"});
  T(s, 20, 20, "CronDataIntervalTimetable(\"@monthly\")", {size: 11, mono: true, color: "--ink"});
  cap(el, "Ілюстрація: run, запущений 2015-04-01, володіє березнем; вікно з now() зсувається разом із годинником. Q3 ловить такі рядки.");
};

VIZ.idempotency = el => {
  bars(el, {groups: [
      {label: "raw.articles", vals: [174, 174]},
      {label: "dwh.articles", vals: [174, 174]},
      {label: "article_features", vals: [174, 174]}],
    series: [["перший запуск", "--s1"], ["другий запуск", "--s2"]],
    min: 0, max: 200, ystep: 50, h: 230, label: "Рядки після двох запусків 2022-03", fmt: fmtInt});
  cap(el, "Реальні кількості рядків після двох запусків make rerun MONTH=2022-03 (README §2, scripts/prove_idempotency.sh).");
};

VIZ.gate = el => {
  bars(el, {groups: [
      {label: "passed", vals: [117]},
      {label: "passed_with_waiver", vals: [14]},
      {label: "rejected", vals: [31], sub: "14 дек · 4 демо · 13 дублі"}],
    series: [["виконань gate", "--s1"]],
    min: 0, max: 130, ystep: 25, h: 240, label: "Історія gate", fmt: fmtInt});
  cap(el, "Реальні результати gate за всі виконання (docs/design.md §7.2). 13 = 31 − 14 − 4: місяці, що падали до дедуплікації по сховищу.");
};

VIZ.cleaning = el => {
  let mode = "drop";
  const host = H("div");
  segButtons(el, [["drop", "Викинуто"], ["all", "Порівняти з «без деку»"]], mode, k => { mode = k; draw(); });
  el.appendChild(host);
  const draw = () => {
    host.innerHTML = "";
    const rows = mode === "drop"
      ? [["без заголовка й деку", 5, "--bad"], ["повторний article_id", 41, "--bad"]]
      : [["викинуто разом", 46, "--bad"], ["без деку, залишено", 19712, "--good"]];
    hbars(host, {rows, min: 0, max: mode === "drop" ? 50 : 21000, label: "Рядки очистки", fmt: fmtInt});
  };
  draw();
  cap(el, "Реальні кількості рядків (docs/design.md §7.2, src/newsflow/etl/transform.py). Перемикач показує масштаб: 46 викинутих проти 19 712 збережених.");
};

VIZ.star = el => {
  const s = box(el, 640, 260, "Зіркова схема", 460);
  const node = (x, y, w, h, t1, t2, c) => {
    S("rect", {x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 8, style: `fill:var(--soft);stroke:var(${c})`}, s);
    T(s, x, y - 3, t1, {anchor: "middle", size: 12, color: "--ink", weight: 600, mono: true});
    T(s, x, y + 14, t2, {anchor: "middle", size: 10.5});
  };
  const link = (x1, y1, x2, y2) => S("line", {x1, y1, x2, y2, style: "stroke:var(--muted)"}, s);
  link(320, 130, 320, 40); link(320, 130, 110, 130); link(320, 130, 530, 130); link(320, 130, 320, 220);
  node(320, 130, 200, 54, "dwh.articles", "факти · 1 рядок = 1 стаття", "--accent");
  node(320, 34, 210, 44, "conf/taxonomy.yaml", "вимір: 17 категорій", "--s3");
  node(110, 130, 160, 44, "author_hash", "вироджений вимір", "--s2");
  node(530, 130, 160, 44, "source_feed_id", "вироджений · huffpost", "--s2");
  node(320, 226, 240, 44, "author_desk_prior", "агрегат: той самий автор, event_ts <", "--s4");
  cap(el, "Схема: таблиця фактів dwh.articles (209 481 рядок) і її виміри; author_desk_prior — агрегат над тим самим грейном.");
};

VIZ.pit = el => {
  const s = box(el, 640, 210, "As-of join", 460);
  S("line", {x1: 40, x2: 600, y1: 110, y2: 110, style: "stroke:var(--muted);stroke-width:1.5"}, s);
  const pt = (x, lab, sub, c) => {
    S("circle", {cx: x, cy: 110, r: 8, style: `fill:var(${c})`}, s);
    T(s, x, 76, lab, {anchor: "middle", size: 12, color: "--ink", weight: 600});
    T(s, x, 94, sub, {anchor: "middle", size: 11});
  };
  pt(170, "рядок A", "seen = 1 916", "--s1");
  pt(470, "рядок B", "seen = 1 917", "--s2");
  S("line", {x1: 320, x2: 320, y1: 48, y2: 160, "stroke-dasharray": "5 4", style: "stroke:var(--ink)"}, s);
  T(s, 320, 38, "запит: event_timestamp між A і B", {anchor: "middle", size: 11.5, color: "--ink"});
  S("path", {d: "M318 160 Q 240 190 174 120", fill: "none", style: "stroke:var(--good);stroke-width:2"}, s);
  T(s, 250, 200, "повертає A = 1 916", {anchor: "middle", size: 11.5, color: "--good", weight: 600});
  T(s, 470, 150, "B — у майбутньому, невидимий", {anchor: "middle", size: 11, color: "--bad"});
  cap(el, "Реальний результат make feast-demo (docs/defense-notes.md, Q11): між двома рядками байлайна повертається ранній. Розташування на осі — ілюстрація.");
};

VIZ.skew = el => {
  flow(el, [
    {title: "headline_norm — не може розійтися", steps: [
      {t: "raw.articles.headline", d: "train"}, {t: "newsflow.text.normalise", d: "одна функція", kind: "pick"}, {t: "CMS title", d: "serve"}
    ]},
    {title: "author_desk_prior — може, до 1 дня", steps: [
      {t: "as-of join, event_ts <", d: "train", kind: "train"}, {t: "conf/features.yaml", d: "асиметрію задекларовано", kind: "warn"}, {t: "Feast online, нічний refresh", d: "serve"}
    ]}
  ]);
  cap(el, "Схема: джерела двох ознак у тренуванні та serving (conf/features.yaml).");
};

VIZ.fstore = el => {
  flow(el, [
    {title: "Lab 2 · offline", steps: [
      {t: "features.article_features", d: "PostgreSQL"},
      {t: "author_desk_state.parquet", d: "144 473 рядки · 28 867 байлайнів"},
      {t: "get_historical_features", d: "point-in-time", kind: "train"}
    ]},
    {title: "Спільне", steps: [{t: "FeatureView author_desk_stats", d: "одна схема, одне джерело, registry у PostgreSQL", kind: "pick"}]},
    {title: "Lab 4 · online", steps: [
      {t: "materialize щоночі", d: "PostgreSQL online", kind: "frozen"},
      {t: "get_online_features", d: "бюджет 25 мс у p95 300 мс", kind: "frozen"}
    ]}
  ]);
  cap(el, "Схема двох половин feature store; кількості рядків експорту — docs/defense-notes.md (Q13), бюджети — docs/design.md §6.1.");
};

VIZ.split = el => {
  const r = row(el);
  bars(cell(r), {groups: [
      {label: "train", sub: "2012–2016", vals: [162335]},
      {label: "validation", sub: "2017, 12 фолдів", vals: [29889]},
      {label: "hold-out", sub: "2018-01…2022-09", vals: [17257]}],
    series: [["рядків", "--s1"]], min: 0, max: 175000, ystep: 25000, w: 420, h: 240, label: "Рядки за вікнами", fmt: v => v >= 1000 ? Math.round(v / 1000) + "k" : v});
  bars(cell(r), {groups: [
      {label: "медіана", vals: [2549]},
      {label: "2018-05", vals: [1411]},
      {label: "2018-06", vals: [143]}],
    series: [["статей / місяць", "--s2"]], min: 0, max: 3000, ystep: 500, w: 360, h: 240, label: "Злам обсягу", fmt: fmtInt});
  cap(el, "Реальні розміри вікон «as actually loaded» і обсяги місяців навколо зламу (docs/design.md §5.2, §7.2).");
};

VIZ.baseline = el => {
  bars(el, {groups: [
      {label: "tier 1, валідація", sub: "± 0.0290", vals: [0.5848]},
      {label: "tier 1", vals: [0.4605]},
      {label: "без prior", vals: [0.4246]},
      {label: "rule", sub: "покриття 66.8 %", vals: [0.2614]},
      {label: "majority", vals: [0.0009]}],
    series: [["macro-F1", "--s1"]], min: 0, max: 0.7, ystep: 0.1, h: 250, label: "Macro-F1", fmt: f4,
    ref: {v: 0.62, label: "очікування Lab 1: 0.62–0.68"}});
  cap(el, "Реальні macro-F1 на hold-out (і середнє валідації для tier 1) — README §4, docs/design.md §7.2.");
};

VIZ.registry = el => {
  flow(el, [
    {title: "Q17: версія → дані → код → перезапуск", steps: [
      {t: "get-model-version -v 7", d: "теги data_version, git_commit"},
      {t: "git log -S <md5>", d: "коміт .dvc-файлу"},
      {t: "dvc pull", d: "дані за хешем", kind: "train"},
      {t: "git checkout <commit>", d: "якщо не -dirty"},
      {t: "make reproduce VERSION=7", d: "±0.005", kind: "pick"}
    ]}
  ]);
  cap(el, "Схема ланцюга lineage, який автоматизує src/newsflow/reproduce.py.");
};

VIZ.tolerance = el => {
  hbars(el, {rows: [
      ["наш reproduce", 0.0, "--good"],
      ["допуск README", 0.005, "--s1"],
      ["2 % від 0.4605", 0.0092, "--warn"],
      ["2 процентні пункти", 0.02, "--bad"]],
    min: 0, max: 0.022, label: "Абсолютна різниця macro-F1", fmt: f4});
  cap(el, "Реальні: різниця 0.0000 і допуск 0.005 (README §5). Рядки «2 %» — арифметика над 0.4605, ілюстрація питання.");
};

VIZ.ex_diagrams = el => {
  let k = "layers";
  const host = H("div");
  segButtons(el, [["layers", "Три шари"], ["dag", "Граф DAG"], ["track", "Трекінг і реєстр"]], k, v => { k = v; draw(); });
  el.appendChild(host);
  const D = {
    layers: [{title: "remote: s3://newsflow-dvc", steps: [
      {t: "raw.articles", d: "батч + data_version"}, {t: "dwh.articles", d: "typed rows"},
      {t: "quality gate", d: "Q1–Q10", kind: "warn"},
      {t: "features.article_features", d: "fv1.54623f56 · event_ts <", kind: "train"},
      {t: "training / serving", d: "dataset.load · Feast online"}]}],
    dag: [{title: "ingest_month · batch = data interval", steps: [
      {t: "extract"}, {t: "validate", d: "Q1–Q3", kind: "warn"}, {t: "transform"}, {t: "load", d: "DELETE + INSERT"},
      {t: "build_features"}, {t: "quality_check", d: "Q4–Q10", kind: "pick"}]}],
    track: [{title: "lineage на кожному кроці", steps: [
      {t: "training run", d: "data_version, git_commit, feature_version"},
      {t: "MLflow 3.16.1", d: "PostgreSQL + s3://newsflow-mlflow"},
      {t: "newsflow-category-router v2", d: "теги на версії", kind: "train"},
      {t: "@champion", d: "Lab 4 вантажить за alias", kind: "pick"}]}]
  };
  const draw = () => { host.innerHTML = ""; flow(host, D[k]); };
  draw();
  cap(el, "Схема: три шаблони Appendix 3, заповнені іменами з репозиторію.");
};

VIZ.m_data = el => {
  flow(el, [{title: "scripts/fetch_raw.sh (make data)", steps: [
    {t: "файл є?", d: "так → одразу checksum"},
    {t: "dvc pull", d: "ремоут minio", kind: "train"},
    {t: "curl дзеркало", d: "якщо ремоут недоступний", kind: "frozen"},
    {t: "md5sum", d: "== bcd47919…?", kind: "warn"},
    {t: "rows 209527 · ok", kind: "pick"}
  ]}]);
  cap(el, "Схема логіки scripts/fetch_raw.sh; очікуваний вивід — README §1.");
};

VIZ.m_dag = el => {
  flow(el, [{title: "dags/ingest_month.py → src/newsflow/etl/", steps: [
    {t: "extract", d: "→ raw.articles"},
    {t: "validate", d: "Q1–Q3", kind: "warn"},
    {t: "transform", d: "_STAGE, −5 / −41"},
    {t: "load", d: "→ dwh.articles"},
    {t: "build_features", d: "→ article_features", kind: "train"},
    {t: "quality_check", d: "Q4–Q10 → batch_runs", kind: "pick"}
  ]}]);
  cap(el, "Схема задач DAG і модулів, які вони викликають; через XCom ходять лише лічильники.");
};

VIZ.m_gate = el => {
  flow(el, [
    {title: "fault → що зламано → чек", steps: [
      {t: "unmapped_label", d: "1 рядок → CRYPTO"}, {t: "Q4", d: "observed 1", kind: "warn"}
    ]},
    {title: "", steps: [{t: "null_headline", d: "5 % без тексту"}, {t: "Q7", d: "> 0.02", kind: "warn"}]},
    {title: "", steps: [{t: "duplicate_rows", d: "+10 копій"}, {t: "Q5", d: "дублікати id", kind: "warn"}]},
    {title: "", steps: [{t: "truncate_batch", d: "10 рядків"}, {t: "Q8", d: "< 50", kind: "warn"}]}
  ]);
  cap(el, "Схема чотирьох навмисних збоїв (conf/quality_contract.yaml: faults, src/newsflow/etl/extract.py).");
};

VIZ.m_features = el => {
  flow(el, [{title: "src/newsflow/etl/features.py", steps: [
    {t: "_prior_counts", d: "SQL, event_ts <, без anon"},
    {t: "seen ≥ 5?", d: "інакше нульовий вектор", kind: "warn"},
    {t: "17-вектор n/seen", d: "author_desk_prior", kind: "train"},
    {t: "feature_version", d: "fv1.54623f56"},
    {t: "replace_partition", d: "article_features", kind: "pick"}
  ]}]);
  cap(el, "Схема побудови рядка ознак; версія — README §4.");
};

VIZ.m_train = el => {
  bars(el, {groups: [
      {label: "HOME & LIVING", vals: [0.0]},
      {label: "EDUCATION", vals: [0.12]},
      {label: "ARTS & CULT.", vals: [0.21]},
      {label: "SCI & TECH", vals: [0.27]},
      {label: "BUS. & MONEY", vals: [0.38]}],
    series: [["recall на hold-out", "--s2"]], min: 0, max: 0.5, ystep: 0.1, h: 240, label: "Найгірші recall", fmt: f2,
    ref: {v: 0.45, label: "поріг gate 0.45"}});
  cap(el, "Реальні recall п'яти найгірших категорій tier 1 на hold-out (docs/design.md §7.2): тому promotion_gate каже NOT eligible.");
};

VIZ.m_mlflow = el => {
  flow(el, [{title: "src/newsflow/reproduce.py", steps: [
    {t: "resolve", d: "champion → v2"},
    {t: "restore_data_version", d: "md5 на диску?", kind: "train"},
    {t: "check_commit", d: "4c168e2bc9ad"},
    {t: "feature_version", d: "fv1.54623f56"},
    {t: "fit_and_evaluate", d: "без 12 фолдів"},
    {t: "0.4605 → 0.4605", d: "Δ 0.0000 ≤ 0.005", kind: "pick"}
  ]}]);
  cap(el, "Схема кроків make reproduce; числа — реальний прогін з README §5.");
};
