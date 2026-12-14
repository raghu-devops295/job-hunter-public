"""
LinkedIn jobs from LinkedIn's PUBLIC guest job search (free backup for the Apify source).

The same search you see on linkedin.com/jobs when you are NOT logged in. No login, no cookies, no
account - so your own LinkedIn account is never used. LinkedIn returns 10 jobs per page:
    https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=...&location=...&f_TPR=r86400&start=0
and the full ad (description + "Apply on company website" link) per job:
    https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/<job id>

Used when Apify fails (e.g. the free $5/month credit is used up -> HTTP 403) or has no APIFY_TOKEN.
Same searches and countries as apify_linkedin.py, same job ids ("linkedin:<id>"), so a job seen through
Apify is not shown again through this source.

Polite: one request every PAUSE seconds. If LinkedIn says "too many requests" (429) we stop and keep
what we have - never retry hard.
"""
import html
import re
import time
from urllib.parse import parse_qs, quote, urlparse

import requests

from jobhunter.sources.common import strip_html

SEARCH = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
POSTING = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{id}"
PAUSE = 1.5            # seconds between requests
MAX_DESCRIPTIONS = 80  # full ads fetched per run (only for jobs whose title passes title_ok)
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
           "Accept-Language": "en-US,en;q=0.9"}


class RateLimited(Exception):
    pass


def _get(url: str) -> str | None:
    time.sleep(PAUSE)
    r = requests.get(url, headers=BROWSER, timeout=30)
    if r.status_code in (429, 999):          # 999 = LinkedIn's own "go away"
        raise RateLimited(f"HTTP {r.status_code}")
    if r.status_code in (400, 404, 410):
        return None
    r.raise_for_status()
    return r.text


def _text(fragment: str | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(strip_html(fragment or ""))).strip()


def parse_cards(page: str) -> list[dict]:
    """Job cards from one search page -> [{id, title, company, location, url, posted_at}]"""
    jobs = []
    for card in re.split(r"<li[\s>]", page or "")[1:]:
        m = re.search(r"urn:li:jobPosting:(\d+)", card) or re.search(r"/jobs/view/[^\"?]*?-(\d{6,})", card)
        title = re.search(r'class="base-search-card__title"[^>]*>(.*?)</h3>', card, re.S)
        if not m or not title:
            continue
        company = re.search(r'class="base-search-card__subtitle"[^>]*>(.*?)</h4>', card, re.S)
        location = re.search(r'class="job-search-card__location"[^>]*>(.*?)</span>', card, re.S)
        posted = re.search(r'<time[^>]*datetime="([\d-]+)"', card)
        link = re.search(r'class="base-card__full-link[^"]*"[^>]*href="([^"]+)"', card) or \
            re.search(r'href="(https://[a-z.]*linkedin\.com/jobs/view/[^"]+)"', card)
        url = html.unescape(link.group(1)).split("?")[0] if link else f"https://www.linkedin.com/jobs/view/{m.group(1)}"
        jobs.append({"id": m.group(1), "title": _text(title.group(1)), "company": _text(company and company.group(1)),
                     "location": _text(location and location.group(1)), "url": url,
                     "posted_at": posted.group(1) if posted else None})
    return jobs


def parse_posting(page: str) -> tuple[str, str]:
    """Full ad page -> (description text, employer's own apply URL or "")"""
    page = page or ""
    desc = re.search(r'class="show-more-less-html__markup[^"]*"[^>]*>(.*?)</div>', page, re.S)
    apply = ""
    m = re.search(r'id="applyUrl"[^>]*>\s*<!--\s*"?([^"<]+?)"?\s*-->', page)
    if m:
        link = html.unescape(m.group(1))
        apply = (parse_qs(urlparse(link).query).get("url") or [""])[0] if "linkedin.com" in link else link
    return _text(desc and desc.group(1)), apply


def fetch() -> list[dict]:
    from jobhunter.sources.apify_linkedin import SEARCHES, apify_countries, company_apply_url, title_ok
    top, other = apify_countries()
    found, seen, report = [], set(), []
    try:
        for keyword, top_limit, other_limit in SEARCHES:
            for countries, limit in ((top, top_limit), (other, other_limit)):
                pages = (limit + 9) // 10     # 10 jobs per page
                for country in countries:
                    for page in range(pages):
                        text = _get(f"{SEARCH}?keywords={quote(keyword)}&location={quote(country)}"
                                    f"&f_TPR=r86400&start={page * 10}")
                        cards = parse_cards(text)
                        new = [c for c in cards if c["id"] not in seen and title_ok(c["title"])]
                        seen |= {c["id"] for c in cards}
                        found += new
                        if len(cards) < 10:
                            break
        report.append("searches done")
    except RateLimited as error:
        report.append(f"LinkedIn said stop ({error}) - kept what was found so far")
    except requests.RequestException as error:
        report.append(f"search error ({str(error)[:80]}) - kept what was found so far")

    # Full ads for the first MAX_DESCRIPTIONS jobs; the rest (or all after a 429) are scored on title only.
    jobs, reading = [], True
    for i, card in enumerate(found):
        description, apply = "", ""
        if reading and i < MAX_DESCRIPTIONS:
            try:
                description, apply = parse_posting(_get(POSTING.format(id=card["id"])))
            except RateLimited as error:
                report.append(f"descriptions stopped after {i} ({error})")
                reading = False
            except requests.RequestException:
                pass
        jobs.append(_job(card, description, company_apply_url(apply)))
    print(f"    LinkedIn (free guest search): {len(jobs)} jobs kept ({'; '.join(report)})")
    return jobs


def _job(card: dict, description: str, apply_url: str) -> dict:
    return {"id": f"linkedin:{card['id']}", "source": "linkedin", "title": card["title"],
            "company": card["company"], "location": card["location"],
            "remote": "remote" in (card["location"] + " " + card["title"]).lower(),
            "url": apply_url or card["url"], "linkedin_url": card["url"], "careers_url": apply_url,
            "description": description, "posted_at": card["posted_at"]}
