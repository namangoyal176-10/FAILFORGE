# Development
Run ./start on a fresh installation and use a second terminal for npm run build and .venv/bin/python -m pytest -q. Tests write demo records and cancel an active test. Use a dedicated checkout.

Extend checks in api.py and request-scoped behavior in demo.py. Add failing and corrected fixtures for new scenarios. Keep the loopback policy and include no databases or reports in commits.

Run `node browser.mjs` with Chrome installed and the three local servers running. The browser suite registers QA projects and runs comparisons at 1440, 768 and 375 CSS pixels. Use a fresh checkout with no extra FORGE_PORT configured. Playwright Core uses the installed Chrome channel. GitHub Actions runs both suites on runner-local services.
