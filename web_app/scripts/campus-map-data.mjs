import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const landmarksSource = new URL('../public/assets/landmarks.json', import.meta.url);
const brickPathsSource = new URL('./data/grade-one-brick-path-walks.json', import.meta.url);
const moduleId = 'virtual:campus-map';

// Each guide follows the same points as a bidirectional release walk test.
function getGuides(data) {
  const brick = JSON.parse(readFileSync(brickPathsSource, 'utf8'))
    .find(({ name }) => name === '状元桥接高一红砖路（偏移 0 米）').points_xyz_m;
  const wide = data.road_rework_stage.north_terrace_and_stairs.stairs;
  const upperPlaza = data.landmarks.find(({ id }) => id === 'upper_plaza').walk_pos;
  const stairs = data.landmarks.find(({ id }) => id === 'terrace_stairs').walk_pos;
  const wideConnection = wide.walk_connections?.full_route ?? [
    ...[...wide.route].reverse(),
    [-387.8, stairs[1], stairs[2]], [-391.1, stairs[1], stairs[2]],
    [-394.5, upperPlaza[1], stairs[2]], [-398, upperPlaza[1], stairs[2]], upperPlaza,
  ];
  const topOfStairs = wideConnection.findIndex((point) => (
    Math.hypot(...point.map((axis, index) => axis - wide.route[0][index])) < 0.08
  ));
  const art = data.local_revision.art_waterfront_v24.walks
    .find(({ name }) => name === '右转木栈道至附楼外').points_xyz_m;
  const guides = [
    {
      id: 'grade-one-brick-path', name: '高一学堂红砖路',
      note: '从接西侧校道的一端沿 5 米宽红砖路走到状元桥侧。',
      points: brick,
      stops: [
        { index: 0, name: '西侧校道接点' },
        { index: brick.length - 1, name: '状元桥侧红砖路口' },
      ],
    },
    {
      id: 'science-plaza-stairs', name: '理科楼宽梯至男三广场',
      note: `理科楼侧和男生三区上层广场之间有 ${wide.flight_count} 段台阶、${wide.intermediate_landings} 处休息平台。`,
      points: wideConnection,
      stops: [
        { index: 0, name: '理科楼侧梯脚' },
        { index: wide.walk_connections?.top_index ?? (topOfStairs >= 0 ? topOfStairs : wide.route.length - 1), name: '梯顶转入上层步道' },
        { index: wideConnection.length - 1, name: '男生三区上层广场' },
      ],
    },
    {
      id: 'art-lakeside-boardwalk', name: '艺术厅临湖木栈道',
      note: '木栈道在圆馆侧门外转向，沿附楼接到石铺地。',
      points: art,
      stops: [
        { index: 0, name: '圆馆侧门外' },
        { index: 6, name: '木栈道右折处' },
        { index: art.length - 1, name: '附楼外石铺地' },
      ],
    },
  ];
  const park = data.local_revision.shouping_park_access_v28;
  if (park) guides.push({
    id: 'shouping-park-entry',
    name: park.approach_side === 'left_from_gate' ? '逸仙堂左侧到寿屏公园' : '逸仙堂侧边到寿屏公园',
    note: park.approach_side === 'left_from_gate'
      ? '面向逸仙堂，从左侧石铺台坪进入。题字石两侧的石阶都通往上方平台。'
      : '从逸仙堂侧边绕到后山口，再沿模型中的石阶上坡。',
    points: park.route_xyz_m,
    stops: [
      { index: 0, name: '逸仙堂侧边' },
      { index: park.entry_stop_index, name: '寿屏公园入口' },
      { index: park.route_xyz_m.length - 1, name: park.upper_stop_name ?? '山径亭台前' },
    ],
  });
  return guides;
}

export function campusMapData() {
  return {
    name: 'campus-map-data',
    resolveId(id) {
      if (id === moduleId) return '\0' + moduleId;
    },
    load(id) {
      if (id !== '\0' + moduleId) return;
      this.addWatchFile(fileURLToPath(landmarksSource));
      this.addWatchFile(fileURLToPath(brickPathsSource));
      const data = JSON.parse(readFileSync(landmarksSource, 'utf8'));
      const { min, max, north_direction } = data.world_bounds;
      const landmarks = data.landmarks.map(({ id, name, category, zone, position, description, search_aliases }) => (
        { id, name, category, zone, position, description, search_aliases }
      ));
      const shoupingOutline = data.local_revision.shouping_park_access_v28?.park_outline_xz_m;
      return `export default ${JSON.stringify({ bounds: { min, max, north_direction }, landmarks, guides: getGuides(data), shoupingOutline })}`;
    },
  };
}
