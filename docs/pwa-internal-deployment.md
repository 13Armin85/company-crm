# Internal PWA deployment

The web build generates a versioned `/sw.js` with `pwa-plugin.ts`. Build with a
unique `VITE_APP_UPDATED_AT` for every release and an empty `VITE_API_BASE_URL`
when API traffic is served through the same reverse proxy. Publish the entire
`build/client` directory, including manifests, branding icons and `offline.html`.

## Server endpoints

| Environment | HTTPS / PWA                  | Existing HTTP               |
| ----------- | ---------------------------- | --------------------------- |
| Production  | `https://192.168.10.20`      | `http://192.168.10.20`      |
| Test        | `https://192.168.10.20:2027` | `http://192.168.10.20:2026` |

Users must trust the organization's root certificate on their devices before
installation. The public certificate is available at `/pwa-ca.cer`; the Persian
device setup guide is `/pwa-setup.html`. After trusting the certificate, open
Settings → نصب برنامه on the HTTPS origin. Main and test use separate origins,
service worker scopes and sessions. Retaining HTTP allows existing links to work.

Settings → نصب برنامه always includes the HTML setup guide (view and download)
and the public certificate download for every user, on both HTTP and HTTPS,
including devices where the app is already installed. These links use the
current origin so the test guide remains on the test environment.

## Certificate operations

Certificate material is kept under `/var/lib/amard-pwa-tls` on the server:

- `ca.key`, `ca.pem`: private root key and public CA certificate.
- `server/key.pem`, `server/leaf.pem`, `server/cert.pem`: server key, leaf and chain.
- `public/`: public certificate and installation guide only.
- `renew-tls.sh`: root-owned renewal script.

Only `server/` and `public/` are mounted read-only into the Caddy proxies. Private
keys and database backups must never enter Docker build contexts or Git. Root
files and directories are restricted to root. Keep an access-controlled backup
of the root certificate/key; changing the root requires updating device trust.

`amard-pwa-tls-renew.timer` checks daily, renews the one-year server certificate
when fewer than 30 days remain, verifies it against the existing CA, and reloads
both Caddy proxies. Inspect it with `systemctl status amard-pwa-tls-renew.timer`
and `journalctl -u amard-pwa-tls-renew.service`. The CA expires after ten years.

The current release and rollback configuration, verified database dumps, and
validation logs live under `/home/plane/responsive-pwa-20261212` on the server.
Rollback requires restoring both Compose overrides and the test Caddy/settings
files before recreating only API, workers, web and proxy containers. Database,
uploads and unrelated services are preserved.

## Proxy and application requirements

- Mount the certificate chain and key into `/etc/caddy/pwa-tls` read-only.
- Set Caddy's `default_sni 192.168.10.20` for clients connecting by IP without a
  DNS ServerName. Verify a real TLS handshake in addition to configuration syntax.
- Publish test HTTPS container port 443 on host port 2027, separately from main 443.
- Serve `/sw.js` as JavaScript with `Service-Worker-Allowed: /`.
- Serve `/sw.js`, both manifests and `/offline.html` with
  `Cache-Control: no-cache, no-store, must-revalidate`.
- Include only the exact corresponding HTTP/HTTPS environment origins in
  `CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS`. Preserve forwarded HTTPS
  scheme and the external port so login returns to the original secure origin.

## Cache and update behavior

The service worker caches public immutable assets only, with a 140-entry bound.
API responses, authentication, user uploads and application HTML are excluded.
If the server cannot be reached during navigation, a public connection help page
appears. Work data and layout preferences continue to be stored by the backend;
the PWA does not queue offline writes or cache private ticket data.

New workers wait for explicit user action. The update button is disabled while
the current page has unsaved forms, and the page reloads only after the user
requests that update. Installation and updates require a reachable secure origin.

## Verification

Run the web TypeScript checks and `app/pwa` Vitest suite, build both environments,
and check that the generated worker has a release identifier instead of
`__CRM_PWA_RELEASE__`. Validate Caddy configuration before activation. Verify TLS
using the actual CA and IP hostname, without disabling certificate validation.
In a browser check manifest installability, service worker control, update
waiting/application, offline help/recovery and the cache contents. Exercise
navigation and forms at mobile portrait, landscape, tablet and desktop widths.

## Ticket clock policy

Ticket clocks consume time only in the explicit «در حال انجام» status. Every
other status freezes the remaining budget, including negative overdue time.
Returning to «در حال انجام» resumes that budget without counting the paused
interval. The first work-start timestamp remains unchanged for audit history.
Paused clocks expose `state: paused` and `stopped_at` in both detail and table
responses; elapsed clocks retain second precision across pauses and extensions.

After deploying this policy, run `reconcile_ticket_clocks` from
`plane.app.services.ticket_core` once to freeze previously running tickets whose
current status is no longer in progress. This operation is idempotent and uses
row locks. Take a database backup before running it. The paused duration is
stored in the existing ticket JSON metadata; no schema migration is required.
