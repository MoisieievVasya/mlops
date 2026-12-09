/* Lab 3 — LLM baseline and retrieval. Every measured number below is from README §6 / design 7.2
   (generated from MLflow by `make llm-report`) or from files in the repo at tag lab-3. */

const L3 = {
  tiers: [["tier 1", "чемпіон", .2926, .275], ["vote", "6 прецедентів", .4730, .500], ["zero-shot", "LLM", .3817, .402], ["RAG 256", "LLM + retrieval", .4079, .461]],
  sweep: {cs: [64, 128, 256], hit4: [.6765, .6275, .7451], mrr4: [.5441, .5319, .5572], hit1: [.4608, .4608, .4412], f1: [.3900, .3739, .4079],
    chunks: [105, 51, 34], tokIn: [1020, 1282, 1410], p50: [945, 1008, 1040], p95: [1315, 1343, 1441], cold: [946, 1017, 1054],
    judge: [3.29, 3.46, 3.49], ctrl: [1.07, 1.19, 1.15]},
  runs: [["zero-shot", 250, 45, 431, 558, 495, .76, 4.51], ["rag 64", 1020, 89, 945, 1315, 946, .34, 12.67], ["rag 128", 1282, 92, 1008, 1343, 1017, .32, 14.76], ["rag 256", 1410, 92, 1040, 1441, 1054, .32, 15.64]],
};
const fms = v => Math.round(v).toLocaleString("en-US");
const pct = v => Math.round(v * 100) + "%";

VIZ.intro = el => {
  flow(el, [
    {title: "сім кроків PDF → артефакти репозиторію", steps: [
      {t: "1 · дизайн", d: "5.1, 5.3, 5.4, 6.1 D4, 6.3, 6.7, 7.1 A7/A8"}, {t: "2 · LLM-кут", d: "та сама задача на абстейнутих 31.2 %"},
      {t: "3 · baseline run", d: "zero-shot, prompt_sha256", kind: "train"}, {t: "4 · retrieval", d: "conf/llm.yaml + make index → 2,567"},
      {t: "5 · оцінка", d: "102 питання, hit@4, MRR, judge, sweep", kind: "train"}, {t: "6 · cost/latency", d: "p50/p95/cold, Wh, $"},
      {t: "7 · scorecard", d: "3 рядки Lab 3, тег lab-3", kind: "pick"}]},
  ]);
  bars(el, {groups: L3.tiers.map(([l, s, f]) => ({label: l, sub: s, vals: [f]})), series: [["macro-F1 на тих самих 102 рядках", "--s1"]],
    min: 0, max: .5, ystep: .1, w: 620, h: 250, label: "Чотири тири на evalset", fmt: f4});
  cap(el, "Реальні macro-F1 з README §6 (make llm-report з MLflow). LLM кращий за чемпіона на зрізі, де той утримується, але простий vote прецедентів кращий за будь-який LLM-рядок.");
};

VIZ.system = el => {
  flow(el, [
    {title: "інжест — make index (src/newsflow/llm/index.py)", steps: [
      {t: "Corpus", d: "17 сторінок гайду + 2,550 прецедентів"}, {t: "Chunk", d: "256 слів, overlap 16, [CATEGORY]"},
      {t: "Embed", d: "bge-small-en-v1.5, 384-d, CPU", kind: "frozen"}, {t: "Index", d: "pgvector: rag.chunks + index_meta", kind: "pick"}]},
    {title: "query path — newsflow.llm.assist (той самий код для оцінки і для Lab 4)", steps: [
      {t: "Question", d: "стаття з top-1 < 0.6"}, {t: "Retrieve", d: "4 guide + 6 прецедентів; перевірка rc1.…"},
      {t: "LLM", d: "Qwen2.5-3B AWQ на vLLM; classify_rag.md (hash)", kind: "train"}, {t: "Answer", d: "category ∈ 17 · reason · cited"}]},
    {title: "цикл оцінки — make llm-sweep", steps: [
      {t: "Evalset", d: "102 питання, sha256 на run"}, {t: "Run", d: "conf/llm.yaml + 1 override"},
      {t: "Metrics", d: "hit@4 · MRR@4 · F1 · judge + control"}, {t: "MLflow run", d: "params · metrics · хеші", kind: "pick"},
      {t: "change one", d: "chunk_size 64 / 128 / 256", kind: "warn", arrow: "↺"}]},
  ]);
  cap(el, "Схема за Diagram 4 і діаграмою evaluation loop із design 5.4/6.1; числа — з виводу make index і README. Пунктир — заморожене, зелена рамка — модель, синя — артефакт, що зберігається.");
};

VIZ.t_token = el => {
  flow(el, [{title: "один токен (схема)", steps: [
    {t: "tokenize", d: "1,410 токенів у RAG"}, {t: "prefill", d: "усі позиції паралельно → KV-кеш", kind: "train"},
    {t: "logits", d: "остання позиція → словник"}, {t: "sampler", d: "temperature 0 + JSON-граматика", kind: "pick"},
    {t: "decode ×N", d: "1 токен = 1 крок, читає всі ваги", kind: "warn", arrow: "↺"}]}]);
  const rw = row(el), a = cell(rw), b = cell(rw);
  bars(a, {groups: L3.runs.map(r => ({label: r[0], vals: [r[1]]})), series: [["токени промпту", "--s2"]],
    max: 1600, ystep: 400, w: 380, h: 240, label: "Токени промпту", fmt: fms});
  cap(a, "Реальні середні tokens in на виклик (README §6). RAG-промпт у 5.6× довший за zero-shot.");
  bars(b, {groups: L3.runs.map(r => ({label: r[0], sub: r[2] + " out", vals: [r[3]]})), series: [["p50, ms", "--s1"]],
    max: 1200, ystep: 300, w: 380, h: 240, label: "p50 latency", fmt: fms});
  cap(b, "Реальні p50 (102 послідовні виклики). 128 → 256: +128 токенів промпту при тих самих 92 вихідних дають лише +32 ms.");
};

VIZ.t_quant = el => {
  bars(el, {groups: [{label: "bf16 ваги", sub: "оцінка ≈ 6", vals: [6]}, {label: "AWQ 4-bit ваги", sub: "1.95 GiB", vals: [1.95]},
    {label: "пік із KV-кешем", sub: "util 0.85", vals: [6.1]}, {label: "Lab 5 бюджет", sub: "util 0.5", vals: [3.8]}],
    series: [["GiB", "--s3"]], max: 8, ystep: 2, w: 600, h: 250, label: "Пам'ять GPU", fmt: f2, ref: {v: 7.6, label: "карта ≈ 7.6 GiB"}});
  cap(el, "Реальні: 1.95 GiB ваг і пік 6.1 GiB (design 5.3, 6.3), 3.8 GiB при utilization 0.5 (коментар у поточному conf/llm.yaml). bf16 ≈ 6 GiB — оцінка з defense notes, не вимір; рівень карти — ілюстрація.");
};

VIZ.t_rag = el => {
  flow(el, [
    {title: "чотири блоки RAG — що міряє evalset", steps: [
      {t: "1 · Corpus", d: "гайд + прецеденти · не тестується", kind: "warn"},
      {t: "2 · Index", d: "chunk · embed · store · лише через sweep", kind: "frozen"},
      {t: "3 · Retrieve", d: "hit@4 0.7451 · MRR@4 0.5572", kind: "pick"},
      {t: "4 · Generate", d: "F1 0.4079 · judge 3.49 / 1.15", kind: "pick"}]},
  ]);
  cap(el, "Схема з реальними числами configured run (README §6). Синя рамка — блок, який evalset міряє напряму; жовта — не міряє (якість і свіжість корпусу: прецеденти закінчуються 2016 роком).");
};

VIZ.t_chunk = el => {
  const s = L3.sweep;
  linChart(el, {xs: s.cs, series: [{name: "hit@4", c: "--s1", v: s.hit4}, {name: "MRR@4", c: "--s2", v: s.mrr4},
    {name: "hit@1", c: "--s3", v: s.hit1, dash: true}, {name: "macro-F1", c: "--s4", v: s.f1}],
    ymin: .3, ymax: .8, ystep: .1, w: 640, h: 270, label: "Sweep chunk_size", xlabel: "chunk_size, слів (guide-чанків: 105 / 51 / 34)", fmt: f2});
  cap(el, "Реальні результати make llm-sweep (design 7.2). Немонотонно: 128 найгірший; hit@1 (пунктир) рухається проти hit@4. Обрано 256.");
};

VIZ.t_grounding = el => {
  flow(el, [
    {title: "Q6 — цитата поза контекстом", steps: [
      {t: "показано g1…g4, p1…p6"}, {t: "модель пише g6", kind: "warn"}, {t: "labels() не знає g6", d: "лишається як є"},
      {t: "citation_outside_context_rate", d: "3 / 102: q029, q089, q020", kind: "pick"}]},
    {title: "Q8 — чанк правильний, відповідь ні", steps: [
      {t: "hit@4 = 1"}, {t: "F1 низький", kind: "warn"}, {t: "prompts/classify_rag.md", d: "де контекст стає інструкцією", kind: "pick"},
      {t: "predictions.jsonl", d: "reason цитує правило? → модель : промпт"}]},
  ]);
  bars(el, {groups: [{label: "RAG 256", sub: "LLM читає контекст", vals: [.4079]}, {label: "vote", sub: "той самий retrieval", vals: [.4730]}],
    series: [["macro-F1", "--s1"]], min: 0, max: .5, ystep: .1, w: 420, h: 220, label: "Retrieval vs generation", fmt: f4});
  cap(el, "Реальні числа (README §6). Прецеденти несуть правильну відповідь частіше, ніж модель її використовує, тож баг у генерації — у промпті («evidence, not votes»).");
};

VIZ.t_prompts = el => {
  flow(el, [{title: "промпт → run (src/newsflow/llm/prompts.py, evaluate.py)", steps: [
    {t: "prompts/classify_rag.md", d: "коментар · system · --- · user"}, {t: "sha256 файлу", d: "a6a0c7b7a00b1b27…", kind: "pick"},
    {t: "Template.substitute", d: "забутий $x → помилка", kind: "warn"}, {t: "vLLM"}, {t: "MLflow run", d: "tag prompt_sha256 + файл в artifacts", kind: "pick"}]},
    {title: "три файли, три хеші (configured run)", steps: [
      {t: "classify_rag.md", d: "a6a0c7b7a00b1b27…"}, {t: "classify_zeroshot.md", d: "7859b5c614b7e1f9…"}, {t: "judge_grounded.md", d: "9e102bfb9b8cd307…"}]}]);
  cap(el, "Схема шляху промпту; хеші — реальні, з таблиці «What the configured run was answered with» у README §6.");
};

VIZ.t_judge = el => {
  const s = L3.sweep;
  bars(el, {groups: s.cs.map((c, i) => ({label: `chunk ${c}`, sub: `Δ ≈ ${(s.judge[i] - s.ctrl[i]).toFixed(2)}`, vals: [s.judge[i], s.ctrl[i]]})),
    series: [["real reason", "--s1"], ["control: чужий reason", "--s5"]], min: 0, max: 5, ystep: 1, w: 560, h: 250, label: "Judge real vs control", fmt: f2});
  cap(el, "Реальні середні оцінки судді 1–5 (design 7.2). Контроль — reason іншої статті з тим самим контекстом; поблажливий суддя дав би високий контроль. Δ з округлених середніх; defense notes: 2.23–2.34.");
};

VIZ.t_evalset = el => {
  bars(el, {groups: [["0.1–0.2", 4], ["0.2–0.3", 14], ["0.3–0.4", 29], ["0.4–0.5", 25], ["0.5–0.6", 30]].map(([l, v]) => ({label: l, vals: [v]})),
    series: [["питань", "--s2"]], max: 35, ystep: 5, w: 520, h: 240, label: "Впевненість чемпіона на evalset", fmt: v => v});
  cap(el, "Реальний розподіл champion_confidence у eval/llm_evalset.jsonl (102 питання, усі < τ = 0.6; медіана 0.41). Чемпіон правий на 28 зі 102, на HOME & LIVING — на 0 із 6.");
};

VIZ.t_vectordb = el => {
  flow(el, [
    {title: "pgvector у складі — обрано (7.1 A8)", steps: [
      {t: "dwh / raw", d: "тексти й мітки прецедентів"}, {t: "одна транзакція", d: "DROP + CREATE vector(384) + meta", kind: "pick"},
      {t: "точний скан <=>", d: "2,584 рядки, мс; тай-брейк chunk_id"}, {t: "один бекап"}]},
    {title: "Qdrant — відхилено на цьому масштабі", steps: [
      {t: "друга копія даних", kind: "warn"}, {t: "індекс і meta в різних сховищах", d: "немає атомарності", kind: "warn"},
      {t: "HNSW, payload-фільтри", d: "виграє з ~1M векторів"}, {t: "міграція", d: "warehouse.nearest — одна функція", kind: "pick"}]},
  ]);
  cap(el, "Схема порівняння з design 7.1 A8 і src/newsflow/warehouse.py; 2,584 рядки — вивід make index.");
};

VIZ.t_freshness = el => {
  flow(el, [
    {title: "корпус змінився: порядок дій", steps: [
      {t: "правка сторінки / reload складу"}, {t: "make index", d: "2,567 doc · ix.… · corpus_sha256", kind: "train"},
      {t: "make llm-eval MODE=rag", d: "той самий evalset"}, {t: "make llm-report", d: "README + 7.2", kind: "pick"}]},
    {title: "захист від skew", steps: [
      {t: "chunk_size змінено без index", d: "rag_config_version ≠", kind: "warn"}, {t: "IndexMismatchError", d: "Retriever відмовляє", kind: "pick"},
      {t: "sweep упав на 64", kind: "warn"}, {t: "finally: index.build(base)", kind: "pick"},
      {t: "склад перезавантажено", d: "лише corpus_sha256 ≠ — ще не перевіряється", kind: "warn"}]},
  ]);
  cap(el, "Схема з src/newsflow/llm/sweep.py, retrieve.py, index.py. Жовте — ситуація, синє — що її ловить; останній випадок поки не захищено.");
};

VIZ.t_infer = el => {
  const rw = row(el), a = cell(rw), b = cell(rw);
  bars(a, {groups: L3.runs.map(r => ({label: r[0], vals: [r[7]]})), series: [["API-еквівалент, $/міс", "--s4"]],
    max: 60, ystep: 15, w: 400, h: 240, label: "API $ per month", fmt: f2, ref: {v: 50, label: "оцінка 6.7: $50"}});
  cap(a, "Реальні: ті самі виміряні токени × $0.30 / $2.50 за M × 24,000 викликів (README §6). Стеля M13 — $100.");
  hbars(b, {rows: [["self-hosted", .04, "--good"], ["API, rag 256", 15.64, "--s4"], ["оцінка 6.7", 50, "--muted"]],
    min: 0, max: 60, w: 400, label: "$ per month", fmt: v => "$" + v});
  cap(b, "Реальні: локально 15 mWh/виклик × $0.104/kWh ≈ $0.04 на місяць; API $15.64. Оцінка 6.7 — до вимірів.");
};

VIZ.t_rlhf = el => {
  flow(el, [{title: "RLHF (схема)", steps: [
    {t: "SFT", d: "демонстрації людей", kind: "train"}, {t: "порівняння", d: "люди ранжують відповіді"},
    {t: "reward model", d: "r(x, y) замість людини в циклі", kind: "pick"}, {t: "PPO + KL", d: "max r − β·KL(π‖π_SFT)", kind: "train"}]},
    {title: "паралель у лабі (схема)", steps: [
      {t: "LLM-as-judge", d: "автоматичний оцінювач"}, {t: "ризик", d: "поблажливість / гладкий текст", kind: "warn"},
      {t: "контроль", d: "3.49 vs 1.15", kind: "pick"}]}]);
  cap(el, "Ілюстрація етапів RLHF; числа судді — реальні (design 7.2).");
};

VIZ.t_ops = el => {
  const rw = row(el), a = cell(rw), b = cell(rw);
  bars(a, {groups: L3.runs.map(r => ({label: r[0], vals: [r[6]]})), series: [["частка закешованих токенів промпту", "--s3"]],
    max: 1, ystep: .25, w: 400, h: 240, label: "Prefix-cache share", fmt: pct});
  cap(a, "Реальні cached_tokens_share (README §6). Однаковий system-префікс zero-shot кешується; RAG-контекст щоразу інший.");
  bars(b, {groups: L3.runs.map(r => ({label: r[0], vals: [r[2]]})), series: [["вихідні токени", "--s2"]],
    max: 120, ystep: 30, w: 400, h: 240, label: "Tokens out", fmt: fms});
  cap(b, "Реальні tokens out на виклик — найдешевший детектор підміни моделі: інша модель інакше багатослівна.");
};

VIZ.t_baseline = el => {
  bars(el, {groups: L3.tiers.map(([l, s, f, a]) => ({label: l, sub: s, vals: [f, a]})),
    series: [["macro-F1", "--s1"], ["agreement", "--s2"]], min: 0, max: .6, ystep: .1, w: 640, h: 260, label: "Same metric, same rows", fmt: f3});
  hbars(el, {rows: [["zero-shot rescued", 25.5, "--good"], ["zero-shot broken", -12.7, "--bad"], ["RAG rescued", 28.4, "--good"], ["RAG broken", -9.8, "--bad"]],
    min: -20, max: 35, w: 520, label: "Rescued vs broken", fmt: v => (v > 0 ? "+" : "") + v + "%"});
  cap(el, "Реальні числа README §6. Rescued — частка всіх 102 рядків, де чемпіон помилявся, а LLM ні; broken — навпаки. Agreement LLM = 27.5 % + rescued − broken.");
};

VIZ.ex_tail = el => {
  bars(el, {groups: [...L3.runs.map(r => ({label: r[0], vals: [r[3], r[4], r[5]]})), {label: "умова Q3", sub: "гіпотетично", vals: [4000, 15000, null]}],
    series: [["p50", "--s1"], ["p95", "--s2"], ["cold", "--s3"]], min: 0, max: 16000, ystep: 4000, w: 660, h: 260, label: "Latency, ms", fmt: fms,
    ref: {v: 5000, label: "бюджет 6.3: p95 ≤ 5 s"}});
  cap(el, "Реальні p50 / p95 / cold для чотирьох run'ів (README §6) поруч зі сценарієм із питання (4 s / 15 s, не наш вимір). Наш p95/p50 ≈ 1.3–1.4, у сценарії 3.75.");
};

VIZ.ex_hitmrr = el => {
  let mode = "ours";
  const box_ = H("div");
  const draw = () => {
    box_.innerHTML = "";
    const g = mode === "ours"
      ? [{label: "hit@4", vals: [.7451]}, {label: "MRR@4", vals: [.5572]}, {label: "hit@1", vals: [.4412]}, {label: "MRR / hit", vals: [.5572 / .7451]}]
      : [{label: "hit@5", vals: [.9]}, {label: "MRR", vals: [.3]}, {label: "hit@1 ≤", vals: [.15]}, {label: "MRR / hit", vals: [1 / 3]}];
    bars(box_, {groups: g, series: [[mode === "ours" ? "наш configured run (chunk 256)" : "сценарій з умови Q7", mode === "ours" ? "--s1" : "--s5"]],
      max: 1, ystep: .25, w: 520, h: 240, label: "Hit rate vs MRR", fmt: f3});
  };
  segButtons(el, [["ours", "наш run"], ["q7", "умова Q7"]], mode, k => { mode = k; draw(); });
  el.appendChild(box_); draw();
  cap(el, "Наш run — реальні метрики (design 7.2). Умова Q7 — гіпотетична; hit@1 ≤ 0.15 виведено з MRR ≥ h₁ + (0.9 − h₁)/5. MRR/hit — середнє 1/rank серед влучань.");
};

VIZ.ex_cost = el => {
  hbars(el, {rows: [["API: 1,410 in", 423, "--s2"], ["API: 92 out", 230, "--s4"], ["API: разом", 653, "--s1"], ["локально: 15 mWh", 1.6, "--good"]],
    min: 0, max: 750, w: 560, label: "Cost per call, micro-dollars", fmt: v => v + " µ$"});
  cap(el, "Розрахунок з реальних токенів і потужності (README §6, conf/llm.yaml: $0.30 / $2.50 за M, $0.104/kWh). 6 % токенів (вихід) дають 35 % API-вартості.");
};

VIZ.m_config = el => {
  flow(el, [{title: "conf/llm.yaml → хеші на кожному run", steps: [
    {t: "retrieval:", d: "chunk 256 · overlap 16 · bge-small · top_k 4 + 6"}, {t: "rag_config_version", d: "rc1.7483c0b3035b", kind: "pick"},
    {t: "rag.index_meta", d: "записано при make index"}, {t: "Retriever", d: "≠ → IndexMismatchError", kind: "warn"}]},
    {title: "override лише для sweep", steps: [
      {t: "settings.load(['retrieval.chunk_size=64'])"}, {t: "deepcopy + set", d: "невідомий ключ → KeyError"},
      {t: "llm_config_sha256", d: "хеш ефективного конфігу", kind: "pick"}]}]);
  cap(el, "Схема з src/newsflow/llm/settings.py і retrieve.py; rc1.7483c0b3035b — реальний rag_config_version configured run (README §6).");
};

VIZ.m_index = el => {
  const s = L3.sweep, rw = row(el), a = cell(rw), b = cell(rw);
  bars(a, {groups: s.cs.map((c, i) => ({label: `chunk ${c}`, vals: [s.chunks[i]]})), series: [["guide-чанків", "--s2"]],
    max: 120, ystep: 30, w: 380, h: 230, label: "Guide chunks", fmt: v => v});
  cap(a, "Реальні (design 7.2; перевірено перерахунком chunk_words по 17 сторінкам, 261–349 слів).");
  hbars(b, {rows: [["guide-чанки", 34, "--s2"], ["прецеденти", 2550, "--s1"], ["рядків разом", 2584, "--s3"]],
    min: 0, max: 3000, w: 380, label: "Index rows", fmt: fms});
  cap(b, "Реальний вивід make index (README §6): 2,567 документів = 17 + 2,550; 2,584 рядки = 34 + 2,550; 39.4 s.");
};

VIZ.m_serve = el => {
  flow(el, [{title: "make llm-serve (serve.py) → client.py", steps: [
    {t: "conf/llm.yaml", d: "serve.* + llm.model"}, {t: "uvx vllm==0.30.0", d: "окреме середовище", kind: "frozen"},
    {t: "vllm serve …-AWQ", d: "--served-model-name, --seed, --enable-prompt-tokens-details", kind: "train"},
    {t: "OpenAI SDK", d: "base_url · max_retries=0 · json_schema strict"}, {t: "Completion", d: "usage tokens · cached · latency", kind: "pick"}]}]);
  cap(el, "Схема з src/newsflow/llm/serve.py і client.py; версії і прапорці — з conf/llm.yaml на тезі lab-3.");
};

VIZ.m_assist = el => {
  flow(el, [{title: "Assist.suggest(headline, dek)", steps: [
    {t: "article_text", d: "headline — dek"}, {t: "Retriever.search", d: "embed_query → 4 guide + 6 precedent"},
    {t: "render", d: "[g1]… [p1] filed under X…"}, {t: "LLM", d: "1,410 in / 92 out, p50 1,040 ms", kind: "train"},
    {t: "parse", d: "JSON → category ∈ 17", kind: "pick"}, {t: "labels → chunk_id", d: "невідома лишається"}]}]);
  cap(el, "Схема з src/newsflow/llm/assist.py; токени і латентність — реальні середні configured run (README §6).");
};

VIZ.m_eval = el => {
  hbars(el, {rows: [["hit@4", .7451, "--s1"], ["MRR@4", .5572, "--s1"], ["vote F1", .4730, "--s3"], ["RAG F1", .4079, "--s2"],
    ["tier 1 F1", .2926, "--muted"], ["judge Δ / 5", 2.34 / 5, "--s4"], ["outside-ctx", 3 / 102, "--bad"], ["invalid", 1 / 102, "--bad"]],
    min: 0, max: 1, w: 560, label: "One run", fmt: f3});
  cap(el, "Реальні метрики одного run'у tier3-rag-cs256-k4 (README §6), нормовані до 0–1 (judge_discrimination 2.34 поділено на 5).");
};

VIZ.m_sweep = el => {
  const s = L3.sweep;
  bars(el, {groups: s.cs.map((c, i) => ({label: `chunk ${c}`, sub: `${fms(s.tokIn[i])} tok in`, vals: [s.f1[i], s.hit4[i]]})),
    series: [["macro-F1", "--s1"], ["hit@4", "--s2"]], min: .2, max: .8, ystep: .1, w: 600, h: 260, label: "Sweep result", fmt: f3,
    ref: {v: .4730, label: "vote 0.4730"}});
  cap(el, "Реальні run'и make llm-sweep (design 7.2). Пунктир — vote прецедентів; жоден LLM-рядок його не перевищує. Tier 1 = 0.2926 (нижче шкали).");
};
