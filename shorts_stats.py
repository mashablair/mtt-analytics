"""
shorts_stats.py
Pulls all-time stats for YouTube Shorts for the Maria Talks Tech channel.
Uses the Analytics API's creatorContentType filter to definitively identify Shorts.
Writes results to MTT_Shorts_Stats_Report.md, overwriting each run.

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
OUTPUT_FILE = "MTT_Shorts_Stats_Report.md"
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

def fetch_shorts_stats(yt_analytics, start_date, end_date):
    """
    Query Analytics API for all-time per-video Shorts metrics.
    Returns list of [videoId, views, likes, comments, subsGained, subsLost].
    """
    resp = yt_analytics.reports().query(
        ids="channel==MINE",
        startDate=start_date,
        endDate=str(end_date),
        metrics="views,likes,comments,subscribersGained,subscribersLost",
        dimensions="video",
        filters="creatorContentType==shorts",
        sort="-views",
        maxResults=200,
    ).execute()
    return resp.get("rows", [])


def fetch_video_details(youtube, video_ids):
    """Return {video_id: {title, published_at}} for all IDs (batched in groups of 50)."""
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


def write_report(shorts, end_date):
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    lines = [
        "# MTT Shorts Report",
        "",
        f"**Period:** all time (since {CHANNEL_START})  ",
        f"**Generated:** {now_str}  ",
        f"**Shorts included:** {len(shorts)}",
        "",
        "---",
        "",
    ]

    for s in shorts:
        like_rate = format_like_rate(s["likes"], s["views"])
        subs = format_subs(s["subs_gained"], s["subs_lost"])
        lines.append(
            f"- **{s['title']}** — {s['published_at']} — "
            f"{s['views']:,} views — "
            f"{s['comments']:,} comments — "
            f"{like_rate}% — "
            f"{s['likes']:,} likes — "
            f"{subs} subs"
        )

    lines.append("")
    with open(OUTPUT_FILE, "w") as f:
        f.write("\n".join(lines))


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    creds = get_credentials()
    youtube = build("youtube", "v3", credentials=creds)
    yt_analytics = build("youtubeAnalytics", "v2", credentials=creds)

    end_date = datetime.today().date()

    print(f"Fetching all-time Shorts data ({CHANNEL_START} → {end_date}) ...")

    raw_rows = fetch_shorts_stats(yt_analytics, CHANNEL_START, end_date)
    if not raw_rows:
        print("No Shorts found. Report not written.")
        return

    print(f"Found {len(raw_rows)} Shorts — fetching details ...")

    video_ids = [row[0] for row in raw_rows]
    details = fetch_video_details(youtube, video_ids)

    shorts = [
        {
            "title": details.get(row[0], {}).get("title", row[0]),
            "published_at": details.get(row[0], {}).get("published_at", "unknown"),
            "views": int(row[1]),
            "likes": int(row[2]),
            "comments": int(row[3]),
            "subs_gained": int(row[4]),
            "subs_lost": int(row[5]),
        }
        for row in raw_rows
    ]

    # Sort by published date descending (newest first)
    shorts.sort(key=lambda s: s["published_at"], reverse=True)

    write_report(shorts, end_date)
    print(f"Done! Saved to {OUTPUT_FILE} ({len(shorts)} Short{'s' if len(shorts) != 1 else ''} included).")


if __name__ == "__main__":
    main()
