# Contributing

Thanks for helping! This project is intentionally small and dependency-free.

## Ground rules

1. **Standard library only.** The tool must keep running on PCs where `pip` is not allowed.
   Please do not add runtime dependencies.
2. **No real data.** Never commit real XML dumps, VINs, serial numbers or customer reports.
   Use the synthetic helpers in `tests/helpers.py` (`encode_header`, `encode_sample`, `build_xml`).
3. **Spec changes need tests.** If a scale or bit position changes, update
   `docs/DECODING.md` and `tests/test_decoder.py` in the same pull request.

## Workflow

```bash
git checkout -b my-change
python -m unittest discover -s tests -v
ruff check .                      # optional: pip install ruff
git commit -m "Describe the change"
```

Open a pull request against `main`; CI runs the tests on Windows and Linux for
Python 3.10 – 3.14.

## Style

- Follow the existing code style (`ruff check .` must pass; line length 120).
- Keep functions short and comment the *why*, not just the *what*.
- The code comments are in Spanish; English is welcome in docs, issues and pull requests.

## Reporting bugs

Use the bug-report template and attach a sanitized or synthetic XML. Never attach real customer data.
