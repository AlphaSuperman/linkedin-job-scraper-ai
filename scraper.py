import os
import time
import json
import csv
import logging
import argparse
import schedule
from datetime import datetime
from pathlib import Path

import requests
from dotenv import load_dotenv
from google import genai
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options

# =========================
# LOAD ENVIRONMENT VARIABLES
# =========================
load_dotenv()

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
GEMINI_API_KEY     = os.getenv("GEMINI_API_KEY")
LI_AT_COOKIE       = os.getenv("LI_AT_COOKIE")

# =========================
# LOGGING SETUP
# =========================
LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)

log_filename = LOG_DIR / f"linkedin_scraper_{datetime.now().strftime('%Y%m%d')}.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.FileHandler(log_filename, encoding="utf-8"),
        logging.StreamHandler()
    ]
)

logger = logging.getLogger("LinkedInScraper")

# =========================
# CONFIG
# =========================

# Your skillset — Gemini will match job descriptions against these
MY_SKILLS = [
    "Python", "SQL", "FastAPI", "Django", "PostgreSQL",
    "Pandas", "Git", "GitHub", "Postman", "AWS",
    "API testing", "REST API", "Backend", "Flask"
]

# Single persistent CSV — all matched jobs across all runs go here
MATCHED_JOBS_CSV = "matched_jobs.csv"

COOKIES = [
    {
        "domain": ".linkedin.com",
        "name":   "li_at",
        "value":  LI_AT_COOKIE,
        "path":   "/",
        "secure": True
    }
]

SEARCH_KEYWORD = "python jobs"
SCHEDULE_TIME  = "10:00"


# =========================
# 1. AUTH
# =========================
class LinkedInAuth:

    def __init__(self, driver):
        self.driver = driver
        self.log = logging.getLogger("LinkedInAuth")

    def login(self):
        self.log.info("Opening LinkedIn domain to plant cookies...")
        self.driver.get("https://www.linkedin.com/robots.txt")
        time.sleep(3)

        for cookie in COOKIES:
            try:
                clean = {
                    k: v for k, v in cookie.items()
                    if k in ("name", "value", "domain", "path", "secure")
                }
                self.driver.add_cookie(clean)
                self.log.debug(f"Cookie added: {clean['name']}")
            except Exception as e:
                self.log.warning(f"Failed to add cookie '{cookie['name']}': {e}")

        self.log.info("Navigating to LinkedIn feed to verify login...")
        self.driver.get("https://www.linkedin.com/feed/")
        time.sleep(6)

        current = self.driver.current_url
        if "feed" in current or "mynetwork" in current:
            self.log.info("Login successful — feed loaded")
        elif "login" in current or "checkpoint" in current:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            path = LOG_DIR / f"login_failed_{timestamp}.png"
            self.driver.save_screenshot(str(path))
            self.log.error(
                f"Login failed — cookie expired. Screenshot: {path}\n"
                "   To refresh li_at:\n"
                "   1. Log in to linkedin.com in Chrome\n"
                "   2. F12 -> Application -> Cookies -> www.linkedin.com\n"
                "   3. Copy 'li_at' value and update LI_AT_COOKIE in .env"
            )
        else:
            self.log.warning(f"Unexpected URL after login: {current}")


# =========================
# 2. SCRAPER
# =========================
class LinkedInScraper:

    def __init__(self, driver):
        self.driver = driver
        self.log = logging.getLogger("LinkedInScraper")

    def open_search(self, keyword):
        url = f"https://www.linkedin.com/search/results/content/?keywords={keyword}"
        self.log.info(f"Opening search URL for keyword: '{keyword}'")
        self.driver.get(url)
        time.sleep(7)

    def _save_debug_screenshot(self, label="debug"):
        path = LOG_DIR / f"{label}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        self.driver.save_screenshot(str(path))
        self.log.info(f"Debug screenshot saved: {path}")

    def scroll(self, times=15):
        self.log.info(f"Scrolling page {times} times to load posts...")
        for i in range(times):
            self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            self.log.debug(f"Scroll {i+1}/{times} done")
            time.sleep(2)

            loaded = len(self.driver.find_elements(
                By.CSS_SELECTOR,
                "div.feed-shared-update-v2, div.occludable-update, div[data-urn]"
            ))
            self.log.debug(f"Posts loaded so far: {loaded}")

            if loaded >= 20:
                self.log.info(f"Target reached — {loaded} posts loaded after {i+1} scrolls")
                break

        self.log.info("Scrolling complete")

    def get_posts(self):
        posts_data = []

        SELECTORS = [
            (By.CSS_SELECTOR, "div.feed-shared-update-v2"),
            (By.CSS_SELECTOR, "div.occludable-update"),
            (By.CSS_SELECTOR, "li.reusable-search__result-container"),
            (By.XPATH,        "//div[@data-urn]"),
            (By.XPATH,        "//div[@role='listitem']"),
            (By.XPATH,        "//li[@role='listitem']"),
        ]

        posts = []
        for by, selector in SELECTORS:
            try:
                found = self.driver.find_elements(by, selector)
                if found:
                    self.log.info(f"Selector matched [{selector}] -> {len(found)} elements")
                    posts = found
                    break
                else:
                    self.log.debug(f"Selector gave 0 results: {selector}")
            except Exception as e:
                self.log.warning(f"Selector error [{selector}]: {e}")

        if not posts:
            self.log.error("All selectors returned 0 results — saving debug screenshot")
            self._save_debug_screenshot("no_posts_found")
            self.log.error(
                "Open the screenshot in logs/ folder to check:\n"
                "  1. Is LinkedIn showing a login page? -> cookie has expired, refresh li_at\n"
                "  2. Is the page blank/CAPTCHA? -> LinkedIn blocked headless, try adding delays\n"
                "  3. Is the layout different? -> LinkedIn changed their DOM, update selectors"
            )
            return []

        self.log.info(f"Found {len(posts)} raw elements on page")

        for idx, post in enumerate(posts):
            try:
                text = post.text.strip()
                if len(text) < 50:
                    self.log.debug(f"Post {idx+1} skipped (too short: {len(text)} chars)")
                    continue
                posts_data.append(text)
            except Exception as e:
                self.log.error(f"Error extracting post {idx+1}: {e}")

        self.log.info(f"Extracted {len(posts_data)} valid posts after filtering")
        self._save_debug_screenshot("success_page")
        return posts_data


# =========================
# 3. POST PARSER (via OpenRouter)
# =========================
class PostParser:

    def __init__(self):
        self.url = "https://openrouter.ai/api/v1/chat/completions"
        self.log = logging.getLogger("PostParser")

    def extract(self, text):
        prompt = f"""
Extract the following fields from this LinkedIn job post:

HR Name
Company Name
Post Date
Post Content
HR Email
HR Contact Number

Return ONLY JSON:
{{
  "hr_name":      "",
  "company_name": "",
  "post_date":    "",
  "post_content": "",
  "email":        "",
  "phone":        ""
}}

If a field is missing -> "Not Available"

TEXT:
{text}
"""
        headers = {
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
            "Content-Type":  "application/json"
        }

        payload = {
            "model":    "openai/gpt-3.5-turbo",
            "messages": [{"role": "user", "content": prompt}]
        }

        try:
            self.log.debug("Sending request to OpenRouter API...")
            response = requests.post(self.url, headers=headers, json=payload)
            result   = response.json()

            if "choices" not in result:
                raise ValueError(f"Unexpected API response: {result}")

            content = result["choices"][0]["message"]["content"]
            parsed  = json.loads(content)
            self.log.debug("Parsed API response successfully")
            return parsed

        except Exception as e:
            self.log.error(f"Parser error: {e}")
            return {
                "hr_name":      "Not Available",
                "company_name": "Not Available",
                "post_date":    "Not Available",
                "post_content": text[:300],
                "email":        "Not Available",
                "phone":        "Not Available"
            }


# =========================
# 4. GEMINI SKILL MATCHER
# =========================
class SkillMatcher:
    """
    Uses Gemini 2.0 Flash to check if a job description matches
    the candidate's skillset. Returns (is_match, matched_skills_list).
    """

    def __init__(self):
        self.log        = logging.getLogger("SkillMatcher")
        self.client     = genai.Client(api_key=GEMINI_API_KEY)
        self.skills_str = ", ".join(MY_SKILLS)
        self.log.info(f"SkillMatcher initialised | Skills: {self.skills_str}")

    def is_match(self, post_content: str) -> tuple:
        """
        Returns:
            (True,  ["Python", "FastAPI", ...])  ->  job matches skillset
            (False, [])                           ->  no match
        """
        prompt = f"""
You are a job-matching assistant.

Candidate's skillset:
{self.skills_str}

Job description:
{post_content}

Task:
1. Check if this job description requires ANY of the candidate's skills.
2. List which skills from the candidate's skillset are mentioned or implied.
3. Decide if this is a MATCH (at least 2 skills overlap).

Return ONLY valid JSON with no extra text and no markdown code fences:
{{
  "match":          true or false,
  "matched_skills": ["skill1", "skill2"]
}}
"""
        try:
            response = self.client.models.generate_content(
                model="gemini-2.0-flash",
                contents=prompt
            )

            raw = response.text.strip()

            # Strip markdown code fences if Gemini adds them
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
                raw = raw.strip()

            result  = json.loads(raw)
            matched = result.get("matched_skills", [])
            is_match = result.get("match", False)

            if is_match:
                self.log.info(f"MATCH found — skills: {matched}")
            else:
                self.log.debug(f"No match — skills found: {matched}")

            return is_match, matched

        except Exception as e:
            self.log.error(f"SkillMatcher error: {e}")
            return False, []


# =========================
# 5. CSV EXPORTER
# =========================
class CSVExporter:

    def __init__(self):
        self.log = logging.getLogger("CSVExporter")

    def save(self, data, filename=None):
        """Save all scraped posts to a timestamped CSV (raw output)."""
        if not filename:
            filename = f"linkedin_jobs_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"

        fields = [
            "hr_name", "company_name", "post_date",
            "post_content", "email", "phone",
            "created_at", "updated_at"
        ]

        with open(filename, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for row in data:
                writer.writerow(row)

        self.log.info(f"Raw CSV saved: {filename} ({len(data)} rows)")
        return filename

    def save_matched(self, data: list, matched_skills_map: dict):
        """
        Appends matched jobs to a single persistent CSV (matched_jobs.csv).
        Deduplication key = company_name + post_content first 100 chars.
        Never overwrites — only appends new unique entries.
        """
        output_path = Path(MATCHED_JOBS_CSV)

        fields = [
            "hr_name", "company_name", "post_date",
            "post_content", "email", "phone",
            "matched_skills", "created_at", "updated_at"
        ]

        # Load existing entries to build dedup set
        existing_keys = set()
        if output_path.exists():
            with open(output_path, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    existing_keys.add(self._dedup_key(row))
            self.log.info(f"Loaded {len(existing_keys)} existing entries from {MATCHED_JOBS_CSV}")
        else:
            self.log.info(f"{MATCHED_JOBS_CSV} does not exist yet — will create it")

        # Filter out duplicates
        new_rows = []
        skipped  = 0

        for i, row in enumerate(data):
            key = self._dedup_key(row)
            if key in existing_keys:
                self.log.debug(f"Duplicate skipped: {row.get('company_name')} | {row.get('post_content', '')[:60]}")
                skipped += 1
                continue

            row_copy = dict(row)
            row_copy["matched_skills"] = ", ".join(matched_skills_map.get(i, []))
            new_rows.append(row_copy)
            existing_keys.add(key)

        if not new_rows:
            self.log.info(f"No new unique matched jobs to add (skipped {skipped} duplicates)")
            return

        write_header = not output_path.exists()

        with open(output_path, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            if write_header:
                writer.writeheader()
            writer.writerows(new_rows)

        self.log.info(
            f"matched_jobs.csv updated — "
            f"{len(new_rows)} new rows added | {skipped} duplicates skipped"
        )

    @staticmethod
    def _dedup_key(row: dict) -> str:
        """Unique fingerprint per job = company + first 100 chars of content."""
        company = (row.get("company_name") or "").strip().lower()
        content = (row.get("post_content") or "")[:100].strip().lower()
        return f"{company}||{content}"


# =========================
# 6. MAIN PIPELINE
# =========================
class LinkedInPipeline:

    def __init__(self):
        self.log = logging.getLogger("LinkedInPipeline")

    def _build_driver(self):
        chrome_options = Options()
        chrome_options.add_argument("--headless=new")
        chrome_options.add_argument("--disable-gpu")
        chrome_options.add_argument("--window-size=1920,1080")
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--log-level=3")
        chrome_options.add_argument(
            "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )
        return webdriver.Chrome(options=chrome_options)

    def run(self, keyword=SEARCH_KEYWORD):
        run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.log.info(f"========== Pipeline START | run_id={run_id} | keyword='{keyword}' ==========")

        driver = self._build_driver()

        try:
            auth     = LinkedInAuth(driver)
            scraper  = LinkedInScraper(driver)
            parser   = PostParser()
            matcher  = SkillMatcher()
            exporter = CSVExporter()

            # Step 1: Login
            auth.login()

            # Step 2: Open search
            scraper.open_search(keyword)

            # Step 3: Scroll to load 20+ posts
            scraper.scroll()

            # Step 4: Extract raw post text
            posts = scraper.get_posts()

            if not posts:
                self.log.warning("No posts found. Exiting pipeline early.")
                return

            # Step 5: Parse each post via OpenRouter
            final_data = []
            for i, post in enumerate(posts):
                self.log.info(f"Parsing post {i+1}/{len(posts)}...")
                parsed = parser.extract(post)
                parsed["created_at"] = datetime.now().isoformat()
                parsed["updated_at"] = datetime.now().isoformat()
                final_data.append(parsed)

            # Step 6: Save raw CSV (all posts, timestamped)
            raw_file = f"linkedin_jobs_{run_id}.csv"
            exporter.save(final_data, filename=raw_file)

            # Step 7: Skill matching via Gemini
            self.log.info(f"Running skill matching on {len(final_data)} posts...")
            matched_data       = []
            matched_skills_map = {}

            for i, row in enumerate(final_data):
                description = row.get("post_content", "")
                if not description or description == "Not Available":
                    self.log.debug(f"Post {i+1} skipped — no description available")
                    continue

                is_match, skills = matcher.is_match(description)

                if is_match:
                    idx = len(matched_data)
                    matched_skills_map[idx] = skills
                    matched_data.append(row)

                time.sleep(1)   # avoid Gemini rate limiting

            self.log.info(
                f"Skill matching complete — "
                f"{len(matched_data)}/{len(final_data)} posts matched"
            )

            # Step 8: Save matched jobs to persistent deduplicated CSV
            if matched_data:
                exporter.save_matched(matched_data, matched_skills_map)
            else:
                self.log.info("No skill-matched jobs found in this run")

            self.log.info(
                f"========== Pipeline COMPLETE | "
                f"{len(final_data)} scraped | "
                f"{len(matched_data)} matched | "
                f"run_id={run_id} =========="
            )

        except Exception as e:
            self.log.critical(f"Pipeline crashed: {e}", exc_info=True)

        finally:
            driver.quit()
            self.log.info("Browser closed")


# =========================
# 7. SCHEDULER
# =========================
def scheduled_job():
    logger.info(f"Scheduled trigger fired at {datetime.now().strftime('%H:%M:%S')}")
    pipeline = LinkedInPipeline()
    pipeline.run()


def start_scheduler():
    schedule.every().day.at(SCHEDULE_TIME).do(scheduled_job)
    logger.info(f"Scheduler active — pipeline will auto-run daily at {SCHEDULE_TIME}")
    logger.info("Press Ctrl+C to stop the scheduler.")

    while True:
        schedule.run_pending()
        time.sleep(30)


# =========================
# 8. ENTRY POINT
# =========================
if __name__ == "__main__":

    arg_parser = argparse.ArgumentParser(description="LinkedIn Job Scraper with AI Skill Matching")

    arg_parser.add_argument(
        "--mode",
        choices=["run", "schedule"],
        default="run",
        help=(
            "'run'      -> execute once right now (default)\n"
            "'schedule' -> keep running and auto-execute every day at 10:00 AM"
        )
    )

    arg_parser.add_argument(
        "--keyword",
        type=str,
        default=SEARCH_KEYWORD,
        help="Search keyword for LinkedIn (default: 'python jobs')"
    )

    args = arg_parser.parse_args()

    if args.mode == "run":
        logger.info("Manual run triggered")
        pipeline = LinkedInPipeline()
        pipeline.run(keyword=args.keyword)

    elif args.mode == "schedule":
        start_scheduler()
