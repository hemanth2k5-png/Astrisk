# Astrisk — project handoff for Claude Code

Astrisk is a mobile-first billing and invoice app for small field-service businesses. Workers create bills on their phones at the customer's home and share them as PDFs; admins see every bill and call.

This file is the single source of truth for requirements, decisions and architecture agreed during the planning phase. Read it fully before doing anything.

---

## 1. Current status

| Phase | Status |
|---|---|
| Requirements discovery | Done, approved by the owner |
| Architecture | Drafted and agreed at a high level (section 7) |
| UI direction | Chosen: "Carbon Copy" (section 9) |
| Implementation plan | Agreed in conversation, built phase by phase (see `infra/envs/dev/main.tf` header). Not yet written up as a document |
| Phases 0-6 | Done (admin MFA enforcement is built and tested but switched off by owner choice, see section 5): repo and bootstrap, CI/CD, DynamoDB and Cognito, worker API and app, admin screens and API (bills, cancel, summary, export, workers, authenticator set-up) |
| Phase 7 | Deployed: alert topic and CloudTrail (bootstrap), 9 alarms (`modules/monitoring`), restore-test script and runbook (`docs/runbooks/monitoring-and-restore.md`). Alert email tested 2026-12-06; restore test passed 2026-12-08 (repeat once real bills exist). **Pending:** a rehearsal of a table recovery |
| Dev deploy | Deployed 2026-12-08 (CloudFront was blocked by AWS account verification until then; see `docs/issues-log.md`). The first real company and its admin were created 2026-12-11 (see section 15) |
| Multi-company | Backend and frontend merged and deployed to dev 2026-12-09 (company DEMO, fake data). Public /config route and SSM parameter removed. See `docs/plans/multi-company.md` |
| Single stack | Owner decision 2026-12-10: no separate `prod` stack. The one stack (named `dev`) serves the real company and a fake test company `TESTMNC` (admin, two associates, 24 made-up bills; `backend/scripts/seed_test_company.py`). Deploys wait for the owner's approval. See `docs/plans/prod-stack.md` |
| First client live | 2026-12-11: the first real company, its settings (including logo) and its first admin were created by script from the git-ignored `local/` folder; the company code and contact details are recorded only there. Associates are added by that admin from the Workers tab |
| Android app | 2026-12-15: signed APK built (a thin wrapper around the live site, no extra cost). PR #19 adds the site-to-app link file and `docs/android-apk.md`. Keystore and APK stay in git-ignored `local/android/` |
| Pending (as of 2026-12-20) | The deploy of PR #18 (no-bill details form, support contact) is **waiting for the owner's approval** in GitHub since 2026-12-13, so it is not live; PR #19 not merged yet. Owner to: approve deploys, back up the APK signing key, send the support phone and email to put in the company settings, send screenshots for the UI polish pass |
| Next | Watch the first real bills (logo, numbers, no-bill calls); UI polish once screenshots arrive; repeat the restore test once real bills exist; table-recovery rehearsal |

---

## 1a. Terminology

In the app and in documents, the people who create bills are called **associates** (owner, 2026-12-05), not workers. Internal identifiers keep the old name: the role value and Cognito group `worker`, `worker_id`, `worker_name`, the `/workers` route. Changing those would need a data migration once real data exists, so do it only if asked.

---

## 2. How to work with the owner

- The owner, Hemanth Sai C, is a junior cloud engineer. He is strong on Terraform, GitHub Actions (OIDC), IAM, CloudWatch and incident handling. He has little frontend experience and wants the frontend fully generated.
- Explain decisions briefly and plainly. Be honest about risks and trade-offs; don't over-engineer.
- Ask one focused question at a time when something is genuinely undecided. Never assume something marked open or parked below.
- Keep replies short; he is cost- and credit-conscious.
- The README's AI-assistance section was removed for now (owner, 2026-12-06). Do not add it back unless asked.

---

## 3. Hard rules (public repository)

This repo is **public** and is a portfolio piece.

1. **Never commit the client's business name, address, phone numbers, logo or any real customer data.** Business details are runtime configuration, stored outside the repo (e.g. SSM Parameter Store or a settings record in the database).
2. **Never commit secrets.** No AWS keys, passwords or tokens. CI uses GitHub OIDC roles only. Enable GitHub secret scanning and push protection.
3. **Fake data only** in code, tests, seeds, screenshots and the dev environment.
4. Keep the app name generic: **Astrisk**. The client's name appears only via configuration.
5. **Licensing:** the owner decided on no permissive license (all rights reserved, or a non-commercial source-available license). See open item O1: the repo currently contains an MIT `LICENSE` file that conflicts with this decision.

---

## 4. Context and goals

- **First client:** a small home-appliance service and repair business in India (Tamil Nadu). Workers visit customers' homes, repair appliances, replace parts and collect payment on the spot. Today they write bills by hand in a carbon-copy bill book titled "Invoice cum Receipt".
- **One app serves many small businesses (owner decision, 2026-12-09).** The first client goes live first. Each company's data is kept apart by a permanent company ID inside every database key (see section 11a and `docs/plans/multi-company.md`). Business details are configuration per company, not hard-coded.
- **Owner's goals:** (a) a real, deployed system in daily use; (b) a portfolio project for junior cloud engineering roles. Cloud credibility should come from doing simple things properly (IaC, CI/CD, monitoring, backups, least privilege, cost control), not from unnecessary complexity.
- **Scale:** 5–10 workers, each creating 5–10 bills a day: about 25–100 bills a day, 750–3,000 a month.
- **Budget:** running costs of about ₹200–500 a month after free credits. The design must cost close to nothing when idle.
- **Timeline:** no external deadline; the owner sets it. Estimated effort 150–250 hours.

---

## 5. Users and access

There are exactly two roles.

### Worker
- Logs in with **username and password**, no MFA.
- Can **create and view only their own bills**, and mark calls as done with no bill. **They cannot edit a bill once it is saved** (client, 2026-12-09): a mistake is corrected by an admin.
- Sees their own work history (section 6.6).
- Does **not** see the admin summary or other workers' bills.
- Password reset is done by an admin (no self-service reset, so no email or SMS is needed). Anyone signed in can change their own password from the Account menu (current password plus a new one; added 2026-12-11).
- Access can be **revoked at any time**, and revocation must take effect **within minutes, even on a phone that is already logged in** (short-lived tokens plus a check that the account is still active on every API request).

### Admin
- Two admins at launch: the business owner and the developer. **Same role, separate logins**, so the edit log shows who did what.
- **MFA required** using a free authenticator app (TOTP). No SMS. **Switched off for now** (owner, 2026-12-05): the enforcement is built and tested but sits behind `require_admin_mfa` (Terraform; the module default is true, the dev environment sets false). Owner decision 2026-12-10: it stays off at go-live too (too complicated for the admins); switch it on later if wanted.
- Can see all bills and calls, search everything, view the summary, **edit and cancel bills**, export data, and add, reset or revoke worker accounts, and create bills for themselves or on behalf of an associate (owner, 2026-12-08).
- Each admin can recover the other's account.
- There are no managers or other roles.

---

## 6. Functional requirements

### 6.1 Bills
- A bill has the same fields as the paper bill (section 10). Exact layout and which fields are mandatory are still partly parked (section 13).
- **Totals and the amount in words are always calculated automatically**, never typed. (The paper sample had a wrong total.)
- **Workers set prices** on site (instructed to stay below MRP for parts). The owner reviews prices periodically. No product catalogue in v1.
- The worker selects the **payment mode** on each bill (assumed: Cash, UPI, Cheque).
- **Line items are free text.** For every item the worker types both the name and the price by hand; there is no predetermined list or price (owner, 2026-12-05). This applies to editing too.
- Each bill records which worker created it and when.

### 6.2 Bill numbers
- Every bill gets a **unique, sequential number** in a fresh series with a digital prefix, e.g. `D-000124`. The prefix itself is not decided yet; make it configuration.
- Numbers are assigned by the server when the bill is saved (an atomic counter), never reused, including after cancellation.

### 6.3 Editing and the edit log
- Bill amounts and details **can be edited after creation, by admins only** (client, 2026-12-09). Associates cannot edit a saved bill; an unsent offline draft can still be changed before it is saved.
- Every change writes a log entry with: bill, field, old value, new value, who, when. Written atomically with the edit.
- **The app offers no way to edit or delete log entries**, for anyone.
- Known limit: an AWS admin could alter the database directly. CloudTrail records access; accept and document this.
- How customers get a corrected bill is parked (the customer may already hold the old PDF). For now: after an admin edits, the admin re-shares the PDF from the admin bill screen.

### 6.4 Cancellation
- **Only admins** can cancel a bill. There is no hard delete.
- A cancelled bill is kept, hidden from normal views, its number is never reused, and the cancellation is logged.

### 6.5 Sharing, PDF and printing
- Workers send the bill to the customer **as a PDF file** via WhatsApp or Messenger, not as a link.
- PDFs are **generated on the server on demand** (lightweight Python PDF library in Lambda) and are not stored. They always reflect the current bill.
- The share button uses the phone's share sheet (Web Share API with files). Fallback for older phones: download the PDF and attach it manually.
- Bills can also be downloaded and printed.
- There are **no public bill links**: nothing about customers is reachable without logging in.
- No automatic SMS or WhatsApp sending (it would break the budget).

### 6.6 Work history (workers)
- Workers see their own bills and no-bill calls, grouped by day, newest first.
- Filters: All / Bills / No bill. Search by customer name, phone or bill number.
- Opening a bill shows a summary with Share PDF, Download, Print and Edit.
- Edited bills show an "Edited" badge.
- Workers do not see earnings totals (only admins see the summary). Pending client confirmation.

### 6.7 Calls with no bill
- Not every call produces a bill (e.g. the customer refuses the service).
- The worker (or an admin) marks a call as **done, no bill** with one small form: **product** and **location** (owner, 2026-12-11; both required, short text, no customer name or reason). The point is to count and trace each associate's calls per day.
- The button is next to New bill on the admin Bills screen and in the associates' bottom bar; admins also see the list line "Call done, no bill" with product and location.
- The app automatically records the worker and the time.

### 6.8 Search (admins)
Search bills by bill number, customer phone, date range, worker and payment mode.

### 6.9 Admin summary
- Admin-only. Shows total calls (billed and not billed), amount collected, broken down by worker, for a chosen date range (and payment mode where useful).
- **Calculated from bill and call records** when opened, not stored in logs.
- No cash-handover tracking.

### 6.10 Export and retention
- Bills are kept until the business owner decides otherwise.
- Admins can **export bills** (e.g. CSV) to a local computer, which also acts as an extra backup.

### 6.11 Offline
- The app is online by default. **No signal is rare.**
- Offline fallback: the bill is saved on the phone as a draft and gets its number when the phone reconnects. This is acceptable because the PDF can't be sent without internet anyway.
- Show the worker clearly which drafts haven't synced yet.

### 6.12 Other
- English only.
- **Support contact (owner, 2026-12-11):** each company's settings may hold `support_phone` and `support_email`; the Account menu then shows "Need help? Contact ..." with tap-to-call and tap-to-email links. They are set through `company_bill.py` and live only in the company's record (never in the repo). Not shown on the login screen.
- The app shows no developer credit anywhere (owner, 2026-12-05): the name "Astrisk" on the login screen is enough (the slogan was removed 2026-12-10).

---

## 7. Architecture (agreed)

Guiding principle: **pay nothing when idle.** Fully serverless on AWS.

| Layer | Choice | Notes |
|---|---|---|
| Region | `ap-south-1` (Mumbai) | Latency; data stays in India |
| Frontend | Installable web app (PWA): plain HTML, CSS and JavaScript, **no framework, no build step** | Hosted on S3 behind CloudFront. Works on Android and iPhone. Default CloudFront domain is fine (no custom domain needed: only staff see the URL) |
| API | API Gateway (HTTP API) → **one Lambda running FastAPI** (Python) | One function to deploy, monitor and debug |
| Database | **DynamoDB** (on-demand) | Free allowance, no idle cost. Design tables and indexes around the access patterns in section 8 |
| Auth | **Cognito user pool** | Groups `worker` and `admin`; admin-created users only; TOTP MFA required for admins; short access-token lifetime; backend checks the user is still enabled on every request |
| PDF | Generated in the Lambda on demand | Not stored |
| Monitoring | CloudWatch alarms → SNS email; CloudTrail; AWS Budgets alerts (around ₹200 and ₹500) | Budget alerts from day one |
| Backups | DynamoDB point-in-time recovery + admin export | Test a restore at least once |
| IaC | **Terraform** with S3 remote state and locking (bootstrap stack) | Every resource in code, nothing created by hand in the console |
| CI/CD | **GitHub Actions with OIDC** (no stored keys) | PR checks: `terraform fmt`, `validate`, TFLint, Checkov, plan with a read-only role, app tests. Deploy to dev automatically; to production only after manual approval |

**Login screen:** custom login screen in the app (decided, O3). Signs in with Cognito's username-and-password flow over TLS and handles the TOTP challenge for admins.

---

## 8. Data access patterns (to drive the DynamoDB design)

Design the keys and GSIs for these; do not assume SQL-style ad-hoc queries.

1. Get a bill by bill number.
2. List a worker's own bills and no-bill calls, newest first, by day.
3. Search a worker's own bills by customer name, phone or bill number.
4. Admin: list all bills and calls in a date range.
5. Admin: filter by worker, customer phone, payment mode, date range.
6. Admin summary: counts and totals by worker for a date range (computed on read; ~3,000 bills/month is small).
7. Get the edit log for a bill.
8. Allocate the next bill number atomically.
9. Exclude cancelled bills from normal views; still retrievable by admins.
10. Look up whether a user is still active (revocation check).

---

## 9. UI design: "Carbon Copy" (chosen)

Warm paper look with ruled lines, echoing the bill book workers already use. Mobile-first (design width 390 px).

**Visual references:** `docs/design/` (JPGs and static HTML mockups of every screen below, plus the sample PDF bill). They are references, not app code. Logo exploration prompt: `docs/logo-prompt.md`.

- **Colours:** paper `#FFFDF9` (screens and cards), page/background `#F3EEE4`, ink `#1C1917`, muted text `#57534E`, control borders `#6B6560` (at least 3:1 against paper), decorative rules `#A8A29E` and `#DDD6C9` (never a control edge), placeholder `#6E6862`, accent rust `#9A3412` (primary actions, selected states, totals), rust tint `#FBEDE4` (drafts, pressed states).
- **Type:** IBM Plex Sans only (weights 400, 500, 600, 700), with tabular numerals on amounts, totals and bill numbers. Field labels are small sentence-case text (13 px, 600, muted), not uppercase.
- **Fields** are underlined, like the lines on the paper bill. Line items sit in a bordered table with an Amount column.
- **Buttons:** square-ish (4 px radius), at least 44 px tall. Primary dark ink or rust; secondary outlined.
- **Icons:** simple inline stroke SVGs. No emoji.
- Accessible: real `<button>`, `<label>` + `<input>`, text contrast at least 4.5:1.

### Screens designed so far
1. **Login** — large app name (no slogan), username, password (no example text), Sign in, "Forgot your password? Ask your admin to reset it."
2. **New bill** ("Invoice cum receipt") — "No. assigned on save" + date; customer name, phone, pin code, address, machine model, serial, date of purchase, customer ID; particulars table with "Add item"; auto total and amount in words; payment mode (Cash / UPI / Cheque); **Save and share PDF**; **Mark call done, no bill**.
3. **My work** (history) — header with worker name, search, filter chips, list grouped by day (name, bill no., payment mode, time, amount, share icon; no-bill calls; "Edited" badge); bottom bar with New bill and No bill.
4. **Bill detail** — bill summary card, Share PDF, Download, Print, and (admins only) Edit, with a note that edits are logged. Associates see "Ask your admin to correct it".

### Admin screens (designed; references in `docs/design/`)
Bottom tab bar: Bills, Summary, Workers, Export. **Admins can create bills** (owner, 2026-12-08): the form has an "Attended by" list with the admin first and then the active associates. A bill entered for an associate belongs to that associate (their history, their summary totals, they can edit it) and records which admin entered it (`entered_by`). Admin bills need the authenticator when `require_admin_mfa` is on.
5. **All bills** (`admin-bills-and-detail`) — search by bill number or phone; date chips; worker and payment filters; "show cancelled"; rows grouped by day, including no-bill calls, with "Edited" and "Cancelled" badges.
6. **Admin bill detail** — the bill card, edit history shown open, Share/Download PDF, Edit, Cancel with a confirm step. No reason field is required.
7. **Summary** (`admin-summary-and-export`) — amount collected, calls billed vs not billed, by worker, by payment mode. Cancelled bills are left out of totals.
8. **Export** — date range, Download CSV (cancelled bills included and marked).
9. **Workers** (`admin-workers-and-enrol`) — list with active/switched-off state; add worker, reset password, switch off/on, reset another admin's authenticator.
10. **Authenticator set-up** — shown to any admin without one before any data: key in groups, link, code box. Cognito's MFA is optional pool-wide, so the app enforces enrolment and the API refuses admin calls until it is done. Only when `require_admin_mfa` is on (currently off in dev).

---

## 10. Bill / PDF content

A5-style portrait page, print-friendly (mostly black on white), matching the paper bill:

- Header: business name, short description, address, phone numbers — **all from configuration**. A company may also have a **logo** (settings field `logo`, a small PNG made by `company_bill.py` from the client's image via `logo_file`): when set it replaces the text name and tagline in the header. Logos are client artwork: they live only under `local/` and in that company's settings record, never in the repo or tests.
- Bill number (prefix from config), title "Invoice cum Receipt", date.
- Customer name, phone, address (with pin code), machine model, machine serial, customer ID, date of purchase (blank shown as "—").
- Particulars table: #, description, amount; total amount in figures and in words ("Rupees two thousand only").
- Payment mode, "Attended by: <worker name>", note "Goods once sold cannot be taken back." (pending client confirmation), "For <business name>", "Computer-generated bill".
- No watermark or developer credit on the bill.
- No manufacturer or brand names on bills.

---

## 11. Environments and accounts

- **The one stack (named `dev`):** the owner's AWS account. Holds the real companies and the fake test companies (`TESTMNC`, `DEMO`). Doubles as the public portfolio demo.
- **Single stack (owner decision, 2026-12-10, replaces the separate `prod` stack of 2026-12-09):** this is a side project with no contract, so one stack serves everything to keep cost and upkeep minimal. Companies are kept apart by the company id in every key, which `TESTMNC` also tests. Before real data goes in: MFA on the owner's AWS login, deletion protection on (done), deploys that wait for approval (done). Admin MFA stays off by owner choice.
- **One app, many companies (owner decision, 2026-12-09):** every company's bills, associates and admins live in the same stack and the same table, kept apart by a permanent company ID in every key; the server takes the company from the signed-in user's record, never from the request. **Superseded 2026-12-10:** there is one stack; it holds every real company and the fake test company `TESTMNC`, kept apart by the company id. The client's name never appears in the repo: company details live only in the git-ignored `local/` folder and, at runtime, in that company's settings record.
- Owner decision 2026-12-10: one stack serves everything, so real customer data does go into it. Fake data lives in the test company `TESTMNC` (and `DEMO`), never mixed with a real company.
- **AWS plan:** the production account must be on the **Paid plan** (the Free plan account closes after 6 months or when credits run out). New-customer Free Tier credits still apply on the Paid plan.
- Some things don't move with the code (e.g. any verified sender identities); handle per account.

---

## 11a. Decision: generic app, customised per company (owner, 2026-12-05)

Build the app **generic**; customise it for each company **later, mainly the bill**. So:

- One deployment serves every company. Company-specific wording and options are held in each company's settings record (company ID in the key), not in a separate deployment. See `docs/plans/multi-company.md`.
- Anything company-specific is **configuration, not code**: business details (in the company's settings record), company code (starts bill numbers), payment modes, bill layout and wording (title, notes such as "Goods once sold...", which fields appear, labels), and later tax fields (GSTIN etc.).
- Do not hard-code the first client's wording, fields or layout in the PDF renderer or the frontend. Today's `pdf.py` and bill form are the generic default template. When a company needs a different bill, add a template/config option rather than forking the code.
- Customising a bill for a company is done with the project skill `company-bill` (`.claude/skills/company-bill/`, script `backend/scripts/company_bill.py`): it takes the company's details, validates them, writes the settings file for `create_company.py` and renders a preview PDF. Company details live only under the git-ignored `local/` folder. Do not run it unprompted, and ask before changing code for something the config options cannot express (owner, 2026-12-05).

---

## 12. Out of scope for v1

- GST compliance (but don't block adding GSTIN, HSN/SAC codes and tax breakdown later).
- A screen for creating companies or a super-admin role (companies are created by a script for now).
- Native Android or iOS apps.
- Automatic SMS or WhatsApp messages.
- Cash-handover tracking.
- Product catalogue / fixed price list.
- Self-service password reset.

---

## 13. Open and parked items

| # | Item | Status |
|---|---|---|
| O1 | Repo has an MIT `LICENSE`, which conflicts with the "no permissive license" decision | Owner to decide: remove it or replace it before any code is pushed |
| O2 | Bill number prefix | Parked (config value) |
| O3 | Cognito hosted login vs custom login screen | **Decided (owner): custom login screen in the app** |
| O4 | Which bill fields are mandatory | Client (2026-12-09, relayed by owner): everything offered is important, so pin code, address, machine model and serial number become required too. **Built** as the configurable `required_fields` option (generic default: none); set for this client's deployment through the `company-bill` skill |
| O5 | Payment modes | Client (2026-12-09): **Cash and UPI only**. This is configuration for the client's deployment (`payment_modes`), not a change to the generic default |
| O6 | Labour/visit charges vs parts | **Decided (client, 2026-12-09, clarified by owner):** line items stay free text; associates type a "Service charge" line themselves. No change to the app |
| O7 | Signatures on the digital bill; keep "goods once sold" note | Client (2026-12-09): "no need". Read as: no signature space and no "goods once sold" note. The note is already off by default (`bill_note` empty), so this is configuration. **Owner to confirm the reading** |
| O8 | How long after creation a worker can edit a bill | Client (2026-12-09): **associates cannot edit a bill once saved**. Only admins edit. **Built 2026-12-09**: only admins edit (`PATCH /admin/bills/{no}`); associates have no Edit |
| O9 | Corrected-bill process for customers who already have the old PDF | Client (2026-12-09): follows O8, so corrections are made by an admin. Whether a corrected bill is marked "Revised" was not answered |
| O10 | Whether workers see their own earnings totals | **Decided (client, 2026-12-09): no, only the owner sees earnings.** This is how it works today |
| O11 | Admin screen designs | **Done** (mockups in `docs/design/`, see section 9). Owner to review |
| O12 | Workers' phones | **Answered (client, 2026-12-09): everyone uses their own phone, with mobile data** |
| O13 | Written agreement with the client: confidentiality, code ownership (client can keep running it), consent to a public repo | **Owner decision (2026-12-09): not needed now.** This is an informal arrangement; the legal side is handled when the app goes into real production use. The client's name stays out of the public repo regardless |

---

## 14. Next step: the implementation plan

With the owner, produce a phased implementation plan before any code. It should cover at least:

1. Repo structure (e.g. `infra/`, `backend/`, `frontend/`, `docs/`).
2. Terraform bootstrap (remote state) and the dev environment.
3. DynamoDB table and index design from section 8.
4. Cognito setup (groups, MFA, token lifetimes, revocation).
5. Backend API endpoints, authorisation rules (workers: own records only), bill numbering, edit log, PDF generation.
6. Frontend screens (section 9), offline drafts, share sheet.
7. Admin features: search, summary, cancel, worker management, export.
8. CI/CD pipeline and production promotion.
9. Monitoring, alarms, budgets, backups and a restore test.
10. Testing approach and a cost estimate per month after credits.
11. Production cut-over in the client's account.

Present the plan, get explicit approval, then build in small, reviewable steps.

---

## 15. Decisions and lessons log (2026-12-10 to 2026-12-20)

Written so a fresh session can pick up without the chat. No client identifiers here (hard rule 1): the real company's code, contacts and passwords live only in `local/`.

### Decisions (owner)
- **One stack for everything** (dev and real). No separate prod. Fake companies `TESTMNC` and `DEMO` sit beside real ones; the company id in every key keeps them apart. Reason: side job, no contract, minimum cost and upkeep.
- **Deploys need the owner's approval**: GitHub environment `dev` has a required reviewer (the owner; self-review allowed). Merging a PR queues a deploy that waits; check Actions, "Review deployments". Only one deploy runs at a time.
- **Protections on**: DynamoDB table and Cognito pool deletion protection; admin MFA **off** (too complicated for the admins; setting `require_admin_mfa = false`, flip it back to turn it on).
- **Everyone can change their own password** (Account menu). Cognito rules: at least 10 characters with upper case, lower case and a number. Test accounts (`demo.*`, `testmnc.*`) share one simple password kept in `local/dev-test-users.txt`; never reuse it for a real company.
- **Bill numbers** are per company, server-made, atomic, 6 digits (`CODE-000001`), never reused; offline drafts get theirs on sync; a retry returns the same bill.
- **No-bill calls** (owner 2026-12-11): one small form, product and location (both required), for associates and admins. Admin Bills screen has New bill and No bill side by side; associates keep the bottom-bar button.
- **Support contact**: per-company `support_phone` / `support_email` in the settings record, shown in the Account menu only (never on the login page, never in the repo).
- **Company logo**: `logo_file` in the details file (under `local/`); `company_bill.py` trims blank margins, shrinks and stores it as a small PNG in the settings record; the PDF header shows it instead of the typed name and tagline. Settings fields the deployed server does not know are dropped on update, so deploy before setting a new field.
- **Login screen**: large Astrisk name, no slogan, no example text, Show/Hide password, black focus outline (was rust), the button reads "Signing in..." until the app has loaded.
- **Android**: Trusted Web Activity APK, package `app.astrisk.billing`, free sideload first; Play Store would be a one-time US$25; iOS not planned. Lose the signing key and installed apps can never be updated, so it is backed up by the owner.
- **Considered and dropped**: a throwaway Ubuntu VM on AWS for Linux practice (owner uses WSL2 instead). Facts if it returns: stopped instances still pay for their disk, and a standard Ubuntu image cannot be exported as a VM.

### Lessons and gotchas
- **Start-up loop bug** ("The app could not start" after a reload): the app asked `/config` without the login token (401). It stayed hidden because the half-loaded user was cached, so going back worked. Fixed by calling it through `api()`. The browser-test mocks now answer 401 to `/config` without a token, and a test reloads after sign-in. Mocks that are more permissive than the real API hide this class of bug: keep them strict.
- The service worker answers only page loads with the saved index page (never scripts or data), and `config.json` is not cached by it (the app keeps its own copy). Cache name `astrisk-shell-v8`; bump it when a view file is added to its list.
- Frontend checks: `cd e2e && CHROME_PATH=...chrome.exe node worker.mjs` (also `admin.mjs`, `offline.mjs`). Console "no connection" noise from deliberate offline steps makes the process exit 1 even when every step passes; read the PASS/FAIL lines.
- Live check pattern used after deploys: sign in as test users with real Chrome against the site, one click, reload three times, with and without an installed service worker.
- AWS CLI needs `AWS_PROFILE=Sai-Admin` and `AWS_DEFAULT_REGION=ap-south-1` set in the shell. A local `terraform plan` on Windows shows frontend files as "changed" because of line endings; CI on Linux does not.
- Windows APK build quirks (details in `docs/android-apk.md`): Bubblewrap wants an empty `sdk/tools` folder and build-tools 36.1.0; `NoDefaultCurrentDirectoryInExePath` must be unset; its final signing step breaks on a Java path with spaces, so sign with `apksigner` by hand.
- Creating a company (all from `backend/scripts/`, never commit the output): write `local/<name>/details.json` (with `code` and optionally `logo_file`, support fields), run `company_bill.py` (validates, writes `business.json`, renders `preview.pdf`), then `create_company.py --table astrisk-dev-main --details ...` and `seed_user.py --pool-id ... --company CODE --username code.name --role admin` (usernames start with the lower-case company code and a dot). Settings reach the API within about 5 minutes.

### How the owner likes to work (confirmed in this stretch)
- Bundle related changes into one PR after he has reviewed them; do not push or open the PR until he says so. Short answers, plain words, one question at a time with a recommendation.
- He decides on cost and effort: minimum running cost, no heavy compliance for a side job, but the real-data basics (deletion protection, approval gate, strong enough passwords) stay.
