"""Render a year of aggregated GitHub profile contributions."""

import argparse
import calendar
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFont


ASSETS = Path(__file__).resolve().parent.parent / "assets"
COUNT = re.compile(r"^(No|[\d,]+) contributions? on ")
TOTAL = re.compile(r"([\d,]+)\s+contributions?\s+in\s+(\d{4})")


class ContributionCalendar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.dates = {}
        self.counts = {}
        self.heading = ""
        self.read_heading = False
        self.tooltip = None
        self.label = ""

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "td" and attrs.get("data-date") and attrs.get("id"):
            self.dates[attrs["id"]] = date.fromisoformat(attrs["data-date"])
        elif tag == "tool-tip" and attrs.get("for", "").startswith("contribution-day-"):
            self.tooltip = attrs["for"]
            self.label = ""
        elif tag == "h2" and attrs.get("id") == "js-contribution-activity-description":
            self.read_heading = True

    def handle_endtag(self, tag):
        if tag == "tool-tip" and self.tooltip:
            if match := COUNT.match(self.label.strip()):
                value = match[1]
                self.counts[self.tooltip] = 0 if value == "No" else int(value.replace(",", ""))
            self.tooltip = None
        elif tag == "h2":
            self.read_heading = False

    def handle_data(self, text):
        if self.tooltip:
            self.label += text
        if self.read_heading:
            self.heading += text


def load_year(username, year):
    params = urlencode({"from": f"{year}-01-01", "to": f"{year}-12-31"})
    url = f"https://github.com/users/{quote(username, safe='')}/contributions?{params}"
    request = Request(url, headers={"User-Agent": "github-profile-contribution-chart", "Accept-Language": "en"})
    with urlopen(request, timeout=20) as response:
        parser = ContributionCalendar()
        parser.feed(response.read().decode("utf-8"))
        parser.close()

    monthly = [0] * 12
    reported = TOTAL.search(parser.heading)
    if not reported or int(reported[2]) != year:
        raise ValueError("The profile calendar did not report the requested year.")
    days = {day: parser.counts[entry] for entry, day in parser.dates.items() if day.year == year}
    if len(days) != 365 + calendar.isleap(year):
        raise ValueError("The profile calendar did not include every day of the year.")
    for day, count in days.items():
        monthly[day.month - 1] += count
    if sum(monthly) != int(reported[1].replace(",", "")):
        raise ValueError("Daily counts do not match the total reported by GitHub.")
    return monthly


def render_chart(counts, year):
    image = Image.new("RGB", (820, 690), "#0B1923")
    draw = ImageDraw.Draw(image)
    number_font = ImageFont.load_default(size=64)
    label_font = ImageFont.load_default(size=33)
    value_font = ImageFont.load_default(size=35)

    total = f"{sum(counts):,}"
    draw.text((42, 57), total, font=number_font, fill="#E5FBFF", anchor="lm")
    label_x = 61 + int(draw.textlength(total, font=number_font))
    draw.text((label_x, 61), "total contributions", font=label_font, fill="#ABCFD9", anchor="lm")
    draw.line((42, 107, 778, 107), fill="#274655", width=2)

    highest = max(1, max(counts))
    for month, value in enumerate(counts, 1):
        y = 144 + (month - 1) * 45
        left, right = 162, 650
        draw.text((42, y), calendar.month_abbr[month], font=label_font, fill="#C8E0EB", anchor="lm")
        draw.rounded_rectangle((left, y - 8, right, y + 8), radius=8, fill="#193343")
        if value:
            bar = max(1, round((right - left) * value / highest))
            draw.rounded_rectangle(
                (left, y - 8, left + bar, y + 8), radius=min(8, bar // 2),
                fill="#6DE8DB" if value == highest else "#66ACFF",
            )
        ink = "#D9F1FC" if value else "#A5BCC9"
        draw.text((778, y), f"{value:,}", font=value_font, fill=ink, anchor="rm")

    ASSETS.mkdir(parents=True, exist_ok=True)
    image.save(ASSETS / f"contribution-totals-{year}.webp", lossless=True, method=6)


if __name__ == "__main__":
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument("username", help="GitHub username")
    arguments.add_argument("year", type=int, help="Calendar year")
    options = arguments.parse_args()
    counts = load_year(options.username, options.year)
    render_chart(counts, options.year)
    print(f"{options.year}: {sum(counts):,} contributions", counts)
