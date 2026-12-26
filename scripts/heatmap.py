"""Draw a rolling GitHub-style calendar with an accessible text summary."""
from collections import Counter
from datetime import timedelta


def count(number, singular):
    return f"{number:,} {singular}" + ("" if number == 1 else "s")


def calendar(events, start, end):
    visible = [event for event in events if start <= event.day <= end]
    days = Counter(e.day for e in visible)
    kinds = Counter(e.kind for e in visible)
    summary = "   ·   ".join(count(kinds[key], label) for key, label in
                             [("commit", "commit"), ("pull", "pull request"), ("issues", "issue")])
    dates = f"{start:%b %d, %Y} – {end:%b %d, %Y}"
    title = count(len(visible), "contribution")
    sunday = start - timedelta(days=(start.weekday() + 1) % 7)
    columns = (end - sunday).days // 7 + 1
    pitch = 809 / columns
    chart = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="900" height="240" viewBox="0 0 900 240" role="img" aria-labelledby="title desc">
<title id="title">{title} · {dates}</title>
<desc id="desc">{summary}. Each square represents one day in UTC.</desc>
<style>
text {{font: 13px -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif;fill:#506172}}
.head {{font-size:20px;font-weight:600;fill:#182c39}}
.stats {{font-size:14px;fill:#324e5e}}
.bg {{fill:#ffffff;stroke:#d8e1e8}}
.d0 {{fill:#e9eff2}} .d1 {{fill:#6acfb5}} .d2 {{fill:#20a68a}} .d3 {{fill:#0d7969}} .d4 {{fill:#075047}}
@media (prefers-color-scheme: dark) {{
 text {{fill:#a4b6c3}} .head {{fill:#f0f6fc}} .stats {{fill:#c7d7e0}}
 .bg {{fill:#0d1117;stroke:#303943}}
 .d0 {{fill:#202b35}} .d1 {{fill:#126d5f}} .d2 {{fill:#14977d}} .d3 {{fill:#39c9a5}} .d4 {{fill:#89efd0}}
}}
</style>
<rect class="bg" x="0.5" y="0.5" width="899" height="239" rx="12"/>
<text class="head" x="24" y="35">{title}</text>
<text x="876" y="34" text-anchor="end">{dates}</text>"""]
    for row, label in [(1, "Mon"), (3, "Wed"), (5, "Fri")]:
        chart.append(f'<text x="24" y="{83 + row * 15}">{label}</text>')
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        column, row = divmod((day - sunday).days, 7)
        x = 69 + column * pitch
        if day.day == 1 and column < columns - 1:
            chart.append(f'<text x="{x:.1f}" y="60">{day:%b}</text>')
        value = days[day]
        level = min(value, 4)
        chart.append(f'<rect class="d{level}" x="{x:.1f}" y="{72 + row * 15}" width="12.5" '
                     f'height="12.5" rx="2.6"><title>{day} · {count(value, "contribution")}</title></rect>')
    chart.append(f'<text class="stats" x="24" y="214" xml:space="preserve">{summary}</text>')
    chart.append('<text x="731" y="214" text-anchor="end">Less</text>')
    for index in range(5):
        chart.append(f'<rect class="d{index}" x="{741 + 18 * index}" y="203" width="13" height="13" rx="2.6"/>')
    chart.append('<text x="838" y="214">More</text>')
    chart.append('</svg>')
    return "\n".join(chart) + "\n"
