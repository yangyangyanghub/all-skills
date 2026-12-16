# 实战坑清单（tbb-point-location）

来源：2026-12 邯郸人社局在建图斑项目，40 个图斑全流程跑通后总结。

## 一、坐标系判定

### 坑 1：prj 写的是度，数据是米
`.prj` 内容 `GEOGCS["GCS_China_Geodetic_Coordinate_System_2000",UNIT["Degree"]]` 完全可能是导出工具写错的。
**唯一可靠判据是 bbox 数值**：绝对值 ≤ 180/90 才是经纬度。

### 坑 2：带带号的高斯克吕格
形如 `x=38600000, y=4020000` 时，第一位数字 38 是 3 度带带号，直接按 .prj 转会失败或严重偏移。
处理：先去掉带号（`x - 带号*1000000`），或让用户确认投影参数。

### 坑 3：无 .prj
shapefile 缺 .prj 时只能靠数值猜，且必须向用户确认。不要静默假设 CGCS2000 3 度带。

## 二、面内取点

### 坑 4：质心落在面外
L 形、环形、多部件图斑的 `centroid` 经常在面外或落在洞里。
`representative_point()`（内部点算法，基于扫描线）才是安全选择。

### 坑 5：多部件图斑只出一个点
MultiPolygon 用 `representative_point()` 只返回一个部件内的点，这满足「点位位于矢量内」。
如果业务要求每个部件一个点，需要先 `geoms` 拆开再逐部件取点。

### 坑 6：自相交几何导致报错
`geom.is_valid == False` 时先 `buffer(0)` 修复，否则 `representative_point` 可能异常。

## 三、坐标纠偏

### 坑 7：偏移量不是固定的
GCJ-02 偏移随经纬度变化，邯郸约 515~587 米，不同城市不同。不要用固定偏移量近似。

### 坑 8：逆算不能直接用正算公式
`GCJ-02 → WGS84` 无解析解，需要迭代（本技能用 3 次迭代，误差 < 1cm）。

### 坑 9：天地图不需要纠偏
天地图用 CGCS2000，与 WGS84 差厘米级。把 GCJ-02 传给天地图会得到错误地址。

## 四、地图 HTML

### 坑 10：Leaflet `reading 'min'` 报错
`L.map('map', {...})` 未设置初始 view 就添加矢量图层，renderer 初始化失败，
canvas/svg 都不渲染，console 报 `Cannot read properties of undefined (reading 'min')`。
**必须 `.setView([lat,lng], zoom)` 后再 addLayer**，最后再 `fitBounds`。

### 坑 11：`L.layerGroup` 没有 `getBounds`
只有 `L.featureGroup` 才有。用错会导致 fitBounds 抛错。

### 坑 12：图斑太小看不见
几亩到几十亩的图斑在 zoom 10 只占 1~2 像素，全景看不到轮廓是正常物理现象。
面板里加提示「放大到 14 级以上可见轮廓」，不要在汇报时被当成 bug。

### 坑 13：高德瓦片必须用 GCJ-02 渲染
瓦片 URL：
- 矢量：`https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}`
- 影像：`https://webst0{s}.is.autonavi.com/appmaptile?style=6&x={x}&y={y}&z={z}`
subdomains 用 `1234`。数据点必须同步为 GCJ-02，否则整体偏移。

## 五、天地图逆地理编码

### 坑 14：type 参数
文档示例写 `type=geocode`，逆地理实际 `rgc` 和 `geocode` 都能返回地址，本技能统一用 `rgc`。

### 坑 15：postStr 格式
必须是 JSON 字符串：`{"lon":114.6,"lat":36.6,"ver":1}`，数字型坐标。
键名是 `postStr`，不是 `poststr`。GET 请求整体 URL 编码。

### 坑 16：错误码
| code | 含义 |
|------|------|
| 301001 | 非法 key（或 key 类型不是服务端） |
| 301002 | 权限不足 |
| 308011 | 请求参数非法长度或不合规（常见于 tk 不是 32 位） |

### 坑 17：字段拼写特殊
返回字段是 `road_distance` / `address_distance` / `poi_distance`（部分文档写 `distince`），
脚本里两种都做了兼容。

### 坑 18：地址不是门牌地址
`formatted_address` 是「省市区镇 + 最近地物 + 方位 + 距离」，如
`河北省邯郸市邱县新马头镇合义街龙港化工警卫室东南约57米`。
要门牌级地址用 `addressComponent.address`（如 `邯郸市邱县合义街`）。

## 六、数据核对

### 坑 19：功能区不是行政区
`经开区`、`冀南新区`、`高新区` 是功能区，跨多个行政区。
天地图返回 `丛台区`/`邯山区` 是对的，不是解析错误。台账里必须加「县区核对」列区分。

### 坑 20：拆分图斑点位相邻
同一地块拆成 `_4`、`_6` 等编号后，内部点距离可能只有几十米，属正常。

### 坑 21：QPS 限制
天地图服务端 tk 有 QPS 限制，批量请求间隔 0.3s 比较稳。失败重试 3 次，key 类错误不重试。
