"""Render the last six months of publicly searchable GitHub commits."""

import argparse
import calendar
from datetime import date, datetime
from json import load
from os import environ
from pathlib import Path
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
OUTPUT = Path(__file__).resolve().parent.parent / "assets" / "commits-en.webp"


def month_ranges(today):
    current = today.year * 12 + today.month - 1
    for month_index in range(current - 5, current + 1):
        year, month = divmod(month_index, 12)
        month += 1
        first = date(year, month, 1)
        last = min(today, date(year, month, calendar.monthrange(year, month)[1]))
        yield first, last


def count_commits(username, first, last):
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2026-03-10",
        "User-Agent": "github-profile-commit-chart",
    }
    if token := environ.get("GH_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"

    query = f"author:{username} author-date:{first}..{last} is:public"
    for attempt in range(3):
        params = urlencode({
            "q": query,
            "per_page": 1 + attempt,
            "sort": "author-date",
            "order": "asc" if attempt % 2 == 0 else "desc",
        })
        request = Request(f"https://api.github.com/search/commits?{params}", headers=headers)
        try:
            with urlopen(request, timeout=15) as response:
                payload = load(response)
        except HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
            sleep(int(error.headers.get("Retry-After", 2 ** attempt)))
            continue
        except URLError:
            if attempt == 2:
                raise
            sleep(2 ** attempt)
            continue
        if not payload["incomplete_results"]:
            return payload["total_count"]
        sleep(2 ** attempt)
    raise RuntimeError(f"GitHub returned incomplete results for {first:%Y-%m}")


def render_chart(counts, today):
    image = Image.new("RGB", (1060, 608), "#0B1923")
    draw = ImageDraw.Draw(image)
    title_font = ImageFont.load_default(size=52)
    label_font = ImageFont.load_default(size=37)
    number_font = ImageFont.load_default(size=41)

    first, last = counts[0][0], counts[-1][0]
    period = f"{MONTHS[first.month - 1]} {first.year} to {MONTHS[last.month - 1]} {last.year}"
    draw.text((55, 65), period, font=title_font, fill="#E2FBFF", anchor="lm")
    draw.line((56, 112, 1003, 112), fill="#244252", width=2)
    highest = max(1, max(count for _, count in counts))

    for index, (month, count) in enumerate(counts):
        y = 158 + index * 72
        label = MONTHS[month.month - 1]
        if month == today.replace(day=1):
            label += "*"
        draw.text((56, y), label, font=label_font, fill="#CBDFEB", anchor="lm")
        left, right = 228, 858
        draw.rounded_rectangle((left, y - 13, right, y + 13), radius=13, fill="#173342")
        if count:
            bar = round((right - left) * count / highest)
            draw.rounded_rectangle(
                (left, y - 13, left + max(1, bar), y + 13),
                radius=min(13, bar // 2),
                fill="#69E6DD" if index == len(counts) - 1 else "#6AACFF",
            )
        value = f"{count:,}".replace(",", ".")
        draw.text((1003, y), value, font=number_font, fill="#E2FBFF", anchor="rm")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(OUTPUT, lossless=True, method=6)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username", help="GitHub username")
    parser.add_argument("--date", type=date.fromisoformat, help="Last day included (ISO date)")
    args = parser.parse_args()
    today = args.date or datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    counts = [
        (first, count_commits(args.username, first, last))
        for first, last in month_ranges(today)
    ]
    render_chart(counts, today)
    print("Commits:", ", ".join(f"{month:%Y-%m}: {count}" for month, count in counts))


if __name__ == "__main__":
    main()
