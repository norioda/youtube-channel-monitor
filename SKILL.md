# YouTube Channel Monitor

Monitor YouTube channels daily, extract transcripts from new videos, summarize content focusing on AI trends, technology trends, job displacement, investment opportunities, and stocks mentioned. Deliver summaries to Discord webhook.

## Security Features

✅ **Credential Management** - Webhooks loaded from environment variables (safe parsing, no shell execution)  
✅ **Webhook Process Protection** - Passed via env var, not visible in `ps` output  
✅ **Input Injection Protection** - Base64 encoding prevents shell injection  
✅ **Webhook URL Masking** - Logs show only "configured", not URL fragments  
✅ **Secure State Management** - Atomic file writes with fsync, restrictive permissions (0o600)  
✅ **Concurrent Run Protection** - flock prevents overlapping executions  
✅ **Rate Limiting** - Configurable delays between API calls  
✅ **Automatic Cleanup** - Temp files cleaned on script exit  
✅ **Health Log Rotation** - Keeps last 100 entries to prevent bloat

## Setup

### 1. Configure Environment Variables

Copy the environment template:
```bash
cd ~/.openclaw/skills/youtube-channel-monitor
cp .env.example .env
```

Edit `.env` and add your Discord webhook URLs:
```bash
YOUTUBE_WEBHOOK_PETER="https://discord.com/api/webhooks/YOUR_WEBHOOK_URL"
YOUTUBE_WEBHOOK_ALLIN="https://discord.com/api/webhooks/YOUR_WEBHOOK_URL_2"
```

⚠️ **NEVER commit .env to version control!**

### 2. Configure Channels

Edit `config/channels.yaml`:
```yaml
channels:
  - name: "Peter Diamandis"
    url: "https://www.youtube.com/@peterdiamandis"
    max_videos: 5
    min_duration_minutes: 2  # Skip Shorts

  - name: "All-In Podcast"
    url: "https://www.youtube.com/@allin"
    max_videos: 5
    min_duration_minutes: 10

summary_model: "kimi"
max_age_hours: 48
rate_limit_delay: 3
```

### 3. Run Manually

```bash
./scripts/run.sh
```

### 4. Schedule with Cron

Add to crontab to run daily at 8 AM:
```cron
0 8 * * * cd ~/.openclaw/skills/youtube-channel-monitor && ./scripts/run.sh >> /var/log/youtube-monitor.log 2>&1
```

## Configuration Options

| Option | Description | Default |
|--------|-------------|---------|
| `max_videos` | Maximum videos to check per channel | 5 |
| `min_duration_minutes` | Skip videos shorter than this | 2 |
| `max_age_hours` | Only process videos newer than this | 48 |
| `rate_limit_delay` | Seconds between video processing | 3 |

## Output

- **State file**: `data/processed.json` - tracks processed videos (last 1000 entries)
- **Health log**: `data/health.log` - run status and video counts
- **Logs**: Detailed logging via stdout/stderr
- **Discord**: Embeds posted to configured webhooks

## Error Handling

- **Transcript unavailable:** Skipped with diagnostic message
- **Summarization failed:** Logged, continues to next video
- **Discord webhook failed:** Retries with exponential backoff
- **Invalid video:** Duration filtering skips Shorts
- **Environment missing:** Clear error message with setup instructions

## Files

| File | Purpose |
|------|---------|
| `scripts/run.sh` | Main orchestrator (security hardened) |
| `scripts/check_channels.py` | Video discovery with duration filtering |
| `scripts/summarize.py` | AI-powered content analysis with heuristic fallback |
| `scripts/send_to_discord.py` | Discord webhook with thumbnail validation |
| `config/channels.yaml` | Per-channel configuration (no secrets) |
| `data/processed.json` | State tracking |
| `data/youtube-monitor.lock` | Prevents concurrent runs |
| `.env.example` | Environment template |
| `scripts/load_config.py` | Unified configuration loader |
| `scripts/test_suite.py` | Automated test suite |

## Security Best Practices

1. **Store webhooks in .env, NOT in config files**
2. **Add .env to .gitignore**
3. **Use separate webhooks for each channel**
4. **Mask webhooks in any logs or screenshots**
5. **Rotate webhooks if compromised**

## Requirements

- Python 3.8+
- yt-dlp (`pip install yt-dlp`)
- PyYAML (`pip install pyyaml`)
- Existing youtube-watcher skill
- Discord webhook URLs (stored in .env)

## Testing

Run the included test suite to validate functionality:

```bash
cd ~/.openclaw/skills/youtube-channel-monitor/scripts
python3 test_suite.py
```

**Tests include:**
- Age filtering (`is_recent`)
- Duration filtering (`is_long_enough`)
- Discord field truncation
- Config loading
- Summarizer output structure
- Atomic state file writes
- Environment file parsing

**Expected output:**
```
✓ test_is_recent passed
✓ test_is_long_enough passed
...
Results: 8 passed, 0 failed
```

## Troubleshooting

**"No webhook configured for channel"**
→ Check `.env` file exists and contains `YOUTUBE_WEBHOOK_*` variables

**"Webhook not found"**
→ Verify the webhook URL is correct and active

Check health log:
```bash
tail -20 data/health.log
```

## License

Beta quality. Review security notes and test thoroughly before production deployment.
