# Defense-prep pages — how one is made

One page per lab: `docs/prep/lab-N.html`, built by `python3 docs/prep/build.py N` from

- `docs/prep/template.html` — shared layout, CSS, chart helpers, renderer (do not edit);
- `docs/prep/lab-N.json` — the content;
- `docs/prep/lab-N.viz.js` — one chart/diagram function per section (optional per section).

The model for tone and depth is a defense-prep page made for a computer-vision course (MIL on
CAMELYON-16). Its HTML is at
`/home/v.moisieiev/.claude/projects/-home-v-moisieiev-Documents-GitHub-mlops/1b2fbec4-e0bd-4090-867a-3fce0b6399f3/tool-results/artifact-ca1b286f-1796639326-a2e3.html`.
Line 610 is one 285 KB JSON line — never `Read` it whole. Look at 2–3 sections with python:

```bash
python3 - <<'EOF'
import json, re
t = open("<that path>").read()
d = json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', t, re.S).group(1))
for sid in ("intro", "abmil", "m_train"):
    s = next(x for x in d["sections"] if x["id"] == sid)
    print(s["summary"], "\n", s["oneliner"], "\n", d["full"][sid][:4000], "\n=====")
print(d["cheat"])
EOF
```

and its chart code with `sed -n '374,420p' <that path>`.

## What the page is for

A student defends the lab orally. The grader asks (a) about the code and the decisions in this
repository, (b) theory questions from the lab's appendix, (c) sometimes a short written exercise.
The page must let the student revise everything in one place: for each topic a short summary with
**the real numbers of this project**, one paragraph to say aloud, a chart or diagram built on real
numbers, and a full answer with the follow-up questions a grader is likely to ask.

Read the lab PDF first to learn its grading scheme and appendix; put that scheme in the `lede`.

## `lab-N.json`

```json
{
  "meta": {
    "title": "Lab N Defense Review",                 // 2–4 words, English, no colon
    "eyebrow": "KSE MLOps · Lab N · підготовка до захисту",
    "h1": "<short Ukrainian title of what the lab is about>",
    "lede": "<2–4 sentences: what was built, the grading scheme from the PDF, how to use the page>",
    "search_hint": "напр. <3 terms a student would search>",
    "key": "mlops-lab-N-done"                         // localStorage key, unique per lab
  },
  "chip": {"Огляд": "o", "Теорія": "t", "Вправи": "e", "Практика": "p"},
  "cheat": [["<label>", "<one line of the key numbers/facts>"], ...],   // 8–14 rows
  "sections": [
    {"id": "intro", "part": "Огляд", "title": "...", "summary": "<ul><li>...</li></ul>", "oneliner": "..."},
    ...
  ],
  "full": {"intro": "<markdown>", ...}               // one entry for every section id
}
```

- Parts, in this order: `Огляд` (1–2 sections: the lab in one card, the system map), `Теорія` (one
  section per appendix theory question or per concept the lab teaches), `Вправи` (only if the lab has
  written exercises or numeric/design tasks — solve them step by step), `Практика` (code walkthrough:
  one section per subsystem — which files, which functions, what each step does, why it was built
  that way, what breaks if changed; ids prefixed `m_`).
- 16–26 sections in total. Every appendix question of the lab must be covered by some section.
- `summary`: HTML `<ul>` of 4–7 `<li>`; bold the numbers (`<b>`), code in `<code>`. Real numbers
  from this repo only.
- `oneliner`: 2–4 sentences the student can say aloud as the answer. Plain text, no HTML.
- `full`: markdown (rendered by marked, GFM). 2 500–7 000 characters each. Structure like the model:
  a one-line roadmap, `---`, then `## 1. …` numbered sections (intuition → mechanism/formulas or
  config → how it is in our code with file paths and short real snippets → numbers we measured →
  trade-offs/what we would change), ending with `## Можливі запитання` — 4–8 likely follow-ups, each
  `**Q:** …` followed by a short answer. Code blocks fenced with a language.
- Language: Ukrainian prose; identifiers, commands, file paths, metric names stay as in the code.
  Write like a strong student explaining, not like marketing. No emoji.

## Accuracy rules (these matter more than length)

- Every number must come from this repository: README.md, docs/design.md, docs/defense-notes.md,
  docs/evidence/*, eval/*, reports in the repo, or the code/config. If you cannot find a number,
  do not invent one — describe qualitatively.
- Figures that illustrate a concept rather than report a measurement are labelled «схема» or
  «ілюстрація» in their caption; measured ones say «Реальні …» and name the source file.
- `docs/defense-notes.md` already holds written answers to each lab's Appendix 2 — use them as the
  backbone of the Теорія sections, but restructure and extend; do not paste them verbatim.
- Paths you cite must exist (check with `ls`/`grep`). The lab's state is git tag `lab-N`
  (`git show lab-N:path`); the current tree is a superset — say so when a file was added later.

## `lab-N.viz.js`

Plain JS, executed in the page; define `VIZ.<section id> = el => { ... }`. Aim for a visual in
at least 60 % of sections. Helpers already in the template (signatures):

```js
flow(el, [{title, steps: [{t, d, kind}]}])        // pipeline of boxes; kind: "frozen"|"train"|"pick"|"warn"
bars(el, {groups:[{label, sub, vals:[...]}], series:[[name, "--s1"]], min, max, ystep, w, h, label, fmt, ref:{v,label}, minw})
hbars(el, {rows:[[name, value, "--s2"]], min, max, w, label, fmt})       // signed horizontal bars
linChart(el, {xs:[...], series:[{name, c:"--s1", v:[...], dash}], ymin, ymax, ystep, w, h, label, xlabel, ylabel, fmt})
scatter(el, {pts:[{name, x, y, c, dx, dy, anchor}], lo, hi, step, w, h, label, xlabel, ylabel})
row(el) / cell(row)                                 // side-by-side panels
segButtons(el, [[key, label], ...], initKey, onChange)   // toggle for small interactive charts
cap(el, "caption")                                  // always add a caption saying what is shown and where it is from
legend(el, [[name, "--s1"]]);  box(el, w, h, label, minw) + S()/T() for custom SVG
f2/f3/f4 number formatters
```

Colours are CSS variables only: `--s1 --s2 --s3 --s4 --s5` (series), `--good --bad --warn`,
`--accent --muted --ink --line --soft`. Never hard-code hex colours. Keep text short inside SVG.

## Build and check

```bash
python3 docs/prep/build.py N
```

It must print `N sections rendered … 0 visual errors` and exit 0. Fix and rebuild until it does.
Do not publish anything, do not commit, do not touch files outside `docs/prep/lab-N.*`.
