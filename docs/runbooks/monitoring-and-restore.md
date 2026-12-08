# Monitoring, audit trail and restore

For whoever is on call. Names use the `dev` environment; swap `prod` for the client's account.

## Alerts

Nine CloudWatch alarms email the `astrisk-<env>-alerts` topic when they fire and again when they recover. An idle stack is healthy: missing data is not a problem.

| Alarm | Fires when | First thing to check |
|---|---|---|
| `app-exceptions` | the app hit a bug (an unhandled exception; the user saw a 500) | the log group `/aws/lambda/astrisk-<env>-api`: the traceback sits next to "An error occurred running the application" |
| `lambda-errors` | the Lambda itself failed: timeout, out of memory, start-up error | same log group; a bug in the app does NOT fire this one, because the app server turns it into a 500 |
| `lambda-throttles` | Lambda refused requests (concurrency) | account concurrency; a runaway client |
| `lambda-slow` | a request took over 12 s (timeout is 15 s) | DynamoDB alarms, then the export range (93 days is the most) |
| `api-5xx` | a client got a server error | same as `app-exceptions`; also a timeout |
| `api-4xx-spike` | 100 or more 401/403/404/422 in 5 minutes | the API access pattern. Sign-in goes from the browser straight to Cognito and never reaches the API, so a 401 here means a bad or expired token, not a guessed password. Failed sign-ins are visible in Cognito's own logs and the CloudTrail sign-in events |
| `dynamodb-read-throttles`, `dynamodb-write-throttles` | DynamoDB throttled the table or an index | a hot loop; on-demand tables ramp up, so a short burst can recur. Index (GSI) throttles are not covered by these two alarms |
| `dynamodb-system-errors` | DynamoDB itself failed requests | the AWS status page; usually clears alone |

Not alarmed: CloudFront (its metrics exist only in us-east-1) and Cognito (no useful metric). Budget emails come from AWS Budgets, set up in `infra/bootstrap`.

**After the first apply:** each address gets a "Confirm subscription" email from AWS. Alerts do not flow until the link is clicked. Check with `aws sns list-subscriptions-by-topic --topic-arn <alerts_topic_arn>`: `PendingConfirmation` means nobody clicked.

**Test the whole path** (sends the email, changes nothing else; the alarm returns to OK by itself at the next evaluation):

```
aws cloudwatch set-alarm-state --alarm-name astrisk-dev-lambda-errors --state-value ALARM --state-reason "test"
```

Record the date in the log at the bottom.

**After the first real traffic**, confirm the API Gateway alarms are reading data (they use the `ApiId` dimension only, and an alarm on a dimension that is not published never fires): `aws cloudwatch list-metrics --namespace AWS/ApiGateway --dimensions Name=ApiId,Value=<api id>` should list `5xx`, `4xx` and `Count`. Do the same for `AWS/DynamoDB` with `Name=TableName,Value=astrisk-<env>-main` and check that `SystemErrors` appears with an `Operation` dimension.

## Audit trail (CloudTrail)

One trail per account, created by `infra/bootstrap`, logs kept 365 days in the bucket `astrisk-audit-<account id>-<region>`. It sits outside the `astrisk-<env>-` name prefix on purpose: the CI deploy role cannot delete or change the logs. It records:

- management events: everything done in the console, CLI and Terraform, including IAM changes and who signed in to AWS;
- writes to the `astrisk-<env>-main` table: PutItem, UpdateItem, DeleteItem and transactions. This is what backs the promise in CLAUDE.md 6.3 that tampering with the database directly leaves a trace. The app's own writes appear too, so look for a principal that is not the Lambda role.

Console Event history shows management events only (90 days). Table writes are in the bucket: `aws s3 ls s3://<bucket>/AWSLogs/<account id>/CloudTrail/ --recursive`, or Athena if you want to query it. Log file validation is on: `aws cloudtrail validate-logs --trail-arn <arn> --start-time <iso>`.

Before the first apply in an account, run `aws cloudtrail describe-trails`. The first trail's management events are free; a second one is billed. If the account already has an organization trail, set `create_cloudtrail = false` and check that the existing trail also records the DynamoDB write events.

## Backups

- DynamoDB point-in-time recovery is on: any second in the last 35 days.
- Admins can export bills as CSV (Export tab). Do it monthly and keep the file somewhere other than AWS: that is the copy that survives losing the account.
- Deletion protection (`deletion_protection` in the data module) stops `terraform destroy` and console deletes of the table.

## Restore test

Do this once before go-live and after any change to the table. It never touches the live table.

```
python backend/scripts/restore_test.py --table astrisk-dev-main
```

It restores to `astrisk-dev-main-restore-<date>`, waits, compares item counts per key prefix (BILL, LOG, CALL, USER, COUNTER, IDEM) with the live table, and checks that an edited bill still has its log entries. A restored count can be lower than live (writes since the restore point), never higher. Add `--exact` only when nothing is writing. Add `--at <UTC time>` to restore to an earlier point, which is the real recovery case.

An admin then deletes the restored table (the script prints the command). Until then it costs storage, and it has no point-in-time recovery, deletion protection or tags.

## Real recovery

Decide first what was lost. In both cases, stop people from creating bills while you work (switch off the associates, or tell them), and keep the latest CSV export and any bill numbers you know customers hold.

**Bill numbers must never go backwards (CLAUDE.md 6.2).** Customers hold PDFs with the numbers already issued. A restore to an earlier time rolls the `COUNTER#bill` item back, and the next bill would reuse a number a customer already has. After any restore to an earlier time, before reopening: find the highest number issued (the newest export, the highest `BILL#` in the live table before the incident, or the table-write events in CloudTrail after the restore point) and set the counter's `n` to at least its numeric part (the next bill gets `n + 1`; `D-000124` means `n = 124`): `aws dynamodb update-item --table-name astrisk-<env>-main --key '{"pk":{"S":"COUNTER#bill"},"sk":{"S":"META"}}' --update-expression "SET n = :n" --expression-attribute-values '{":n":{"N":"124"}}'`. Read the item first to check what it holds now. The rehearsal must also confirm what CloudTrail records for the app's create transaction, because that is the source for numbers issued after the restore point.

### Some items are wrong or missing (a bad edit, a script gone wrong)

1. Restore to a side table at a time just before the damage: `python backend/scripts/restore_test.py --table astrisk-<env>-main --at <UTC time>`.
2. Copy only the affected items back with the CLI or a short script. The edit log (`LOG#`) lives in the bill's own partition, so copy the whole partition `pk = BILL#<number>`.
3. Do not copy `COUNTER#bill` back: a lower counter would reuse bill numbers.
4. An admin deletes the side table.

### The table is gone or unusable

DynamoDB cannot restore over an existing table: a restore always creates a new table. The Lambda reads `TABLE_NAME` and its IAM policy points at `astrisk-<env>-main`, so the table that ends up serving the app must have that name. In this order:

1. Restore to a side table, `restore_test.py --at <UTC time>` (or without `--at` for the latest point), and check the report. Do not delete anything yet.
2. Turn off deletion protection on the damaged table (the `deletion_protection` variable of the data module, applied through Terraform), then delete it.
3. Restore again, this time to the original name. The source is now a deleted table, so give its ARN: `aws dynamodb restore-table-to-point-in-time --source-table-arn <arn of the deleted table> --target-table-name astrisk-<env>-main --use-latest-restorable-time`. Whether and for how long a deleted table can be restored this way, and how it differs from the backup DynamoDB takes when a table is deleted, is to be **confirmed in the DynamoDB documentation during the rehearsal**; do not rely on it until then.
4. Run `terraform plan`. If it shows only in-place updates (point-in-time recovery, tags, deletion protection), apply it. Only if it wants to create or replace the table, bring it under management: `terraform import module.data.aws_dynamodb_table.main astrisk-<env>-main`, then plan again.
5. Fix the bill counter as described above, then reopen.

This procedure has not been rehearsed. The restore test proves the data comes back; rehearse the second case on the dev stack, with a spare copy of the data, before the client depends on it.

## Log

| Date | What | By | Result |
|---|---|---|---|
| 2026-12-06 | Test email sent from an alarm (`astrisk-dev-app-exceptions`) | Owner | Passed: ALARM and OK emails received |
| 2026-12-08 | Restore test run (`astrisk-dev-main-restore-20261208-0734`, latest restorable time) | Owner | Passed: counts matched (2 user records, no bills yet); restored table deleted. Repeat once real bills exist |
| | Recovery of a deleted table rehearsed | | pending |
