# Monitoring, audit trail and restore

For whoever is on call. Names use the `dev` environment; swap `prod` for the client's account.

## Alerts

Eight CloudWatch alarms email the `astrisk-<env>-alerts` topic when they fire and again when they recover. An idle stack is healthy: missing data is not a problem.

| Alarm | Fires when | First thing to check |
|---|---|---|
| `lambda-errors` | the API raised an unhandled error | the Lambda log group `/aws/lambda/astrisk-<env>-api`, newest stream |
| `lambda-throttles` | Lambda refused requests (concurrency) | account concurrency; a runaway client |
| `lambda-slow` | a request took over 12 s (timeout is 15 s) | DynamoDB alarms, then the export range (93 days is the most) |
| `api-5xx` | a client got a server error | same as `lambda-errors`; also a timeout |
| `api-4xx-spike` | 100 or more 401/403/404/422 in 5 minutes | log lines with the status; many 401s may be someone guessing passwords |
| `dynamodb-read-throttles`, `dynamodb-write-throttles` | DynamoDB throttled the table or an index | a hot loop; on-demand tables ramp up, so a short burst can recur |
| `dynamodb-system-errors` | DynamoDB itself failed requests | the AWS status page; usually clears alone |

Not alarmed: CloudFront (its metrics exist only in us-east-1) and Cognito (no useful metric). Budget emails come from AWS Budgets, set up in `infra/bootstrap`.

**After the first apply:** each address gets a "Confirm subscription" email from AWS. Alerts do not flow until the link is clicked. Check with `aws sns list-subscriptions-by-topic --topic-arn <alerts_topic_arn>`: `PendingConfirmation` means nobody clicked.

**Test the whole path** (sends the email, changes nothing else; the alarm returns to OK by itself at the next evaluation):

```
aws cloudwatch set-alarm-state --alarm-name astrisk-dev-lambda-errors --state-value ALARM --state-reason "test"
```

Record the date in the log at the bottom.

## Audit trail (CloudTrail)

One trail per account, created by `infra/bootstrap`, logs kept 365 days in the bucket `astrisk-<env>-trail-<account id>`. It records:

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

Decide first what was lost.

- **Some items are wrong or missing** (a bad edit, a script gone wrong): restore to a side table at a time just before the damage, `restore_test.py --at ...`, then copy only the affected items back with the CLI or a short script. The log entries (`LOG#`) are part of the bill's partition, so copy the whole partition `pk = BILL#<number>`. Do not copy the `COUNTER#bill` item back unless you mean to: a lower counter would reuse bill numbers.
- **The table is gone or unusable:** the Lambda reads `TABLE_NAME` and its IAM policy points at `astrisk-<env>-main`, so the restored table must end up with that name. Turn off deletion protection, delete the damaged table, restore to the original name (`aws dynamodb restore-table-to-point-in-time --source-table-name astrisk-<env>-main --target-table-name astrisk-<env>-main-restored --use-latest-restorable-time` while the damaged table still exists; once it is deleted, use `--source-table-arn` instead, which AWS allows for tables that had point-in-time recovery on, for 35 days after deletion). DynamoDB cannot restore over an existing table, so a restore always targets a new name: if the Lambda must keep using `astrisk-<env>-main`, delete the damaged table first and restore to that name. Then bring Terraform back in line: `terraform state rm module.data.aws_dynamodb_table.main`, `terraform import module.data.aws_dynamodb_table.main astrisk-<env>-main`, `terraform apply` (it re-enables point-in-time recovery, tags and deletion protection).

This procedure has not been rehearsed. The restore test above proves the data comes back; rehearse the second case on the dev stack before the client depends on it.

## Log

| Date | What | By | Result |
|---|---|---|---|
| | Test email sent from an alarm | | pending |
| | Restore test run | | pending |
| | Recovery of a deleted table rehearsed | | pending |
