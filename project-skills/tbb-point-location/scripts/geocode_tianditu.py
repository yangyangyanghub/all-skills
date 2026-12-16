# -*- coding: utf-8 -*-
"""
天地图逆地理编码：坐标 -> 详细地址，写 Excel。

用法:
    python geocode_tianditu.py --xlsx 图斑导航坐标.xlsx --tk 你的32位tk [--outdir 输出目录] [--prefix 前缀]

说明:
- 天地图使用 CGCS2000（≈WGS84）坐标，必须传 WGS84/原始经纬度，禁止传 GCJ-02
- tk 通过参数或环境变量 TDT_TK 传入，不写入任何输出文件
- 自动识别列：WGS84经度/WGS84纬度、经度/纬度、LON/LAT
- 输出含「县区核对」列：功能区（经开区/冀南新区等）会标注实际所属行政区
"""
import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request

import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill

API = "https://api.tianditu.gov.cn/geocoder"
FUNC_ZONES = {"经开区", "冀南新区", "高新区", "开发区", "新区", "经开区"}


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


def rgc(tk, lon, lat, retries=3):
    ps = json.dumps({"lon": f"{lon:.6f}", "lat": f"{lat:.6f}", "ver": 1})
    url = API + "?" + urllib.parse.urlencode({"postStr": ps, "type": "rgc", "tk": tk})
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if str(data.get("status")) == "0" and data.get("result"):
                return data
            # 非法 key / 权限不足，不重试
            if str(data.get("code")) in ("301001", "301002", "301003"):
                return data
            last = data
        except Exception as e:
            last = {"status": "404", "msg": f"网络异常: {e}"}
        time.sleep(1.0 + i)
    return last or {"status": "404", "msg": "unknown"}


def gv(d, *keys):
    cur = d
    for k in keys:
        if not isinstance(cur, dict):
            return ""
        cur = cur.get(k)
        if cur is None:
            return ""
    return "" if cur is None else str(cur)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--tk", default=os.environ.get("TDT_TK", ""))
    ap.add_argument("--outdir", default=None)
    ap.add_argument("--prefix", default="图斑")
    ap.add_argument("--sleep", type=float, default=0.3, help="请求间隔秒，默认 0.3")
    args = ap.parse_args()

    if not args.tk or len(args.tk) != 32:
        print("错误：需要 32 位天地图 tk（--tk 或环境变量 TDT_TK）", file=sys.stderr)
        sys.exit(2)

    outdir = args.outdir or os.path.dirname(os.path.abspath(args.xlsx))
    os.makedirs(outdir, exist_ok=True)

    ws = openpyxl.load_workbook(args.xlsx, read_only=True).active
    rows = list(ws.iter_rows(values_only=True))
    headers = list(rows[0])
    i_lon = find_col(headers, "WGS84经度", "经度", "LON", "x")
    i_lat = find_col(headers, "WGS84纬度", "纬度", "LAT", "y")
    if i_lon is None or i_lat is None:
        print("错误：未找到 WGS84/经度 列", file=sys.stderr)
        sys.exit(2)
    i_tb = find_col(headers, "图斑编号", "TBBH", "XSBH", "编号")
    i_cnty = find_col(headers, "县名称", "区县")
    i_name = find_col(headers, "项目名称", "项目名", "名称")
    i_area = find_col(headers, "面积")

    out_headers = ["图斑编号", "县名称", "项目名称", "面积(亩)", "经度(WGS84)", "纬度(WGS84)",
                   "详细地址", "省", "市", "区县", "乡镇街道",
                   "最近道路", "道路距离(m)", "最近POI", "POI距离(m)", "POI方位",
                   "县区核对", "行政区划代码", "状态", "备注"]
    out, ok = [], 0
    total = len(rows) - 1
    for idx, row in enumerate(rows[1:], 1):
        lon = float(row[i_lon])
        lat = float(row[i_lat])
        resp = rgc(args.tk, lon, lat)
        res = resp.get("result") or {}
        ac = res.get("addressComponent") or {}
        addr = gv(res, "formatted_address")
        good = str(resp.get("status")) == "0" and bool(addr)
        if good:
            ok += 1
        tb = str(row[i_tb]) if i_tb is not None else ""
        cnty = str(row[i_cnty]) if i_cnty is not None else ""
        name = str(row[i_name]) if i_name is not None and row[i_name] else ""
        area = row[i_area] if i_area is not None else ""
        got_county = gv(ac, "county")
        if cnty in FUNC_ZONES and got_county and got_county != cnty:
            check = f"功能区，行政属{got_county}"
        elif cnty and cnty == got_county:
            check = "一致"
        elif cnty and got_county:
            check = f"待核（原:{cnty} → 图:{got_county}）"
        else:
            check = ""
        out.append([tb, cnty, name, area, lon, lat, addr,
                    gv(ac, "province"), gv(ac, "city"), got_county, gv(ac, "town"),
                    gv(ac, "road"), gv(ac, "road_distance"), gv(ac, "poi"), gv(ac, "poi_distance"),
                    gv(ac, "poi_position"), check,
                    gv(ac, "county_code") or gv(ac, "city_code"),
                    "成功" if good else "失败",
                    "" if good else f"{resp.get('msg', '')}(status={resp.get('status')})"])
        print(f"[{idx}/{total}] {tb} -> {addr or resp.get('msg')}")
        time.sleep(args.sleep)

    xlsx_out = os.path.join(outdir, f"{args.prefix}_图斑地址_天地图.xlsx")
    wb = openpyxl.Workbook()
    w = wb.active
    w.title = "图斑地址"
    w.append(out_headers)
    for c in w[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDEBF7")
        c.alignment = Alignment(horizontal="center", vertical="center")
    for r in out:
        w.append(r)
    widths = {"图斑编号": 22, "县名称": 10, "项目名称": 34, "面积(亩)": 10,
              "经度(WGS84)": 13, "纬度(WGS84)": 13, "详细地址": 64, "省": 10, "市": 10,
              "区县": 10, "乡镇街道": 14, "最近道路": 20, "道路距离(m)": 12,
              "最近POI": 26, "POI距离(m)": 12, "POI方位": 10, "县区核对": 26,
              "行政区划代码": 14, "状态": 8, "备注": 24}
    for i, h in enumerate(out_headers, 1):
        w.column_dimensions[w.cell(1, i).column_letter].width = widths.get(h, 14)
    w.freeze_panes = "A2"
    wb.save(xlsx_out)

    print(f"\n完成：{ok}/{total} 条成功")
    print("输出:", xlsx_out)
    if ok == 0:
        print("提示：0 条成功通常是 tk 无效/类型不对（需服务端类型）或额度用尽")
        sys.exit(3)


if __name__ == "__main__":
    main()
