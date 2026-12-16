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


COLORS = (
    "#51D8C8", "#6BEBCB", "#2899BF", "#65C8E6",
    "#4288DC", "#92BFFF", "#5B63C8", "#8C83DE",
    "#B6A7F3", "#7BE5E6", "#4EB4E7", "#9085F4",
)
CHART_SIZE = (700, 608)
ART_HEIGHT = 403
INK = "#E8F7FF"
MUTED = "#ABC7D6"
SURFACE = "#0D1B26"


def render_chart(counts, year):
    # Work at double resolution so the ring and its lettering stay sharp on mobile.
    image = Image.new("RGBA", (1400, 1216), SURFACE)
    draw = ImageDraw.Draw(image)

    def text(x, y, label, size, fill=INK, anchor="lm"):
        draw.text(
            (x * 2, y * 2), label, font=ImageFont.load_default(size=size * 2),
            fill=fill, anchor=anchor,
        )

    text(37, 44, f"{year} Contributions", 36)
    draw.line((74, 150, 1326, 150), fill="#254555", width=2)

    total = sum(counts)
    center_x, center_y = 350, 244
    ring = tuple(n * 2 for n in (198, 92, 502, 396))
    draw.ellipse(ring, outline="#193847", width=50)
    angle = -90.0
    for count, color in zip(counts, COLORS):
        if count:
            sweep = 360 * count / total
            gap = min(1.5, sweep * 0.18) if count < total else 0
            draw.arc(ring, angle + gap / 2, angle + sweep - gap / 2, color, width=50)
            angle += sweep

    total_text = f"{total:,}"
    text(center_x, center_y - 13, total_text, 72 if len(total_text) <= 5 else 59, anchor="mm")
    text(center_x, center_y + 45, "total", 31, MUTED, anchor="mm")

    draw.line((74, 844, 1326, 844), fill="#254555", width=2)
    for index, (count, color) in enumerate(zip(counts, COLORS)):
        row, column = divmod(index, 3)
        x = 39 + column * 214
        y = 456 + row * 44
        draw.ellipse(((x - 2) * 2, (y - 6) * 2, (x + 10) * 2, (y + 6) * 2), fill=color)
        text(x + 23, y, calendar.month_abbr[index + 1], 32, MUTED)
        text(x + 186, y, f"{count:,}", 34, anchor="rm")

    return image.resize(CHART_SIZE, Image.Resampling.LANCZOS)


def render_assets(counts, year):
    chart = render_chart(counts, year)
    chart.save(ASSETS / f"contribution-ring-{year}.webp", lossless=True, method=6)

    # A single floated image keeps the artwork and chart together without custom CSS in the README.
    def panel(art):
        canvas = Image.new("RGBA", (CHART_SIZE[0], ART_HEIGHT + CHART_SIZE[1]))
        # Remove only the transparent perimeter and keep identical framing for every frame.
        artwork = art.convert("RGBA").crop(art_bounds)
        artwork.thumbnail((386, ART_HEIGHT - 16), Image.Resampling.LANCZOS)
        canvas.alpha_composite(artwork, ((canvas.width - artwork.width) // 2, (ART_HEIGHT - artwork.height) // 2))
        canvas.alpha_composite(chart, (0, ART_HEIGHT))
        return canvas

    with Image.open(ASSETS / "signal-grid.gif") as gif:
        # Use the same fixed crop for all frames to avoid jumps around the animated details.
        art_bounds = (45, 84, 515, 715)
        frames, durations = [], []
        for index in range(gif.n_frames):
            gif.seek(index)
            frames.append(panel(gif))
            durations.append(gif.info["duration"])
        frames[0].save(ASSETS / f"contribution-panel-still-{year}.webp", lossless=True, method=6)
        frames[0].save(
            ASSETS / f"contribution-panel-{year}.webp", save_all=True, append_images=frames[1:],
            duration=durations, loop=1, quality=87, alpha_quality=95, minimize_size=True, method=5,
        )


if __name__ == "__main__":
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument("username", help="GitHub username")
    arguments.add_argument("year", type=int, help="Calendar year")
    options = arguments.parse_args()
    counts = load_year(options.username, options.year)
    render_assets(counts, options.year)
    print(f"{options.year}: {sum(counts):,} contributions", counts)
