# Development and verification

Install dependencies as described in README. Install the additional Django and Flask examples with `uv pip install -r requirements-examples.txt` and run `npm ci`. Stop the running app first. Reserve loopback ports 8711, 8712, 18991 through 18996 and, for browser testing, 5173. Run the following from the checkout.

```sh
npm run build
./verify
./verify browser
```

The verification script uses Git for disposable test revisions, launches five paired framework examples, creates temporary SQLite databases and random QA credentials, starts loopback processes and removes its workspace on exit. Never point tests at production. The write-method tests target only a disposable in-process HTTP fixture. Raw pytest expects the verification harness.

The browser suite uses installed Chrome by default. For Firefox, install its Playwright build with node_modules/.bin/playwright-core install firefox and run QA_BROWSER=firefox ./verify browser. CI runs both variants. Each checks three viewport sizes and uses axe-core on Home and Lab. The account lifecycle suite also exercises owner registration, sign-in, password changes, recovery and sign-out with desktop and mobile layout checks.

Keep adapter restrictions in adapter.py, session handling in accounts.py and assertion logic in api.py. Add regression cases for failures as well as corrected behavior. Never commit databases, tokens, environment files or private reports.
