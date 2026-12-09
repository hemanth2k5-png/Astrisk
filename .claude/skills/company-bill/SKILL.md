---
name: company-bill
description: Set up the bill for one company. Takes the company's details (name, tagline, address, phones, bill number prefix, bill title, footer note, payment modes, required fields), validates them, writes the bill configuration, and renders a preview PDF with the real renderer. Use when the owner wants a new company's bill, or wants to change a company's bill wording or details.
---

# Company bill

Astrisk's bill is generic. Everything company-specific is configuration (CLAUDE.md section 11a), held in one SSM parameter per deployment: `/astrisk/<env>/business`. This skill turns a company's details into that configuration and shows what the bill will look like.

## Rules (the repo is public)

- Company details are real data. Never write them into a tracked file, a test, a commit message, a PR or a screenshot under `docs/`. Work only in `local/<company-slug>/` (git-ignored). The script refuses to write anywhere else git would track.
- Use fake data for anything that goes in the repo. The preview PDF uses a fake customer on purpose.
- Applying the configuration to AWS changes a live setting. Show the preview and the command, and run it only when the owner says to.
- Do not touch `backend/app/pdf.py` or the frontend for a company. If the details fit the options below, the bill is done by configuration alone.

## Options a bill takes today

| Key | What it controls | Limit |
|---|---|---|
| `name` (required) | Header, and the "For ..." line at the bottom | 60 chars |
| `tagline` | Line under the name | 80 chars |
| `address` | Header address | 200 chars |
| `phones` | Header phone line | up to 3 |
| `bill_prefix` | Bill number prefix, e.g. `INV-` gives `INV-000124` | 1-6 letters, digits, dashes |
| `bill_title` | Title above the bill number | 40 chars |
| `bill_note` | Small print above the signature line (e.g. returns policy). Empty means none | 200 chars |
| `payment_modes` | Choices on the bill form | 1-6 |
| `required_fields` | Extra bill fields the company insists on, on top of name, phone, one priced item and payment mode | any of `pin_code`, `address`, `machine_model`, `machine_serial`, `purchase_date`, `customer_id` |

PDF text is Latin-1 only (built-in fonts), so Tamil or other scripts print as `?`. The script warns about this.

## Steps

1. Collect the details. If the owner already gave some, use them. For the rest ask one focused question at a time, and offer the generic default instead of asking when a field is clearly optional (tagline, bill note). Do not invent a company name, address or phone number.
2. Write them to `local/<company-slug>/details.json`, a JSON object using the keys above. Create the folder if needed.
3. Run from `backend/` with the project's Python (the `.venv` there has the dependencies):

   ```
   .venv/Scripts/python.exe scripts/company_bill.py ../local/<company-slug>/details.json
   ```

   It prints errors (fix the details and run again), warnings (tell the owner), and writes `business.json` and `preview.pdf` beside the details file.
4. Look at the preview (open the PDF, or convert it to an image and view it). Check that long names and addresses fit, the number format looks right, and the footer note reads well. Fix the details and rerun until it does. Tell the owner where `preview.pdf` is.
5. When the owner approves, give them the `aws ssm put-parameter` command the script printed, with `<env>` filled in. The API re-reads the parameter every 5 minutes, so the change shows within about that long. For the dev stack that is `/astrisk/dev/business`.
6. Before applying to an environment that already has bills, tell the owner two things (the script prints them too): a new `bill_prefix` applies to new bills only, and admin search by digits alone (`124`) looks for the new prefix, so older bills need their full number; and a payment mode that is removed leaves old bills that used it uneditable until an admin picks a current mode.
7. Run `git status` and confirm nothing under `local/` shows up.

## When the company needs more than these options

Examples: a tax number such as GSTIN, different field labels, hiding the machine fields, a signature line, a different layout. Say plainly that the current options cannot do it, and ask the owner before changing code. If they agree, add a generic option (config key, default that keeps today's bill unchanged, a test, and an entry in the table above) rather than a company-specific branch. Both the PDF renderer (`backend/app/pdf.py`) and the bill form (`frontend/js/views/form.js`) may be involved, and bills already issued must still render the same.
