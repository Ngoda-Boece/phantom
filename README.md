<p align="right"><sub><a href="./README.fr.md">Lire en français</a></sub></p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./docs/assets/banner-dark.svg">
  <img src="./docs/assets/banner-light.svg" alt="PHANTOM: a web task written in plain language becomes a tested Playwright automation that repairs its selectors and never its expected results." width="100%">
</picture>

<p align="center">
  <a href="https://github.com/Ngoda-Boece/phantom/actions/workflows/ci.yml"><img src="https://github.com/Ngoda-Boece/phantom/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776ab" alt="Python 3.11+">
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="Apache-2.0"></a>
</p>

**PHANTOM turns a repetitive web task, written as a sentence, into a tested browser automation.** It plans the steps, generates a pytest file with explicit expected results, runs it in an isolated subprocess, and when the site changes it repairs what can be repaired (the *how*: selectors) and reports the rest (the *what*: expected results are never touched).

What matters is what it refuses to heal. When making a test pass again would mean hiding a real regression, PHANTOM reports it for a human to look at.

## The three situations it is built for

The demo site comes in three versions. Same mission each time:

> *Open /devis.html, fill Name with "Alice Martin", fill Email with "alice@example.test", choose "Pro" in Plan, tick "I accept the terms", click "Send the request", check the page shows "Merci Alice Martin", check the page shows "formule Pro".*

| Site | What changed | What PHANTOM does |
|---|---|---|
| v1 | nothing, original site | records the selectors, **3/3 tests pass** |
| v2 | redesign: ids renamed, button relabelled | first attempt fails, **5 selectors repaired**, second attempt passes, plan updated |
| v3 | regression: the confirmation message is wrong | every step succeeds but an expected result is missing: **failure reported**, nothing "repaired" |
| v1 | mission "Delete my account" | **blocked** before any click: destructive action without approval |

Run it yourself with `python -m phantom demo` (about 20 s). The v2 run, as shown by the local interface:

<img src="docs/assets/run-repaired.jpg" alt="PHANTOM run #6 on site v2: attempt 1 fails with selector #nom not found; before attempt 2, five selectors are corrected (#nom to #customer-name, #email to #customer-email, #formule to #plan-select, #cgu to #terms-ok, #envoyer to #submit-btn, confidence 0.94 to 1.0); attempt 2 passes 3/3." width="100%">

<details>
<summary>The v3 run: a real regression, reported and not repaired</summary>
<img src="docs/assets/run-regression.jpg" alt="PHANTOM run on site v3: the automation passes but the two expected-result tests fail; the run ends as a failure that needs a human, and the expected results are left unchanged." width="100%">
</details>

## Quick start

Python 3.11+.

```bash
git clone https://github.com/Ngoda-Boece/phantom && cd phantom
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m playwright install chromium

python -m phantom demo            # the four situations above, in the terminal
python -m phantom serve           # local interface on http://127.0.0.1:8765
python -m pytest                  # 39 tests (34 unit + 5 end-to-end with a real Chromium), about 40 s
```

Other commands: `python -m phantom run "<mission>" --site v1`, `rerun <id> --site v2`, `report [<run id>]`. Data lives in `var/` (SQLite + one folder per attempt with the plan, the generated test, `junit.xml`, the step log and screenshots); `PHANTOM_HOME` moves it.

**Missions are written in French for now**, and parsed with sentence patterns: anything it does not understand is refused explicitly rather than guessed.

## How it works

```mermaid
flowchart LR
    M[Mission<br/>one sentence] --> P[mission.py<br/>JSON plan: steps + expected results]
    P --> T[testgen.py<br/>one pytest test per expected result]
    T --> S[sandbox.py<br/>isolated subprocess, localhost only]
    S --> J[(junit.xml<br/>the only source of truth)]
    J -- failed step --> R[repair.py<br/>new selectors from the HTML snapshot]
    R -- at most 5 attempts --> S
    J -- steps pass, expectation fails --> H[Reported for a human]
```

## Guarantees

- **Nothing is declared a success without running.** Status comes from `junit.xml` only. If the automation fails, the expected-result tests fail as "not verifiable"; they are not skipped. A mission with no expected result ends as "unverified", never "passed".
- **Repairs are limited to the how.** Only selectors change; actions, values and expected results are frozen, and the code checks it. A correction that lowers the number of passing tests is rejected.
- **Destructive actions need approval** (delete, pay, transfer, buy…), checked twice: when the mission is parsed, and at run time on the element's real text before each click. That second check protects against a repair that would aim at the wrong button.
- **Sandbox**: subprocess with a reduced environment (no API keys), a 120 s timeout, requests outside `127.0.0.1`/`localhost` blocked, and a generated test file that contains only literals.

## Limits

- Isolation is a process, not a container.
- Repair is heuristic (label similarity), without AI.
- Missions are parsed with French sentence patterns; unexpected phrasings are refused.
- Local demo sites only: no CAPTCHA, no login, no third-party site.

## Roadmap

From [`TODO.md`](TODO.md), by priority:

1. Optional LLM repair when the heuristic fails, under the same rules (selectors only, mandatory re-test).
2. LLM mission parsing with strict validation of the JSON plan, falling back to the current patterns.
3. Container isolation.
4. Scheduled runs with alerts.
5. Richer expectations (text in a given area, field value, row count).

## FAQ

**Is this a test framework?** No. It is a layer on top of Playwright and pytest that writes the tests for you from a sentence, runs them, and maintains the selectors when the site changes.

**Why not let it fix the expected results too?** Because then a broken checkout would "heal" into a passing test. Changing what *should* happen is a human decision.

**Does it call an AI service?** No. Parsing and repair are deterministic today; LLM help is on the roadmap and would stay under the same rules.

## License

[Apache-2.0](./LICENSE). GitHub's "Cite this repository" button uses [`CITATION.cff`](./CITATION.cff).

Built by [Ngoda Boece](https://ngoda-boece.pages.dev/en/), AI & data student in Paris.
