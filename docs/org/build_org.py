#!/usr/bin/env python3
"""Build the analysis computing org chart from org.yaml.

Writes two files next to the YAML:
  org.html  a fixed 16:9 grid: spokespersons, coordinators, then one
            column per group with its lead on top and subgroups below
  org.md    the same data as a table, for docs, email and forms

Render the HTML to PNG with headless Chrome (see README.md).
"""
import html
import sys
from pathlib import Path

import yaml

ROLES = ("analysis", "operations")


def esc(text):
    return html.escape(str(text))


def names(people):
    return ", ".join(people)


def load(path):
    data = yaml.safe_load(Path(path).read_text())
    groups = data["groups"]
    for g in groups:
        bad = set(g["reports_to"]) - set(ROLES)
        if bad:
            sys.exit(f"{g['name']}: unknown reports_to {sorted(bad)}")
    # Operations sits above the columns it oversees, so those columns
    # must be the last ones; anything else would need crossing lines.
    ops = [i for i, g in enumerate(groups) if "operations" in g["reports_to"]]
    if ops and ops != list(range(len(groups) - len(ops), len(groups))):
        sys.exit("groups reporting to operations must be the last columns")
    return data


def connector(bars, total):
    """One row of tree lines. Each bar is a list of child spans: a
    horizontal line joins the centres of its children, and a vertical
    stub drops into each child. Separate bars are not joined."""
    cells, col = [], 1
    for spans in bars:
        for k, span in enumerate(spans):
            cls = ["stub"]
            if len(spans) > 1:
                cls.append("bar")
                if k == 0:
                    cls.append("first")
                elif k == len(spans) - 1:
                    cls.append("last")
            cells.append(f'<div class="{" ".join(cls)}" '
                         f'style="grid-column:{col}/span {span}"></div>')
            col += span
    return f'<div class="row" style="--n:{total}">{"".join(cells)}</div>'


def drop(col, span, total):
    """A vertical line from the centre of a box down to the bar below."""
    return (f'<div class="row" style="--n:{total}"><div class="stub" '
            f'style="grid-column:{col}/span {span}"></div></div>')


def build_html(d):
    groups = d["groups"]
    n = len(groups)
    n_ops = sum("operations" in g["reports_to"] for g in groups)
    n_ana = n - n_ops

    tier = []
    tier.append(f'<div class="row" style="--n:{n}"><div class="box spk" '
                f'style="grid-column:1/span {n}"><b>Spokespersons</b>'
                f'<span>{esc(names(d["spokespersons"]))}</span></div></div>')
    tier.append(drop(1, n, n))
    tier.append(connector([[n_ana, n_ops] if n_ops else [n]], n))

    coord = [f'<div class="box ac" style="grid-column:1/span {n_ana}">'
             f'<b>Analysis Coordinators</b>'
             f'<span>{esc(names(d["analysis_coordinators"]))}</span></div>']
    if n_ops:
        coord.append(f'<div class="box oc" style="grid-column:{n_ana + 1}/span {n_ops}">'
                     f'<b>Operations Coordinators</b>'
                     f'<span>{esc(names(d["operations_coordinators"]))}</span></div>')
    tier.append(f'<div class="row" style="--n:{n}">{"".join(coord)}</div>')

    # Lines from each coordinator box down to its own columns.
    drops = [f'<div class="stub" style="grid-column:1/span {n_ana}"></div>']
    if n_ops:
        drops.append(f'<div class="stub" style="grid-column:{n_ana + 1}/span {n_ops}"></div>')
    tier.append(f'<div class="row" style="--n:{n}">{"".join(drops)}</div>')
    tier.append(connector([[1] * n_ana] + ([[1] * n_ops] if n_ops else []), n))

    # Group leads share one row so their boxes line up at equal height;
    # subgroups follow in a second row of columns.
    leads, cols = [], []
    for g in groups:
        tag = ""
        if set(g["reports_to"]) == set(ROLES):
            tag = '<i>also reports to Analysis Coordinators</i>'
        leads.append(f'<div class="box lead" style="--c:{g["color"]}">'
                     f'<b>{esc(g["name"])}</b><span>{esc(names(g["lead"]))}</span>{tag}</div>')
        subs = "".join(
            f'<div class="sub" style="--c:{g["color"]}"><b>{esc(s["name"])}</b>'
            f'<span>{esc(names(s["people"]))}</span></div>'
            for s in g["subgroups"])
        cols.append(f'<div class="col">{subs}</div>')
    tier.append(f'<div class="row leads" style="--n:{n}">{"".join(leads)}</div>')
    tier.append(f'<div class="row cols" style="--n:{n}">{"".join(cols)}</div>')

    band = "".join(
        f'<div class="band" style="--c:{c["color"]}"><b>{esc(c["name"])}</b> '
        f'<span>{esc(names(c["people"]))}</span>'
        f'<i>cross-cutting, advises the Analysis Coordinators</i></div>'
        for c in d.get("cross_cutting", []))

    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{esc(d['title'])}</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: #fff; font-family: "Helvetica Neue", Arial, sans-serif; color: #0f172a; }}
  .page {{ width: 1920px; height: 1080px; padding: 36px 48px; display: flex; flex-direction: column; }}
  header {{ display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 18px; }}
  h1 {{ font-size: 34px; margin: 0; font-weight: 700; }}
  .asof {{ font-size: 18px; color: #64748b; }}
  .row {{ display: grid; grid-template-columns: repeat(var(--n), minmax(0, 1fr)); column-gap: 20px; }}
  .box {{ justify-self: center; text-align: center; padding: 14px 28px; border-radius: 10px; color: #fff; white-space: nowrap; }}
  .box b {{ display: block; font-size: 24px; }}
  .box span {{ display: block; font-size: 22px; margin-top: 4px; }}
  .box i {{ display: block; font-size: 14px; margin-top: 6px; opacity: .85; }}
  .spk {{ background: #1E40AF; }}
  .ac {{ background: #7C3AED; }}
  .oc {{ background: #BE185D; justify-self: stretch; padding: 14px 8px; }}
  .ac b, .oc b {{ font-size: 21px; }}
  .stub {{ height: 30px; position: relative; }}
  .stub::after {{ content: ""; position: absolute; left: 50%; top: 0; bottom: 0; border-left: 2px solid #94a3b8; }}
  .stub.bar::before {{ content: ""; position: absolute; top: 0; left: -10px; right: -10px; border-top: 2px solid #94a3b8; }}
  .stub.bar.first::before {{ left: 50%; }}
  .stub.bar.last::before {{ right: 50%; }}
  .leads {{ align-items: stretch; }}
  .cols {{ align-items: start; margin-top: 14px; }}
  .col {{ display: flex; flex-direction: column; gap: 14px; }}
  .lead {{ justify-self: stretch; background: var(--c); padding: 16px 10px; white-space: normal; display: flex; flex-direction: column; justify-content: center; }}
  .sub {{ border: 1px solid #e2e8f0; border-left: 8px solid var(--c); border-radius: 8px; padding: 14px 16px; background: #f8fafc; }}
  .sub b {{ display: block; font-size: 22px; }}
  .sub span {{ display: block; font-size: 21px; color: #334155; margin-top: 3px; }}
  .band {{ margin-top: auto; padding: 12px 20px; border-radius: 10px; background: var(--c); color: #fff; font-size: 22px; display: flex; gap: 14px; align-items: baseline; }}
  .band i {{ margin-left: auto; font-size: 16px; opacity: .8; }}
</style></head>
<body><div class="page">
<header><h1>{esc(d['title'])}</h1><div class="asof">as of {esc(d['as_of'])}</div></header>
{"".join(tier)}
{band}
</div></body></html>
"""


def build_md(d):
    lines = [f"# {d['title']}", "", f"As of {d['as_of']}.", "",
             f"- Spokespersons: {names(d['spokespersons'])}",
             f"- Analysis Coordinators: {names(d['analysis_coordinators'])}",
             f"- Operations Coordinators: {names(d['operations_coordinators'])}"]
    for c in d.get("cross_cutting", []):
        lines.append(f"- {c['name']} (cross-cutting): {names(c['people'])}")
    lines += ["", "| Group | Lead | Subgroup | People |", "|---|---|---|---|"]
    for g in d["groups"]:
        subs = g["subgroups"] or [{"name": "", "people": []}]
        for k, s in enumerate(subs):
            first = k == 0
            lines.append(f"| {g['name'] if first else ''} | {names(g['lead']) if first else ''} "
                         f"| {s['name']} | {names(s['people'])} |")
    return "\n".join(lines) + "\n"


def main():
    src = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("org.yaml"))
    d = load(src)
    (src.parent / "org.html").write_text(build_html(d))
    (src.parent / "org.md").write_text(build_md(d))
    print(f"wrote {src.parent / 'org.html'} and {src.parent / 'org.md'}")


if __name__ == "__main__":
    main()
