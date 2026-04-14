"""
long_videos_stats.py
Pulls all-time stats for long-form videos + total subscribers for the Maria Talks Tech
YouTube channel. Uses the Analytics API's creatorContentType filter. Writes to
MTT_Long_Videos_Stats_Report.md, overwriting each run.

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


def comment_rate(comments, views):
    """Comments as a share of views."""
    if views == 0:
        return 0.0
    return comments / views


def like_to_view_rate(likes, views):
    """Likes as a share of views (proxy for audience approval)."""
    if views == 0:
        return 0.0
    return likes / views * 100


def build_so_what(rows):
    """Return structured actionable observations from all-time data."""
    if not rows:
        return "No long-form video activity was recorded."

    lines = []
    sorted_by_views = sorted(rows, key=lambda r: r["views"], reverse=True)
    top_5 = sorted_by_views[:5]
    bottom_3 = sorted(rows, key=lambda r: r["views"])[:3]

    # 1) Top performers by views
    lines += [
        "**Top performers by views:**",
        "",
    ]
    for idx, item in enumerate(top_5, start=1):
        if idx == 1 and len(top_5) > 1 and top_5[1]["views"] > 0 and item["views"] >= top_5[1]["views"] * 3:
            note = " — outlier-level performance"
        else:
            note = ""
        lines.append(f"{idx}. {item['video_label']} — {item['title']} — {item['views']:,}{note}")

    # 2) Engagement leaders by comment rate (avoid tiny-sample noise)
    min_views_for_engagement = 500
    engagement_pool = [r for r in rows if r["views"] >= min_views_for_engagement]
    if not engagement_pool:
        engagement_pool = rows
    engagement_ranked = sorted(
        engagement_pool,
        key=lambda r: comment_rate(r["comments"], r["views"]),
        reverse=True,
    )
    top_engagement = engagement_ranked[:3]
    highest_views_video = sorted_by_views[0] if sorted_by_views else None

    lines += [
        "",
        "**Top performers by engagement (comments relative to views):**",
        "",
    ]
    for item in top_engagement:
        pct = comment_rate(item["comments"], item["views"]) * 100
        note = ""
        if highest_views_video and item["title"] == highest_views_video["title"]:
            note = " — outlier by reach, still strong on engagement"
        lines.append(
            f"- {item['video_label']} ({item['title']}): {item['comments']:,} comments / {item['views']:,} views ({pct:.2f}%){note}"
        )

    if highest_views_video:
        non_outlier = next((r for r in engagement_ranked if r["title"] != highest_views_video["title"]), None)
        if non_outlier:
            pct = comment_rate(non_outlier["comments"], non_outlier["views"]) * 100
            lines.append(
                f"- Standout outside the top-view outlier: **{non_outlier['video_label']} ({non_outlier['title']})** at {pct:.2f}% comment rate."
            )

    # 3) Lowest performers by views
    lines += [
        "",
        "**Lowest performers:**",
        "",
    ]
    for item in bottom_3:
        lines.append(f"- {item['video_label']} ({item['title']}): {item['views']:,} views")

    # 4) Audience quality signal vs discovery bottleneck
    like_rates = [like_to_view_rate(r["likes"], r["views"]) for r in rows if r["views"] > 0]
    median_like_rate = statistics.median(like_rates) if like_rates else 0.0
    high_like_rate_count = sum(1 for rate in like_rates if rate >= 3.0)
    lines += [
        "",
        "**Like rates:**",
        "",
        f"Median like-to-view rate is {median_like_rate:.2f}%, and {high_like_rate_count} of {len(like_rates)} videos are at or above 3.00%. "
        "Audience response is generally healthy once people find the content, so discovery remains the bigger bottleneck than content quality.",
    ]

    return "\n".join(lines)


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
            f"- **{r['video_label']} — {r['title']}** — {r['published_at']} — "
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

    # Assign stable IDs by original publish order (oldest first), then title as tie-breaker.
    id_order = sorted(rows, key=lambda r: (r["published_at"], r["title"].lower()))
    for idx, item in enumerate(id_order, start=1):
        item["video_label"] = f"MTT-{idx:02d}"

    write_report(rows, current_subs, end_date)
    print(f"Done! Saved to {OUTPUT_FILE} ({len(rows)} video{'s' if len(rows) != 1 else ''} included).")


if __name__ == "__main__":
    main()
