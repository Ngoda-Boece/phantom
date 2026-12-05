# Contributing

Open an issue before a large change.

```bash
pip install -r requirements.txt && python -m playwright install chromium
python -m pytest                 # everything, about 40 s
python -m pytest -m "not e2e"    # fast tests only
```

Rules: repairs change selectors only, never actions, values or expected results; status comes from `junit.xml` only; any new destructive verb goes into both checks (parse time and before each click).
