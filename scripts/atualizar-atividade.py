"""Render a year of aggregated GitHub profile contributions."""

import argparse
import calendar
from datetime import date
from html.parser import HTMLParser
from math import ceil, cos, degrees, pi, sin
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
    "#54DCCC", "#7DE7CB", "#54B6DC", "#78D2EA",
    "#649BE9", "#8CBDFC", "#777FDF", "#A092F4",
    "#BFB0F9", "#77E4F0", "#60B9EE", "#9E8DF5",
)
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
CHART_SIZE = (700, 732)
CHART_FONT = ASSETS / "fonts" / "chart-bold.ttf"
CHART_INK = "#FFFFFF"
SEGMENT_INK = "#081827"


def polar(center, radius, angle):
    return center[0] + radius * cos(angle), center[1] + radius * sin(angle)


def arc_points(center, radius, start, end):
    steps = max(2, ceil(abs(end - start) * 100))
    return [polar(center, radius, start + (end - start) * step / steps) for step in range(steps + 1)]


def quadratic(start, corner, end):
    return [
        tuple((1 - t) ** 2 * a + 2 * (1 - t) * t * b + t ** 2 * c for a, b, c in zip(start, corner, end))
        for t in (0.2, 0.4, 0.6, 0.8, 1)
    ]


def draw_segment(draw, center, inner, outer, start, end, color):
    roundness = min(19, (end - start) * inner * 0.24)
    outside = arc_points(center, outer, start + roundness / outer, end - roundness / outer)
    inside = arc_points(center, inner, end - roundness / inner, start + roundness / inner)
    outer_end, inner_end = polar(center, outer - roundness, end), polar(center, inner + roundness, end)
    inner_start, outer_start = polar(center, inner + roundness, start), polar(center, outer - roundness, start)
    points = outside + quadratic(outside[-1], polar(center, outer, end), outer_end)
    points += [inner_end] + quadratic(inner_end, polar(center, inner, end), inside[0])
    points += inside[1:] + quadratic(inside[-1], polar(center, inner, start), inner_start)
    points += [outer_start] + quadratic(outer_start, polar(center, outer, start), outside[0])
    draw.polygon([(x * 2, y * 2) for x, y in points], fill=color)


def label_segment(image, center, inner, outer, start, end, month, count):
    angle = (start + end) / 2
    radius = (inner + outer) / 2
    capacity = 2 * (radius - 23) * sin((end - start) / 2) - 7
    if capacity < 23:
        return

    # Both lines are constrained by the same slice and stay upright around the ring.
    def fit_label(value, size):
        font = ImageFont.truetype(CHART_FONT, size)
        if font.getlength(value) > capacity * 2:
            font = ImageFont.truetype(CHART_FONT, int(size * capacity * 2 / font.getlength(value)))
        return font

    label_font = fit_label(month, 60)
    number = f"{count:,}"
    number_font = fit_label(number, 64)

    stamp = Image.new("RGBA", (224, 168))
    text = ImageDraw.Draw(stamp)
    text.text((112, 58), month, font=label_font, fill=SEGMENT_INK, anchor="mm")
    text.text((112, 118), number, font=number_font, fill=SEGMENT_INK, anchor="mm")
    clockwise = (degrees(angle) + 180) % 180 - 90
    stamp = stamp.rotate(-clockwise, resample=Image.Resampling.BICUBIC, expand=True)
    x, y = polar(center, radius, angle)
    image.alpha_composite(stamp, (round(x * 2 - stamp.width / 2), round(y * 2 - stamp.height / 2)))


def render_chart(counts, year, reveal=1):
    image = Image.new("RGBA", tuple(2 * value for value in CHART_SIZE))
    draw = ImageDraw.Draw(image)
    center = (350, 397)
    inner, outer = 179, 317
    total = sum(counts)
    title_font = ImageFont.truetype(CHART_FONT, 112)
    total_font = ImageFont.truetype(CHART_FONT, 200 if len(f"{total:,}") <= 5 else 148)
    caption_font = ImageFont.truetype(CHART_FONT, 54)

    angle = -pi / 2
    reveal_end = angle + 2 * pi * reveal
    if total:
        for month, count, color in zip(MONTHS, counts, COLORS):
            if count:
                sweep = 2 * pi * count / total
                gap = min(0.030, sweep * 0.18) if count < total else 0
                start, end = angle + gap / 2, angle + sweep - gap / 2
                visible_end = min(reveal_end, end)
                if visible_end - start > 0.003:
                    draw_segment(draw, center, inner, outer, start, visible_end, color)
                    if visible_end == end:
                        label_segment(image, center, inner, outer, start, end, month, count)
                angle += sweep
    else:
        x, y = center
        bbox = tuple(value * 2 for value in (x - outer, y - outer, x + outer, y + outer))
        draw.ellipse(bbox, outline="#36556D", width=(outer - inner) * 2)

    draw.text((700, 79), str(year), font=title_font, anchor="mm", fill=CHART_INK)
    draw.text((center[0] * 2, center[1] * 2 - 42), f"{total:,}", font=total_font, anchor="mm", fill=CHART_INK)
    draw.text((center[0] * 2, center[1] * 2 + 112), "Contributions", font=caption_font, anchor="mm", fill=CHART_INK)
    return image.resize(CHART_SIZE, Image.Resampling.LANCZOS)


def wide_chart(chart):
    canvas = Image.new("RGBA", (820, chart.height))
    canvas.alpha_composite(chart, ((canvas.width - chart.width) // 2, 0))
    return canvas


def render_assets(counts, year):
    name = f"contribution-chart-{year}"
    steps = 23
    frames = [
        render_chart(counts, year, reveal=1 - (1 - step / (steps - 1)) ** 2.3)
        for step in range(steps)
    ]
    options = {
        "save_all": True,
        "duration": [64] * (steps - 1) + [350],
        "loop": 1,
        "quality": 90,
        "alpha_quality": 95,
        "minimize_size": True,
        "method": 5,
    }

    frames[-1].save(ASSETS / f"{name}.webp", lossless=True, method=6)
    frames[0].save(ASSETS / f"{name}-intro.webp", append_images=frames[1:], **options)

    wide_frames = [wide_chart(frame) for frame in frames]
    wide_frames[-1].save(ASSETS / f"{name}-wide.webp", lossless=True, method=6)
    wide_frames[0].save(ASSETS / f"{name}-wide-intro.webp", append_images=wide_frames[1:], **options)


if __name__ == "__main__":
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument("username", help="GitHub username")
    arguments.add_argument("year", type=int, help="Calendar year")
    options = arguments.parse_args()
    counts = load_year(options.username, options.year)
    render_assets(counts, options.year)
    print(f"{options.year}: {sum(counts):,} contributions", counts)
