/* Lab 4 — one visual per section. Numbers come from docs/evidence/*, README §7 and docs/design.md
   (6.3, 6.7, 7.3); figures that only illustrate a mechanism say «схема» in their caption. */

const L4 = {
  // docs/evidence/drift-runs.txt — p-values per column, three 10-minute windows
  windows: ["baseline 1", "baseline 1 + 2", "baseline 2 + shift"],
  rows: [302, 602, 600],
  p: {
    text_len_words:     [8.98e-08, 1.00e-10, 8.40e-09],
    author_seen_count:  [1.38e-17, 1.65e-33, 6.38e-39],
    confidence:         [1.05e-04, 9.63e-07, 1.59e-08],
    has_dek:            [4.37e-01, 2.72e-01, 0],
    publish_dow:        [5.40e-03, 9.05e-03, 2.98e-02],
    publish_month:      [1.28e-14, 2.26e-32, 9.73e-37],
    predicted_category: [2.21e-02, 2.82e-06, 8.77e-08],
  },
  method: {text_len_words: "ks", author_seen_count: "ks", confidence: "ks", has_dek: "z",
           publish_dow: "chisquare", publish_month: "chisquare", predicted_category: "chisquare"},
};
const CAP = 40;                                   // -log10(p) shown for p = 0
const nlog = p => p === 0 ? CAP : Math.min(CAP, -Math.log10(p));
const fmtNlog = v => v >= CAP ? "p = 0" : v.toFixed(1);

VIZ.intro = el => {
  flow(el, [
    {title: "задачі умови → що їх доводить у репозиторії", steps: [
      {t: "2 · образи", d: "tag = commit"}, {t: "3 · Minikube", d: "probes, alias, MLflow"},
      {t: "4 · CronJob drift", d: "*/5, вікно 10 хв"}, {t: "5 · зсув → алерт", d: "has_dek p = 0", kind: "warn"},
      {t: "6 · stretch", d: "retrain Job", kind: "train"}, {t: "7 · system-up", d: "246 s", kind: "pick"}]},
    {title: "docs/evidence/ — вихід make drift-demo", steps: [
      {t: "pods-svc.txt"}, {t: "missing-model.txt"}, {t: "replays.txt"}, {t: "drift-runs.txt"},
      {t: "alert-and-retrain.txt", kind: "warn"}, {t: "promote-and-rollback.txt", kind: "pick"}, {t: "bench.txt"}]},
  ]);
  cap(el, "Схема: задачі 2–7 з PDF і файли-докази, які README §7 цитує. Задачі 1 (design) і 8 (scorecard) — текстові, у docs/design.md і README.");
};

VIZ.topology = el => {
  flow(el, [
    {title: "Minikube · namespace newsflow — обслуговування", steps: [
      {t: "клієнт", d: "replay / агент / curl, k8s-forward"}, {t: "ml-service", d: "/predict · /readyz · /healthz", kind: "pick"},
      {t: "mlflow", d: "реєстр, @champion", kind: "frozen"}, {t: "llm-service", d: "/ask · /retrieve"}]},
    {title: "Minikube — моніторинг і дія", steps: [
      {t: "CronJob drift", d: "*/5, Evidently"}, {t: "Pushgateway"}, {t: "Prometheus", d: "scrape 15 s, 7 правил"},
      {t: "Alertmanager", kind: "warn"}, {t: "Mailpit", d: "ml-on-duty@"}, {t: "retrain-trigger → Job", d: "@candidate", kind: "train"}]},
    {title: "поза кластером, через ExternalName", steps: [
      {t: "warehouse", d: "PostgreSQL 16 + pgvector", kind: "frozen"}, {t: "objectstore", d: "s3://newsflow-mlflow", kind: "frozen"},
      {t: "llm-server", d: "vLLM 0.30.0 на GPU хоста", kind: "frozen"}]},
  ]);
  cap(el, "Схема Diagram 3 (design 6.1). Пунктир — те, що кластер використовує, але не запускає; синя рамка — шлях запиту /predict.");
};

VIZ.t_container = el => {
  flow(el, [
    {title: "newsflow-ml:<commit> — шари знизу вгору", steps: [
      {t: "python:3.12-slim-bookworm", kind: "frozen"}, {t: "venv з uv.lock", d: "~1 GB, основна вага"},
      {t: "src/ conf/ sql/", d: "код"}, {t: "NEWSFLOW_IMAGE_COMMIT", d: "+ OCI label", kind: "pick"}, {t: "USER 10001", d: "не root"}]},
    {title: "чого в образі немає", steps: [
      {t: "модель", d: "з реєстру за alias на старті", kind: "warn"}, {t: "ваги LLM", d: "vLLM на GPU хоста", kind: "warn"},
      {t: "секрети", d: "Secrets з .env", kind: "warn"}]},
  ]);
  cap(el, "Схема за docker/serving/Dockerfile (таргет ml); розміри — з defense-notes Lab 4. LLM-образ додає ~65 MB ONNX-ембедера і prompts/.");
};

VIZ.t_k8s = el => {
  const pods = [["mlflow", 480], ["ml-service", 374], ["llm-service", 308], ["grafana", 180], ["prometheus", 80],
                ["mailpit", 50], ["alertmanager", 42], ["retrain-trigger", 41], ["pushgateway", 34]];
  bars(el, {groups: pods.map(([n, v]) => ({label: n.replace("-service", "").replace("retrain-trigger", "trigger"), vals: [v]})),
    series: [["пам'ять пода, MiB", "--s1"]], max: 500, ystep: 100, w: 700, h: 250, label: "Пам'ять 9 Deployments", fmt: v => v.toFixed(0), minw: 520});
  cap(el, "Реальні числа kubectl top з docs/evidence/bench.txt (під навантаженням): разом ≈ 1 589 MiB ≈ 1.6 GiB з 4 GiB ноди. Кожен з 9 Deployments має свій ClusterIP Service.");
};

VIZ.t_probes = el => {
  flow(el, [
    {title: "старий под ml-service-5468f8cc55-pgrdh (alias champion)", steps: [
      {t: "1/1 Running", kind: "pick"}, {t: "/readyz 200"}, {t: "в endpoints Service", kind: "pick"}, {t: "обслуговує трафік"}]},
    {title: "новий под ml-service-5ff5b6788b-hxmhz (alias does-not-exist)", steps: [
      {t: "0/1 Running", kind: "warn"}, {t: "/readyz 503", d: "alias … not found", kind: "warn"},
      {t: "/healthz alive", d: "liveness OK → без рестартів"}, {t: "поза endpoints", d: "maxUnavailable: 0"}, {t: "rollout undo"}]},
  ]);
  cap(el, "Реальний перебіг з docs/evidence/missing-model.txt (make missing-model-demo): readiness відсікає трафік, liveness не вбиває под.");
};

VIZ.t_tag = el => {
  flow(el, [
    {title: "від скарги на передбачення до коду і даних", steps: [
      {t: "request_id", d: "рядок prediction_log"}, {t: "image_commit", d: "dc9be0ef887d", kind: "pick"},
      {t: "git checkout", d: "src/newsflow/serving/"}, {t: "model.git_commit", d: "4c168e2… (v2)"},
      {t: "data_version", d: "bcd47919… → DVC"}, {t: "make reproduce", d: "VERSION=2", kind: "train"}]},
  ]);
  cap(el, "Реальні ідентифікатори з docs/evidence/promote-and-rollback.txt і README §4 (lineage v2).");
};

VIZ.t_alias = el => {
  flow(el, [
    {title: "make promote VERSION=5, потім VERSION=2", steps: [
      {t: "/predict → v2", d: "image dc9be0ef887d"}, {t: "@champion v2 → v5", d: "@previous = v2", kind: "train"},
      {t: "rollout restart", d: "без збірки"}, {t: "/predict → v5", d: "той самий image", kind: "pick"},
      {t: "@champion v5 → v2", d: "кандидат гірший", kind: "warn"}, {t: "/predict → v2"}]},
  ]);
  cap(el, "Реальний вивід docs/evidence/promote-and-rollback.txt: змінюється лише версія за alias; image id пода sha256:80eee982… однаковий до, після і після відкату.");
};

VIZ.t_online = el => {
  hbars(el, {rows: [
    ["мережа CMS → сервіс", 20, "--s1"], ["Feast lookup", 25, "--s1"], ["нормалізація", 10, "--s1"],
    ["TF-IDF", 35, "--s1"], ["модель + калібрування", 5, "--s1"], ["лог (план: async)", 5, "--s1"],
    ["запас під трансформер", 200, "--s4"], ["виміряно p95, 1 клієнт", 55.2, "--good"], ["виміряно p95, 8 клієнтів", 252.2, "--warn"]],
    min: 0, max: 300, w: 600, label: "Бюджет p95 300 ms", fmt: v => v + " ms"});
  cap(el, "Перші сім рядків — бюджет design 6.3 (план, не вимір). Останні два — реальні p95 /predict з docs/evidence/bench.txt.");
};

VIZ.t_drift_types = el => {
  flow(el, [
    {title: "covariate shift: P(x) змінився", steps: [{t: "dek зник у 40 %"}, {t: "KS / χ² / Z на входах", d: "бачимо одразу", kind: "pick"}, {t: "ін'єктовано", kind: "train"}]},
    {title: "label shift: P(y) змінився", steps: [{t: "більше POLITICS"}, {t: "prediction drift", d: "predicted_category χ², confidence KS"}, {t: "бачимо частково"}]},
    {title: "concept drift: P(y|x) змінився", steps: [{t: "нове правило секцій"}, {t: "лише macro-F1 на мітках", kind: "warn"}, {t: "невидимий до міток", kind: "warn"}]},
  ]);
  cap(el, "Схема. Під час демо якість на мічених рядках рухалась у межах шуму: macro-F1 0.500 → 0.446 (README §7), а вхідний тест уже дав p = 0.");
};

VIZ.t_reference = el => {
  const cols = [["publish_month", "--s2"], ["publish_dow", "--s3"], ["has_dek", "--s1"]];
  bars(el, {groups: L4.windows.map((w, i) => ({label: w, sub: `${L4.rows[i]} рядків`, vals: cols.map(([c]) => nlog(L4.p[c][i]))})),
    series: cols.map(([c, k]) => [c, k]), max: CAP, ystep: 10, w: 640, h: 260, label: "Календарні колонки на чистому трафіку",
    fmt: fmtNlog, ref: {v: 4, label: "поріг алерту, −log10(1e-4) = 4"}});
  cap(el, "Реальні −log10(p) з docs/evidence/drift-runs.txt. publish_month «дрейфує» на незміненому трафіку (еталон — увесь 2017, вікно — 10 хв), тому алерт на ньому стріляв би завжди; has_dek перетинає поріг лише після зсуву (p = 0 показано як 40).");
};

VIZ.t_tests = el => {
  const color = {ks: "--s1", chisquare: "--s2", z: "--s3"};
  const host = H("div");
  segButtons(el, L4.windows.map((w, i) => [String(i), w]), "0", k => draw(+k));
  el.appendChild(host);
  const draw = i => {
    host.innerHTML = "";
    hbars(host, {rows: Object.keys(L4.p).map(c => [c, nlog(L4.p[c][i]), color[L4.method[c]]]),
      min: 0, max: CAP, w: 600, label: "−log10(p) по колонках", fmt: fmtNlog});
  };
  draw(0);
  legend(el, [["KS", "--s1"], ["χ²", "--s2"], ["Z (дві пропорції)", "--s3"]]);
  cap(el, "Реальні p-value з docs/evidence/drift-runs.txt як −log10(p); 4 = поріг алерту, 1.3 = p 0.05. author_seen_count під KS має p до 6.38e-39 без жодної ін'єкції — монотонна фіча.");
};

VIZ.t_fresh = el => {
  flow(el, [
    {title: "що робив сервіс (/metrics ml-service)", steps: [
      {t: "newsflow_http_requests_total", d: "/predict 200 за 15 хв > 0"}, {t: "запис у лог", d: "провалився або нікуди", kind: "warn"}]},
    {title: "що побачив drift job (Pushgateway, завжди)", steps: [
      {t: "window_rows = 0"}, {t: "newest_row_age росте"}, {t: "тест не запущено", d: "< 100 рядків"}]},
    {title: "алерти", steps: [
      {t: "ServedButNotLogged", d: "обидві умови, for 10m → page", kind: "warn"}, {t: "RequestLogFailing", d: "будь-який провал → page"},
      {t: "DriftJobStale", d: "немає звіту > 900 s → ticket"}]},
  ]);
  cap(el, "Схема за k8s/monitoring/alert-rules.yml і drift.py: порожнє вікно — успішний прогін з нулем, який читає правило.");
};

VIZ.t_oncall = el => {
  flow(el, [
    {title: "30.11, UTC (місцевий +02:00)", steps: [
      {t: "13:50:10", d: "replay зі зсувом 40 %"}, {t: "13:55:10", d: "drift job: has_dek p = 0"},
      {t: "13:55:11", d: "NewsflowDekDrift firing", kind: "warn"}, {t: "13:55:22", d: "лист ml-on-duty@ у Mailpit", kind: "pick"},
      {t: "13:55:22", d: "Job retrain-65d74144ff", kind: "train"}, {t: "13:55:47", d: "v5 @candidate"}]},
    {title: "runbook у тілі листа — перші 10 хвилин", steps: [
      {t: "Grafana", d: "has_dek_share + що зрушило"}, {t: "(a) збій CMS", d: "тікет, не перенавчати", kind: "pick"},
      {t: "(b) реальна зміна", d: "@candidate + recall → lead"}, {t: "(c) ні те, ні інше", d: "причина + silence"}]},
  ]);
  cap(el, "Реальні часові мітки з docs/evidence/alert-and-retrain.txt і drift-runs.txt; replays.txt і drift-runs.txt пишуть місцевий час (15:50:10, 15:55:10).");
};

VIZ.t_retrain = el => {
  bars(el, {groups: [{label: "кандидат v5", sub: "@candidate", vals: [0.4232]}, {label: "чемпіон v2", sub: "@champion", vals: [0.4286]}],
    series: [["macro-F1 на свіжих 20 % вікна (540 рядків)", "--s2"]], min: 0.40, max: 0.44, ystep: 0.01, w: 420, h: 230,
    label: "Кандидат проти чемпіона", fmt: f4, minw: 320});
  cap(el, "Реальні числа з docs/evidence/alert-and-retrain.txt. Вісь починається з 0.40. Це вікно-тригер, а не чистий hold-out — інформація для людини, не гейт 5.4.");
};

VIZ.t_managed = el => {
  flow(el, [
    {title: "тримаємо зараз → на GCP (design 6.7, $/міс, оцінка)", steps: [
      {t: "mlflow pod + БД", d: "480 MiB, workers, job runner"}, {t: "Vertex AI Registry", d: "≈ $5", kind: "pick"}]},
    {title: "", steps: [
      {t: "Prometheus, Pushgateway, Alertmanager, Grafana, CronJob"}, {t: "Model Monitoring + Cloud Monitoring", d: "≈ $10 + $20", kind: "pick"}]},
    {title: "що втрачаємо", steps: [
      {t: "Z-тест has_dek, p < 1e-4", d: "аналітична частота хибних"}, {t: "дистанції платформи", d: "JS / L∞, її розклад", kind: "warn"}]},
  ]);
  cap(el, "Схема. Ціни — оцінки GCP-колонки design 6.7, не рахунок; пам'ять mlflow — kubectl top з bench.txt.");
};

VIZ.t_latency = el => {
  flow(el, [
    {title: "1 · змінились входи", steps: [{t: "latency_ms у логу ↑"}, {t: "разом з дрейфом text_len_words", kind: "pick"}]},
    {title: "2 · повільна залежність (лог синхронний)", steps: [{t: "histogram /metrics ↑"}, {t: "latency_ms пласка", d: "різниця = запис у PostgreSQL", kind: "pick"}]},
    {title: "3 · повільна нода", steps: [{t: "kubectl top / throttling ↑"}, {t: "входи і model-time пласкі", kind: "pick"}]},
    {title: "4 · нова модель", steps: [{t: "newsflow_model_version", d: "крок у той самий момент", kind: "warn"}]},
  ]);
  cap(el, "Схема. Ключ — дві різні латентності: end-to-end histogram у Prometheus і model-only latency_ms у monitoring.prediction_log.");
};

VIZ.e_shift = el => {
  bars(el, {groups: L4.windows.map((w, i) => ({label: w, sub: `${L4.rows[i]} рядків`,
      vals: [[1.00, 1.00, 0.80][i], [0.86, 0.86, 1.00][i], [0.489, 0.500, 0.446][i]]})),
    series: [["частка рядків з dek", "--s1"], ["share of drifted columns", "--s4"], ["macro-F1 на мічених", "--s2"]],
    max: 1, ystep: 0.2, w: 660, h: 260, label: "Три вікна drift job", fmt: f2});
  cap(el, "Реальні числа README §7 / docs/evidence/drift-runs.txt. has_dek p у цих вікнах: 0.437, 0.272, 0. Share уже 0.86 на чистому трафіку; macro-F1 рухається в межах шуму.");
};

VIZ.e_threshold = el => {
  const alphas = [["α = 0.05", 0.05], ["α = 0.01", 0.01], ["α = 1e-3", 1e-3], ["α = 1e-4 (наш)", 1e-4]];
  hbars(el, {rows: alphas.map(([n, a], i) => [n, Math.log10(288 * a * 30), i === 3 ? "--good" : "--bad"]),
    min: -1, max: 3, w: 600, label: "Хибні тривоги на місяць", fmt: v => {
      const x = Math.pow(10, v); return (x < 10 ? x.toFixed(2) : x.toFixed(0)) + " / міс"; }});
  cap(el, "Розрахунок, не вимір: під H0 p рівномірне, 288 звітів на добу × α × 30 днів, шкала log10 (0 = одна на місяць). Перекриття вікон робить звіти залежними, тож це порядок величини. Для чутливості: 5 % без dek → p ≈ 1e-10 (README §7).");
};

VIZ.e_bringup = el => {
  const steps = [["tools", 1], ["platform", 4], ["bootstrap", 8], ["cluster", 29], ["images", 164], ["deploy", 34], ["smoke", 6]];
  bars(el, {groups: steps.map(([n, v]) => ({label: n, vals: [v]})), series: [["секунд, чистий клон, кластер видалено", "--s1"]],
    max: 180, ystep: 30, w: 620, h: 240, label: "make system-up по кроках", fmt: v => v.toFixed(0)});
  cap(el, "Реальні таймінги з README §7 (тег 73f91ee21e1e): разом 246 s, з них images 164 s (67 %).");
};

VIZ.e_bench = el => {
  const rw = row(el), a = cell(rw), b = cell(rw);
  linChart(a, {xs: [1, 4, 8], series: [
      {name: "p50", c: "--s1", v: [33.5, 86.9, 174.7]}, {name: "p95", c: "--s2", v: [55.2, 126.1, 252.2]},
      {name: "p99", c: "--s3", v: [60.7, 158.2, 285.0]}, {name: "бюджет p95", c: "--bad", v: [300, 300, 300], dash: true}],
    ymin: 0, ymax: 300, ystep: 50, w: 460, h: 250, label: "Латентність /predict", xlabel: "одночасних клієнтів", ylabel: "ms", fmt: v => v.toFixed(0)});
  cap(a, "Реальні числа docs/evidence/bench.txt, 400 запитів на рівень, 0 помилок.");
  bars(b, {groups: [1, 4, 8].map((c, i) => ({label: `${c} кл.`, vals: [[27.0, 44.9, 44.9][i], c / ([36.9, 88.8, 177.7][i] / 1000)]})),
    series: [["виміряно, req/s", "--s1"], ["c / mean latency", "--s5"]], max: 50, ystep: 10, w: 380, h: 250, label: "Насичення", fmt: v => v.toFixed(1), minw: 300});
  cap(b, "Виміряний throughput і закон Літтла з виміряної середньої латентності (36.9 / 88.8 / 177.7 ms): насичення ≈ 45 req/s.");
};

VIZ.m_image = el => {
  flow(el, [
    {title: "docker/serving/Dockerfile", steps: [
      {t: "uv 0.13.5", kind: "frozen"}, {t: "base", d: "uv sync --frozen --no-install-project"},
      {t: "ml", d: "--extra serve", kind: "pick"}, {t: "llm", d: "+ ембедер ONNX + prompts"}, {t: "monitor", d: "+ evidently 0.7.23"}]},
    {title: "порядок шарів у таргеті", steps: [
      {t: "залежності", d: "кешуються між комітами", kind: "frozen"}, {t: "COPY src conf sql"}, {t: "uv sync --no-editable"},
      {t: "ARG GIT_COMMIT", d: "останнім", kind: "pick"}, {t: "USER 10001 · :8080"}]},
  ]);
  cap(el, "Схема за docker/serving/Dockerfile; четвертий образ — docker/mlflow/Dockerfile (mlflow v3.16.1 + psycopg2-binary + boto3).");
};

VIZ.m_k8s = el => {
  flow(el, [
    {title: "make k8s-deploy (частина system-up)", steps: [
      {t: "k8s_secrets.sh", d: "4 Secrets з .env"}, {t: "kubectl kustomize", d: "LoadRestrictionsNone"},
      {t: "sed :COMMIT", d: "→ тег образу", kind: "pick"}, {t: "sed CONFIG_SHA", d: "→ rollout при зміні конфігу"},
      {t: "kubectl apply"}, {t: "rollout status ×8", d: "крім llm-service"}]},
    {title: "system_up.sh, секунди (README §7)", steps: [
      {t: "tools 1"}, {t: "platform 4"}, {t: "bootstrap 8"}, {t: "cluster 29"}, {t: "images 164", kind: "warn"}, {t: "deploy 34"}, {t: "smoke 6", kind: "pick"}]},
  ]);
  cap(el, "Схема рендеру за Makefile і scripts/system_up.sh; таймінги — реальні, з чистого клону.");
};

VIZ.m_ml_service = el => {
  flow(el, [
    {title: "старт: _loader у фоновому треді (повтор кожні 15 s)", steps: [
      {t: "apply_schema", d: "003_monitoring.sql"}, {t: "alias → версія"}, {t: "сигнатура = FEATURE_COLUMNS"},
      {t: "load_model"}, {t: "класи ⊆ таксономії"}, {t: "warm-up"}, {t: "/readyz 200", kind: "pick"}]},
    {title: "POST /predict", steps: [
      {t: "to_frame", d: "функції newsflow.text"}, {t: "predict_proba"}, {t: "abstain = conf < 0.6"},
      {t: "INSERT prediction_log", d: "синхронно, 1 retry", kind: "warn"}, {t: "відповідь", d: "+ model + image_commit"}]},
  ]);
  cap(el, "Схема за src/newsflow/serving/ml_service.py, features.py, request_log.py.");
};

VIZ.m_drift = el => {
  flow(el, [
    {title: "один прогін drift.run(), CronJob */5", steps: [
      {t: "@champion → v"}, {t: "window_stats", d: "rows, вік, інші версії"}, {t: "current_window", d: "10 хв, лише v"},
      {t: "quality", d: "≥ 50 мічених"}, {t: "≥ 100 рядків?", kind: "warn"}, {t: "Evidently", d: "reference версії"},
      {t: "push", d: "замінює групу", kind: "pick"}, {t: "MLflow run", d: "+ HTML-звіт"}]},
  ]);
  bars(el, {groups: L4.windows.map((w, i) => ({label: w, vals: [L4.rows[i]]})), series: [["рядків у вікні (поріг тесту 100)", "--s1"]],
    max: 700, ystep: 100, w: 520, h: 210, label: "Розмір вікна", fmt: v => v.toFixed(0), ref: {v: 100, label: "MIN_ROWS = 100"}, minw: 340});
  cap(el, "Схема за src/newsflow/monitoring/drift.py; розміри вікон — реальні, з docs/evidence/drift-runs.txt (кожен батч у двох звітах).");
};

VIZ.m_alerts = el => {
  flow(el, [
    {title: "від числа до людини", steps: [
      {t: "Pushgateway", d: "honor_labels"}, {t: "Prometheus", d: "eval 15 s"},
      {t: "has_dek p < 1e-4 and rows ≥ 100", kind: "warn"}, {t: "Alertmanager", d: "group_wait 10 s"}]},
    {title: "маршрути (continue: true)", steps: [
      {t: "action=\"retrain\""}, {t: "webhook retrain-trigger", d: "send_resolved: false", kind: "train"},
      {t: "далі →"}, {t: "email ml-on-duty@", d: "send_resolved: true, repeat 4h", kind: "pick"}]},
  ]);
  cap(el, "Схема за k8s/monitoring/prometheus.yml, alert-rules.yml і alertmanager.yml; у демо firing → лист = 11 s (alert-and-retrain.txt).");
};

VIZ.m_retrain = el => {
  flow(el, [
    {title: "вебхук trigger.py", steps: [
      {t: "POST /alertmanager"}, {t: "firing і action=retrain?", kind: "warn"},
      {t: "ім'я = sha256(fp:startsAt)[:10]", d: "повтор → 409"}, {t: "POST jobs", d: "RBAC: лише jobs"}]},
    {title: "Job retrain.py (у демо 13:55:22 → 13:55:47)", steps: [
      {t: "2017 + мічені 24 год"}, {t: "train 28 844", d: "calib 3 205"}, {t: "compare 540", d: "0.4232 vs 0.4286"},
      {t: "@candidate v5", kind: "train"}, {t: "@champion", d: "немає шляху", kind: "frozen"}]},
  ]);
  cap(el, "Схема за src/newsflow/monitoring/trigger.py і retrain.py; числа — реальні, з docs/evidence/alert-and-retrain.txt.");
};
