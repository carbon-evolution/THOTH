"""Natural Earth 50m admin-0 -> compact country outlines for the dashboard globe (web/countries.json)."""
import json, math, sys
src, dst = sys.argv[1], sys.argv[2]
TRACKED = set("TW JP KR SG MY ID PH VN TH IN AU US GB DE FR ES IL HK CN NZ CA".split())
def dp(pts, tol):
    if len(pts) < 4: return pts
    keep = [False] * len(pts); keep[0] = keep[-1] = True; stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop(); (x1, y1), (x2, y2) = pts[a], pts[b]; dx, dy = x2 - x1, y2 - y1; L = math.hypot(dx, dy) or 1e-9
        best, bi = -1, -1
        for i in range(a + 1, b):
            d = abs(dy * (pts[i][0] - x1) - dx * (pts[i][1] - y1)) / L
            if d > best: best, bi = d, i
        if best > tol: keep[bi] = True; stack += [(a, bi), (bi, b)]
    return [p for p, k in zip(pts, keep) if k]
def area(r): return abs(sum(r[i][0] * r[i - 1][1] - r[i - 1][0] * r[i][1] for i in range(len(r)))) / 2
out = {}
for f in json.load(open(src))["features"]:
    p = f["properties"]; cc = p["ISO_A2_EH"] if p["ISO_A2_EH"] != "-99" else p["ISO_A2"]
    if cc in ("-99", "AQ"): continue
    g = f["geometry"]; polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
    big = max(area(q[0]) for q in polys)
    if cc in TRACKED:  # finer detail for small countries, drop specks around big ones
        tol, min_area = (0.025, 0.004) if big < 15 else (0.07, 0.03) if big < 150 else (0.16, 0.25)
    else:
        tol, min_area = 0.35, 0.6
    rings = []
    for poly in polys:
        r = poly[0]
        if area(r) < min_area: continue
        far = max(range(len(r)), key=lambda i: (r[i][0] - r[0][0]) ** 2 + (r[i][1] - r[0][1]) ** 2)
        s = dp(r[:far + 1], tol)[:-1] + dp(r[far:], tol)  # closed ring: simplify the two halves
        if len(s) >= 4: rings.append([v for x, y in s[:-1] for v in (round(x * 10), round(y * 10))])
    if not rings: continue
    # several features can share a code (AU = Australia + Indian Ocean Ter. + Ashmore): merge them,
    # named after the largest
    prev = out.get(cc)
    if prev:
        name = p["NAME"] if big > prev["_big"] else prev["n"]
        out[cc] = {"n": name, "r": prev["r"] + rings, "_big": max(big, prev["_big"])}
    else:
        out[cc] = {"n": p["NAME"], "r": rings, "_big": big}
for v in out.values():
    v.pop("_big")
json.dump({"scale": 10, "countries": out}, open(dst, "w"), separators=(",", ":"), ensure_ascii=False)
print(len(out), "countries", sum(len(v["r"]) for v in out.values()), "rings", sum(len(r) for v in out.values() for r in v["r"]) // 2, "points")
