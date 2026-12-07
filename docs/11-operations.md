# 11. Running HotelOS in production

One server runs everything with Docker Compose: PostgreSQL, Redis, the API, one background worker,
the website, a Caddy proxy (HTTPS) and a daily backup.

> The images and the compose file have **not been run yet**: they were written on a machine without
> Docker. The `production` job in CI builds them, starts the system and restores a backup. Treat
> deployment as unproven until that job has passed.

## 11.1 First installation

Needs a Linux server with Docker, a domain name pointing to it, ports 80 and 443 open, and an email
(SMTP) account. Choose a hosting region that your data protection adviser accepts.

1. Copy the repository to the server and create `infra/prod/.env` from `infra/prod/.env.example`.
2. Store a copy of that file somewhere safe **off the server**. Without `FIELD_ENCRYPTION_KEYS`
   the identity document numbers are unreadable; without `BACKUP_PASSPHRASE` the backups are.
3. Start it:

```bash
docker compose -f infra/prod/compose.yml up -d --build
```

4. Create the owner account (it asks for a password):

```bash
docker compose -f infra/prod/compose.yml exec api python manage.py bootstrap --email you@example.com --name "Your Name"
```

5. Sign in at `https://<your domain>/pt-PT/dashboard` and follow the
   [go-live checklist](#115-go-live-checklist).

## 11.2 Updating

Back up first, then get the new code and start again. Database changes are applied before the API
restarts.

```bash
docker compose -f infra/prod/compose.yml exec backup bash /scripts/backup.sh
```

```bash
git pull && docker compose -f infra/prod/compose.yml up -d --build
```

There is no automatic way back. To undo an update, return to the previous code **and** restore the
backup taken before it.

## 11.3 Backups and restore

A backup of the database and the photos is made when the system starts and every 24 hours, encrypted,
into `infra/prod/backups` (change with `BACKUP_DIR`), and kept for 30 days.

- **Copy that folder to another place every day** (another provider or another building). HotelOS does
  not do this for you, and a backup on the same disk is lost with the disk.
- Up to 24 hours of bookings and payments can be lost. Continuous archiving, which narrows this to
  minutes, is not set up; a managed PostgreSQL service with point-in-time recovery is an alternative.

**Restore drill**, monthly and before going live. It restores a fresh backup into a scratch database
and compares every table. Run it when nobody is using the system:

```bash
docker compose -f infra/prod/compose.yml exec backup bash /scripts/drill.sh
```

**Real restore** onto a new server: put the same `.env` and the backup files in place, then:

```bash
docker compose -f infra/prod/compose.yml up -d --build db
```

This creates the photo store with the right owner:

```bash
docker compose -f infra/prod/compose.yml run --rm --no-deps api true
```

Restore the database. `--no-deps` matters: the database must still be empty.

```bash
docker compose -f infra/prod/compose.yml run --rm --no-deps --entrypoint bash backup -c 'bash /scripts/restore.sh /backups/db-STAMP.dump.enc "$DATABASE_URL"'
```

Restore the photos, then start everything:

```bash
docker compose -f infra/prod/compose.yml run --rm --no-deps --entrypoint bash -v hotelos_media:/restore backup -c 'openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -pass env:BACKUP_PASSPHRASE -in /backups/media-STAMP.tar.gz.enc | tar -xzf - -C /restore'
```

```bash
docker compose -f infra/prod/compose.yml up -d
```

## 11.4 Monitoring

Point an uptime service at these and have it email or text someone:

| Address | Fails when |
|---|---|
| `https://<domain>/api/v1/health/ready` | The API, database or Redis is down |
| `https://<domain>/api/v1/health/jobs` | The worker has stopped, or emails and other background events are stuck or have failed |
| `https://<domain>/en` | The website is down |

These do not watch the backups or the disk. Check weekly that `docker compose ps` shows `backup` as
healthy (unhealthy means no backup for 26 hours) and that the disk is not filling up.

Logs: `docker compose -f infra/prod/compose.yml logs --tail 100 api worker`. There is no central log
or error-tracking service.

When `health/jobs` fails, see what is waiting, fix the cause (often the email settings), then retry:

```bash
docker compose -f infra/prod/compose.yml exec api python manage.py outbox --retry
```

## 11.5 Go-live checklist

None of these can be ticked by installing the software.

- [ ] CI is green, including the `production` job
- [ ] Domain, HTTPS and email sending work; a test booking email arrives and is not marked as spam
- [ ] `.env` copied off the server; backups copied off the server daily; restore drill passed
- [ ] Uptime alerts reach a person
- [ ] Accountant has verified tax and tourist-tax rates
- [ ] Certified invoicing software in place, and staff know how to record its document numbers
- [ ] Payments: if taking online payments, one real end-to-end test in the provider's sandbox
      (the Stripe connection has never been run against a Stripe account)
- [ ] Privacy notice and booking terms written and reviewed; retention period set
- [ ] Guest reporting to the authorities arranged (HotelOS only exports a spreadsheet)
- [ ] Every staff member has their own account; two-factor on; no shared passwords
- [ ] Load test run on the real server (staging copy):
      `python3 infra/loadtest/load.py https://staging.example.com`
- [ ] Independent security test, if the owner or the payment provider requires one

## 11.6 Security review (December 2026)

A code review by the developer, not an independent penetration test. Dependency audits
(`pip-audit`, `npm audit`) found no known vulnerabilities; CI repeats them.

Fixed: online holds are now limited to 30 an hour per visitor; an overlong idempotency key gave a
server error; production errors did not reach the logs; delivered background events and used
idempotency keys were kept for ever; a basic content security policy was added.

Accepted for now:

- No bot check (CAPTCHA). Someone with many addresses could still hold rooms or send booking emails
  to a stranger. It needs a third-party service.
- Five wrong passwords lock an account for 15 minutes, so a stranger who knows a staff email can
  keep that person out.
- The content security policy does not restrict scripts.
- Public room and hotel pages are not rate limited.

## 11.7 Load test (December 2026)

On the developer's 8-core laptop, with 60 rooms, without Redis, proxy or network, rate limits off:

| Measure | Result |
|---|---|
| Searches, 20 at a time | 116 per second, 95% under 0.3 s |
| Bookings, 20 at a time | 51 per second, 95% under 0.3 s per step except holding (0.4 s) |
| 60 guests wanting the same 12 rooms | 12 confirmed, no double booking |
| Server errors or timeouts | None |

This shows the code behaves under pressure, not what your server will do.
