# GEO audit for food brands: are you cited by AI assistants?

**Sample audit (live):** https://bertrandxipi.github.io/geo-audit-food-brands/ · [PDF](docs/sample-audit.pdf)

![Two-page GEO audit generated from archived AI answers](docs/preview.png)

A reproducible pipeline that measures whether a food producer or online grocer is cited by AI assistants
(Claude with web search today; ChatGPT, Google AI Mode / AI Overviews and Perplexity through the same archive
format), explains why, and produces a two-page audit with a 30-day action plan. Every figure in the audit links
back to a raw, hashed AI answer on disk.

The published sample is an internal demo case: an unpublished interactive map of French AOP cheeses and their
producers. It scores 0 %, as expected for a project that is not online yet; the audit shows who the assistants cite
instead and which sources to earn. Audits of real brands produced with this tool are not published here.

## Method

| Step | Script | What is archived |
|---|---|---|
| Measure | `scripts/mesurer.py` | `resultats/<slug>/<timestamp>/`: `meta.json` (panel, CLI versions, prompt, cost), `reponses.jsonl` (date, engine, model, exact question, answer, URLs consulted, path + sha256 of the raw stream), `brut/` (full CLI stream) |
| Analyse | `scripts/analyser.py` | `analyse.json`, `requetes.csv`: brand cited or not, rank, competitors, cited sites; each aggregate keeps the list of answer ids |
| Stability | `scripts/comparer.py` | `comparaison.json`: same questions word for word, same ids, rate difference between two runs |
| Signals | `scripts/signaux.py` | raw search results, home page, robots.txt, llms.txt for the brand and 3 competitors |
| Report | `scripts/rapport.py` | `audits/<slug>/`: HTML, PDF, Markdown and `preuves.csv`; wording comes from `templates/regles.json` |

- **Panel**: 20 to 30 questions per brand: brand (M), category (C) and comparison (K) questions, plus aliases,
  domains and competitors (`panels/carte-aop-fromages.json`).
- **Spontaneous citation rate** = answers naming the brand (alias or link to its domain) / answers to questions
  that do not name it. Three repetitions per question; a second run checks stability, because a single rate can
  suggest a gap that is only noise.
- **Measured vs assumed**: each finding is tagged green when counted in archived files, ochre when it relies on
  the Ahrefs study of brand visibility in AI (correlation between web/YouTube mentions and AI visibility, not
  causation). No result is promised.
- **Neutral runs**: `claude -p` runs from an empty temporary folder with WebSearch only, no memory, settings or MCP,
  so the measurement is not biased by the operator's context.
- **No scraping** of ChatGPT or Google: those engines go through an assisted manual entry (`scripts/saisie.py`)
  that stores pasted answers in the same format.

## Run

```bash
python3 scripts/mesurer.py panels/<slug>.json --moteurs claude --reps 3   # about 0.05 USD and 25 s per answer, 4 in parallel
python3 scripts/analyser.py resultats/<slug>/<timestamp>
python3 scripts/comparer.py resultats/<slug>/<run1> resultats/<slug>/<run2>
python3 scripts/signaux.py panels/<slug>.json
python3 scripts/rapport.py panels/<slug>.json
scripts/verif_secrets.sh
```

Requires Python 3 and the Claude Code CLI. Optional engines read `GEMINI_API_KEY` / `PERPLEXITY_API_KEY` from the
environment. The panel, audit texts and code comments are in French.

## Stack

Python 3, Claude Code CLI in headless mode as the measured engine, HTML template rendered to PDF.

## Human × AI

Bertrand framed the offer (audit, then evaluation, then deployment for food e-merchants), chose the metric
definitions, the rule that every number must point to a raw answer, and the line between measured and assumed.
Claude Code agents wrote the scripts, ran the measurements and generated the audits; Bertrand reviews each audit
before deciding whether it is ever sent.

## License

MIT for the code. Archived AI answers and search results are kept as evidence for the sample case only.
