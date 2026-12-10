#!/bin/bash
# Daily database backup on the server. Keeps the last 14 dumps.
# Install with:  crontab -e   then add:
#   30 3 * * * /home/azureuser/dtu-smart-campus/deploy/backup.sh >> /home/azureuser/backup.log 2>&1
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p backups
file="backups/smartcampus-$(date +%F).sql.gz"
docker compose -f docker-compose.yml -f docker-compose.prod.yml exec -T postgres \
    pg_dump -U smartcampus smartcampus | gzip > "$file"
ls -1t backups/smartcampus-*.sql.gz | tail -n +15 | xargs -r rm --
echo "$(date -Iseconds) backup written: $file"
