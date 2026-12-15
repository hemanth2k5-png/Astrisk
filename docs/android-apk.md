# Android app (APK)

The Android app is a thin wrapper (a Trusted Web Activity, built with Google's free Bubblewrap tool) that opens the
same web app. It adds no server cost and needs no rebuild when the web app changes: it always loads the live site.
Rebuild only to change the app name, icon, package id or version.

- Package id: `app.astrisk.billing`. Site: the CloudFront address of the stack.
- `frontend/.well-known/assetlinks.json` ties the site to the app's signing key (a public fingerprint, not a secret).
  Without it the app still works but shows a browser address bar. If the signing key is ever replaced, the
  fingerprint here must be replaced too, then deployed.
- **Keep the signing key safe.** The keystore and its password live only in the git-ignored `local/android/`
  folder. Back them up somewhere private: if they are lost, an installed app can never be updated in place and the
  Play Store would not accept a new version. Never commit them.

## Rebuilding (Windows)

1. Android SDK command-line tools in `local/android/sdk` with `build-tools;36.1.0` and `platforms;android-36`
   (Bubblewrap also wants an empty `sdk/tools` folder), and a JDK 17+ (`~/.bubblewrap/config.json` points at both).
2. In `local/android/app` (with `twa-manifest.json`): `npx @bubblewrap/cli update --skipVersionUpgrade`, then
   `npx @bubblewrap/cli build --skipPwaValidation` with `BUBBLEWRAP_KEYSTORE_PASSWORD` / `BUBBLEWRAP_KEY_PASSWORD` set
   and `NoDefaultCurrentDirectoryInExePath` unset. Its last signing step fails on a Java path with spaces; sign
   `app-release-unsigned-aligned.apk` with `apksigner sign` instead.
3. Raise `appVersion` / `appVersionCode` in `twa-manifest.json` for each new build.
