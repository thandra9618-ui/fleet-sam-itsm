"""Tiny server-side SVG charts (no JS dependency, renders in any browser and in a static export)."""
from html import escape


def _nice_max(v: float) -> float:
    if v <= 0:
        return 1
    import math
    e = 10 ** math.floor(math.log10(v))
    for m in (1, 2, 2.5, 5, 10):
        if v <= m * e:
            return m * e
    return 10 * e


def _fmt(v: float) -> str:
    if abs(v) >= 1e6:
        return f"{v / 1e6:.1f}m"
    if abs(v) >= 1e4:
        return f"{v / 1e3:.0f}k"
    if abs(v) >= 100:
        return f"{v:,.0f}"
    return f"{v:g}" if v == int(v) else f"{v:.1f}"


def line(labels, series, title="", width=640, height=240, ref=None, y_label=""):
    """series: [(name, values, css_var[, markers])], ref: (value, label) dashed reference line.
    One series: labelled at its end. Several: legend row on top (end labels would collide)."""
    series = [s if len(s) == 4 else (*s, True) for s in series]
    multi = len(series) > 1
    pad_l, pad_r, pad_t, pad_b = 48, 80, 34 if multi else 16, 28
    w, h = width - pad_l - pad_r, height - pad_t - pad_b
    vals = [v for _, s, _, _ in series for v in s if v is not None] + ([ref[0]] if ref else [])
    lo = 0 if min(vals) >= 0 and min(vals) < 0.5 * max(vals) else min(vals) * 0.95
    if lo == 0:
        hi = _nice_max(max(vals) * 1.05)
    else:                                     # zoomed axis: snap to a round step so ticks read cleanly
        import math
        st = _nice_max((max(vals) - lo) / 3.5)
        lo = math.floor(min(vals) / st) * st
        hi = lo + 4 * st
        while hi < max(vals):
            hi += st
    x = lambda i: pad_l + (w * i / max(len(labels) - 1, 1))
    y = lambda v: pad_t + h - (v - lo) / (hi - lo) * h
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}" class="chart">']
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        out.append(f'<line x1="{pad_l}" x2="{pad_l + w}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grid"/>'
                   f'<text x="{pad_l - 6}" y="{y(v) + 4:.1f}" class="tick" text-anchor="end">{_fmt(v)}</text>')
    step = max(1, -(-len(labels) // (7 if width < 800 else 12)))
    for i, lab in enumerate(labels):
        if i % step == 0 or i == len(labels) - 1:
            out.append(f'<text x="{x(i):.1f}" y="{height - 8}" class="tick" text-anchor="middle">{escape(str(lab))}</text>')
    if ref:
        out.append(f'<line x1="{pad_l}" x2="{pad_l + w}" y1="{y(ref[0]):.1f}" y2="{y(ref[0]):.1f}" class="ref"/>'
                   f'<text x="{pad_l + w + 6}" y="{y(ref[0]) + 4:.1f}" class="lab">{escape(ref[1])}</text>')
    if multi:
        lx = pad_l
        for name, _, var, mk in series:
            out.append(f'<line x1="{lx}" x2="{lx + 18}" y1="12" y2="12" stroke="var({var})" stroke-width="2"/>'
                       + (f'<circle cx="{lx + 9}" cy="12" r="4" fill="var({var})"/>' if mk else "")
                       + f'<text x="{lx + 24}" y="16" class="lab">{escape(name)}</text>')
            lx += 40 + 7 * len(name)
    for name, s, var, mk in series:
        pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(s) if v is not None)
        out.append(f'<polyline points="{pts}" fill="none" stroke="var({var})" stroke-width="2" stroke-linejoin="round"/>')
        for i, v in enumerate(s):
            if v is not None and mk:
                out.append(f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="5" fill="var({var})" stroke="var(--surface)" stroke-width="2">'
                           f'<title>{escape(name)} · {escape(str(labels[i]))}: {_fmt(v)}</title></circle>')
        last = max(i for i, v in enumerate(s) if v is not None)
        if not multi:
            out.append(f'<text x="{x(last) + 8:.1f}" y="{y(s[last]) + 4:.1f}" class="lab">{escape(name)}</text>')
    out.append("</svg>")
    return "".join(out)


def hbar(items, title="", width=520, value_fmt=_fmt, var="--s1"):
    """items: [(label, value)] horizontal bars, sorted by caller."""
    row, pad_l, pad_r = 26, 170, 70
    height = row * len(items) + 10
    mx = _nice_max(max(v for _, v in items) or 1)
    w = width - pad_l - pad_r
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}" class="chart">']
    for k, (lab, v) in enumerate(items):
        yy = 5 + k * row
        bw = max(w * v / mx, 1)
        out.append(f'<text x="{pad_l - 8}" y="{yy + 15}" class="tick" text-anchor="end">{escape(lab)}</text>'
                   f'<rect x="{pad_l}" y="{yy + 4}" width="{bw:.1f}" height="{row - 10}" rx="4" fill="var({var})">'
                   f'<title>{escape(lab)}: {value_fmt(v)}</title></rect>'
                   f'<text x="{pad_l + bw + 6:.1f}" y="{yy + 15}" class="lab">{value_fmt(v)}</text>')
    out.append("</svg>")
    return "".join(out)
