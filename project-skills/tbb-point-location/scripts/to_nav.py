# -*- coding: utf-8 -*-
"""
经纬度 -> 高德(GCJ-02)/百度(BD-09) 导航坐标 + 导航链接 + 可点击地图 HTML。

用法:
    python to_nav.py --xlsx 图斑内部点_经纬度.xlsx [--outdir 输出目录] [--prefix 前缀] [--shp 图斑.shp]

说明:
- 输入须含经纬度列（自动识别 WGS84经度/WGS84纬度、经度/纬度、LON/LAT）
- --shp 可选，用于在地图上叠加图斑轮廓（轮廓顶点同样做 GCJ-02 纠偏）
- 坐标纠偏偏移量在中国境内通常 300~700 米，属正常
"""
import argparse
import json
import math
import os
import sys

import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill

A = 6378245.0
EE = 0.00669342162296594323


def out_of_china(lng, lat):
    return not (73.66 < lng < 135.05 and 3.86 < lat < 53.55)


def _tlat(x, y):
    r = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
    r += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
    r += (20.0 * math.sin(y * math.pi) + 40.0 * math.sin(y / 3.0 * math.pi)) * 2.0 / 3.0
    r += (160.0 * math.sin(y / 12.0 * math.pi) + 320 * math.sin(y * math.pi / 30.0)) * 2.0 / 3.0
    return r


def _tlng(x, y):
    r = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
    r += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
    r += (20.0 * math.sin(x * math.pi) + 40.0 * math.sin(x / 3.0 * math.pi)) * 2.0 / 3.0
    r += (150.0 * math.sin(x / 12.0 * math.pi) + 300.0 * math.sin(x / 30.0 * math.pi)) * 2.0 / 3.0
    return r


def wgs2gcj(lng, lat):
    if out_of_china(lng, lat):
        return lng, lat
    dlat = _tlat(lng - 105.0, lat - 35.0)
    dlng = _tlng(lng - 105.0, lat - 35.0)
    radlat = lat / 180.0 * math.pi
    magic = math.sin(radlat)
    magic = 1 - EE * magic * magic
    sq = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((A * (1 - EE)) / (magic * sq) * math.pi)
    dlng = (dlng * 180.0) / (A / sq * math.cos(radlat) * math.pi)
    return lng + dlng, lat + dlat


def gcj2wgs(lng, lat):
    wlng, wlat = lng, lat
    for _ in range(3):
        glng, glat = wgs2gcj(wlng, wlat)
        wlng += lng - glng
        wlat += lat - glat
    return wlng, wlat


def gcj2bd(lng, lat):
    z = math.sqrt(lng * lng + lat * lat) + 0.00002 * math.sin(lat * math.pi * 3000.0 / 180.0)
    t = math.atan2(lat, lng) + 0.000003 * math.cos(lng * math.pi * 3000.0 / 180.0)
    return z * math.cos(t) + 0.0065, z * math.sin(t) + 0.006


def find_col(headers, *cands):
    norm = {str(h).replace(" ", "").upper(): i for i, h in enumerate(headers)}
    for c in cands:
        key = c.replace(" ", "").upper()
        if key in norm:
            return norm[key]
    for c in cands:
        key = c.replace(" ", "").upper()
        for h, i in norm.items():
            if key in h:
                return i
    return None


HTML_TPL = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>__TITLE__</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>
  html,body{margin:0;height:100%;font-family:"Microsoft YaHei",sans-serif}
  #map{height:100%}
  .panel{position:absolute;top:10px;right:10px;z-index:1000;background:#fff;border-radius:8px;
         box-shadow:0 2px 10px rgba(0,0,0,.15);padding:12px 14px;font-size:13px;max-width:300px}
  .panel h3{margin:0 0 8px;font-size:14px}
  .panel label{display:block;margin:4px 0;cursor:pointer}
  .pop b{display:block;margin-bottom:4px;font-size:13px}
  .pop .meta{color:#666;font-size:12px;line-height:1.6}
  .pop a{display:inline-block;margin:6px 6px 0 0;padding:4px 10px;border-radius:4px;
         background:#1677ff;color:#fff;text-decoration:none;font-size:12px}
  .pop a.bd{background:#e63946}
</style>
</head>
<body>
<div id="map"></div>
<div class="panel">
  <h3>__TITLE__</h3>
  <label><input type="checkbox" id="chkPoly" checked> 显示图斑范围</label>
  <label><input type="checkbox" id="chkSat"> 卫星底图</label>
  <div style="margin-top:8px;color:#666">共 __COUNT__ 个图斑<br>点位于图斑内部，坐标已纠偏(GCJ-02)<br>
  <span style="color:#999">图斑较小，放大到 14 级以上可见轮廓</span></div>
</div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
const DATA = __DATA__;
const street = L.tileLayer('https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}',{subdomains:'1234',maxZoom:18});
const sat = L.tileLayer('https://webst0{s}.is.autonavi.com/appmaptile?style=6&x={x}&y={y}&z={z}',{subdomains:'1234',maxZoom:18});
// 必须先 setView 再添加矢量图层，否则 renderer 初始化异常
const map = L.map('map',{layers:[street], renderer:L.canvas()}).setView([__CENTER_LAT__,__CENTER_LON__],12);
let polyLayer = L.featureGroup().addTo(map);
const colors = ['#1677ff','#e63946','#2a9d8f','#e9c46a','#8e44ad','#f4a261','#1d3557'];
DATA.forEach((d,i)=>{
  const c = colors[i % colors.length];
  (d.rings||[]).forEach(ring=>{
    L.polygon(ring.map(p=>[p[1],p[0]]),{color:c,weight:2.5,fillOpacity:.28}).addTo(polyLayer);
  });
  const m = L.circleMarker([d.lat,d.lon],{radius:8,color:'#fff',weight:2,fillColor:c,fillOpacity:1}).addTo(map);
  const gd = `https://uri.amap.com/navigation?to=${d.lon},${d.lat},${encodeURIComponent(d.name)}&mode=car&coordinate=gaode&callnative=1`;
  const bd = `https://api.map.baidu.com/marker?location=${d.lat},${d.lon}&title=${encodeURIComponent(d.name)}&content=${d.tb}&output=html&src=webapp`;
  m.bindPopup(`<div class="pop"><b>${d.name}</b>
    <div class="meta">${d.cnty} · ${d.tb}<br>面积 ${d.area} 亩<br>
    GCJ-02: ${d.lon.toFixed(6)}, ${d.lat.toFixed(6)}<br>
    WGS84: ${d.wlon.toFixed(6)}, ${d.wlat.toFixed(6)}</div>
    <a href="${gd}" target="_blank">高德导航</a>
    <a class="bd" href="${bd}" target="_blank">百度地图</a></div>`);
});
try { map.fitBounds(polyLayer.getBounds().pad(0.08)); } catch(e) { console.warn('fitBounds skipped', e); }
document.getElementById('chkPoly').onchange = e => e.target.checked ? map.addLayer(polyLayer) : map.removeLayer(polyLayer);
document.getElementById('chkSat').onchange = e => {
  if(e.target.checked){ map.removeLayer(street); map.addLayer(sat); } else { map.removeLayer(sat); map.addLayer(street); }
};
</script>
</body>
</html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--outdir", default=None)
    ap.add_argument("--prefix", default="图斑")
    ap.add_argument("--shp", default=None, help="可选：图斑 shp，用于地图叠加轮廓")
    ap.add_argument("--title", default=None)
    args = ap.parse_args()

    outdir = args.outdir or os.path.dirname(os.path.abspath(args.xlsx))
    os.makedirs(outdir, exist_ok=True)
    prefix = args.prefix
    title = args.title or f"{prefix} · 导航点位图"

    ws = openpyxl.load_workbook(args.xlsx, read_only=True).active
    rows = list(ws.iter_rows(values_only=True))
    headers = list(rows[0])
    i_lon = find_col(headers, "WGS84经度", "经度", "LON", "x")
    i_lat = find_col(headers, "WGS84纬度", "纬度", "LAT", "y")
    i_tb = find_col(headers, "图斑编号", "TBBH", "XSBH", "编号")
    i_cnty = find_col(headers, "县名称", "区县", "县")
    i_name = find_col(headers, "项目名称", "项目名", "名称")
    i_area = find_col(headers, "面积")
    if i_lon is None or i_lat is None:
        print("错误：未找到经度/纬度列", file=sys.stderr)
        sys.exit(2)

    # 可选读图斑轮廓
    rings_by_tb = {}
    if args.shp:
        import shapefile
        from shapely.geometry import shape
        r = shapefile.Reader(os.path.splitext(args.shp)[0], encoding="utf-8")
        flds = [f[0] for f in r.fields[1:]]
        k = next((i for i, f in enumerate(flds) if f in ("图斑编", "图斑编号", "TBBH", "XSBH")), None)
        for sr in r.iterShapeRecords():
            tb = str(sr.record[k]) if k is not None else str(len(rings_by_tb))
            g = shape(sr.shape.__geo_interface__)
            if not g.is_valid:
                g = g.buffer(0)
            polys = list(g.geoms) if g.geom_type == "MultiPolygon" else [g]
            rings_by_tb[tb] = [[list(wgs2gcj(x, y)) for x, y in p.exterior.coords] for p in polys]

    out_rows, feats = [], []
    for row in rows[1:]:
        lon = float(row[i_lon]); lat = float(row[i_lat])
        glng, glat = wgs2gcj(lon, lat)
        blng, blat = gcj2bd(glng, glat)
        tb = str(row[i_tb]) if i_tb is not None else ""
        cnty = str(row[i_cnty]) if i_cnty is not None else ""
        name = str(row[i_name]) if i_name is not None and row[i_name] else tb
        area = row[i_area] if i_area is not None else ""
        offset = round(math.hypot((glng - lon) * 92000, (glat - lat) * 111000), 1)
        out_rows.append([tb, cnty, name, area, lon, lat, glng, glat, blng, blat, offset,
                         f"https://uri.amap.com/navigation?to={glng:.6f},{glat:.6f},{name}&mode=car&coordinate=gaode&callnative=1",
                         f"https://api.map.baidu.com/marker?location={blat:.6f},{blng:.6f}&title={name}&content={tb}&output=html&src=webapp"])
        feats.append({"tb": tb, "cnty": cnty, "name": name, "area": str(area),
                      "lon": round(glng, 8), "lat": round(glat, 8),
                      "wlon": round(lon, 8), "wlat": round(lat, 8),
                      "rings": rings_by_tb.get(tb, [])})

    # Excel
    xlsx_out = os.path.join(outdir, f"{prefix}_图斑导航坐标.xlsx")
    wb = openpyxl.Workbook()
    w = wb.active
    w.title = "导航坐标"
    hs = ["图斑编号", "县名称", "项目名称", "面积(亩)", "WGS84经度", "WGS84纬度",
          "GCJ02经度", "GCJ02纬度", "BD09经度", "BD09纬度", "坐标偏移(米)", "高德导航", "百度地图"]
    w.append(hs)
    for c in w[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDEBF7")
        c.alignment = Alignment(horizontal="center", vertical="center")
    for r in out_rows:
        w.append(r)
        rc = w.max_row
        for col, url in ((12, r[11]), (13, r[12])):
            cell = w.cell(rc, col)
            cell.hyperlink = url
            cell.style = "Hyperlink"
    for i, h in enumerate(hs, 1):
        w.column_dimensions[w.cell(1, i).column_letter].width = 30 if h in ("图斑编号", "项目名称") else 14
    w.freeze_panes = "A2"
    wb.save(xlsx_out)

    # HTML
    center_lat = sum(f["lat"] for f in feats) / len(feats)
    center_lon = sum(f["lon"] for f in feats) / len(feats)
    html = (HTML_TPL.replace("__DATA__", json.dumps(feats, ensure_ascii=False))
            .replace("__COUNT__", str(len(feats)))
            .replace("__TITLE__", title)
            .replace("__CENTER_LAT__", f"{center_lat:.6f}")
            .replace("__CENTER_LON__", f"{center_lon:.6f}"))
    html_path = os.path.join(outdir, f"{prefix}_图斑导航地图.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)

    offs = [r[10] for r in out_rows]
    print(f"点数: {len(out_rows)} | 坐标偏移: {min(offs)} - {max(offs)} 米")
    print("Excel:", xlsx_out)
    print("HTML:", html_path)
    if args.shp and not rings_by_tb:
        print("警告：shp 未匹配到轮廓，地图只显示点位")


def name_fallback(row, i_cnty):
    return ""


if __name__ == "__main__":
    main()
