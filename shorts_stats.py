"""
shorts_stats.py
Pulls all-time stats for YouTube Shorts for the Maria Talks Tech channel.
Uses the Analytics API's creatorContentType filter to definitively identify Shorts.
Writes results to MTT_Shorts_Stats_Report.md, overwriting each run.

Requirements:
    pip install google-api-python-client google-auth-oauthlib google-auth-httplib2
"""

import os
import statistics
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


def comment_rate(comments, views):
    if views == 0:
        return 0.0
    return comments / views


def like_to_view_rate(likes, views):
    if views == 0:
        return 0.0
    return likes / views * 100


def build_so_what(shorts):
    """Return structured actionable observations from all-time Shorts data."""
    if not shorts:
        return "No Shorts activity was recorded."

    lines = []
    sorted_by_views = sorted(shorts, key=lambda s: s["views"], reverse=True)
    top_5 = sorted_by_views[:5]
    bottom_3 = sorted(shorts, key=lambda s: s["views"])[:3]

    lines += [
        "**Top performers by views:**",
        "",
    ]
    for idx, item in enumerate(top_5, start=1):
        if idx == 1 and len(top_5) > 1 and top_5[1]["views"] > 0 and item["views"] >= top_5[1]["views"] * 3:
            note = " — outlier-level performance"
        else:
            note = ""
        lines.append(f"{idx}. {item['short_id']} — {item['title']} — {item['views']:,}{note}")

    min_views_for_engagement = 500
    engagement_pool = [s for s in shorts if s["views"] >= min_views_for_engagement]
    if not engagement_pool:
        engagement_pool = shorts
    engagement_ranked = sorted(
        engagement_pool,
        key=lambda s: comment_rate(s["comments"], s["views"]),
        reverse=True,
    )
    top_engagement = engagement_ranked[:3]

    lines += [
        "",
        "**Top performers by engagement (comments relative to views):**",
        "",
    ]
    for item in top_engagement:
        pct = comment_rate(item["comments"], item["views"]) * 100
        lines.append(
            f"- {item['short_id']} ({item['title']}): {item['comments']:,} comments / {item['views']:,} views ({pct:.2f}%)"
        )

    lines += [
        "",
        "**Lowest performers:**",
        "",
    ]
    for item in bottom_3:
        lines.append(f"- {item['short_id']} ({item['title']}): {item['views']:,} views")

    like_rates = [like_to_view_rate(s["likes"], s["views"]) for s in shorts if s["views"] > 0]
    median_like_rate = statistics.median(like_rates) if like_rates else 0.0
    high_like_rate_count = sum(1 for rate in like_rates if rate >= 2.0)
    lines += [
        "",
        "**Like rates:**",
        "",
        f"Median like-to-view rate is {median_like_rate:.2f}%, and {high_like_rate_count} of {len(like_rates)} Shorts are at or above 2.00%. "
        "Audience response is generally stronger than discovery, so distribution and topic packaging remain key levers.",
    ]

    return "\n".join(lines)


def write_report(shorts):
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    total_subs_gained = sum(s["subs_gained"] for s in shorts)
    total_subs_lost = sum(s["subs_lost"] for s in shorts)
    net_subs = total_subs_gained - total_subs_lost

    lines = [
        "# MTT Shorts Report",
        "",
        f"**Period:** all time (since {CHANNEL_START})  ",
        f"**Generated:** {now_str}  ",
        f"**Shorts included:** {len(shorts)}  ",
        f"**Subscribers gained (gross):** +{total_subs_gained:,}  ",
        f"**Subscribers net from Shorts:** {net_subs:+,}",
        "",
        "---",
        "",
    ]

    for s in shorts:
        like_rate = format_like_rate(s["likes"], s["views"])
        subs = format_subs(s["subs_gained"], s["subs_lost"])
        lines.append(
            f"- **{s['short_id']} — {s['title']}** — {s['published_at']} — "
            f"{s['views']:,} views — "
            f"{s['comments']:,} comments — "
            f"{like_rate}% — "
            f"{s['likes']:,} likes — "
            f"{subs} subs"
        )

    so_what = build_so_what(shorts)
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

    # Assign stable IDs by original publish order (oldest first), then title as tie-breaker.
    id_order = sorted(shorts, key=lambda s: (s["published_at"], s["title"].lower()))
    for idx, item in enumerate(id_order, start=1):
        item["short_id"] = f"MTT-S{idx:02d}"

    # Sort by published date descending (newest first) for report display.
    shorts.sort(key=lambda s: s["published_at"], reverse=True)

    write_report(shorts)
    print(f"Done! Saved to {OUTPUT_FILE} ({len(shorts)} Short{'s' if len(shorts) != 1 else ''} included).")


if __name__ == "__main__":
    main()
