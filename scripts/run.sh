#!/bin/bash
# Main orchestrator for YouTube channel monitoring
# Fixed version: Security hardening, error handling, performance improvements

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$(dirname "$SCRIPT_DIR")"
CONFIG_FILE="${CONFIG_FILE:-$SKILL_DIR/config/channels.yaml}"
STATE_FILE="${STATE_FILE:-$SKILL_DIR/data/processed.json}"
TEMP_DIR="${TEMP_DIR:-$SKILL_DIR/data/temp}"
HEALTH_FILE="${HEALTH_FILE:-$SKILL_DIR/data/health.log}"
ENV_FILE="${ENV_FILE:-$SKILL_DIR/.env}"
LOCK_FILE="${LOCK_FILE:-$SKILL_DIR/data/youtube-monitor.lock}"

# Load environment variables from .env file safely (no shell execution)
if [[ -f "$ENV_FILE" ]]; then
    while IFS='=' read -r key value; do
        # Skip empty lines and comments
        [[ -z "$key" || "$key" =~ ^[[:space:]]*# ]] && continue
        # Trim whitespace from key
        key="$(echo "$key" | xargs)"
        # Remove surrounding quotes from value
        value="${value#\"}"
        value="${value%\"}"
        value="${value#\'}"
        value="${value%\'}"
        export "$key=$value"
    done < "$ENV_FILE"
fi

TOTAL_PROCESSED=0
RUN_STATUS="running"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info() { echo -e "${GREEN}[INFO]${NC} $1"; }
log_warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }
log_debug() { echo -e "${BLUE}[DEBUG]${NC} $1"; }

# Cleanup function to remove temp files on exit
cleanup() {
    if [[ -d "$TEMP_DIR" ]]; then
        rm -rf "$TEMP_DIR"/*
    fi
}

on_exit() {
    local exit_code=$?

    if [[ "$RUN_STATUS" == "completed" ]]; then
        log_health "completed"
    elif [[ $exit_code -eq 0 ]]; then
        log_health "completed"
    elif [[ $exit_code -eq 124 || $exit_code -eq 143 ]]; then
        log_health "interrupted"
    else
        log_health "failed"
    fi

    cleanup
    exit $exit_code
}

trap on_exit EXIT

check_deps() {
    if ! command -v yt-dlp &> /dev/null; then
        log_error "yt-dlp is required but not installed"
        exit 1
    fi
    if ! command -v python3 &> /dev/null; then
        log_error "python3 is required but not installed"
        exit 1
    fi
}

init_state() {
    if [[ ! -f "$STATE_FILE" ]]; then
        log_info "Creating state file: $STATE_FILE"
        echo "[]" > "$STATE_FILE"
    fi
    mkdir -p "$TEMP_DIR"
    chmod 700 "$TEMP_DIR"
}

parse_config() {
    if [[ ! -f "$CONFIG_FILE" ]]; then
        log_error "Config file not found: $CONFIG_FILE"
        exit 1
    fi
    
    # Load only the exports (first 3 lines) - channel data comes later
    eval "$(python3 "$SCRIPT_DIR/load_config.py" "$CONFIG_FILE" | head -3)"
    
    # Set defaults if not loaded
    SUMMARY_MODEL=${SUMMARY_MODEL:-"kimi"}
    MAX_AGE_HOURS=${MAX_AGE_HOURS:-48}
    RATE_LIMIT_DELAY=${RATE_LIMIT_DELAY:-90}
}

# FIXED: Use base64 encoding to prevent heredoc injection
is_processed() {
    local video_id="$1"
    if [[ -f "$STATE_FILE" ]]; then
        local video_id_b64=$(echo -n "$video_id" | base64 -w0)
        python3 << PYEOF
import json, sys, base64
video_id = base64.b64decode("""$video_id_b64""").decode('utf-8')
try:
    with open('$STATE_FILE', 'r') as f:
        data = json.load(f)
    exists = any(v.get('video_id') == video_id for v in data)
    sys.exit(0 if exists else 1)
except Exception:
    sys.exit(1)
PYEOF
        return $?
    fi
    return 1
}

mark_processed() {
    local video_id="$1"
    local title="$2"
    local channel="$3"
    local video_id_b64=$(echo -n "$video_id" | base64 -w0)
    local title_b64=$(echo -n "$title" | base64 -w0)
    local channel_b64=$(echo -n "$channel" | base64 -w0)
    python3 << PYEOF
import json, sys, base64, os, tempfile
from datetime import datetime
from pathlib import Path

state_file = Path('$STATE_FILE')
state_dir = state_file.parent

try:
    with open(state_file, 'r') as f:
        data = json.load(f)
except:
    data = []

video_id = base64.b64decode("""$video_id_b64""").decode('utf-8')
title = base64.b64decode("""$title_b64""").decode('utf-8')
channel = base64.b64decode("""$channel_b64""").decode('utf-8')

data.append({
    "video_id": video_id,
    "title": title,
    "channel": channel,
    "processed_at": datetime.now().isoformat()
})
data = data[-1000:]

# Atomic write: write to temp file, fsync, then atomic replace
try:
    with tempfile.NamedTemporaryFile('w', dir=state_dir, delete=False) as tmp:
        json.dump(data, tmp, indent=2)
        tmp.flush()
        os.fsync(tmp.fileno())
    tmp_path = tmp.name
    os.replace(tmp_path, state_file)
    # Set restrictive permissions on state file
    os.chmod(state_file, 0o600)
except Exception as e:
    print(f"Error writing state file: {e}", file=sys.stderr)
    sys.exit(1)
PYEOF
}

log_health() {
    local status="$1"
    echo "$(date -Iseconds): Run $status - processed $TOTAL_PROCESSED videos" >> "$HEALTH_FILE"
    
    # Rotate health log to keep last 100 entries
    if [[ -f "$HEALTH_FILE" ]]; then
        local line_count=$(wc -l < "$HEALTH_FILE" 2>/dev/null || echo "0")
        if [[ "$line_count" -gt 100 ]]; then
            tail -100 "$HEALTH_FILE" > "$HEALTH_FILE.tmp"
            mv "$HEALTH_FILE.tmp" "$HEALTH_FILE"
        fi
    fi
}

get_channel_webhook() {
    local channel_name="$1"
    # Convert channel name to env var name: "Peter Diamandis" -> YOUTUBE_WEBHOOK_PETER
    local env_var=$(echo "$channel_name" | tr '[:lower:]' '[:upper:]' | tr ' ' '_' | tr -cd '[:alnum:]_')
    local full_var="YOUTUBE_WEBHOOK_${env_var}"
    local webhook="${!full_var:-}"
    
    # Fallback to legacy format if not found
    if [[ -z "$webhook" ]]; then
        case "$channel_name" in
            "Peter Diamandis") webhook="${YOUTUBE_WEBHOOK_PETER:-"${YOUTUBE_WEBHOOK_1:-}"}" ;;
            "All-In Podcast") webhook="${YOUTUBE_WEBHOOK_ALLIN:-"${YOUTUBE_WEBHOOK_2:-}"}" ;;
            "Being Exponential") webhook="${YOUTUBE_WEBHOOK_BEINGEXPONENTIAL:-}" ;;
            "ZipTrader") webhook="${YOUTUBE_WEBHOOK_ZIPTRADER:-}" ;;
        esac
    fi
    
    echo "$webhook"
}

process_video() {
    local video_json="$1"
    local webhook_url="$2"
    local model="$3"
    local channel_name="$4"
    local enriched_video_json
    enriched_video_json=$(echo "$video_json" | python3 -c "import json,sys; data=json.load(sys.stdin); data['channel']=sys.argv[1]; print(json.dumps(data))" "$channel_name")
    local video_id=$(echo "$enriched_video_json" | python3 -c "import json,sys; print(json.load(sys.stdin).get('video_id',''))")
    local title=$(echo "$enriched_video_json" | python3 -c "import json,sys; print(json.load(sys.stdin).get('title','Unknown'))")
    local url=$(echo "$enriched_video_json" | python3 -c "import json,sys; print(json.load(sys.stdin).get('url',''))")
    local channel="$channel_name"
    
    # Extract title once for use in summarization
    local video_title="$title"

    log_info "Processing: $title"
    if is_processed "$video_id"; then
        log_warn "Already processed: $title"
        return 0
    fi

    log_info "  Extracting transcript..."
    local transcript_file="$TEMP_DIR/${video_id}_transcript.txt"
    local transcript_stderr="$TEMP_DIR/${video_id}_stderr.txt"

    if ! python3 "$HOME/.openclaw/workspace/skills/youtube-watcher/scripts/get_transcript.py" "$url" > "$transcript_file" 2>"$transcript_stderr"; then
        local error_msg=$(cat "$transcript_stderr" 2>/dev/null || echo "Unknown error")
        if echo "$error_msg" | grep -qi "no.*subtitles\|no transcript\|not available"; then
            log_warn "  No transcript available"
        else
            log_error "  Transcript extraction failed: ${error_msg:0:100}"
        fi
        rm -f "$transcript_file" "$transcript_stderr"
        return 0
    fi
    rm -f "$transcript_stderr"

    if [[ ! -s "$transcript_file" ]]; then
        log_warn "  Empty transcript, skipping"
        rm -f "$transcript_file"
        return 0
    fi

    log_info "  Summarizing..."
    local summary_file="$TEMP_DIR/${video_id}_summary.json"
    local summary_stderr="$TEMP_DIR/${video_id}_summarize.err"
    if ! python3 "$SCRIPT_DIR/summarize.py" "$transcript_file" "$video_title" "$model" > "$summary_file" 2>"$summary_stderr"; then
        log_error "  Summarization failed:"
        if [[ -s "$summary_stderr" ]]; then
            tail -3 "$summary_stderr" | while IFS= read -r line; do
                log_error "    $line"
            done
        fi
        rm -f "$transcript_file" "$summary_file" "$transcript_stderr"
        return 0
    fi
    rm -f "$summary_stderr"

    log_info "  Sending to Discord..."
    local video_info_file="$TEMP_DIR/${video_id}_info.json"
    echo "$enriched_video_json" > "$video_info_file"

    # Pass webhook URL via environment variable (secure, not in process args)
    if DISCORD_WEBHOOK_URL="$webhook_url" python3 "$SCRIPT_DIR/send_to_discord.py" "$video_info_file" "$summary_file"; then
        log_info "  ✓ Sent to Discord"
        mark_processed "$video_id" "$title" "$channel"
        TOTAL_PROCESSED=$((TOTAL_PROCESSED + 1))  # FIXED: Use arithmetic expansion
    else
        log_error "  ✗ Failed to send to Discord"
    fi

    rm -f "$transcript_file" "$summary_file" "$video_info_file"
}

process_single_channel() {
    local channel_name="$1"
    local channel_url="$2"
    local max_videos="$3"
    local min_duration_minutes="${4:-2}"
    
    # Get webhook from environment
    local channel_webhook=$(get_channel_webhook "$channel_name")
    
    if [[ -z "$channel_webhook" ]]; then
        log_error "No webhook configured for channel: $channel_name"
        log_error "Set YOUTUBE_WEBHOOK_<channel_name> environment variable"
        return 0
    fi

    log_info "Checking channel: $channel_name"
    log_info "  Webhook: configured"
    log_info "  Min duration: ${min_duration_minutes} min (skips Shorts)"

    local min_duration_seconds=$((min_duration_minutes * 60))

    local videos_json
    if ! videos_json=$(python3 "$SCRIPT_DIR/check_channels.py" "$channel_url" "$max_videos" "$MAX_AGE_HOURS" "$min_duration_seconds" 2>/dev/null); then
        log_error "Failed to fetch videos from $channel_name"
        return 0
    fi

    local video_count=$(echo "$videos_json" | python3 -c "import json,sys; print(len(json.load(sys.stdin)))" 2>/dev/null || echo "0")
    log_info "  Found $video_count recent videos"
    [[ "$video_count" -eq 0 ]] && return 0

    echo "$videos_json" | python3 -c "import json,sys; [print(json.dumps(v)) for v in json.load(sys.stdin)]" > "$TEMP_DIR/videos.txt"
    
    while IFS= read -r video_json; do
        local before_count="$TOTAL_PROCESSED"
        process_video "$video_json" "$channel_webhook" "$SUMMARY_MODEL" "$channel_name"
        if [[ "$TOTAL_PROCESSED" -gt "$before_count" ]]; then
            sleep "$RATE_LIMIT_DELAY"  # Rate limit only after an actual Discord post
        fi
    done < "$TEMP_DIR/videos.txt"
    rm -f "$TEMP_DIR/videos.txt"
}

process_channels_to_file() {
    # Use unified config loader (skip first 3 lines which are exports)
    python3 "$SCRIPT_DIR/load_config.py" "$CONFIG_FILE" | tail -n +4
}

print_header() {
    log_info "Starting YouTube channel monitor"
    log_info "Config: $CONFIG_FILE"
    log_info "Model: $SUMMARY_MODEL"
    log_info "Max age: $MAX_AGE_HOURS hours"
}

main() {
    # Prevent concurrent runs using flock
    exec 200>"$LOCK_FILE"
    if ! flock -n 200; then
        log_error "Another instance is already running. Exiting."
        exit 1
    fi
    
    check_deps
    init_state
    parse_config
    print_header
    
    process_channels_to_file > "$TEMP_DIR/channels.txt"
    while IFS='|' read -r name url max_videos min_duration; do
        [[ -z "$name" ]] && continue
        [[ "$name" == "YAML_ERROR" ]] && { log_error "Config parsing failed: $url"; continue; }
        process_single_channel "$name" "$url" "$max_videos" "$min_duration"
        echo "---"
    done < "$TEMP_DIR/channels.txt"
    rm -f "$TEMP_DIR/channels.txt"

    RUN_STATUS="completed"
    log_info "Complete. Processed $TOTAL_PROCESSED videos."
}

main "$@"
