# 漫游纪中开发与模型说明

[最新版公网入口](https://campus.bi1wjd.tech/) · [项目首页](../README.md)

## 运行与部署

使用 Node.js 22.12 或更新版本。在 `web_app/` 下运行。

```bash
npm ci
npm run dev
```

```bash
npm run typecheck
npm run build
```

Vite 将生产文件写入 `dist/`。构建时会同步 Draco 解码器。将 `dist/` 作为完整静态目录提供服务，保留 `index.html`、`assets/` 和 `draco/` 的相对位置。站点支持根路径和子路径部署，子路径入口以斜杠结尾。模型或地图资产发布时，网页通过 [`CAMPUS_ASSET_REVISION`](src/engine/assetUrl.ts) 统一区分资源版本。

## 校园资料提交

网页顶部的「补充资料」支持文字和多张原图，地点和昵称选填。照片逐张上传，每张最多 15 MB。提交成功后显示编号。维护者只将主动同意公开署名的昵称列入 GitHub 贡献者名单。

在本地用现成资产测试提交时，从 `web_app/` 分别启动后端和 Vite。将下列状态目录换成一个可写、独立于静态根目录的路径。

```bash
python3 server/campus_origin.py --port 8770 --root "$(pwd)/public" --state /path/to/private-contribution-data
CAMPUS_SUBMISSION_ORIGIN=http://127.0.0.1:8770 npm run dev
```

生产服务读取完整构建目录，默认将提交保存在 `/var/lib/jizhong-campus-contributions/submissions/`。按提交编号进入目录即可核对 `submission.json` 和 `photos/` 中的原图。归档目录与静态网站分开。部署使用 [源站服务覆盖配置](server/jizhong-campus-origin.conf)，前端和提交接口共用网站域名。

维护者可用 [投稿审阅命令](server/review_contributions.py) 查稿、合并重复、标记采用版本和备份。地标、模型版本和可选相机机位随稿保存。有机位的稿件可以从 `show` 的 `viewUrl` 回到模型中原来的视角。GitHub 署名和照片展示各有独立同意记录。

```bash
sudo -u jizhong-campus-origin python3 /srv/jizhong-campus/service/review_contributions.py list
sudo -u jizhong-campus-origin python3 /srv/jizhong-campus/service/review_contributions.py show 提交编号
sudo -u jizhong-campus-origin python3 /srv/jizhong-campus/service/review_contributions.py review 提交编号 adopted --version v26
sudo -u jizhong-campus-origin python3 /srv/jizhong-campus/service/review_contributions.py contributors --version v26
```

`backup` 创建已完成投稿和审阅记录的私有快照，`verify` 核对完整性，`restore` 恢复到新目录。

## 漫游

桌面可用键盘步行，手机可用屏幕摇杆与触控视角。模式包括鸟瞰、步行、自动巡游。场景设置提供时段、画质、环境音和步行速度。步速默认 1 倍，支持在 0.5 至 2 倍之间按 0.05 倍调整。

## 发布资源

[地标文件](public/assets/landmarks.json)保存 108 个地标、8 个巡游关键帧、入口点和校园边界。浏览器场景采用 Three.js 的右手坐标系，Y 轴向上。地标的 `walk_pos` 是步行落脚点，`camera_pos` 和 `camera_target` 定义观景机位。

| 资源 | 用途 |
| --- | --- |
| [可视模型](public/assets/zones/) | 文保中轴、现代校区、植被、高一和高二学堂等四份分区模型 |
| [碰撞模型](public/assets/colliders/) | 校园地面与主体建筑、修订学堂和局部场地两份 Rapier 碰撞模型 |
| [小地图](public/assets/minimap_bg.png) | 校园俯视底图 |
| [等高线](public/assets/terrain_contours.json) | 5 米间隔的可选地形图层，源自约 30 米高程格网 |

首屏先显示校园低精度预览，详细分块逐步加载。进入步行时检查地标和两份碰撞资源是否就绪。重新导出或拼接场景后，可运行[发布模型压缩脚本](scripts/compact-campus-glb.py)，移除最终场景引用不到的旧网格和资源。

```bash
python3 scripts/compact-campus-glb.py public/assets /path/to/compact-assets
```

脚本输出六份 GLB。把输出目录中的 `zones/` 和 `colliders/` 覆盖到发布资产目录，再递增资源版本标识并重新构建。

## 模型校核与重建入口

- [寿屏公园入口与石阶](scripts/connect-shouping-park.py)以[现有地面断面取样](scripts/inspect-shouping-park.mjs)和[公园参考范围](scripts/data/shouping-park-outline.json)作输入。[入口道路和植被净空](scripts/clear-shouping-park-approach.py)可在同版蓝场资源上重放。
- [天象馆蓝场分组](scripts/rebuild-blue-court-groups.py)按配准参数重建两组场坪、漆面和篮架。[北区场坪写入](scripts/patch-north-basketball-courts.py)的实测补片及命令位于共享任务的 v28 验收记录。
- [宿舍楼号与步行落点更新](scripts/apply-dorm-landmarks.py)读取[地标和校道验收数据](scripts/data/north-dorm-connections-v28.json)。[第一饭堂门前接坪](scripts/apply-canteen-entry-seam.mjs)可在合版模型上追加同位置可见面和碰撞面。
- [校准校园比例](scripts/calibrate-campus-survey.py)、[校界裁切](scripts/clip-campus-boundary.py)与[重铺校道](scripts/revise-campus-roads.py)同步处理可视模型和碰撞。平面比例以第 31 版校园定位图、早期定向图和后续校友标注核对。
- [西南坡地](scripts/grade-southwest-campus.py)结合已知场坪、校道与高程格网恢复坡地和接道。v23 发布验收读取理科楼可见屋脊以及男三上层广场的九个落脚面，核对至少 8 米的相对高差。
- [庆龄广场](scripts/relocate-qingling-square.py)、[双池与附房](scripts/complete-swimming-complex.py)、[庆龄堂正面](scripts/refine-qingling-gym-facade.py)和[升旗台配套用房](scripts/add-flag-court-service-building.py)分别处理本版重点片区。 [泳池围栏与入口](scripts/enclose-swimming-complex.py)围合大小泳池，文科楼侧可穿过北端附房进入池区。
- [三饭堂宽梯重建](scripts/rebuild-five-north-landings.py)从宽梯修订前的资产重新生成六跑五平台、花坛和两侧坡地，同时更新通行碰撞、地标接路和二维导览路径。
- [宽梯周边山坡生成](scripts/rebuild-stair-hillside.py)接收[原坡断面取样](scripts/inspect-north-stair-hillside.mjs)和[等高线约束计算](scripts/plan-north-stair-hillside.py)生成的坡面坐标，输出可视和碰撞面。[专项复核](scripts/verify-north-stair-hillside.py)比较改前改后，量测可见面与碰撞面并记录后续验收断面。
- [旧科学馆连续场坪](scripts/level-old-science-courts.py)保留三区篮球及长排球设施，把场间缝接为连续水泥和涂层。[清理泳池西侧旧树池](scripts/clear-pool-road-planters.mjs)裁掉庆龄堂后道内两个旧树池，沿用道路原碰撞。
- [学堂资产导出](scripts/export-v50-academies.py)、[牌坊连廊](scripts/connect-heritage-gate.py)和[地标更新](scripts/update-photo-landmarks.py)记录既有片区的生成入口。高二学堂的中部贴墙楼梯和西南后梯可从一楼走到四楼，临状元桥前楼为两层。逸仙湖畔图书馆、书香园、香山书房、旧艺术馆和天象馆亦结合实拍校正。

- [高二学堂立面修缮](scripts/patch-grade-two-finish.py)更新红砖、青瓦、檐廊板底、走廊地砖和窗框。[教室装修脚本](scripts/finish-academy-classrooms.py)以 v50 工程的门窗与楼板为输入，当时定位高一 26 间、高二 24 间教室。v23 沿用 v19 后的高一布局，后部三排共 34 间，临桥前楼两层，后部教学楼三层。[树枝净空脚本](scripts/clear-academy-foliage.py)根据逐间定位记录裁去穿入教室的枝叶。
- [学堂和湖岸实拍修缮](scripts/refine-academy-waterfront.py)更新学堂窗套、浅棕木匾与金字，补齐状元桥花箱及图书馆的临湖楼梯。[高二向书香园调位](scripts/align-grade-two-toward-garden.py)同步移动楼体、护栏碰撞和地标，将接道连接到原桥头。
- [庆龄广场与旗台](scripts/refit-qingling-plaza-and-stairs.py)按现场红框铺设广场。在初中教学楼旁做 11.2 米进深的两段石阶，沿旧科学馆屋檐留出通道。[初中教学楼、旧科学馆和 L 形教学楼](scripts/align-middle-school-buildings.py)依据第 31 版确认图分栋建模。[校友楼和慕贞堂](scripts/align-v31-alumni-and-muzhen.py)分别落在图上对应的两个轮廓内。
- [中央篮球场和排球场](scripts/place-surveyed-central-courts.py)按卫星配准数据铺设三片篮球场和一条带两套线的排球场坪。[天象馆转盘侧三岔](scripts/shift-planetarium-road-fork.py)同步调整道路、旧引道和两处车道范围的碰撞。慕贞堂正门与牌坊同向，门前步道接原校道。
- [临湖艺术厅屋面](scripts/revise-art-hall-roofs.py)依据卫星图调整椭圆主馆、白顶音乐楼、高架连廊及棕顶附体。外轮廓和屋面构件尺寸按照片估建。木廊的通行及高架连廊下净高用碰撞模型复测。
- [艺术厅临湖侧门](scripts/open-art-hall-side-entrance.py)在原圆馆上开洞并补三级石阶。[木栈道右折延伸](scripts/extend-art-hall-waterfront.py)沿附楼临湖外墙接回馆外石铺地。两项脚本均从既有资产输出可视和碰撞 GLB。
- [男生三区 A 座](scripts/rebuild-boys-three-a-courtyard.py)保留约 39 米见方的六层回字结构，长边与第三饭堂平行，首层穿廊接原广场。[云顶路六场矩阵](scripts/raise-yunding-courts.py)按校友反馈将六场排成三列两排，公共场坪比饭堂门前低约 5 米，共用铺装与缓坡入口，外侧设挡墙和护栏。

更新模型时，应同步核对地标、碰撞模型和小地图。具体脚本参数记录在各脚本入口中。坐标定位以确认图为准，楼层构件、局部高程和台阶尺寸结合现有资料估算。

## 重点片区

- 旧校区中轴的前排两堂与牌坊正面齐线，中排两堂居于台地两侧，后排中轴是逸仙堂。牌坊与前排教学楼由两侧廊道相连。
- 高一学堂的中庭留空。高二学堂大堂朝状元桥，院侧保留带护栏的连续走廊。搜索「高一学堂教室」或「高二学堂教室」，点「从这里开始走」可从教室落点进入。教室家具和摆放按实拍估建。高三理科楼和文科楼按轮廓分别建为四层和三层，场坪用缓坡相接。
- 逸仙湖边的图书馆按一座连续建筑建模，包含弧形主体、横窗和临水楼梯塔。新科学馆位于兰溪湖西北侧陆地，入口坡道接状元桥北端。网球场附近主路保留分段台阶。
- 书香园保留月洞门、雕像院、廊亭和石拱桥，香山书房装有分格玻璃。天象馆正门朝转盘，旧艺术馆沿街可见弧形砖墙和玻璃门厅。

## 上游基础导出

校园核心三维底模来自 [Candy-985/modeling](https://github.com/Candy-985/modeling)，漫游引擎与基础网页模型来自 [Sulflower314/3d-jizhong](https://github.com/Sulflower314/3d-jizhong)。当前地标文件记录的上游 Web 底稿提交为 `1547bd89`。站内的项目概述、署名和 GitHub 链接位于「设置 → 关于项目」。加载时也可以打开同一面板。

历史基础导出以 `upstream_ref/中山纪念中学_漫游版.blend` 作为输入，由 [Blender 导出脚本](../blender_pipeline/export_upstream_web.py) 生成基础 Web 资产。其参数和依赖见脚本入口，[上游验收脚本](../blender_pipeline/qa/verify_web_export.py) 与[历史导出报告](public/assets/export_report.json) 对应该基础版本。此分支的修订模型则使用相应的 Blender 工程、定位图形和地形格网逐步更新。只启动或构建网页时，直接使用仓库中现成的发布资源。
