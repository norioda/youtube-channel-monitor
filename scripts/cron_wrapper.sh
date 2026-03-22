#!/bin/bash
# Cron wrapper for YouTube Channel Monitor
# Sources environment variables and runs the monitor

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$(dirname "$SCRIPT_DIR")"

# Source environment variables
if [[ -f "$SKILL_DIR/.env" ]]; then
    source "$SKILL_DIR/.env"
fi

# Change to skill directory
cd "$SKILL_DIR"

# Create log directory if needed
mkdir -p /var/log/youtube-monitor

# Run the monitor with timestamp
echo "=== Starting YouTube Channel Monitor: $(date) ===" >> /var/log/youtube-monitor/cron.log
./scripts/run.sh >> /var/log/youtube-monitor/cron.log 2>&1
EXIT_CODE=$?

echo "=== Completed at $(date) with exit code $EXIT_CODE ===" >> /var/log/youtube-monitor/cron.log
echo "" >> /var/log/youtube-monitor/cron.log

exit $EXIT_CODE
