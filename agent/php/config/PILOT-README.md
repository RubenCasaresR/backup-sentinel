# Backup Sentinel cPanel pilot package

This archive contains only the PHP agent runtime, cPanel wrappers, and sanitized examples.
It contains no private keys, database passwords, tests, caches, or captured data.

Install the directory outside `public_html` with owner-only permissions:

```sh
install -d -m 700 "$HOME/private/backup-sentinel"
tar -xzf backup-sentinel-agent-0.1.0-pilot.tar.gz --strip-components=1 -C "$HOME/private/backup-sentinel"
```

Place the private configuration, key files, `database.cnf`, and generated inventory inside
`$HOME/private/backup-sentinel`. Files must be mode `0600` and directories mode `0700`.
Create the transfer directory with mode `0700` outside `public_html` and do not overlap it
with the private directory or web root.

Example cPanel command (replace the sequence of private paths and PHP path as needed):

```sh
/usr/local/bin/php "$HOME/private/backup-sentinel/bin/backup-sentinel-agent.php" \
  db-inventory --config="$HOME/private/backup-sentinel/agent.json"

/bin/sh "$HOME/private/backup-sentinel/bin/run-pilot.sh" \
  --config="$HOME/private/backup-sentinel/agent.json" \
  --private-root="$HOME/private/backup-sentinel" --type=FULL
```

`db-inventory` writes the private tables/views inventory for a `SELECT`-only account.
The pilot manifest warning `database_capture_scope_tables_views_only` is intentional:
triggers, routines, events, and sequences are outside this pilot's database scope.
The full operational runbook, security limits, and rollback steps are in the repository
documentation and must be reviewed before running against any real account.
