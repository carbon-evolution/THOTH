"""Sample Natural Earth land polygons into an evenly spaced dot grid for the dashboard globe."""
import json, math, sys
src, dst = sys.argv[1], sys.argv[2]
polys = []
for f in json.load(open(src))["features"]:
    g = f["geometry"]
    for p in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]):
        ring = p[0]
        xs = [x for x, _ in ring]; ys = [y for _, y in ring]
        polys.append((min(xs), max(xs), min(ys), max(ys), ring))
def inside(lon, lat):
    for x0, x1, y0, y1, ring in polys:
        if not (x0 <= lon <= x1 and y0 <= lat <= y1):
            continue
        c = False; j = len(ring) - 1
        for i in range(len(ring)):
            xi, yi = ring[i]; xj, yj = ring[j]
            if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
                c = not c
            j = i
        if c:
            return True
    return False
step = 1.6
out = []
lat = -58.0
while lat <= 84:
    n = max(1, int(round(360 * math.cos(math.radians(lat)) / step)))
    for k in range(n):
        lon = -180 + (k + 0.5) * 360 / n
        if inside(lon, lat):
            out += [round(lon * 10), round(lat * 10)]
    lat += step
json.dump({"scale": 10, "step": step, "points": out}, open(dst, "w"), separators=(",", ":"))
print(len(out) // 2, "land dots")
