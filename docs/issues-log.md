# Issues log

Problems met while building and deploying, what caused them and where each stands.

| Date | Issue | Cause | Status |
|---|---|---|---|
| 2026-12-06 | **CloudFront distribution cannot be created.** The deploy fails with `AccessDenied: Your account must be verified before you can add new CloudFront resources` (HTTP 403). Because the API's CORS setting needs the CloudFront domain, API Gateway, its routes, `config.json` and 7 of the 9 alarms are not created either. Deployed: DynamoDB, Cognito, the Lambda, the SSM parameter, the web bucket and 2 alarms. There is no app URL and no API yet | An AWS check on the account, not our Terraform: the same run created CloudFront's access control and headers policy. The account is on the Paid plan with credits | **Fixed 2026-12-08.** AWS Support case created 2026-12-06; the account was verified and a re-run of the failed "Deploy dev" job created the remaining 18 resources |
| 2026-12-06 | CI could not assume the AWS roles (`Not authorized to perform sts:AssumeRoleWithWebIdentity`) | The repo uses GitHub's immutable OIDC subject format (`repo:owner@id/name@id`), but the trust policies expected `repo:owner/name` | Fixed: `github_subject_prefix` variable in `infra/bootstrap`, set in the git-ignored tfvars |
| 2026-12-06 | First CI run: backend tests could not import `app`; frontend tests failed on Node 22; `build.sh` was not executable | CI runs plain `pytest` (not `python -m pytest`), Node 22 treats a folder given to `node --test` as a file, and the script was committed from Windows without the executable bit | Fixed: `backend/pytest.ini`, test files passed explicitly, `bash backend/build.sh` |
| 2026-12-06 | Bootstrap in an account that already had a GitHub OIDC provider and a CloudTrail trail | Both exist once per account | Handled with `create_github_oidc_provider = false`; kept our own trail on (it records writes to the app table; the existing one does not). 2026-12-08: the old trail turned out to be a manual leftover whose log bucket no longer existed; deleted, so ours now gets the free copy of management events |

## Done

- 2026-12-06: alert email path tested. A test alarm sent an ALARM and an OK email to the confirmed subscription.

## Still pending

- A table-recovery rehearsal, and a repeat of the restore test once real bills exist (see the runbook log).
- First admin user and a sign-in on the deployed app.
- Share sheet and PDF sharing need a test on a real phone.
