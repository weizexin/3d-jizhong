# 中山纪念中学翠亨校区 3D 校园漫游

[在线体验最新版](https://bi1wjd-imini-series.tail467cc3.ts.net:10000/project/3d-jizhong/) · [校园俯视图](web_app/public/assets/minimap_bg.png) · [网页开发与模型说明](web_app/README.md)

在浏览器中鸟瞰翠亨校园、第一人称步行或沿导览路线巡游。网站基于 Three.js 和 Rapier3D，校园资产使用 Blender 建模与导出。桌面和手机均可使用小地图、地标搜索、场景设置和明信片截图。

## 当前模型

- 以第 31 版校园定位图为平面基准，参照早期定向图校准全校比例。西南校界按校友手绘边线校正，校道和地形同步收边。
- 云顶路半山球场排成三列两排，台地沿第三饭堂长边布置，比饭堂门前低约 5 米。外围坡面接回既有校界与饭堂弯坡，男生三区 A 座与饭堂长边平行。
- 庆龄广场保留圆形铺装和喷泉，湖边补齐棕榈及低花篱。旗台通过宽台阶通往庆龄堂和下层广场，上层接旧科学馆二楼、右侧教学楼、校友楼及男生宿舍一区。科学馆正门朝校友楼和牌坊，另有崖边石阶下到篮球场。
- 大小泳池共用地块，配有单层附房、围栏和西侧露天看台。旧科学馆设五层机房，屋顶留天文台。高三理科楼设四层红砖内廊，文科楼二、三层设可通行外廊。哲生广场与理科楼首层平接，分段梯接第一饭堂。
- 现版包含 8 个巡游关键帧。小地图支持显示 5 米间隔的等高线。高程来自约 30 米格网，局部台地、楼梯和附房尺寸结合底图与照片估算。

## 本地运行

使用 Node.js 22.12 或更新版本。在仓库根目录运行以下命令。

```bash
cd web_app
npm ci
npm run dev
```

生产构建可用以下命令检查类型并生成静态文件。

```bash
npm run typecheck
npm run build
```

网页入口与静态资源位于 `web_app/dist/`。发布到子路径时保留目录结构，并以带末尾斜杠的路径访问。线上更新使用同一个[固定公网入口](https://bi1wjd-imini-series.tail467cc3.ts.net:10000/project/3d-jizhong/)。

## 仓库结构

| 目录 | 内容 |
| --- | --- |
| [web_app/src/](web_app/src/) | React 界面、校园漫游、碰撞、地标和小地图 |
| [web_app/public/assets/](web_app/public/assets/) | 当前可直接运行的四份可视 GLB、两份碰撞 GLB、地标和小地图资源 |
| [web_app/scripts/](web_app/scripts/) | 校园资产修订、定位配准、校道、地形与场馆建模脚本 |
| [blender_pipeline/](blender_pipeline/) | 上游基础模型的 Blender 导出、阶段性场景及历史验收脚本 |
| [data/](data/) | 校园坐标、高程格网和参考资料索引 |

## 来源与致谢

翠亨校园核心三维底模来自 [Candy-985/modeling](https://github.com/Candy-985/modeling)。浏览器漫游引擎、网页模型和上游 Blender 导出流程来自 [Sulflower314/3d-jizhong](https://github.com/Sulflower314/3d-jizhong)。本 fork 在上游校园模型和交互的基础上，结合后续定位底图、定向图、等高线与校园实拍校正模型。地图资料包含 OpenStreetMap 贡献者数据，等高线原始地形格网来源为 AWS Terrain Tiles / Skadi。

直接运行网页使用仓库内的导出资产。重新导出基础模型或修订片区时，需按脚本提供对应的原始 Blender 工程、定位数据和地形资料。相关入口见[网页开发与模型说明](web_app/README.md)。
