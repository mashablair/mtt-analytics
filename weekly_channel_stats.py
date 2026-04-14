"""
weekly_channel_stats.py
Pulls last 7 days of per-video stats + total new subscribers for the Maria Talks Tech
YouTube channel. Splits results into Long-form and Shorts tables using the Analytics API's
creatorContentType filter. Writes to MTT_Weekly_Channel_Report.md, overwriting each run.

Requirements:
    pip install google-api-python-client google-auth-oauthlib google-auth-httplib2
"""

import os
from datetime import datetime, timedelta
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
OUTPUT_FILE = "MTT_Weekly_Channel_Report.md"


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
    """Return {video_id: title} for the given IDs (batched in groups of 50)."""
    titles = {}
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i : i + 50]
        resp = youtube.videos().list(
            part="snippet",
            id=",".join(batch),
        ).execute()
        for item in resp.get("items", []):
            titles[item["id"]] = item["snippet"]["title"]
    return titles


def fetch_video_stats(yt_analytics, start_date, end_date, content_type):
    """
    Query Analytics API for per-video metrics filtered by content type.
    content_type: 'shorts' or 'videoOnDemand'
    Returns list of [videoId, views, likes, comments, watchMin].
    """
    resp = yt_analytics.reports().query(
        ids="channel==MINE",
        startDate=str(start_date),
        endDate=str(end_date),
        metrics="views,likes,comments,estimatedMinutesWatched",
        dimensions="video",
        filters=f"creatorContentType=={content_type}",
        sort="-views",
        maxResults=200,
    ).execute()
    return resp.get("rows", [])


def fetch_total_subscribers(yt_analytics, start_date, end_date):
    """Return total new subscribers gained over the date range."""
    resp = yt_analytics.reports().query(
        ids="channel==MINE",
        startDate=str(start_date),
        endDate=str(end_date),
        metrics="subscribersGained",
    ).execute()
    rows = resp.get("rows", [])
    return int(rows[0][0]) if rows else 0


def build_rows(raw_rows, titles):
    """Convert raw Analytics API rows to dicts with titles attached."""
    return [
        {
            "title": titles.get(row[0], row[0]),
            "views": int(row[1]),
            "likes": int(row[2]),
            "comments": int(row[3]),
            "watch_minutes": int(row[4]),
        }
        for row in raw_rows
    ]


# ── Report generation ─────────────────────────────────────────────────────────

def build_so_what(long_rows, shorts_rows, total_subs):
    """Return a 3-sentence actionable summary based on the week's data."""
    all_rows = sorted(long_rows + shorts_rows, key=lambda r: r["views"], reverse=True)
    if not all_rows:
        return "No video activity was recorded this week."

    top = all_rows[0]

    lines = []

    # Observation 1 — top performer action
    kind = "Short" if top in shorts_rows else "video"
    lines.append(
        f"**{top['title']}** led the week with {top['views']:,} views ({kind}) — "
        "share it in a community post or pin it to your channel homepage to squeeze more reach out of the algorithm boost it already has."
    )

    # Observation 2 — watch-time depth among long-form (Shorts don't have meaningful watch time)
    if long_rows:
        best_efficiency = max(long_rows, key=lambda r: r["watch_minutes"] / r["views"] if r["views"] else 0)
        if best_efficiency["title"] != top["title"]:
            avg_min = best_efficiency["watch_minutes"] / best_efficiency["views"]
            lines.append(
                f"**{best_efficiency['title']}** had the strongest watch-time depth among long-form videos "
                f"({avg_min:.1f} min/view) — consider using its hook or topic angle as a template for your next upload."
            )
        else:
            bottom_long = long_rows[-1]
            lines.append(
                f"**{bottom_long['title']}** had the lowest traction among long-form at {bottom_long['views']:,} views — "
                "leave it alone and redirect that effort to content in the style of your top performer."
            )

    # Observation 3 — subscriber momentum
    if total_subs >= 100:
        sub_take = (
            f"Gaining **{total_subs:,} new subscribers** this week is strong momentum — "
            "maintain your posting cadence and keep end-screen CTAs prominent."
        )
    elif total_subs >= 20:
        sub_take = (
            f"**{total_subs:,} new subscribers** this week is steady but there's room to grow — "
            "A/B test your next thumbnail and make sure the first 30 seconds of each video clearly signal the value."
        )
    else:
        sub_take = (
            f"Only **{total_subs:,} new subscribers** this week suggests conversion from viewer to subscriber needs work — "
            "add a direct verbal CTA mid-video rather than only at the end, and audit whether your channel description and banner clearly communicate your niche."
        )
    lines.append(sub_take)

    return "\n\n".join(lines)


def make_table(rows):
    """Render a list of video rows as markdown table lines."""
    lines = [
        "| Video | Views | Watch Time (min) | Likes | Comments |",
        "|-------|------:|----------------:|------:|---------:|",
    ]
    for r in rows:
        title = r["title"].replace("|", "\\|")
        lines.append(
            f"| {title} | {r['views']:,} | {r['watch_minutes']:,} | {r['likes']:,} | {r['comments']:,} |"
        )
    return lines


def write_report(long_rows, shorts_rows, total_subs, start_date, end_date):
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    lines = [
        "# MTT Weekly Channel Report",
        "",
        f"**Period:** {start_date} — {end_date}  ",
        f"**Generated:** {now_str}  ",
        f"**New subscribers this week:** {total_subs:,}",
        "",
        "---",
        "",
        f"## Long-form Videos ({len(long_rows)})",
        "",
    ]
    lines += make_table(long_rows) if long_rows else ["_No long-form activity this week._"]

    lines += [
        "",
        "---",
        "",
        f"## Shorts ({len(shorts_rows)})",
        "",
    ]
    lines += make_table(shorts_rows) if shorts_rows else ["_No Shorts activity this week._"]

    so_what = build_so_what(long_rows, shorts_rows, total_subs)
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
    start_date = end_date - timedelta(days=7)

    print(f"Fetching data for {start_date} → {end_date} ...")

    raw_long = fetch_video_stats(yt_analytics, start_date, end_date, "videoOnDemand")
    raw_shorts = fetch_video_stats(yt_analytics, start_date, end_date, "shorts")
    total_subs = fetch_total_subscribers(yt_analytics, start_date, end_date)

    # Resolve video titles from Data API (one batch for all IDs)
    all_ids = [r[0] for r in raw_long] + [r[0] for r in raw_shorts]
    titles = fetch_video_titles(youtube, all_ids) if all_ids else {}

    long_rows = build_rows(raw_long, titles)
    shorts_rows = build_rows(raw_shorts, titles)

    if not long_rows and not shorts_rows:
        print("No video activity found in the last 7 days. Report not written.")
        return

    write_report(long_rows, shorts_rows, total_subs, start_date, end_date)
    print(f"Done! Saved to {OUTPUT_FILE} ({len(long_rows)} long-form, {len(shorts_rows)} Shorts).")


if __name__ == "__main__":
    main()
