# LinkedIn Job Scraper with AI Skill Matching

An automated LinkedIn job discovery tool that uses **Google Gemini API** to score how well each job posting matches a defined skill set. Built with Python, Selenium, and OpenRouter.

## How It Works

1. Logs into LinkedIn using cookie-based authentication (no password stored)
2. Searches for jobs using a configurable keyword
3. Scrolls the feed to load 20+ job posts
4. Parses each post via **OpenRouter (GPT-3.5)** to extract HR name, company, contact details
5. Sends each job description to **Gemini 2.0 Flash** for skill-match scoring
6. Saves matched jobs to a **persistent deduplicated CSV** — same job never appears twice
7. Can run once or on a **daily schedule** at a configured time

## Features

- Cookie-based LinkedIn authentication (headless Chrome)
- Multi-selector DOM parsing with fallback strategies
- Gemini-powered skill matching with configurable skill set
- Persistent deduplication across multiple runs
- Named loggers per class for clean structured logs
- Daily scheduling via the `schedule` library
- CLI interface with `--mode` and `--keyword` arguments
- Debug screenshots saved on login failure or scraping errors

## Project Structure

```
linkedin-job-scraper-ai/
├── scraper.py          # Main pipeline — all classes in one file
├── .env.example        # Template for environment variables
├── .gitignore          # Excludes .env, logs/, CSVs from Git
├── requirements.txt    # Python dependencies
└── README.md           # This file
```

## Setup

### 1. Clone the repository

```bash
git clone https://github.com/AlphaSuperman/linkedin-job-scraper-ai.git
cd linkedin-job-scraper-ai
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Set up environment variables

```bash
cp .env.example .env
```

Open `.env` and fill in your values:

```
OPENROUTER_API_KEY=your_openrouter_api_key
GEMINI_API_KEY=your_gemini_api_key
LI_AT_COOKIE=your_linkedin_li_at_cookie
```

**How to get your LinkedIn `li_at` cookie:**
1. Log in to linkedin.com in Chrome
2. Press `F12` → Application → Cookies → `www.linkedin.com`
3. Find the cookie named `li_at` and copy its value
4. Paste it into `.env`

> Note: The `li_at` cookie expires periodically. If login fails, refresh this value.

### 4. Install ChromeDriver

Make sure Google Chrome is installed and download the matching ChromeDriver from:
https://chromedriver.chromium.org/downloads

Add ChromeDriver to your system PATH.

## Usage

**Run once immediately:**

```bash
python scraper.py --mode run
```

**Run with a custom keyword:**

```bash
python scraper.py --mode run --keyword "fastapi developer"
```

**Schedule to run daily at 10:00 AM:**

```bash
python scraper.py --mode schedule
```

## Output

| File | Description |
|---|---|
| `matched_jobs.csv` | Persistent CSV of all skill-matched jobs across all runs |
| `linkedin_jobs_YYYYMMDD_HHMMSS.csv` | Raw timestamped CSV of all scraped posts per run |
| `logs/linkedin_scraper_YYYYMMDD.log` | Daily log file with full pipeline trace |

## Customising Your Skill Set

Edit the `MY_SKILLS` list in `scraper.py`:

```python
MY_SKILLS = [
    "Python", "FastAPI", "PostgreSQL", "LangChain",
    "REST API", "AWS", "Docker", "Django"
]
```

Gemini will match job descriptions against this list and flag any job where at least 2 skills overlap.

## Tech Stack

- **Python** — core language
- **Selenium** — browser automation and LinkedIn scraping
- **Google Gemini 2.0 Flash** — AI skill-match scoring
- **OpenRouter (GPT-3.5)** — job post parsing and data extraction
- **python-dotenv** — secure credential management
- **schedule** — daily pipeline scheduling
- **argparse** — CLI interface
- **csv** — persistent output storage

## Status

Work in progress — active development.

## Author

Siddhesh Patil
- GitHub: [github.com/AlphaSuperman](https://github.com/AlphaSuperman)
- LinkedIn: [linkedin.com/in/siddheshvpatil](https://linkedin.com/in/siddheshvpatil)
