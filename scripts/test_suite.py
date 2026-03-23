#!/usr/bin/env python3
"""Test suite for YouTube Channel Monitor.

Run with: python3 -m pytest test_suite.py -v
Or standalone: python3 test_suite.py
"""

import os
import sys
import json
import tempfile
import subprocess
from pathlib import Path

# Add scripts directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import check_channels
import send_to_discord

def test_normalize_channel_url():
    """Test channel URL normalization to /videos."""
    from check_channels import normalize_channel_url

    assert normalize_channel_url("https://www.youtube.com/@test") == "https://www.youtube.com/@test/videos"
    assert normalize_channel_url("https://www.youtube.com/@test/") == "https://www.youtube.com/@test/videos"
    assert normalize_channel_url("https://www.youtube.com/@test/videos") == "https://www.youtube.com/@test/videos"

    print("✓ test_normalize_channel_url passed")


def test_is_recent():
    """Test age filtering."""
    from datetime import datetime, timezone
    
    # Test exact threshold
    from check_channels import is_recent
    
    # Recent video (should pass)
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    assert is_recent(today, 48) == True
    
    # Old video (should fail)
    old_date = "20200101"
    assert is_recent(old_date, 48) == False
    
    # Invalid date (should pass - permissive)
    assert is_recent("invalid", 48) == True
    
    # None date (should pass - permissive)
    assert is_recent(None, 48) == True
    
    print("✓ test_is_recent passed")


def test_is_long_enough():
    """Test duration filtering."""
    from check_channels import is_long_enough
    
    # Long enough
    assert is_long_enough(300, 120) == True
    
    # Too short
    assert is_long_enough(60, 120) == False
    
    # Exactly at threshold
    assert is_long_enough(120, 120) == True
    
    # None duration (should pass - permissive)
    assert is_long_enough(None, 120) == True
    
    print("✓ test_is_long_enough passed")


def test_truncate_for_discord():
    """Test Discord field truncation."""
    from send_to_discord import truncate_for_discord
    
    # Short text (no truncation)
    short = "Hello world"
    assert truncate_for_discord(short, 100) == short
    
    # Exact limit
    exact = "x" * 1024
    assert truncate_for_discord(exact, 1024) == exact
    
    # Over limit (should truncate with ...)
    over = "x" * 1025
    result = truncate_for_discord(over, 1024)
    assert len(result) == 1024
    assert result.endswith("...")
    
    # Empty
    assert truncate_for_discord(None, 1024) == ""
    
    print("✓ test_truncate_for_discord passed")


def test_format_section_for_discord():
    """Test Discord section formatting."""
    from send_to_discord import format_section_for_discord
    
    # String value
    result = format_section_for_discord("Test", "Hello world")
    assert result["name"] == "Test"
    assert result["value"] == "Hello world"
    assert result["inline"] == False
    
    # List value
    result = format_section_for_discord("Test", ["item1", "item2"])
    assert "item1" in result["value"]
    assert "item2" in result["value"]
    
    # None value
    assert format_section_for_discord("Test", None) is None
    
    print("✓ test_format_section_for_discord passed")


def test_config_loading():
    """Test unified config loader."""
    import load_config
    
    # Create temp config
    config_content = """
channels:
  - name: "Test Channel"
    url: "https://youtube.com/@test"
    max_videos: 3
    min_duration_minutes: 5

summary_model: "kimi"
max_age_hours: 24
rate_limit_delay: 60
"""
    
    with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
        f.write(config_content)
        config_path = f.name
    
    try:
        config = load_config.load_config(config_path)
        
        assert config['summary_model'] == 'kimi'
        assert config['max_age_hours'] == 24
        assert config['rate_limit_delay'] == 60
        assert len(config['channels']) == 1
        assert config['channels'][0]['name'] == 'Test Channel'
        
        print("✓ test_config_loading passed")
    finally:
        os.unlink(config_path)


def test_summarizer_structure():
    """Test that summarizer returns correct structure."""
    import summarize
    
    test_transcript = """
    This is a test about artificial intelligence and Nvidia.
    The company is investing $10 billion in AI development.
    50% of jobs may be automated by 2030 according to predictions.
    """
    
    result = summarize.summarize_transcript(test_transcript, "Test Video")
    
    # Check structure
    assert 'main_topics' in result
    assert 'key_takeaways' in result
    assert 'ai_analysis' in result or result.get('ai_analysis') is None
    assert 'companies_mentioned' in result
    assert 'numerical_data' in result
    
    # Should extract companies
    if result.get('companies_mentioned'):
        assert 'Nvidia' in result['companies_mentioned'] or 'nvidia' in result['companies_mentioned'].lower()
    
    print("✓ test_summarizer_structure passed")


def test_state_atomic_write():
    """Test atomic state file writing."""
    import tempfile
    import json
    import os
    from pathlib import Path
    
    # This test validates the Python code pattern used in run.sh
    state_file = Path(tempfile.mktemp(suffix='.json'))
    state_dir = state_file.parent
    
    try:
        # Write test data atomically
        data = [{"video_id": "test123", "title": "Test"}]
        
        import tempfile as tf
        with tf.NamedTemporaryFile('w', dir=state_dir, delete=False) as tmp:
            json.dump(data, tmp, indent=2)
            tmp.flush()
            os.fsync(tmp.fileno())
        tmp_path = tmp.name
        os.replace(tmp_path, state_file)
        os.chmod(state_file, 0o600)
        
        # Verify file exists and has correct permissions
        assert state_file.exists()
        stat = state_file.stat()
        # Convert to octal and check last 3 digits
        mode = oct(stat.st_mode)[-3:]
        assert mode == '600'
        
        # Verify content
        with open(state_file, 'r') as f:
            loaded = json.load(f)
        assert loaded[0]['video_id'] == 'test123'
        
        print("✓ test_state_atomic_write passed")
    finally:
        if state_file.exists():
            state_file.unlink()


def test_send_to_discord_imports_time():
    """Guard against missing time import in retry paths."""
    assert hasattr(send_to_discord, 'time')
    print("✓ test_send_to_discord_imports_time passed")


def test_env_file_parsing():
    """Test that .env file parsing handles various formats."""
    import tempfile
    
    env_content = """# This is a comment
YOUTUBE_WEBHOOK_TEST="https://discord.com/webhook/test"
YOUTUBE_WEBHOOK_OTHER='https://discord.com/other'
YOUTUBE_WEBHOOK_PLAIN=https://discord.com/plain

# Another comment
  INDENTED_KEY=value
"""
    
    with tempfile.NamedTemporaryFile(mode='w', suffix='.env', delete=False) as f:
        f.write(env_content)
        env_path = f.name
    
    try:
        # Simulate the bash parsing logic
        vars_found = {}
        with open(env_path, 'r') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                if '=' in line:
                    key, value = line.split('=', 1)
                    key = key.strip()
                    value = value.strip().strip('"').strip("'")
                    vars_found[key] = value
        
        assert vars_found['YOUTUBE_WEBHOOK_TEST'] == 'https://discord.com/webhook/test'
        assert vars_found['YOUTUBE_WEBHOOK_OTHER'] == 'https://discord.com/other'
        assert vars_found['YOUTUBE_WEBHOOK_PLAIN'] == 'https://discord.com/plain'
        assert vars_found['INDENTED_KEY'] == 'value'
        
        print("✓ test_env_file_parsing passed")
    finally:
        os.unlink(env_path)


def run_all_tests():
    """Run all tests."""
    tests = [
        test_normalize_channel_url,
        test_is_recent,
        test_is_long_enough,
        test_truncate_for_discord,
        test_format_section_for_discord,
        test_config_loading,
        test_summarizer_structure,
        test_state_atomic_write,
        test_send_to_discord_imports_time,
        test_env_file_parsing,
    ]
    
    passed = 0
    failed = 0
    
    for test in tests:
        try:
            test()
            passed += 1
        except Exception as e:
            print(f"✗ {test.__name__} failed: {e}")
            failed += 1
    
    print(f"\n{'='*50}")
    print(f"Results: {passed} passed, {failed} failed")
    
    return failed == 0


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)
