#!/usr/bin/env python3
"""Enhanced video transcript summarization with deep content analysis."""

import sys
import json
import re
import subprocess
import time
from pathlib import Path
from collections import Counter

# Enhanced keyword categories with context words
KEYWORD_CATEGORIES = {
    "ai_trends": {
        "keywords": ["artificial intelligence", "machine learning", "deep learning", 
                    "neural network", "large language model", "autonomous agent", 
                    "agi", "agentic ai", "inference", "training", "model"],
        "context": ["breakthrough", "revolution", "transform", "future", "next generation", "disruption"]
    },
    "tech_trends": {
        "keywords": ["technology", "innovation", "breakthrough", "disruptive",
                    "quantum computing", "robotics", "automation", "blockchain", 
                    "edge computing", "cloud infrastructure"],
        "context": ["emerging", "cutting-edge", "state-of-the-art", "paradigm shift"]
    },
    "job_displacement": {
        "keywords": ["automation", "workforce", "employment", "labor market",
                    "job displacement", "career", "profession", "ubi", "universal basic income"],
        "context": ["layoffs", "hiring freeze", "replaced by", "obsolete", "future of work"]
    },
    "investment": {
        "keywords": ["investment", "venture capital", "valuation", "funding",
                    "revenue", "profit", "cash flow", "market cap", "ipo", "acquisition"],
        "context": ["bullish", "bearish", "growth", "returns", "valuation", "billion", "trillion"]
    },
}

# Companies to detect (expandable)
COMPANY_PATTERNS = [
    r'\b(Nvidia|NVIDIA)\b',
    r'\b(OpenAI)\b',
    r'\b(Anthropic)\b',
    r'\b(Google|Alphabet)\b',
    r'\b(Microsoft)\b',
    r'\b(Amazon)\b',
    r'\b(Apple)\b',
    r'\b(Meta|Facebook)\b',
    r'\b(Tesla)\b',
    r'\b(SpaceX)\b',
    r'\b(xAI)\b',
    r'\b(Groq)\b',
]

# Numeric patterns (percentages, dollar amounts, years)
MONEY_PATTERN = re.compile(r'\$[\d,]+(?:\.\d+)?\s*(?:billion|million|trillion|B|M|T)?', re.IGNORECASE)
PERCENT_PATTERN = re.compile(r'\d+(?:\.\d+)?%')
YEAR_PATTERN = re.compile(r'\b(20\d{2})\b')
TIMELINE_PATTERN = re.compile(r'\b(\d+)\s*(?:year|month|week|day)\s*(?:from now|ahead)?', re.IGNORECASE)

def clean_text(text):
    """Clean transcript text for analysis."""
    # Remove speaker markers and timestamps
    text = re.sub(r'>+>\s*', '', text)
    text = re.sub(r'\[.*?\]', '', text)
    text = re.sub(r'Kind:\s*captions?\s*Language:\s*\w+', '', text)
    return text.strip()

def extract_sentences(text, min_length=40, max_length=600):
    """Extract clean sentences from transcript."""
    # Split on sentence boundaries
    sentences = re.split(r'(?<=[.!?])\s+', clean_text(text))
    filtered = []
    
    for sent in sentences:
        sent = sent.strip()
        if min_length <= len(sent) <= max_length:
            # Remove excessive whitespace
            sent = ' '.join(sent.split())
            if sent and not sent.startswith(('>>', '[', '(')):
                filtered.append(sent)
    
    return filtered

def extract_key_arguments(text, category_keywords, max_args=5):
    """Extract key arguments related to category."""
    sentences = extract_sentences(text)
    arguments = []
    
    for sent in sentences:
        sent_lower = sent.lower()
        # Check for category keywords
        has_keyword = any(kw in sent_lower for kw in category_keywords["keywords"])
        has_context = any(ctx in sent_lower for ctx in category_keywords.get("context", []))
        
        if has_keyword or has_context:
            # Score based on information density
            score = 0
            if any(w in sent_lower for w in ["believe", "think", "argue", "claim", "predict", "forecast"]):
                score += 2
            if any(w in sent_lower for w in ["because", "therefore", "reason", "due to"]):
                score += 1
            if len(sent) > 100:
                score += 1
                
            arguments.append((score, sent))
    
    # Sort by score and return top arguments
    arguments.sort(key=lambda x: x[0], reverse=True)
    return [arg[1] for arg in arguments[:max_args]]

def extract_key_quotes(text, min_length=60, max_quotes=8):
    """Extract impactful quotes from speakers."""
    quotes = []
    lines = text.split('\n')
    current_quote = ""
    
    for line in lines:
        line = line.strip()
        if line.startswith('>>') or '>>' in line:
            if current_quote:
                curr_stripped = current_quote.strip()
                if min_length <= len(curr_stripped) <= 400:
                    quotes.append(curr_stripped)
                current_quote = ""
            # Start new quote
            content = re.sub(r'>+>\s*', '', line).strip()
            if len(content) > 20:
                current_quote = content
        elif current_quote and line:
            current_quote += " " + line
    
    # Add final quote if exists
    if current_quote and min_length <= len(current_quote.strip()) <= 400:
        quotes.append(current_quote.strip())
    
    return quotes[:max_quotes]

def extract_companies(text):
    """Extract company mentions with better matching."""
    companies = set()
    
    for pattern in COMPANY_PATTERNS:
        matches = re.findall(pattern, text, re.IGNORECASE)
        companies.update(matches)
    
    # Also look for capitalized tech companies
    tech_companies = re.findall(r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?(?:\s+(?:Inc|Corp|Labs|AI|Technologies))?)\b', text)
    for company in tech_companies:
        if company not in ['The', 'An', 'This', 'That', 'There'] and len(company) > 2:
            companies.add(company)
    
    return list(companies)[:12]

def extract_numerical_data(text):
    """Extract monetary values, percentages, and timelines."""
    data = {
        "money": [],
        "percentages": [],
        "years": [],
        "timelines": []
    }
    
    # Money amounts
    money = MONEY_PATTERN.findall(text)
    data["money"] = list(set(money))[:5]
    
    # Percentages
    percents = PERCENT_PATTERN.findall(text)
    data["percentages"] = list(set(percents))[:5]
    
    # Years
    years = YEAR_PATTERN.findall(text)
    data["years"] = list(set(years))[:5]
    
    # Timelines
    timelines = TIMELINE_PATTERN.findall(text)
    data["timelines"] = list(set(timelines))[:3]
    
    return data

def extract_topics(text):
    """Extract main discussion topics."""
    sentences = extract_sentences(text)
    word_freq = Counter()
    
    for sent in sentences[:500]:  # Analyze first 500 sentences
        words = re.findall(r'\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\b', sent)
        for word in words:
            if len(word) > 3 and word not in ['This', 'That', 'With', 'From', 'Have', 'Been']:
                word_freq[word] += 1
    
    return [word for word, count in word_freq.most_common(8) if count >= 2]

def generate_enhanced_summary(transcript, video_title=""):
    """Generate comprehensive enhanced summary."""
    
    if not transcript or len(transcript.strip()) < 200:
        return {
            "main_topics": None,
            "key_takeaways": None,
            "ai_analysis": None,
            "tech_analysis": None,
            "investment_insights": None,
            "job_impact": None,
            "companies_mentioned": None,
            "key_quotes": None,
            "numerical_data": None,
            "stock_tickers": None
        }
    
    # Clean and analyze
    clean_transcript = clean_text(transcript)
    
    # Extract various components
    main_topics = extract_topics(clean_transcript)
    companies = extract_companies(clean_transcript)
    numerical = extract_numerical_data(clean_transcript)
    quotes = extract_key_quotes(transcript)
    
    # Category-specific extractions
    ai_args = extract_key_arguments(clean_transcript, KEYWORD_CATEGORIES["ai_trends"], 5)
    tech_args = extract_key_arguments(clean_transcript, KEYWORD_CATEGORIES["tech_trends"], 4)
    invest_args = extract_key_arguments(clean_transcript, KEYWORD_CATEGORIES["investment"], 4)
    job_args = extract_key_arguments(clean_transcript, KEYWORD_CATEGORIES["job_displacement"], 3)
    
    # Build comprehensive result
    result = {
        "main_topics": ", ".join(main_topics) if main_topics else None,
        "key_takeaways": build_takeaways(clean_transcript, ai_args, tech_args, invest_args),
        "ai_analysis": format_arguments(ai_args) if ai_args else None,
        "tech_analysis": format_arguments(tech_args) if tech_args else None,
        "investment_insights": format_arguments(invest_args) if invest_args else None,
        "job_impact": format_arguments(job_args) if job_args else None,
        "companies_mentioned": ", ".join(companies) if companies else None,
        "key_quotes": quotes[:5] if quotes else None,
        "numerical_data": format_numerical(numerical) if any(numerical.values()) else None,
        "stock_tickers": None  # Would need better detection
    }
    
    return result

def format_arguments(arguments):
    """Format arguments for display."""
    if not arguments:
        return None
    
    formatted = []
    for i, arg in enumerate(arguments, 1):
        # Truncate if too long
        if len(arg) > 300:
            arg = arg[:297] + "..."
        formatted.append(f"{i}. {arg}")
    
    return "\n".join(formatted)

def format_numerical(data):
    """Format numerical data."""
    parts = []
    if data["money"]:
        parts.append(f"💰 {', '.join(data['money'][:3])}")
    if data["percentages"]:
        parts.append(f"% {', '.join(data['percentages'][:3])}")
    if data["years"]:
        parts.append(f"📅 Years: {', '.join(data['years'][:3])}")
    
    return " | ".join(parts) if parts else None

def build_takeaways(text, ai_args, tech_args, invest_args):
    """Build overall key takeaways."""
    takeaways = []
    
    # Check for predictions
    predictions = re.findall(r'\b(will|going to|predict|forecast|expect)\s+[^.!?]{20,200}', text, re.IGNORECASE)
    if predictions:
        takeaways.append(f"🔮 Predictions: {len(predictions)} found")
    
    # Check for arguments/positions
    total_args = len(ai_args) + len(tech_args) + len(invest_args)
    if total_args > 0:
        takeaways.append(f"🎯 Key arguments: {total_args} extracted")
    
    # Extract sentiment/stance
    bullish = len(re.findall(r'\b(bullish|optimistic|positive|growth|opportunity)\b', text, re.IGNORECASE))
    bearish = len(re.findall(r'\b(bearish|concern|risk|warning|decline)\b', text, re.IGNORECASE))
    if bullish > 0 or bearish > 0:
        sentiment = "📊 Sentiment: " + (f"Bullish ({bullish})" if bullish > bearish else f"Bearish ({bearish})" if bearish > bullish else "Mixed")
        takeaways.append(sentiment)
    
    return " | ".join(takeaways) if takeaways else "Video analyzed - see sections below"

def call_ai_summarizer(transcript, video_title, model="kimi"):
    """Call AI model for summarization. Falls back to heuristic if AI fails."""
    
    # Truncate transcript if too long (most models have token limits)
    max_chars = 15000  # Approximate limit for most models
    if len(transcript) > max_chars:
        transcript = transcript[:max_chars] + "\n\n[Transcript truncated for analysis]"
    
    # Build prompt for AI summarization
    prompt = f"""Analyze this video transcript and provide a structured summary focusing on:

1. **Main Topics** - Key themes discussed
2. **AI Trends** - Any mentions of AI, machine learning, AGI, models, etc.
3. **Technology Trends** - Emerging tech, innovations, breakthroughs
4. **Job Displacement** - Automation impact, workforce changes, UBI discussions
5. **Investment Insights** - Funding, valuations, market opportunities, stocks mentioned
6. **Companies Mentioned** - Tech companies, startups, key players
7. **Key Quotes** - Notable statements or predictions
8. **Numerical Data** - Dollar amounts, percentages, timelines, years

Video Title: {video_title}

Transcript:
{transcript}

Provide output in this JSON format:
{{
    "main_topics": "comma-separated topics",
    "key_takeaways": "brief overall summary",
    "ai_analysis": "detailed AI-related insights or null",
    "tech_analysis": "technology insights or null", 
    "investment_insights": "investment/funding insights or null",
    "job_impact": "workforce impact discussion or null",
    "companies_mentioned": "comma-separated company names or null",
    "key_quotes": ["quote 1", "quote 2"] or null,
    "numerical_data": "key numbers, percentages, dollar amounts or null",
    "stock_tickers": "mentioned stock symbols or null"
}}

Return ONLY the JSON, no markdown formatting."""
    
    try:
        # Try to use oracle CLI if available
        import shutil
        if shutil.which("oracle"):
            result = subprocess.run(
                ["oracle", "-m", model, "-p", prompt],
                capture_output=True,
                text=True,
                timeout=120
            )
            if result.returncode == 0:
                # Try to parse JSON from response
                response = result.stdout.strip()
                # Extract JSON from markdown code blocks if present
                json_match = re.search(r'```json\s*(.*?)\s*```', response, re.DOTALL)
                if json_match:
                    response = json_match.group(1)
                else:
                    # Try to find JSON between braces
                    json_match = re.search(r'\{.*\}', response, re.DOTALL)
                    if json_match:
                        response = json_match.group(0)
                
                ai_summary = json.loads(response)
                # Validate required fields
                if isinstance(ai_summary, dict) and 'main_topics' in ai_summary:
                    return ai_summary
        
        # Fallback: Try using sessions_spawn via OpenClaw if available
        # This would require the script to be run within OpenClaw context
        # For now, fall back to heuristic
        
    except subprocess.TimeoutExpired:
        print("AI summarization timed out, using fallback", file=sys.stderr)
    except json.JSONDecodeError as e:
        print(f"AI response parsing failed: {e}, using fallback", file=sys.stderr)
    except Exception as e:
        print(f"AI summarization failed: {e}, using fallback", file=sys.stderr)
    
    # Return None to indicate AI failed, caller should use heuristic
    return None


def summarize_transcript(transcript, video_title="", model="kimi"):
    """Main entry point for enhanced summarization.
    
    Tries AI-based summarization first, falls back to heuristic extraction.
    """
    # Try AI summarization first
    ai_result = call_ai_summarizer(transcript, video_title, model)
    
    if ai_result is not None:
        # Merge AI result with heuristic extraction for companies/quotes
        # (heuristic extraction is often better for specific patterns)
        heuristic = generate_enhanced_summary(transcript, video_title)
        
        # Use AI result as base, but supplement with heuristic data if AI missed things
        if not ai_result.get('companies_mentioned') and heuristic.get('companies_mentioned'):
            ai_result['companies_mentioned'] = heuristic['companies_mentioned']
        if not ai_result.get('key_quotes') and heuristic.get('key_quotes'):
            ai_result['key_quotes'] = heuristic['key_quotes']
        if not ai_result.get('numerical_data') and heuristic.get('numerical_data'):
            ai_result['numerical_data'] = heuristic['numerical_data']
        
        return ai_result
    
    # Fallback to heuristic extraction
    return generate_enhanced_summary(transcript, video_title)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: summarize.py <transcript_file> [video_title] [model]", file=sys.stderr)
        sys.exit(1)
    
    transcript_file = sys.argv[1]
    video_title = sys.argv[2] if len(sys.argv) > 2 else ""
    model = sys.argv[3] if len(sys.argv) > 3 else "kimi"
    
    try:
        with open(transcript_file, 'r') as f:
            transcript = f.read()
        
        summary = summarize_transcript(transcript, video_title, model)
        print(json.dumps(summary, indent=2))
    
    except FileNotFoundError:
        print(f"Error: File not found: {transcript_file}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)
