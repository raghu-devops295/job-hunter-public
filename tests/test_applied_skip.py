from jobhunter import tracker


def _job(i, title, company, rank=80):
    return {"id": i, "title": title, "company": company, "rank": rank, "fit": {"fit": 80},
            "description": "x", "location": "Amsterdam", "url": "u", "source": "s"}


def test_applied_title_and_company_blocked():
    keys = {tracker.same_job_key("Platform Engineer", "DPG Media")}
    out = tracker.pick([_job("a", "Platform Engineer", "dpgmedia"), _job("b", "SRE", "dpgmedia")], keys)
    assert [j["id"] for j in out] == ["b"]


def test_company_wildcard_blocks_all_roles():
    keys = {"company:" + tracker.same_job_key("x", "DPG Media").split("|")[1]}
    out = tracker.pick([_job("a", "Platform Engineer", "DPG Media"), _job("b", "SRE", "Other Co")], keys)
    assert [j["id"] for j in out] == ["b"]
