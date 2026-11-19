"""
Generate the three introduction figures for the README:

  reports/figures/overview_fixed_vs_forecast.svg   (Overview)
  reports/figures/problem_week_to_week.svg         (Problem)
  reports/figures/data_overview.svg                (Data)

All values are synthetic and hard-coded below, so the figures contain no real
records and regenerate identically on any machine:

  python src/make_intro_figures.py
"""
import os
from statistics import mean

OUT = os.path.join(os.path.dirname(__file__), "..", "reports", "figures")

FONT = "Helvetica, Arial, sans-serif"
INK, MUTED, GRID, CARD_EDGE = "#111827", "#4b5563", "#e5e7eb", "#d1d5db"
BLUE, PURPLE, TEAL, RED = "#2563eb", "#7c3aed", "#0f766e", "#dc2626"
W, H = 800, 500
FOOT = "Synthetic illustration only \u2014 not client data, payroll or model results"


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def text(x, y, s, size=16, fill=INK, weight="normal", anchor="start", italic=False):
    st = ' font-style="italic"' if italic else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{size}" fill="{fill}" '
            f'font-weight="{weight}" text-anchor="{anchor}"{st}>{esc(s)}</text>')


def card(title, subtitle, desc, body, foot=FOOT):
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-labelledby="t d">
<title id="t">{esc(title)}</title>
<desc id="d">{esc(desc)}</desc>
<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="14" fill="#ffffff" stroke="{CARD_EDGE}"/>
{text(32, 46, title, 23, INK, "bold")}
{text(32, 72, subtitle, 15, MUTED)}
{body}
{text(W/2, H-16, foot, 13, MUTED, anchor="middle")}
</svg>
'''


# ---------------------------------------------------------------------------
# Figure 1 - Overview: a forecast-based schedule follows demand, a fixed one does not
# ---------------------------------------------------------------------------
def overview():
    labels = ["2:00", "2:30", "3:00", "3:30", "4:00", "4:30", "5:00", "5:30", "6:00", "6:30", "7:00", "7:30"]
    need = [2, 3, 3, 4, 5, 6, 7, 7, 6, 5, 4, 3]          # trainers needed (synthetic)
    plan = [2, 3, 3, 4, 5, 6, 7, 7, 6, 6, 4, 3]          # forecast-based schedule (synthetic)
    fixed = 5                                            # one flat staffing level all day
    x0, x1, y0, y1, ymax = 70, 560, 398, 110, 8
    n = len(need)
    bw = (x1 - x0) / n
    yv = lambda v: y0 - (y0 - y1) * v / ymax
    parts = []
    for v in range(0, ymax + 1, 2):
        parts.append(f'<line x1="{x0}" x2="{x1}" y1="{yv(v):.1f}" y2="{yv(v):.1f}" stroke="{GRID}"/>')
        parts.append(text(x0 - 10, yv(v) + 5, str(v), 14, MUTED, anchor="end"))
    for i, v in enumerate(need):
        x = x0 + i * bw
        parts.append(f'<rect x="{x+5:.1f}" y="{yv(v):.1f}" width="{bw-10:.1f}" height="{y0-yv(v):.1f}" rx="3" fill="{BLUE}" fill-opacity="0.22"/>')
        if v > fixed:   # short under the fixed schedule
            parts.append(f'<rect x="{x+5:.1f}" y="{yv(v):.1f}" width="{bw-10:.1f}" height="{yv(fixed)-yv(v):.1f}" rx="3" fill="{RED}" fill-opacity="0.55"/>')
        if i % 2 == 0:
            parts.append(text(x + bw / 2, y0 + 22, labels[i], 14, MUTED, anchor="middle"))
    parts.append(text((x0 + x1) / 2, y0 + 46, "Time of day (PM)", 15, MUTED, anchor="middle"))
    parts.append(f'<text x="24" y="{(y0+y1)/2:.0f}" font-family="{FONT}" font-size="15" fill="{MUTED}" '
                 f'text-anchor="middle" transform="rotate(-90 24 {(y0+y1)/2:.0f})">Trainers</text>')
    # fixed schedule
    parts.append(f'<line x1="{x0}" x2="{x1}" y1="{yv(fixed):.1f}" y2="{yv(fixed):.1f}" stroke="{PURPLE}" stroke-width="3" stroke-dasharray="9 6"/>')
    # forecast-based schedule, stepped
    d = []
    for i, v in enumerate(plan):
        xa, xb = x0 + i * bw, x0 + (i + 1) * bw
        d.append(("M" if i == 0 else "L") + f"{xa:.1f},{yv(v):.1f} L{xb:.1f},{yv(v):.1f}")
    parts.append(f'<path d="{" ".join(d)}" fill="none" stroke="{TEAL}" stroke-width="3.5" stroke-linejoin="round"/>')
    # legend / takeaway panel
    fx_h, pl_h = fixed * n / 2, sum(plan) / 2
    short_fixed = sum(1 for v in need if v > fixed)
    lx = 590
    parts.append(f'<rect x="{lx+2}" y="122" width="22" height="14" rx="3" fill="{BLUE}" fill-opacity="0.22"/>')
    parts.append(text(lx + 32, 135, "Trainers needed", 15))
    parts.append(f'<line x1="{lx}" x2="{lx+26}" y1="178" y2="178" stroke="{PURPLE}" stroke-width="3" stroke-dasharray="9 6"/>')
    parts.append(text(lx + 32, 183, "Fixed schedule", 15, PURPLE, "bold"))
    parts.append(text(lx + 32, 204, f"{fx_h:g} trainer-hours", 14, MUTED))
    parts.append(text(lx + 32, 223, f"short in {short_fixed} periods", 14, RED))
    parts.append(f'<line x1="{lx}" x2="{lx+26}" y1="268" y2="268" stroke="{TEAL}" stroke-width="3.5"/>')
    parts.append(text(lx + 32, 273, "Forecast-based", 15, TEAL, "bold"))
    parts.append(text(lx + 32, 294, f"{pl_h:g} trainer-hours", 14, MUTED))
    parts.append(text(lx + 32, 313, "short in none", 14, TEAL))
    parts.append(f'<rect x="{lx+2}" y="350" width="22" height="14" rx="3" fill="{RED}" fill-opacity="0.55"/>')
    parts.append(text(lx + 32, 362, "Shortfall under", 14, MUTED))
    parts.append(text(lx + 32, 380, "the fixed schedule", 14, MUTED))
    desc = (f"Bar chart of trainers needed in each half-hour of one example afternoon, rising from 2 to a peak of 7 "
            f"around 5 PM and falling to 3. A flat fixed schedule of {fixed} trainers is short in {short_fixed} peak periods "
            f"and over-staffed in the quiet ones, using {fx_h:g} trainer-hours. A forecast-based schedule follows the bars, "
            f"covers every period, and uses {pl_h:g} trainer-hours.")
    return card("A forecast-based schedule follows demand; a fixed one does not",
                "Trainers needed in each half-hour of one example afternoon", desc, "\n".join(parts))


# ---------------------------------------------------------------------------
# Figure 2 - Problem: the same half-hour varies a lot from week to week
# ---------------------------------------------------------------------------
def pct90(xs):
    s = sorted(xs)
    k = 0.9 * (len(s) - 1)
    lo = int(k)
    return s[lo] + (s[min(lo + 1, len(s) - 1)] - s[lo]) * (k - lo)


def problem():
    groups = [("2:00 PM", [6, 8, 10, 7, 9, 5, 8, 12, 7, 9, 6, 8]),
              ("4:00 PM", [14, 18, 11, 16, 22, 15, 13, 17, 19, 12, 21, 15]),
              ("5:30 PM", [24, 31, 27, 20, 34, 26, 23, 30, 28, 22, 35, 27]),
              ("7:30 PM", [10, 14, 8, 12, 17, 11, 13, 9, 15, 12, 10, 11])]
    x0, x1, y0, y1, ymax = 70, 560, 398, 110, 40
    gw = (x1 - x0) / len(groups)
    yv = lambda v: y0 - (y0 - y1) * v / ymax
    jit = [-30, 18, -12, 28, -24, 6, -4, 24, -20, 12, -32, 32]
    parts = []
    for v in range(0, ymax + 1, 10):
        parts.append(f'<line x1="{x0}" x2="{x1}" y1="{yv(v):.1f}" y2="{yv(v):.1f}" stroke="{GRID}"/>')
        parts.append(text(x0 - 10, yv(v) + 5, str(v), 14, MUTED, anchor="end"))
    for gi, (lab, vals) in enumerate(groups):
        cx = x0 + gw * (gi + 0.5)
        for j, v in enumerate(vals):
            parts.append(f'<circle cx="{cx + jit[j]:.1f}" cy="{yv(v):.1f}" r="6" fill="{BLUE}" fill-opacity="0.55"/>')
        m, p = mean(vals), pct90(vals)
        parts.append(f'<line x1="{cx-46:.1f}" x2="{cx+46:.1f}" y1="{yv(m):.1f}" y2="{yv(m):.1f}" stroke="{MUTED}" stroke-width="3"/>')
        parts.append(f'<line x1="{cx-46:.1f}" x2="{cx+46:.1f}" y1="{yv(p):.1f}" y2="{yv(p):.1f}" stroke="{TEAL}" stroke-width="3.5"/>')
        parts.append(text(cx, y0 + 22, lab, 15, INK, anchor="middle"))
    parts.append(text((x0 + x1) / 2, y0 + 46, "Same time slot, 12 example weeks", 15, MUTED, anchor="middle"))
    parts.append(f'<text x="24" y="{(y0+y1)/2:.0f}" font-family="{FONT}" font-size="15" fill="{MUTED}" '
                 f'text-anchor="middle" transform="rotate(-90 24 {(y0+y1)/2:.0f})">Athletes booked</text>')
    lx = 590
    parts.append(f'<circle cx="{lx+12}" cy="130" r="6" fill="{BLUE}" fill-opacity="0.55"/>')
    parts.append(text(lx + 32, 135, "One week", 15))
    parts.append(f'<line x1="{lx}" x2="{lx+26}" y1="178" y2="178" stroke="{MUTED}" stroke-width="3"/>')
    parts.append(text(lx + 32, 183, "Average", 15, INK, "bold"))
    parts.append(text(lx + 32, 204, "too few staff in", 14, MUTED))
    parts.append(text(lx + 32, 222, "about half the weeks", 14, RED))
    parts.append(f'<line x1="{lx}" x2="{lx+26}" y1="268" y2="268" stroke="{TEAL}" stroke-width="3.5"/>')
    parts.append(text(lx + 32, 273, "90th percentile", 15, TEAL, "bold"))
    parts.append(text(lx + 32, 294, "covers 10 of the 12", 14, MUTED))
    parts.append(text(lx + 32, 312, "weeks, at extra cost", 14, MUTED))
    desc = ("Dot plot of athletes booked at 2:00, 4:00, 5:30 and 7:30 PM across 12 example weeks. Each time slot "
            "spreads widely from week to week; at 5:30 PM bookings range from about 20 to 35. A grey line marks each "
            "slot's average and a teal line its 90th percentile. Staffing to the average leaves the facility short in "
            "about half the weeks; staffing to the 90th percentile covers 10 of the 12 weeks at extra cost.")
    return card("The same half-hour can look very different from week to week",
                "Athletes booked at four times of day across 12 example weeks", desc, "\n".join(parts))


# ---------------------------------------------------------------------------
# Figure 3 - Data: records arrive at different time scales and are aligned first
# ---------------------------------------------------------------------------
def box(x, y, w, h, head, lines, edge, fill="#ffffff", head_fill=INK):
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" stroke="{edge}" stroke-width="2"/>',
           text(x + 16, y + 26, head, 16, head_fill, "bold")]
    for k, ln in enumerate(lines):
        indent = 14 if ln.startswith(" ") else 0      # continuation line under a bullet
        out.append(text(x + 16 + indent, y + 47 + 19 * k, ln.strip(), 14, MUTED))
    return out


def arrow(x1, y1, x2, y2):
    return [f'<path d="M{x1},{y1:.1f} C{x1+34},{y1:.1f} {x2-34},{y2:.1f} {x2-8},{y2:.1f}" fill="none" stroke="{MUTED}" stroke-width="1.8"/>',
            f'<path d="M{x2-8},{y2-5:.1f} L{x2},{y2:.1f} L{x2-8},{y2+5:.1f} Z" fill="{MUTED}"/>']


def data():
    parts = []
    bx, bw, bh = 32, 236, 58
    fine = [("Bookings & attendance", "per session booking", 100),
            ("Staffing", "per clocked shift, with pay rate", 168)]
    monthly = [("Memberships", "monthly levels by type", 262),
               ("Finance", "monthly payroll and revenue", 330)]
    gx, gw = 326, 254
    grid = (gx, 100, gw, 126)
    mon = (gx, 262, gw, 126)
    parts += box(*grid, "30-minute planning grid",
                 ["every operating period:", "\u2022 demand (bookings)", "\u2022 staff on shift",
                  "\u2022 labor hours and cost"], TEAL, "#f0fdfa", TEAL)
    parts += box(*mon, "Kept monthly",
                 ["\u2022 membership levels, an", "   input to the forecast", "\u2022 payroll and revenue,",
                  "   used to check costs"], PURPLE, "#faf5ff", PURPLE)
    for name, sub, y in fine:
        parts += box(bx, y, bw, bh, name, [sub], BLUE)
        parts += arrow(bx + bw, y + bh / 2, gx, grid[1] + grid[3] / 2)
    for name, sub, y in monthly:
        parts += box(bx, y, bw, bh, name, [sub], BLUE)
        parts += arrow(bx + bw, y + bh / 2, gx, mon[1] + mon[3] / 2)
    ox, oy, ow, oh = 624, 170, 146, 150
    parts += box(ox, oy, ow, oh, "Used for", ["forecasting,", "scheduling, and", "checking against", "what actually", "happened"], INK, "#f9fafb", INK)
    parts += arrow(gx + gw, grid[1] + grid[3] / 2, ox, oy + 50)
    parts += arrow(gx + gw, mon[1] + mon[3] / 2, ox, oy + oh - 50)
    parts.append(f'<rect x="32" y="414" width="{W-64}" height="34" rx="8" fill="#f9fafb" stroke="{GRID}"/>')
    parts.append(text(W / 2, 436, "Real records stay off GitHub. data/sample/ holds a synthetic stand-in with the same structure.",
                      14, MUTED, anchor="middle"))
    desc = ("Diagram of the project's data, which arrives at different time scales. Bookings and attendance (one row per "
            "booking) and staffing (one row per clocked shift, with pay rate) are aligned to a 30-minute planning grid "
            "holding demand, staff on shift, and labor hours and cost for every operating period. Memberships (monthly "
            "levels by type) and finance (monthly payroll and revenue) stay monthly: membership levels are an input to "
            "the forecast and payroll and revenue are used to check costs. Both feed forecasting, scheduling, and checking "
            "schedules against what actually happened. Real records are not stored on GitHub; a synthetic sample with "
            "the same structure is provided.")
    return card("Records arrive at different time scales and are aligned first",
                "What the analysis uses, described in general terms", desc, "\n".join(parts),
                foot="Schematic only \u2014 record types are described in general terms")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for name, fn in [("overview_fixed_vs_forecast.svg", overview),
                     ("problem_week_to_week.svg", problem),
                     ("data_overview.svg", data)]:
        path = os.path.join(OUT, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(fn())
        print("wrote", os.path.normpath(path))
