"""Fetch aggregate GitHub data. Never persist a token, repository name or API response."""
import datetime as dt
import json
import os
import urllib.request
from collections import Counter

QUERY = """
query Profile($login:String!, $start:DateTime!, $end:DateTime!, $cursor:String) {
  user(login:$login) {
    year: contributionsCollection(from:$start, to:$end) {
      totalCommitContributions totalPullRequestContributions totalPullRequestReviewContributions
    }
    recent: contributionsCollection(to:$end) {
      contributionCalendar { totalContributions weeks { contributionDays { date contributionCount } } }
    }
    repositories(first:30, after:$cursor, ownerAffiliations:[OWNER], privacy:PUBLIC) {
      totalCount pageInfo { endCursor hasNextPage }
      nodes { name isFork languages(first:100) { pageInfo { hasNextPage } edges { size node { name } } } }
    }
  }
}
"""


def request(variables):
    token = os.environ.get("GH_TOKEN")
    if not token:
        raise RuntimeError("GH_TOKEN is required for live data")
    payload = json.dumps({"query": QUERY, "variables": variables}).encode()
    req = urllib.request.Request("https://api.github.com/graphql", data=payload, headers={
        "Authorization": "Bearer " + token, "Content-Type": "application/json",
        "User-Agent": "mac-profile-renderer"})
    with urllib.request.urlopen(req, timeout=45) as response:
        return json.load(response)


def sensor_javascript():
    """Count source bytes without the bundled p5 distributions and their examples."""
    url = "https://api.github.com/repos/IsaiahHashimoto/nyuinteractivesensorcode/git/trees/main?recursive=1"
    req = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + os.environ["GH_TOKEN"],
        "User-Agent": "mac-profile-renderer"})
    with urllib.request.urlopen(req, timeout=45) as response:
        tree = json.load(response)
    if tree["truncated"]:
        raise ValueError("Incomplete sensor project file list")
    bundled = {"earthseed-web/p5/p5.js", "earthseed-web/p5/p5.webserial.js"}
    return sum(item["size"] for item in tree["tree"]
               if item["type"] == "blob"
               and item["path"].endswith((".js", ".jsx", ".mjs", ".cjs"))
               and not item["path"].startswith("earthseed-web/libraries/")
               and item["path"] not in bundled
               and "/node_modules/" not in "/" + item["path"]
               and not item["path"].endswith(".min.js"))


def fetch(login, now, call=request):
    now = now.astimezone(dt.timezone.utc)
    day = now.date()
    variables = dict(login=login, start=f"{day.year}-01-01T00:00:00Z",
                     end=now.strftime("%Y-%m-%dT%H:%M:%SZ"), cursor=None)
    languages = Counter()
    cursors = set()
    visited = 0
    while True:
        result = call(variables.copy())
        if result.get("errors") or not (result.get("data") or {}).get("user"):
            raise ValueError("Incomplete GitHub response. Check the login and token access.")
        user = result["data"]["user"]
        if not cursors:
            year = user["year"]
            calendar = user["recent"]["contributionCalendar"]
            repo_count = user["repositories"]["totalCount"]
        page = user["repositories"]
        for repo in page["nodes"]:
            visited += 1
            if repo["isFork"]:
                continue
            if repo["languages"]["pageInfo"]["hasNextPage"]:
                raise ValueError("Repository has more than 100 languages. Refusing partial data.")
            for entry in repo["languages"]["edges"]:
                language = entry["node"]["name"]
                size = entry["size"]
                if repo.get("name") == "nyuinteractivesensorcode" and language == "JavaScript":
                    size = min(size, sensor_javascript())
                languages[language] += size
        info = page["pageInfo"]
        if not info["hasNextPage"]:
            break
        cursor = info["endCursor"]
        if not cursor or cursor in cursors:
            raise ValueError("Invalid repository pagination")
        cursors.add(cursor)
        variables["cursor"] = cursor
    if visited != repo_count or not languages:
        raise ValueError("Incomplete repository data")
    daily = [item for week in calendar["weeks"] for item in week["contributionDays"]]
    dates = [dt.date.fromisoformat(item["date"]) for item in daily]
    counts = [item["contributionCount"] for item in daily]
    if (not 365 <= len(dates) <= 371 or dates[-1] != day or
            any(b-a != dt.timedelta(days=1) for a,b in zip(dates,dates[1:])) or
            any(type(n) is not int or n < 0 for n in counts) or
            sum(counts) != calendar["totalContributions"]):
        raise ValueError("Invalid or incomplete calendar")
    return dict(day=day.isoformat(), counts=counts, repos=visited,
                commits=year["totalCommitContributions"], opened=year["totalPullRequestContributions"],
                reviews=year["totalPullRequestReviewContributions"], languages=dict(languages))
