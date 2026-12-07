# HotelOS

Hotel reservation and management system for a hotel in Portugal or Angola.

- Design documents: [docs/](docs/README.md)
- Staff guide: [English](docs/12-staff-guide.md), [Português](docs/12-staff-guide.pt.md)
- Current state: **Phases 1 to 7**, not yet deployed: rooms, rates, taxes, availability, staff reservations,
  calendar, maintenance, the public website with online booking, bills, payments, refunds,
  reconciliation, invoice records, front desk, housekeeping, guest profiles, data requests and reports.
  The guest-register export is a spreadsheet; nothing is sent to any authority. The Stripe connection has **not been run against a real Stripe
  account**, there is no Multicaixa connection, and HotelOS does not issue fiscal invoices: they come
  from your certified software. See the [phase notes](docs/09-roadmap.md).

## Run it locally

Needs [uv](https://docs.astral.sh/uv/) and Node 24. Each block that starts a server needs its own terminal.

Database (a private PostgreSQL inside the project; with Docker you can use `docker compose -f infra/compose.yml up -d` instead):

```bash
npm install --prefix infra/devdb && npm start --prefix infra/devdb
```

API:

```bash
uv sync --directory backend && uv run --directory backend python manage.py migrate
```

```bash
uv run --directory backend python manage.py bootstrap --email you@example.com --name "Your Name"
```

```bash
uv run --directory backend python manage.py runserver 127.0.0.1:8000
```

Web:

```bash
npm install --prefix frontend && npm run dev --prefix frontend
```

Open <http://localhost:3000/pt-PT/dashboard>, sign in, set up two-factor authentication, then run
the hotel setup. The public website is at <http://localhost:3000>.

To take a first booking, add in this order: tax rates (**Taxes**), a room category and rooms
(**Rooms**), a cancellation policy, rate plan and nightly price (**Rates**). Tax rates are never
pre-filled; ask an accountant for them.

To open online booking, also publish a room category, then go to **Website**: write the privacy
notice and booking terms, choose how guests pay, set up invoicing (**Payments → Settings**), have the accountant verify the tax rate (**Taxes**),
and press **Open online booking**. From then on only verified tax rates are used.

To try online payment in development, activate **Test gateway** under **Payments → Settings**; no money
moves. For Stripe, see [docs/07-payments.md](docs/07-payments.md).

Run `uv run --directory backend python manage.py migrate`
again after pulling changes.

In development, emails (invitations, password links) are printed in the API terminal, and without
`REDIS_URL` background jobs run inline. Production needs Redis plus a Celery worker and beat:
`celery -A config worker -B`. Set `DJANGO_SETTINGS_MODULE=config.settings.prod` for every production process.

## Production note

[docs/11-operations.md](docs/11-operations.md) has the Docker Compose setup, backups, monitoring and go-live
checklist. It has not been run yet. If you deploy another way:

Put a reverse proxy (Caddy, nginx or a load balancer) in front that sends `/api` straight to Django
and **overwrites** `X-Forwarded-For`, then set `NUM_PROXIES=1`. Without it, rate limits and the
audit log cannot tell visitors apart.

## Check it

```bash
uv run --directory backend pytest
```

```bash
npm test --prefix frontend
```

After changing the API:

```bash
uv run --directory backend python manage.py spectacular --file openapi.yaml && npm run api:types --prefix frontend
```

## Lost two-factor device

```bash
uv run --directory backend python manage.py reset_2fa --email you@example.com
```
