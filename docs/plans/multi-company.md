# Plan: one app for many companies

Status: **draft for the owner to review. Nothing here has been built or applied. No AWS action was taken to write it.**
Decisions behind it (owner, 2026-12-09): a single Astrisk app for every company; the app and its layout stay the same; each company's data is kept apart by a concrete ID, not by a name; the app shows no company name; run in the owner's own AWS account; no written agreement yet. This replaces the earlier "one stack per company" idea.

## 1. The decision

**One app, one database table, one user pool. Every record carries a company ID, and the ID is part of every database key.** The server takes the company from the signed-in user's record, never from anything the browser sends.

- **Company ID:** a random, permanent identifier like `co_7k2m9x4q2f`. Never shown, never changed, never reused. This is the lock.
- **Company code:** a short readable code like `ACME`. Set once when the company is created, then fixed. It appears at the front of bill numbers (`ACME-000123`) and of usernames (`acme.ravi`). It is for people to read. Access is never decided by reading text such as a bill number.

## 2. Why this and not the alternatives

| Option | Verdict |
|---|---|
| **One table, company ID inside every key (chosen)** | Standard way to build multi-company apps. Adding a company is a script, not new infrastructure. Cost does not grow with the number of companies. |
| One table per company | Every company needs its own Terraform, IAM, alarms, backups and deploy. Fine for 2 companies, painful for 20. This is the "not possible in the long run" you spotted. |
| One whole stack per company (the plan from earlier today) | Strongest wall, but the same operating burden, and every code change must be rolled out N times. Dropped. |
| Trust the bill prefix as the lock | A prefix is display text. Changing it, a typo or a clash would break or leak access. Kept only as something people read. |

The price of the chosen option: **the wall is made of code, not of separate infrastructure.** A forgotten check could expose another company's data. Section 7 is how we make that hard to do and quick to notice.

## 3. How it works

**Key shapes** (today's key, then the new one):

| Data | Today | New |
|---|---|---|
| Bill | `BILL#D-000124` | `CO#<id>#BILL#ACME-000124` |
| Bill counter | `COUNTER#bill` | `CO#<id>#COUNTER#bill` (each company counts from 1) |
| Associate or admin list | `USERS` | `CO#<id>#USERS` |
| Associate's own work | `WORKER#<sub>` | `CO#<id>#WORKER#<sub>` |
| Bills by day | `DAY#2026-12-09` | `CO#<id>#DAY#2026-12-09` |
| Bills by phone | `PHONE#<number>` | `CO#<id>#PHONE#<number>` |
| User record (found by Cognito id at sign-in) | `USER#<sub>` | unchanged key, plus a `company_id` field |
| Company settings (new) | one SSM parameter | `COMPANY#<id>` record: name, address, phones, bill title, payment modes, required fields, code |

**One request, step by step:**
1. The phone sends its Cognito token. API Gateway checks it.
2. The server reads that user's record: active? role? **company ID?**
3. Every database call is built by one helper that takes the company ID. A query without a company ID is not possible to write.
4. Bills, associates, summary, export, PDF and settings all come back from that company's keys only.
5. No endpoint accepts a company ID in its input. If a request names a bill or user from another company, the answer is "not found".

**Everyone's rules stay as today:** associates see only their own bills; admins see everything in their company; admins can edit and cancel; associates cannot edit. The company is an extra wall around all of that.

## 4. Per-company settings and the login screen

- Settings move from the one SSM parameter to a `COMPANY#<id>` record, cached for 5 minutes per company. The `company-bill` skill writes it (through a script) instead of `aws ssm put-parameter`.
- The login screen cannot know the company before sign-in, so it shows only **Astrisk** and the slogan. The unauthenticated `/config` endpoint goes away; the form's settings (payment modes, required fields) are loaded after sign-in.
- **Offline:** the company's settings (payment modes, required fields, bill title) are cached on the phone per user after each sign-in, the same way the signed-in user's details are cached today. The bill form and offline drafts (section 6.11 of CLAUDE.md) use the cached copy when there is no signal. A settings change reaches a phone the next time it is online and signed in.
- App screens stop showing the company name (the header line under "All bills" and "My work"). **The printed bill keeps the company's own name, address and phones**, because it is their invoice.

## 5. Users and companies

- **One Cognito pool.** Usernames are unique across the pool, so the app builds them as `<company code>.<name>`. The Add associate screen takes "ravi" and shows the result, `acme.ravi`.
- **Company admins** can create, reset, switch off and see only their own company's users. Today those actions take a user id: each one must check that user belongs to the caller's company.
- **Creating a company** is a script (`create_company.py`) run by you: it writes the company record and creates its first admin. There is no screen for it and no "super admin" role in the app. If you need to see a company's data for support, you get an admin login inside that company, like any other admin.

## 6. What changes in the code

Based on a search of the current code, nothing here is a rewrite:

- `backend/app/db.py` (about 15 places that build keys) goes through one company-aware key helper. Bill numbers, the counter, idempotency keys, call records and the edit log follow.
- `backend/app/admin.py`: bills list, summary, export, search, and the user routes become company-scoped.
- `backend/app/config.py`, `pdf.py`, `models.py`, `main.py`: `business()` becomes `company_settings(company_id)`; the validators that read payment modes and required fields take the company's settings.
- **Bill prefix:** the company code is the only prefix. `bill_prefix` stops being a free option: it is removed from `company_bill.py` and the `company-bill` skill (the code is set when the company is created), and the digit search in `admin.py` (typing `124` finds `ACME-000124`) reads the caller's company code instead of `business()['bill_prefix']`.
- `backend/scripts/`: `seed_user.py` takes a company; new `create_company.py`; `company_bill.py` writes the company record.
- `backend/scripts/restore_test.py` breaks with the new keys and is updated: `prefix_counts` would lump everything under `CO`, so it counts per company and per record type; `edited_bill_has_log` filters on `BILL#`, so it looks for `CO#<id>#BILL#`.
- Runbook (`docs/runbooks/monitoring-and-restore.md`): add the per-company recovery procedure in section 12.
- Frontend: load settings after sign-in; remove the company name from the screens; Add associate shows the generated username.
- Tests and e2e updated; the safety tests in section 7 are new.

## 7. The safety net (this is what makes one shared table acceptable)

1. **A two-company test world.** Every test that touches data runs with company A and company B.
2. **Cross-company test for every route.** A parametrised test calls every endpoint as a company B user against company A's data and requires "not found" or "refused": read, edit (PATCH), cancel, PDF, edit log, export, summary, user list, user reset, revoke and restore, and creating a bill with `attended_by` set to a company A associate. (`attended_by` must be checked to be an active associate **in the caller's company**, not only active and a worker.) A second test fails if a route exists that is not in that list, so a new endpoint cannot ship untested.
3. **No hand-written keys.** A test fails if any file other than the key helper contains a raw key pattern such as `BILL#` or `WORKER#`.
4. **Audit lines carry the company ID**, and CloudTrail already records writes to the table.
5. **Later hardening, not in v1:** per-request AWS credentials limited to the caller's company keys (DynamoDB `LeadingKeys`). It makes the database itself refuse a cross-company read even if the code is wrong. Worth doing if many companies or sensitive data appear.

## 8. Stacks

- **dev** (exists): fake data only, with two fake companies for demos and tests.
- **prod** (new): all real companies, authenticator on, table deletion protection on, deployed only after dev succeeds **and you approve** in GitHub. Same AWS account as dev.
- Real data never goes into dev.
- Creating `prod` needs the setup code adjusted for several environments in one account (the state bucket, OIDC provider and trail are account-level; roles, boundary, budget and alerts are per environment; the audit trail must cover the prod table; CI gets an approval-gated prod job). That is the same work as the "bootstrap change and CI promotion" in the earlier plan, done once for `prod` instead of once per company. It is its own PR with a "dev plan shows no destroys" gate, and a backup of the setup state first.

## 9. Moving existing data

Dev holds only fake data (test users and test bills). After the change we reset the dev table and reseed it: no migration. There is no real data anywhere yet. The reset needs your approval at the time.

## 10. Order of work

Each step ends in a reviewed PR. Every AWS apply needs your explicit go-ahead.

1. **Backend tenancy:** key helper, company settings, scoped admin and user routes, the section 7 tests. Pure code and tests, no AWS.
2. **Frontend:** settings after sign-in, no company name on screens, generated usernames.
3. **Scripts and skill:** `create_company.py`, `seed_user.py`, `company-bill` writing the company record.
4. **Deploy to dev**, reset and reseed with two fake companies, run a live cross-company check.
5. **The `prod` stack:** setup-code change, CI promotion with approval.
6. **Go live:** MFA on your IAM user first, create the first real company with `create_company.py`, load its bill setup, first admin and authenticator, test bill, alarm test, restore test.

## 11. Monthly cost once live

**Estimates from public list prices as I know them. Not checked against AWS's current price pages, and no AWS tool was used. Treat as plus or minus 30%.** US dollars, about ₹85 to the dollar. If your account is billed by AWS India, add 18% GST (your cost report already showed a Tax line).

Assumptions: each bill causes about 15 app requests (list, open, PDF, share). Each company has about 10 staff.

| Item | 1 company (1,500 bills/mo) | 5 companies (7,500) | 20 companies (30,000) |
|---|---|---|---|
| API Gateway + Lambda | under $0.5 | about $1 | about $3 |
| DynamoDB (on-demand, storage, point-in-time recovery) | under $0.5 | about $1 | about $3 |
| Cognito (free up to 10,000 monthly users) | $0 | $0 | $0 |
| CloudFront + site files | $0 | $0 | about $0.5 |
| CloudWatch alarms and logs (dev 9 + prod 9 = 18 alarms, 10 free, so 8 are billed at about $0.10 each) | about $1 | about $1 | about $2 |
| CloudTrail (first trail free; data events for table writes) | about $0.5 | about $0.5 | about $1 |
| Budgets, alert emails | $0 | $0 | $0 |
| **Total** | **about $2 to $3 (₹170 to ₹250)** | **about $4 to $6 (₹340 to ₹510)** | **about $10 to $15 (₹850 to ₹1,300)** |

- The dev stack stays up at about $0.2 a month; it is inside these totals.
- **Fixed costs dominate at this size.** Even 20 companies is about the price of a coffee a day.
- The first ₹200 to ₹500 a month target in CLAUDE.md holds for the first several companies.
- Your credits (about $179) cover all of the above for a long time.
- **Not included, optional:** a custom domain (about ₹700 a year plus about $0.5 a month for DNS), a web firewall (from about $6 a month; not needed at this size), and AWS paid support (not recommended).
- What would raise the bill: a bug that loops requests, a large export every minute, or CloudWatch logs left at high volume. The budget alert (about ₹200) is there for exactly that.

## 12. Risks

| Risk | Handling |
|---|---|
| A missed company check shows one company another's data | Section 7: central key helper, two-company tests on every route, route-list guard test, no hand-written keys |
| A company admin acts on another company's user by guessing an id | User routes check the target's company; tested in section 7 |
| One AWS account holds demo, all companies and your own login | MFA on `Sai-Admin` before real data; separate dev and prod stacks; real data only in prod |
| A bad deploy reaches everyone at once | Dev first, then your approval; point-in-time recovery; deletion protection |
| The company code is chosen badly and cannot be changed | Choose it carefully when creating the company; it is used in bill numbers and usernames |
| Something goes wrong for one company only | Point-in-time recovery restores the whole table, not one company. Recovery for one company: restore to a new table, copy back only that company's `CO#<id>#` keys (bills, logs, calls, users and its counter, in the strict order in the runbook), leave every other company untouched. Written into the runbook and rehearsed once before go-live |
| A company wants its own separate infrastructure later | Possible: export that company's keys and import them into a new stack. The company ID makes the export a simple filter |

## 13. Decisions for the owner

1. **Company code is permanent** once set (recommended), because it is printed on bills.
2. **No super-admin screen in v1**: you create companies by script and get an admin login inside a company for support.
3. **dev plus prod in your account**, with real data only in prod (recommended).
4. **Per-request database credentials (the later hardening)**: skip for now, revisit with more companies.
5. **Usernames carry the company code** (`acme.ravi`), so the login and Associates screens show a short company code even though no company name appears. Fine, or do you want usernames without it? (Without it, usernames would have to be unique across all companies, so two companies could not both have a `ravi`.)
