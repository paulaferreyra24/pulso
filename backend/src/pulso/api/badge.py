"""SVG uptime badge in the familiar two-part style (US-08). Pure string building."""

from html import escape

_COLORS = {"good": "#16a34a", "warn": "#d97706", "bad": "#dc2626", "none": "#9ca3af"}


def _tone(value: str) -> str:
    try:
        v = float(value)
    except ValueError:
        return "none"
    if v >= 99.9:
        return "good"
    return "warn" if v >= 95 else "bad"


def _width(text: str) -> int:
    # Approximate Verdana 11px widths: good enough for short labels, no font metrics needed.
    return 10 + int(sum(7.0 if c.isupper() or c in "%mw" else 6.2 for c in text))


def uptime_badge(value: str, label: str = "uptime 30d") -> str:
    text = f"{value}%" if value != "—" else "no data"
    lw, vw = _width(label), _width(text)
    color = _COLORS[_tone(value)]
    label, text = escape(label), escape(text)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{lw + vw}" height="20" '
        f'role="img" aria-label="{label}: {text}">'
        f"<title>{label}: {text}</title>"
        f'<clipPath id="r"><rect width="{lw + vw}" height="20" rx="3"/></clipPath>'
        f'<g clip-path="url(#r)"><rect width="{lw}" height="20" fill="#555"/>'
        f'<rect x="{lw}" width="{vw}" height="20" fill="{color}"/></g>'
        '<g fill="#fff" text-anchor="middle" font-family="Verdana,DejaVu Sans,sans-serif" '
        'font-size="11">'
        f'<text x="{lw / 2}" y="14">{label}</text>'
        f'<text x="{lw + vw / 2}" y="14">{text}</text></g></svg>'
    )
