# Jagoan Hosting deployment

Production is a static Astro site. Main branch pushes run npm ci and npm test (the pretest step builds dist), then a separate job publishes only tested assets plus .deploy-source on jagoan-deploy. Jagoan polls that branch using an outbound, read-only Git connection; no hosting password, SSH key, or Jagoan token is stored in GitHub.

On the hosting account, the deployment script is installed outside public_html in ~/rhamaa-deploy/deploy-jagoan.py. Run it using /bin/flock -n "$HOME/rhamaa-deploy/deploy.lock" /bin/python3 "$HOME/rhamaa-deploy/deploy-jagoan.py". The cron job checks every five minutes. It validates static file types, backs up replaced files, changes only managed website files, and never changes DNS, mail, .well-known, .htaccess, or cgi-bin. Release records and backups are private under ~/rhamaa-deploy. The first old webroot is also backed up separately.

To pause deployment, remove the rhamaa-deploy cron entry. To roll back, revert the relevant main branch change and let CI publish the new tested output; hosting backup files are also available. The hosting script is reviewed and installed manually, not executed from an arbitrary updated branch.

Cloudflare Workers is intentionally inactive for this portfolio. Its GitHub build trigger is disconnected, and workers.dev and preview URLs are disabled. Jagoan is the production hosting target; do not reconnect or enable Cloudflare unless migrating again.
