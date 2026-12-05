# Data model (DynamoDB)

One table, `astrisk-<env>-main`, on-demand billing, point-in-time recovery on. All data below is fictional examples.

Dates and times are stored as ISO-8601 UTC (`2026-01-15T09:30:00Z`). The "day" used for grouping is the **IST** calendar date, computed by the API when the item is written.

## Items

| Item | `pk` | `sk` | Other keys | Notes |
|---|---|---|---|---|
| Bill | `BILL#D-000124` | `META` | gsi1, gsi2, gsi3 | `bill_no` (with prefix from config), customer fields, line items, total, payment mode, `status` (`active` / `cancelled`), `worker_id`, `created_at`, `edited` flag |
| Edit-log entry | `BILL#D-000124` | `LOG#<iso time>#<ulid>` | none | bill, field, old value, new value, who, when. Written in the same transaction as the edit |
| No-bill call | `CALL#<ulid>` | `META` | gsi1, gsi2 | worker and time only |
| Bill counter | `COUNTER#bill` | `META` | none | `ADD 1` with `ReturnValues=UPDATED_NEW`; never decremented, so numbers are never reused |
| Retry guard | `IDEM#<sub>#<client_id>` | `META` | none | maps a phone-generated draft id to its bill number, so a retried save returns the same bill |
| User | `USER#<cognito sub>` | `META` | gsi2 (`USERS` / `<name>#<sub>`) | `active`, `role`, `username`, `display_name`. Checked on every request. The constant `USERS` partition on gsi2 lets admins list everyone without a Scan |

Index keys:

| Index | Partition key | Sort key | Used by |
|---|---|---|---|
| `gsi1` | `gsi1pk = WORKER#<sub>` | `gsi1sk = <iso time>#<id>` | a worker's own bills and calls |
| `gsi2` | `gsi2pk = DAY#<YYYY-MM-DD>` (or `USERS`) | `gsi2sk = <iso time>#<id>` (or `<name>#<sub>`) | admin lists, filters and summary; the user list |
| `gsi3` | `gsi3pk = PHONE#<digits>` | `gsi3sk = <iso time>#<id>` | bills by customer phone (bills only) |

All three project all attributes. At 25–100 items a day, the extra storage is negligible and no query needs a second read.

## Access patterns (CLAUDE.md section 8)

| # | Pattern | How |
|---|---|---|
| 1 | Bill by number | `GetItem pk=BILL#n, sk=META` |
| 2 | Worker's bills and calls, newest first, by day | Query `gsi1`, `gsi1pk=WORKER#sub`, `ScanIndexForward=false`, `gsi1sk BETWEEN` the day's bounds |
| 3 | Worker searches own bills | Bill number: `GetItem`, then check `worker_id`. Name or phone: Query `gsi1` with a `FilterExpression` (a worker has a few hundred items a month) |
| 4 | Admin: all in a date range | One Query on `gsi2` per day in the range (at most about 31) |
| 5 | Admin filters | Phone: `gsi3`. Worker: `gsi1`. Payment mode: `FilterExpression` on whichever index fits the other filters |
| 6 | Summary | Pattern 4, then count and sum in the API |
| 7 | Edit log | Query `pk=BILL#n, begins_with(sk, "LOG#")` |
| 8 | Next bill number | `UpdateItem` on `COUNTER#bill` with `ADD n 1`, atomic |
| 9 | Hide cancelled bills | Workers: filtered out in the API. Admins: filtered unless `include_cancelled` |
| 11 | List users | Query `gsi2`, `gsi2pk=USERS` |
| 10 | Is the user still active | `GetItem pk=USER#sub, sk=META` |

## Revocation

Revoking a worker does three things: set `active=false` on the `USER#` item, disable the Cognito user, and sign them out everywhere. The API checks the `USER#` item on every request, so a phone that is already logged in is locked out on its next call, without waiting for the token to expire. Access tokens last 15 minutes as a second line of defence.

## Edit log limits

The app has no endpoint to change or delete log entries. Anyone with direct AWS access to the table could, so CloudTrail records access, and the table has point-in-time recovery. This is the known limit in CLAUDE.md section 6.3.

## Cancelling and limits

Cancel is one transaction: the bill's `status` goes from `active` to `cancelled` (conditional, so it can only happen once) and a `LOG#` entry with `field=status` is written. Nothing is deleted and the number stays used.

Admin lists, the summary and the export read one `gsi2` partition per day, so they are limited to 93 days at a time. A month of 3,000 bills exports as about 1 MB, well inside Lambda's 6 MB response limit.
