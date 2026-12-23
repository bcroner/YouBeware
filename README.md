# YouBeware

A home for independent journalists. They publish original work and get paid for it directly. Readers can check it.

Django serves the API and the built Angular site. Payments are in gold milligrams and cleared by [NOMGR](https://github.com/bcroner/NOMGR).

## Run it

You need Python 3.12+, Node 22.22+ and a C++17 compiler (on a Mac, `xcode-select --install`).

```
make setup
make demo
make run
```

Open http://localhost:8000. Sign in as `reader`, `mara`, `tomas` or `editor`; the password is `youbeware-demo`. The people and stories are invented. The editors' pages are at `/admin/`.

`make test` runs the tests. Four of them need real row locks and are skipped on SQLite. To include them: `DATABASE_URL=postgres://... make test`.

While working on the site itself, run `make run` and, in another terminal, `cd frontend && npm start`.

## What keeps it honest

Software cannot tell whether a story is true. It can make a story easy to check and hard to change quietly.

| Rule | How it is enforced |
| --- | --- |
| Only approved journalists publish | An editor decides on each application |
| Work is original | The journalist confirms it, and a file another journalist already published is refused |
| Reports show their evidence | No publishing without a source, a conflict statement and an account of how the other side was asked |
| No silent edits | Changes are new versions with a note. Each version holds the hash of the one before |
| Readers can object | Challenges and answers are public. Unanswered ones are marked in yellow |
| "Corrected" means corrected | A challenge can only be closed that way after a correction is published |
| Money buys no attention | The feed is newest first, always |
| Evidence is never paywalled | Sources, disclosures, corrections and challenges are free on paid stories |
| Editors cannot rewrite | They can only remove a story, and the reason is public |

The hash chain shows an edited or missing version. It cannot stop someone with full control of the database from recomputing the whole chain. Publishing the latest hashes somewhere else would close that gap.

## How payments use NOMGR

`nomgr_bridge/bridge.cpp` links NOMGR's own sources (`third_party/NOMGR`, pinned) and calls its `check_trade()`. Its rules are not copied into Python.

A payment is a NOMGR `Offer`: the reader gives gold and receives a `Voucher`, the right to read. The journalist and YouBeware are its required participants. As in NOMGR's queue, the check runs twice, when the offer is queued and again just before gold moves. If NOMGR does not answer, nothing is charged.

| NOMGR | Here |
| --- | --- |
| `Participant`, `natural_person`, `bans` | Every user; business form comes from NOMGR's vocabulary; blocking someone is a boycott |
| `Account.gold_milligram_balance` | The wallet |
| `Gold_Deposit`, `Vault` | Gold that editors record as received |
| `Offer` with `subscription_interval` | A story sale, tip or subscription |
| `Voucher` with `valid_start`, `valid_end` | Access to a story, or to a journalist for 30 days |
| `ID_Pool` | One series of ids for all of the above |

`GET /api/payments/offers/<id>` returns the payment as a NOMGR `Offer`, field for field. A test reads `NOMGR.hpp` and fails if the enum or the field names drift.

Two things NOMGR leaves open, and what YouBeware does:

- **`check_trade()` looks at the whole vault, never at the payer's balance.** Someone with nothing would clear as long as others had gold on deposit. The bridge runs NOMGR's resource check a second time on the payer's own account.
- **NOMGR decides trades but does not move gold.** `backend/payments/services.py` does, in one database transaction, with an append-only ledger. `manage.py audit_ledger` checks that accounts, payments and the vault agree.

NOMGR also gives `interval_type` no meaning yet. YouBeware uses 1 for days.

To move to a newer NOMGR: `git -C third_party/NOMGR pull origin main && make bridge test`.

## Put it online

| Variable | Meaning |
| --- | --- |
| `YOUBEWARE_SECRET_KEY` | Required. Long and random |
| `YOUBEWARE_HOSTS` | Your domain names, separated by commas |
| `DATABASE_URL` | Use Postgres |
| `YOUBEWARE_BEHIND_PROXY` | `1` if a proxy you control ends HTTPS and sets `X-Forwarded-Proto` |
| `YOUBEWARE_MEDIA` | Where uploads are stored |
| `YOUBEWARE_MAX_UPLOAD_MB` | Default 500 |
| `YOUBEWARE_JOURNALIST_CUT_BPS` | The journalist's cut in hundredths of a percent. Default 8500, which is 85% |

```
cd backend
python manage.py migrate
python manage.py collectstatic
python manage.py createsuperuser
gunicorn youbeware.wsgi
```

Run `python manage.py renew_subscriptions` every hour and `python manage.py audit_ledger` every night.

### Before real people use it

- **Holding gold for others is regulated.** Accounts, deposits and withdrawals may need money-transmitter licensing, identity checks and tax reporting. Talk to a lawyer first.
- **Published accusations carry legal risk.** You need terms of use, a copyright complaint process and someone to handle them.
- **Not built yet:** password reset and email, refunds, sales tax, video transcoding, and shared rate limits across several server processes (set Django's `CACHES` to Redis).

## License

GNU Affero General Public License v3, the same as NOMGR. See `LICENSE`.
