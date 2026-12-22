"""
Step 4 of the manual update process: injects data.json and svgs_min.json
into app_template.html to produce the final, self-contained tool.

Run this after process.py and minify_svg.py have regenerated data.json
and svgs_min.json from your updated drugs.csv / patterns.csv.

Usage:
    python3 build.py

Output:
    index.html  (GitHub Pages serves this file as the site's home page)
"""
import base64, json, os, re
from minify_svg import minify_svg

# Colors for the structure drawings. RDKit's own colors are made for a plain
# white page; these are the same families (N blue, O red, S yellow, halogens
# green/teal) but dark enough to read easily on the site's warm background and
# on the honey-colored highlight.
ATOM_COLORS = {
    "#000000": "#1E3338",  # carbon and bonds
    "#0000FF": "#1D4ED8",  # nitrogen
    "#FF0000": "#C81E1E",  # oxygen
    "#00CC00": "#15803D",  # chlorine
    "#33CCCC": "#0F766E",  # fluorine
    "#CCCC00": "#7A5F00",  # sulfur
    "#FF7F00": "#B45309",  # phosphorus
}

def recolor(svg):
    """Apply ATOM_COLORS and remove the white background, so the highlight can
    sit behind the drawing."""
    svg = re.sub(r"<rect[^>]*>\s*</rect>", "", svg)
    return re.sub("|".join(ATOM_COLORS), lambda m: ATOM_COLORS[m.group(0)], svg)


data = json.load(open("data.json"))
svgs = {slug: recolor(svg) for slug, svg in json.load(open("svgs_min.json")).items()}

template = open("app_template.html", encoding="utf-8").read()
template = template.replace("__STEREO_ACTIVITY_HTML__", open("stereo_activity.html", encoding="utf-8").read())
template = template.replace("__STEREO_ACTIVITY_JS__", open("stereo_activity.js", encoding="utf-8").read())
# Shrink the "Same or different?" drawings the same way minify_svg.py shrinks
# the drug drawings (stereo.json keeps RDKit's full output for its tests).
stereo = json.load(open("stereo.json"))
for pair in stereo:
    for key in ("a", "b", "revealA", "revealB"):
        pair[key] = recolor(minify_svg(pair[key]))
template = template.replace("__STEREO_JSON__", json.dumps(stereo, separators=(',', ':')))
# The font is embedded so the site stays one file and never contacts another server.
font = base64.b64encode(open("fonts/nunito.woff2", "rb").read()).decode()
template = template.replace("__NUNITO_WOFF2__", font)
html = template.replace("__DATA_JSON__", json.dumps(data, separators=(',', ':')))
html = html.replace("__SVGS_JSON__", json.dumps(svgs, separators=(',', ':')))

out_path = "index.html"
with open(out_path, "w", encoding="utf-8") as f:
    f.write(html)

size_mb = os.path.getsize(out_path) / 1e6
print(f"Wrote {out_path} ({size_mb:.2f} MB, {len(data['drugs'])} drugs)")
