# Poultry Ledger

Replaces the farm's Google Sheet with a ledger where every bird, cost, sale and
M-Pesa receipt is tied to a batch, anything that does not balance is flagged,
and profit only counts money actually received.

* **backend/**: Flask API (Python 3.8+), PostgreSQL, Alembic migrations.
* **frontend/**: React (JSX) app built with Vite, mobile-first. The build is
  served by Flask from the same address. It installs to the home screen and works offline.

## Run it

```bash
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # set DATABASE_URL and SECRET_KEY
flask --app wsgi db upgrade     # create or upgrade the tables
flask --app wsgi create-user --phone 07XXXXXXXX --name "Owner name" --role owner
flask --app wsgi run --host 0.0.0.0 --port 5000
```

Build the app once (and after every frontend change) so Flask can serve it:

```bash
cd frontend
npm install
npm run build                    # writes frontend/dist, served by Flask at /
```

Open `http://<computer-ip>:5000` on a phone on the same network.

While working on the frontend, run Vite's dev server instead (hot reload;
`/api` is proxied to Flask on port 5000):

```bash
cd frontend && npm run dev       # http://localhost:5173
```

To try it with the spec's sample farm (batch 2026-B07, 306 chicks, 21 dead,
7 stolen, 170 sold to nine buyers for KES 62,750):

```bash
flask --app wsgi seed-demo      # users 0700000001/2/3, password changeme123
```

For production run behind gunicorn and HTTPS (the service worker and the
offline install need HTTPS on anything other than localhost):

```bash
pip install gunicorn
APP_CONFIG=prod gunicorn -w 3 -b 0.0.0.0:8000 wsgi:app
```

Always set `APP_CONFIG=prod` on a live system. It then refuses to start unless
`SECRET_KEY` is a private value of at least 32 characters, and it won't load the
demo accounts, whose password is public.

## Tests

```bash
cd backend && pytest -q          # API: spec section 8, section 6 messages, roles, offline conflicts, matching, reports
cd frontend && npm test          # forms: balance chip, cause rules, fractional birds, offline queue
```

`npm run test:live` renders the whole app as each role against a running
backend loaded with `seed-demo` (set `E2E_BASE` if it is not on port 5000).

### Frontend layout

| Path | What |
|---|---|
| `src/api.js` | fetch wrapper, offline cache and the offline queue (no React) |
| `src/hooks.js` | `useApi`, `useSession`, `useSyncStatus` and friends |
| `src/components/` | shared UI (chips, stepper, tables), dialogs, charts |
| `src/pages/` | one module per section: Home, Record, Batches, Cash, Reports, More |
| `public/sw.js` | service worker that keeps the app opening offline |

## How the books work

| Rule | Where |
|---|---|
| alive = received − dead − stolen − sold − culled − transferred out | `services/stock.py` |
| Sick (recovered) is a health event only; alive does not change | `services/stock.py` |
| Gap = ledger's expected birds on the day of the latest head count − birds counted | `services/stock.py` |
| Realized profit = money received against sales − costs paid; live birds never count | `services/money.py` |
| Projected profit = realized + still owed by buyers + live birds × target price − costs on credit | `services/money.py` |
| Needs attention is recomputed from the ledger, so items clear when fixed; closing one by hand needs a reason | `services/attention.py` |
| Entries are never deleted or edited: mistakes are reversed with a reason and kept in the audit log | `services/*`, `models/ops.py` |

Each sale writes its own stock entry, so birds sold and money are never entered twice.
Sales are recorded on the Sale form; the stock form's Sale button opens it.

### Offline (spec section 7)

Forms save to the phone when there is no signal and show "Waiting to sync".
Entries upload in the order they were made, each with an ID created on the
phone, so a retried upload is never counted twice. The server checks the bird
balance again. If an offline death or loss would take more birds than are alive,
it is kept, marked **Conflict**, and left out of the counts until the owner keeps
or discards it from Needs attention. Entries the server rejects for another
reason stay on the phone under *Waiting to sync* to retry or discard. Nothing
is dropped silently.

### Roles (spec section 2)

| | Owner | Attendant | Accountant |
|---|---|---|---|
| Record stock, feed, expenses, sales, payments | yes | yes | no |
| See money, profit, Cash, Reports | yes | no (hidden, not greyed out) | yes |
| Reverse entries, close or reopen batches, manage users | yes | no | no |
| See closed batches | yes | no | yes |
| Audit log, CSV and PDF export | yes | no | yes |

### Answers assumed for the spec's open questions (section 9)

Each is one setting or one function to change if the owner decides otherwise.

1. **Live birds** are shown at cost (batch `cost_per_bird`, default KES 400) and
   are never profit. Projected profit uses the target price.
2. **Split receipts** are always split by hand, but the form suggests the sales
   with the same amount first, then the same buyer.
3. **Feed** is bought per batch. Shared purchases go to *General overhead* and
   appear in the all-batches P&L, not in any one batch's profit.
4. **Sick (recovered)** does not count toward mortality.
5. **Only the owner** closes a batch, and can reopen it with a reason. Closing a
   batch that still has live birds needs a reason.
6. **Mortality alert** is 2% per week for all ages (`MORTALITY_ALERT_PCT`).

Not built yet: photos on stock entries.
