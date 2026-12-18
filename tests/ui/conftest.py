"""Guard: tests/ui holds standalone Playwright harness scripts, not pytest tests.

They are deliberately NOT collected by `pytest tests/`, `make test`, `make test-all`
or `make e2e`. Run them via `make ui-e2e` / `make ui-zh-smoke` (optional,
browser-driven acceptance checks) -- see tests/ui/README.md.
"""

collect_ignore_glob = ["*"]
