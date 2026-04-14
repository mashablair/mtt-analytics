"""
long_videos_stats.py
Pulls all-time stats for long-form videos + total subscribers for the Maria Talks Tech
YouTube channel. Uses the Analytics API's creatorContentType filter. Writes to
MTT_Long_Videos_Stats_Report.md, overwriting each run.

Requirements:
    pip install google-api-python-client google-auth-oauthlib google-auth-httplib2
"""

import os
from datetime import datetime
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
CREDENTIALS_FILE = "credentials.json"
TOKEN_FILE = "token.json"
OUTPUT_FILE = "MTT_Long_Videos_Stats_Report.md"
CHANNEL_START = "2025-09-01"  # approx. channel creation date


# ── Auth ─────────────────────────────────────────────────────────────────────

def get_credentials():
    """Load saved token or run the OAuth flow and save a new one."""
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())
    return creds


# ── Data fetching ─────────────────────────────────────────────────────────────

def fetch_video_titles(youtube, video_ids):
    """Return {video_id: {title, published_at}} for the given IDs (batched in groups of 50)."""
    details = {}
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i : i + 50]
        resp = youtube.videos().list(
            part="snippet",
            id=",".join(batch),
        ).execute()
        for item in resp.get("items", []):
            published_date = item["snippet"]["publishedAt"][:10]
            details[item["id"]] = {
                "title": item["snippet"]["title"],
                "published_at": published_date,
            }
    return details


def fetch_longform_stats(yt_analytics, start_date, end_date):
    """
    Query Analytics API for all-time per-video long-form metrics.
    Returns list of [videoId, views, likes, comments, watchMin, subsGained, subsLost].
    """
    resp = yt_analytics.reports().query(
        ids="channel==MINE",
        startDate=start_date,
        endDate=str(end_date),
        metrics="views,likes,comments,estimatedMinutesWatched,subscribersGained,subscribersLost",
        dimensions="video",
        filters="creatorContentType==videoOnDemand",
        sort="-views",
        maxResults=200,
    ).execute()
    return resp.get("rows", [])


def fetch_current_subscriber_count(youtube):
    """Return the channel's current total subscriber count from the Data API."""
    resp = youtube.channels().list(part="statistics", mine=True).execute()
    items = resp.get("items", [])
    if items:
        return int(items[0]["statistics"].get("subscriberCount", 0))
    return 0


# ── Report generation ─────────────────────────────────────────────────────────

def format_like_rate(likes, views):
    if views == 0:
        return "0.00"
    return f"{(likes / views * 100):.2f}"


def format_subs(gained, lost):
    net = gained - lost
    if net > 0:
        return f"+{net}"
    elif net < 0:
        return str(net)
    return "0"


def build_so_what(rows):
    """Return a 2-sentence actionable summary based on all-time data."""
    if not rows:
        return "No long-form video activity was recorded."

    top = rows[0]
    lines = []

    # Observation 1 — top performer
    lines.append(
        f"**{top['title']}** is your all-time top long-form performer with {top['views']:,} views — "
        "share it in a community post or pin it to your channel homepage to squeeze more reach out of it."
    )

    # Observation 2 — watch-time depth
    best_efficiency = max(rows, key=lambda r: r["watch_minutes"] / r["views"] if r["views"] else 0)
    if best_efficiency["title"] != top["title"]:
        avg_min = best_efficiency["watch_minutes"] / best_efficiency["views"]
        lines.append(
            f"**{best_efficiency['title']}** has the strongest watch-time depth "
            f"({avg_min:.1f} min/view) — consider using its hook or topic angle as a template for your next upload."
        )
    else:
        bottom = rows[-1]
        lines.append(
            f"**{bottom['title']}** has the lowest traction at {bottom['views']:,} views — "
            "leave it alone and redirect that effort to content in the style of your top performer."
        )

    return "\n\n".join(lines)


def write_report(rows, current_subs, end_date):
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    lines = [
        "# MTT Long-form Video Report",
        "",
        f"**Period:** all time (since {CHANNEL_START})  ",
        f"**Generated:** {now_str}  ",
        f"**Total Current Subscribers Count:** {current_subs:,}  ",
        f"**Videos included:** {len(rows)}",
        "",
        "---",
        "",
    ]

    for r in rows:
        like_rate = format_like_rate(r["likes"], r["views"])
        subs = format_subs(r["subs_gained"], r["subs_lost"])
        lines.append(
            f"- **{r['title']}** — {r['published_at']} — "
            f"{r['views']:,} views — "
            f"{r['watch_minutes']:,} min watch time — "
            f"{like_rate}% — "
            f"{r['likes']:,} likes — "
            f"{r['comments']:,} comments — "
            f"{subs} subs"
        )

    so_what = build_so_what(rows)
    lines += [
        "",
        "---",
        "",
        "## So What?",
        "",
        so_what,
        "",
    ]

    with open(OUTPUT_FILE, "w") as f:
        f.write("\n".join(lines))


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    creds = get_credentials()
    youtube = build("youtube", "v3", credentials=creds)
    yt_analytics = build("youtubeAnalytics", "v2", credentials=creds)

    end_date = datetime.today().date()

    print(f"Fetching all-time long-form data ({CHANNEL_START} → {end_date}) ...")

    raw_rows = fetch_longform_stats(yt_analytics, CHANNEL_START, end_date)
    current_subs = fetch_current_subscriber_count(youtube)

    if not raw_rows:
        print("No long-form video activity found. Report not written.")
        return

    video_ids = [row[0] for row in raw_rows]
    details = fetch_video_titles(youtube, video_ids)

    rows = [
        {
            "title": details.get(row[0], {}).get("title", row[0]),
            "published_at": details.get(row[0], {}).get("published_at", "unknown"),
            "views": int(row[1]),
            "likes": int(row[2]),
            "comments": int(row[3]),
            "watch_minutes": int(row[4]),
            "subs_gained": int(row[5]),
            "subs_lost": int(row[6]),
        }
        for row in raw_rows
    ]

    write_report(rows, current_subs, end_date)
    print(f"Done! Saved to {OUTPUT_FILE} ({len(rows)} video{'s' if len(rows) != 1 else ''} included).")


if __name__ == "__main__":
    main()
