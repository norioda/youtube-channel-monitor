#!/usr/bin/env python3
"""Send video summary to Discord webhook with enhanced formatting."""

import sys
import json
import subprocess
import os
import re
import random
import tempfile
import time
from datetime import datetime, timezone

def validate_thumbnail(video_id, timeout=5):
    """Verify thumbnail exists before sending to Discord."""
    if not video_id:
        return None
    
    thumbnail_url = f"https://img.youtube.com/vi/{video_id}/mqdefault.jpg"
    
    try:
        result = subprocess.run(
            ['curl', '-s', '-I', '-m', str(timeout), thumbnail_url],
            capture_output=True,
            text=True,
            timeout=timeout
        )
        # Accept various HTTP versions and success codes
        if result.returncode == 0 and (' 200' in result.stdout or ' 301' in result.stdout or ' 302' in result.stdout):
            return {"url": thumbnail_url}
    except Exception:
        pass
    
    return None

def truncate_for_discord(text, limit=1024):
    """Truncate text for Discord's field limits."""
    if not text:
        return ""
    if len(text) > limit:
        return text[:limit-3] + "..."
    return text

def format_section_for_discord(name, value):
    """Format a section for Discord with proper handling of long text."""
    if not value:
        return None
    
    if isinstance(value, list):
        value_str = "\n".join([f"• {item}" for item in value[:5]])
    else:
        value_str = str(value)
    
    return {
        "name": name,
        "value": truncate_for_discord(value_str, 1024),
        "inline": False
    }

def send_to_discord(webhook_url, video_info, summary, retries=3):
    """Send formatted summary to Discord webhook."""
    
    # Get video_id for thumbnail validation
    video_id = video_info.get('video_id', '')
    
    # Build description from main topics and takeaways
    description_parts = []
    
    if summary.get('main_topics'):
        description_parts.append(f"**Main Topics:** {summary['main_topics']}")
    
    if summary.get('key_takeaways'):
        description_parts.append(f"\n**Analysis:** {summary['key_takeaways']}")
    
    # Add companies if present
    if summary.get('companies_mentioned'):
        description_parts.append(f"\n**Companies:** {summary['companies_mentioned']}")
    
    description = "\n".join(description_parts) if description_parts else "Video analysis complete"
    
    # Build fields for detailed sections
    fields = []
    
    # AI Analysis (if present)
    if summary.get('ai_analysis'):
        field = format_section_for_discord("🤖 AI Analysis", summary['ai_analysis'])
        if field:
            fields.append(field)
    
    # Tech Analysis
    if summary.get('tech_analysis'):
        field = format_section_for_discord("🔬 Technology Insights", summary['tech_analysis'])
        if field:
            fields.append(field)
    
    # Investment
    if summary.get('investment_insights'):
        field = format_section_for_discord("💰 Investment Insights", summary['investment_insights'])
        if field:
            fields.append(field)
    
    # Job Impact
    if summary.get('job_impact'):
        field = format_section_for_discord("💼 Job Market Impact", summary['job_impact'])
        if field:
            fields.append(field)
        
    # Numerical data
    if summary.get('numerical_data'):
        field = format_section_for_discord("📊 Key Numbers", summary['numerical_data'])
        if field:
            fields.append(field)
    
    # Key Quotes (special handling)
    if summary.get('key_quotes') and isinstance(summary['key_quotes'], list):
        quotes_text = "\n".join([f"\"{q[:200]}\"" for q in summary['key_quotes'][:3]])
        if quotes_text:
            fields.append({
                "name": "💬 Key Quotes",
                "value": truncate_for_discord(quotes_text, 1024),
                "inline": False
            })
    
    # Add fallback if nothing found
    if not fields:
        fields.append({
            "name": "ℹ️ Analysis",
            "value": "Content analyzed. See video for full details.",
            "inline": False
        })
    
    # Limit to 10 fields (Discord limit is 25, but we want compact)
    fields = fields[:10]
    
    # Timestamp
    timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    
    # Build Discord embed
    embed = {
        "title": truncate_for_discord(video_info.get('title', 'Unknown Video'), 256),
        "url": video_info.get('url', ''),
        "description": truncate_for_discord(description, 4096),
        "color": 0x00ff00,
        "timestamp": timestamp,
        "footer": {
            "text": f"Channel: {video_info.get('channel', 'Unknown')}"
        },
        "fields": fields
    }
    
    # Add thumbnail
    thumbnail = validate_thumbnail(video_id)
    if thumbnail:
        embed["thumbnail"] = thumbnail
    
    payload = {"embeds": [embed]}
    
    for attempt in range(retries):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as tmp:
            json.dump(payload, tmp)
            tmp_path = tmp.name
        
        try:
            # Build curl command with webhook from file
            # Use --config to read URL from file (avoids ps exposure)
            curl_config = f'url = "{webhook_url}"\n'
            with tempfile.NamedTemporaryFile(mode='w', suffix='.curlrc', delete=False) as cfg_tmp:
                cfg_tmp.write(curl_config)
                cfg_path = cfg_tmp.name
            
            result = subprocess.run(
                [
                    'curl', '-s', '-X', 'POST',
                    '-H', 'Content-Type: application/json',
                    '-d', f'@{tmp_path}',
                    '-K', cfg_path,
                    '-w', '\nHTTP_CODE: %{http_code}',
                    '-D', '-',  # Include headers in output for Retry-After parsing
                ],
                capture_output=True,
                text=True,
                timeout=30
            )
            
            # Cleanup config file immediately
            try:
                os.unlink(cfg_path)
            except:
                pass
            
            output = result.stdout + result.stderr
            
            # discord returns 204 on success
            if result.returncode == 0 and 'HTTP_CODE: 204' in output:
                os.unlink(tmp_path)
                return True
            elif result.returncode == 0 and 'HTTP_CODE: 429' in output:
                # Parse Retry-After header if present
                retry_after = 5 * (attempt + 1)  # Default backoff
                retry_match = re.search(r'retry-after:\s*(\d+)', output, re.IGNORECASE)
                if retry_match:
                    retry_after = int(retry_match.group(1))
                    print(f"Attempt {attempt + 1}: Rate limited, Discord says wait {retry_after}s", file=sys.stderr)
                else:
                    # Add jitter to prevent thundering herd
                    retry_after = retry_after + random.uniform(0, 2)
                    print(f"Attempt {attempt + 1}: Rate limited, waiting {retry_after:.1f}s", file=sys.stderr)
                time.sleep(retry_after)
                continue
            else:
                print(f"Attempt {attempt + 1}: HTTP error", file=sys.stderr)
                # Only show first 200 chars to avoid leaking full webhook
                if output:
                    print(f"  Response: {output[:200]}...", file=sys.stderr)
                
        except subprocess.TimeoutExpired:
            print(f"Attempt {attempt + 1}: Timeout", file=sys.stderr)
        except Exception as e:
            print(f"Attempt {attempt + 1}: {e}", file=sys.stderr)
        finally:
            try:
                os.unlink(tmp_path)
            except:
                pass
        
        if attempt < retries - 1:
            # Exponential backoff with jitter
            backoff = (2 ** attempt) + random.uniform(0, 1)
            time.sleep(backoff)
    
    return False

if __name__ == "__main__":
    # Read webhook URL from environment variable (secure, not in process args)
    webhook_url = os.environ.get('DISCORD_WEBHOOK_URL', '')
    
    if not webhook_url:
        print("Error: DISCORD_WEBHOOK_URL environment variable not set", file=sys.stderr)
        sys.exit(1)
    
    if len(sys.argv) < 3:
        print("Usage: DISCORD_WEBHOOK_URL=\u003curl\u003e send_to_discord.py \u003cvideo_json\u003e \u003csummary_json\u003e", file=sys.stderr)
        sys.exit(1)
    
    video_json_file = sys.argv[1]
    summary_json_file = sys.argv[2]
    
    try:
        with open(video_json_file, 'r') as f:
            video_info = json.load(f)
        
        with open(summary_json_file, 'r') as f:
            summary = json.load(f)
        
        success = send_to_discord(webhook_url, video_info, summary)
        
        if success:
            print("✓ Sent to Discord")
            sys.exit(0)
        else:
            print("✗ Failed to send to Discord", file=sys.stderr)
            sys.exit(1)
    
    except FileNotFoundError as e:
        print(f"Error: File not found: {e}", file=sys.stderr)
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"Error: Invalid JSON: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
