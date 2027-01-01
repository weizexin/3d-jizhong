import { ArrowUpRight, GitFork, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { ContributionModal } from './ContributionModal';

const FORK_URL = 'https://github.com/weizexin/3d-jizhong';
const SOURCE_PROJECTS = [
  { name: 'Candy-985/modeling', url: 'https://github.com/Candy-985/modeling', contribution: '校园 Blender 底模' },
  { name: 'Sulflower314/3d-jizhong', url: 'https://github.com/Sulflower314/3d-jizhong', contribution: '网页模型与漫游引擎' },
];

const PHOTO_REQUESTS = [
  ['艺术厅与音乐楼', '从连廊两头拍门口、楼层牌和两侧楼墙。也可以写下从哪一层走到哪一栋。隔湖拍摄时，请尽量带上木平台外角和岸线。', 'xiaoyoumei_art_museum'],
  ['西门岗亭与青少年邮局', '从校内拍邮局招牌、门柱和路边，再从转盘外侧拍景石与后方两栋楼。', 'west_gate_stone'],
  ['香山书房（文科楼旁）', '从上山路拍新址入口和平台接缝，再从侧面拍台阶、挡墙和平台边缘。', 'xiangshan_hillside_platform_v37'],
  ['第三饭堂', '从男生三区上层广场拍正门和首层柱廊，从侧面拍屋顶和入口高差。', 'third_canteen'],
  ['寿屏公园林中步道', '从入口双梯上平台开始，沿小路拍到第一个分岔，带上栏杆和转弯处。', 'shouping_park_entrance'],
  ['升旗台体育区', '从宿舍侧拍器材室背面的坡脚、路边和足球场交界。', 'flag_court_service_building'],
  ['云顶路球场北口', '从北口沿路拍挡墙、坡脚与路肩接缝。', 'yunding_basketball'],
  ['东门外接道', '从门内向外拍门楼、铺装终点和转弯处。', 'south_gate_tower'],
  ['东北门', '从校内拍门洞和校道的连接处，注明道路通向哪里。'],
  ['建军篮球馆', '从场边拍入口、外墙转角和球场边线。', 'jianjun_gym'],
  ['山上宿舍', '从公共道路拍楼号、入户平台与上山路，请避开住户和房间内部。'],
  ['新美术楼', '从看台一侧拍楼间通道、外墙转角和出入口。', 'new_fine_arts_27'],
  ['牌坊旁两层小楼', '正面拍健身房和停放观光车的两侧入口，带上楼梯。'],
  ['逸仙堂', '拍门前两方碑刻与周边环境，或补一张孙中山浮雕正面近照。', 'yixiantang'],
  ['原膳堂', '从逸仙堂一侧拍原膳堂的完整外轮廓与屋顶。'],
] as const;

type Request = typeof PHOTO_REQUESTS[number];

type ProjectAboutProps = { open: boolean; onClose: () => void; onContribute?: () => void };

export function ProjectAbout({ open, onClose, onContribute }: ProjectAboutProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  const [request, setRequest] = useState<Request>();
  const [visited, setVisited] = useState<Request[]>([]);
  const renderRequest = (item: Request) => (
    <li key={item[0]}>
      <strong>{item[0]}</strong>
      <p>{item[1]}</p>
      <button type="button" className="atlas-button" aria-label={`补充这里 · ${item[0]}`} onClick={() => {
        setVisited((items) => items.includes(item) ? items : [...items, item]);
        setRequest(item);
      }}>补充这里</button>
    </li>
  );

  useEffect(() => {
    const dialog = dialogRef.current;
    if (open && dialog && !dialog.open) {
      dialog.showModal();
    } else if (!open && dialog?.open) {
      dialog.close();
    }
  }, [open]);

  return (
    <>
      <dialog
        ref={dialogRef}
        className="atlas-surface atlas-project-dialog jz-sheet-scroll"
        aria-labelledby="atlas-project-title"
        onCancel={(event) => {
          event.preventDefault();
          onClose();
        }}
      >
        {open && (
          <>
            <div className="atlas-panel-heading">
              <h2 id="atlas-project-title">关于项目</h2>
              <button type="button" className="atlas-button atlas-icon-button" onClick={onClose} aria-label="关闭关于项目">
                <X size={18} aria-hidden="true" />
              </button>
            </div>

            <section className="atlas-project-photo-requests" aria-labelledby="atlas-project-photo-title">
              <h3 id="atlas-project-photo-title">目前最缺的照片和资料</h3>
              <p>选地点补充实拍，或只写文字说明。请避开人脸和个人信息。</p>
              <ul>{PHOTO_REQUESTS.slice(0, 3).map(renderRequest)}</ul>
              <details>
                <summary>更多地点（{PHOTO_REQUESTS.length - 3}）</summary>
                <ul>{PHOTO_REQUESTS.slice(3).map(renderRequest)}</ul>
              </details>
              {onContribute && (
                <button type="button" className="atlas-button" onClick={onContribute}>补充资料</button>
              )}
            </section>

            <p className="atlas-project-overview">
              我是中山纪念中学的校友，想让大家在浏览器里重走熟悉的校道。这个项目延续了 Candy-985 的校园模型和 Sulflower314 的网页漫游，依据校友的实拍、地图与回忆持续修订。
            </p>

            <a className="atlas-project-repository" href={FORK_URL} target="_blank" rel="noreferrer">
              <GitFork size={19} aria-hidden="true" />
              <span>在 GitHub 查看本项目</span>
              <ArrowUpRight size={16} aria-hidden="true" />
            </a>

            <section className="atlas-project-sources" aria-labelledby="atlas-project-sources-title">
              <h3 id="atlas-project-sources-title">原作与致谢</h3>
              <ul>
                {SOURCE_PROJECTS.map(({ name, url, contribution }) => (
                  <li key={name}>
                    <a href={url} target="_blank" rel="noreferrer">
                      <span>{name}</span>
                      <small>{contribution}</small>
                      <ArrowUpRight size={15} aria-hidden="true" />
                    </a>
                  </li>
                ))}
              </ul>
            </section>


          </>
        )}
      </dialog>
      {visited.map(([place, hint, id]) => (
        <ContributionModal key={place} open={open && request?.[0] === place}
          initialLocation={place} mapLandmarkId={id} requestHint={hint}
          onClose={() => setRequest(undefined)} />
      ))}
    </>
  );
}
