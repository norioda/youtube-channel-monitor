#!/usr/bin/env python3
"""Load channel configuration and emit shell-safe exports."""

import sys
import yaml
import json
from pathlib import Path


def load_config(config_path):
    """Load YAML config and return structured data."""
    with open(config_path, 'r') as f:
        config = yaml.safe_load(f)
    
    # Extract global settings
    summary_model = config.get('summary_model', 'kimi')
    max_age_hours = config.get('max_age_hours', 48)
    rate_limit_delay = config.get('rate_limit_delay', 90)
    
    # Extract channels
    channels = config.get('channels', [])
    
    return {
        'summary_model': summary_model,
        'max_age_hours': max_age_hours,
        'rate_limit_delay': rate_limit_delay,
        'channels': channels
    }


def emit_shell_exports(config):
    """Emit shell-safe export statements."""
    print(f"export SUMMARY_MODEL={json.dumps(config['summary_model'])}")
    print(f"export MAX_AGE_HOURS={config['max_age_hours']}")
    print(f"export RATE_LIMIT_DELAY={config['rate_limit_delay']}")
    
    # Emit channels as newline-separated pipe-delimited records
    for channel in config['channels']:
        name = channel.get('name', 'Unknown')
        url = channel.get('url', '')
        max_videos = channel.get('max_videos', 5)
        min_duration = channel.get('min_duration_minutes', 2)
        print(f"{name}|{url}|{max_videos}|{min_duration}")


def emit_json(config):
    """Emit config as JSON for Python consumers."""
    print(json.dumps(config, indent=2))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: load_config.py <config.yaml> [--json]", file=sys.stderr)
        sys.exit(1)
    
    config_path = sys.argv[1]
    output_format = 'json' if '--json' in sys.argv else 'shell'
    
    try:
        config = load_config(config_path)
        if output_format == 'json':
            emit_json(config)
        else:
            emit_shell_exports(config)
    except FileNotFoundError:
        print(f"Error: Config file not found: {config_path}", file=sys.stderr)
        sys.exit(1)
    except yaml.YAMLError as e:
        print(f"Error: Invalid YAML: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
