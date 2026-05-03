# Alibaba Cloud OSS Desktop Update Checklist

This runbook explains how to host Skylar desktop auto-update packages on
Alibaba Cloud OSS for users in the United States or other overseas regions.

The current code default is:

```text
https://skylar-updates-prod.oss-us-west-1.aliyuncs.com/skylar/releases/latest/
```

The optional CNAME endpoint is:

```text
https://skylar-updates-prod.us-west-1.thepacificwzh.com/skylar/releases/latest/
```

The recommended production path is:

- Use an overseas OSS bucket region
- Bind a custom HTTPS domain
- Put CDN in front of the update origin
- Point Electron `publish.url` at the release directory

## 1. Create an OSS bucket for updates

1. Sign in to the Alibaba Cloud console.
2. Open **Object Storage Service (OSS)**.
3. Click **Create Bucket**.
4. Use a dedicated bucket name such as `skylar-updates-prod`.
5. Choose an overseas region.
   For US-heavy traffic, prefer a non-mainland region with better overseas
   access. Do not default to a mainland China region for US desktop updates.
6. Keep this bucket dedicated to update artifacts only.
7. Choose access control based on your rollout model:
   - Direct public download: allow public read for the update files
   - CDN-backed delivery: configure the bucket to match your CDN origin policy

## 2. Upload the release artifacts

1. Open the bucket you created.
2. Create this folder structure:

   ```text
   skylar/
   skylar/releases/
   skylar/releases/latest/
   ```

3. Upload each release into `skylar/releases/latest/`.

   Windows files:

   - `latest.yml`
   - `Skylar-<version>-Setup.exe`
   - `Skylar-<version>-Setup.exe.blockmap`

   macOS files:

   - `latest-mac.yml`
   - `Skylar-<version>.dmg`
   - `Skylar-<version>.dmg.blockmap`

4. Verify the filenames exactly match the `electron-builder` outputs.

## 3. Bind a custom domain and enable HTTPS

1. Prepare a subdomain such as `updates.yourdomain.com`.
2. In the OSS console, configure a **Custom Domain / CNAME** for the bucket.
3. In your DNS provider, add a CNAME record that points the subdomain to the
   OSS bucket domain supplied by Alibaba Cloud.
4. Attach an HTTPS certificate to the custom domain.
5. Verify the feed in a browser:

   ```text
   https://updates.yourdomain.com/skylar/releases/latest/latest.yml
   ```

6. If `latest.yml` is not reachable over HTTPS, Skylar auto update will not
   work.

## 4. Add CDN in front of the update origin

1. Open the Alibaba Cloud **CDN** console.
2. Add an accelerated domain using `updates.yourdomain.com`.
3. Configure the origin as the OSS bucket or the OSS-bound custom domain.
4. Enable HTTPS on the CDN domain.
5. Make sure cache and origin rules allow:
   - `latest.yml`
   - Windows installers and blockmaps
   - macOS DMG files and blockmaps
6. Re-test from an overseas network, especially a US network:
   - `https://updates.yourdomain.com/skylar/releases/latest/latest.yml`
   - Download speed and stability for `.exe` and `.dmg`

## 5. Point Skylar at the OSS update directory

Update the desktop update feed in one of these places:

- [desktop/electron-builder.yml](</D:/CodexWorkSpace/agent-analysis/desktop/electron-builder.yml>)
- Runtime environment variable `SKYLAR_UPDATE_URL`

The current default uses the OSS bucket domain:

```yaml
publish:
  provider: generic
  url: https://skylar-updates-prod.oss-us-west-1.aliyuncs.com/skylar/releases/latest/
```

Keep the trailing `/`.

If you later want to switch to the CNAME endpoint without changing code, set:

```text
SKYLAR_UPDATE_URL=https://skylar-updates-prod.us-west-1.thepacificwzh.com/skylar/releases/latest/
```

## 6. Release checklist

1. Bump the desktop version in
   [desktop/package.json](</D:/CodexWorkSpace/agent-analysis/desktop/package.json>).
2. Build Windows on Windows:

   ```powershell
   npm run desktop:build:win
   ```

3. Build macOS on macOS:

   ```bash
   npm run desktop:build:mac
   ```

4. Upload the generated artifacts to the OSS `latest/` directory.
5. Open the hosted `latest.yml` or `latest-mac.yml` in a browser.
6. Launch an older Skylar desktop build and confirm it:
   - detects the update
   - downloads the update
   - restarts and installs cleanly
7. Confirm local data still exists after upgrade:
   - Setup configuration
   - Google OAuth tokens
   - SQLite data
   - Logs

## Notes

- For production distribution, prefer overseas OSS plus CDN over a mainland
  China bucket.
- Short-term internal testing can use the raw OSS domain, but that is not the
  recommended long-term update endpoint.
- macOS auto update should be used only with signed and notarized builds.
- Windows can be tested unsigned, but production distribution should be signed.
