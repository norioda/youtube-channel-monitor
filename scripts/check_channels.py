#!/usr/bin/env python3
"""Fetch latest videos from YouTube channels using yt-dlp with duration filtering."""

import sys
import json
import subprocess
from datetime import datetime, timezone


def normalize_channel_url(channel_url):
    """Force channel URLs to the /videos tab so yt-dlp doesn't crawl mixed home-page content."""
    url = channel_url.rstrip('/')
    if any(url.endswith(suffix) for suffix in ('/videos', '/streams', '/shorts', '/featured')):
        return url
    return url + '/videos'


def get_channel_videos(channel_url, max_videos=5):
    """Get recent videos from a YouTube channel."""
    normalized_url = normalize_channel_url(channel_url)
    cmd = [
        "yt-dlp",
        "--flat-playlist",
        "--dump-json",
        "--playlist-end", str(max_videos),
        normalized_url
    ]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=60
        )

        if result.returncode != 0:
            print(f"Error fetching {normalized_url}: {result.stderr}", file=sys.stderr)
            return []

        videos = []
        for line in result.stdout.strip().split('\n'):
            if not line:
                continue
            try:
                data = json.loads(line)
                videos.append({
                    'video_id': data.get('id'),
                    'title': data.get('title'),
                    'url': f"https://youtube.com/watch?v={data.get('id')}",
                    'upload_date': data.get('upload_date'),
                    'duration': data.get('duration'),
                    'channel': data.get('channel'),
                    'description': data.get('description', '')[:500]
                })
            except json.JSONDecodeError:
                continue

        return videos

    except subprocess.TimeoutExpired:
        print(f"Timeout fetching {normalized_url}", file=sys.stderr)
        return []
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return []


def is_recent(upload_date_str, max_age_hours=48):
    """Check if video was uploaded within max_age_hours."""
    if not upload_date_str:
        return True  # Process if date unknown

    try:
        upload_date = datetime.strptime(upload_date_str, "%Y%m%d").replace(tzinfo=timezone.utc)
        age = datetime.now(timezone.utc) - upload_date
        return age.total_seconds() < (max_age_hours * 3600)
    except ValueError:
        return True


def is_long_enough(duration_seconds, min_duration_seconds=120):
    """Check if video meets minimum duration requirement."""
    if duration_seconds is None:
        return True  # Process if duration unknown
    return duration_seconds >= min_duration_seconds


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: check_channels.py <channel_url> [max_videos] [max_age_hours] [min_duration_seconds]", file=sys.stderr)
        sys.exit(1)

    channel_url = sys.argv[1]
    max_videos = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    max_age_hours = int(sys.argv[3]) if len(sys.argv) > 3 else 48
    min_duration_seconds = int(sys.argv[4]) if len(sys.argv) > 4 else 0

    videos = get_channel_videos(channel_url, max_videos)
    
    # Filter by age and duration
    recent_videos = [
        v for v in videos 
        if is_recent(v.get('upload_date'), max_age_hours)
        and is_long_enough(v.get('duration'), min_duration_seconds)
    ]

    print(json.dumps(recent_videos, indent=2))
