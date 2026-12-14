"""Offline check of the free LinkedIn guest search (no network)."""
from jobhunter.sources import linkedin_guest as g

CARD = '''<li>
  <div class="base-card relative base-search-card job-search-card" data-entity-urn="urn:li:jobPosting:4123456789">
    <a class="base-card__full-link absolute" href="https://nl.linkedin.com/jobs/view/azure-devops-engineer-at-adyen-4123456789?position=1&amp;pageNum=0">
    </a>
    <h3 class="base-search-card__title">
            Azure DevOps Engineer
          </h3>
    <h4 class="base-search-card__subtitle">
      <a class="hidden-nested-link" href="https://nl.linkedin.com/company/adyen">Adyen</a>
    </h4>
    <span class="job-search-card__location">
            Amsterdam, North Holland, Netherlands
          </span>
    <time class="job-search-card__listdate--new" datetime="2026-12-13">1 day ago</time>
  </div>
</li>
<li><div data-entity-urn="urn:li:jobPosting:5"><h3 class="base-search-card__title">Sales Manager</h3></div></li>'''

POSTING = '''<code id="applyUrl" style="display: none"><!--"https://www.linkedin.com/jobs/view/externalApply/4123456789?url=https%3A%2F%2Fjob-boards%2Egreenhouse%2Eio%2Fadyen%2Fjobs%2F1%3Fgh_src%3Dli&amp;urlHash=x"--></code>
<div class="show-more-less-html__markup relative overflow-hidden"><p>We run <strong>AKS</strong> &amp; Terraform.</p></div>'''


def test_parse_cards():
    cards = g.parse_cards(CARD)
    assert len(cards) == 2
    c = cards[0]
    assert c["id"] == "4123456789" and c["title"] == "Azure DevOps Engineer" and c["company"] == "Adyen"
    assert c["location"] == "Amsterdam, North Holland, Netherlands" and c["posted_at"] == "2026-12-13"
    assert c["url"] == "https://nl.linkedin.com/jobs/view/azure-devops-engineer-at-adyen-4123456789"


def test_parse_posting():
    text, apply = g.parse_posting(POSTING)
    assert "AKS & Terraform" in text
    assert apply.startswith("https://job-boards.greenhouse.io/adyen/jobs/1")


def test_fetch_filters_titles_and_stops_on_429(monkeypatch):
    monkeypatch.setenv("APIFY_COUNTRIES", "Netherlands")
    monkeypatch.setattr(g, "PAUSE", 0)
    calls = []

    def fake_get(url):
        calls.append(url)
        if "jobPosting" in url:
            return POSTING
        if len([u for u in calls if "search" in u]) > 1:
            raise g.RateLimited("HTTP 429")
        return CARD

    monkeypatch.setattr(g, "_get", fake_get)
    jobs = g.fetch()
    assert [j["id"] for j in jobs] == ["linkedin:4123456789"]          # sales job dropped, stopped at 429
    assert jobs[0]["url"] == "https://job-boards.greenhouse.io/adyen/jobs/1"   # tracking removed
    assert jobs[0]["linkedin_url"].endswith("4123456789") and "AKS" in jobs[0]["description"]
