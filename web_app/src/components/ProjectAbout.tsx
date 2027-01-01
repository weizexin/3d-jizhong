import { ArrowUpRight, GitFork, X } from 'lucide-react';
import { useEffect, useRef } from 'react';

const FORK_URL = 'https://github.com/weizexin/3d-jizhong';
const SOURCE_PROJECTS = [
  { name: 'Candy-985/modeling', url: 'https://github.com/Candy-985/modeling', contribution: '校园 Blender 底模' },
  { name: 'Sulflower314/3d-jizhong', url: 'https://github.com/Sulflower314/3d-jizhong', contribution: '网页模型与漫游引擎' },
];

const PHOTO_REQUESTS = [
  ['升旗台体育区', '从女生宿舍一侧拍球场、校道和器材室，最好能看到足球场交界与房后坡脚。'],
  ['三饭堂宽梯与男生三区', '从理科楼侧梯脚和顶广场分别拍宽梯两侧。希望能看到草坡、挡墙和校道路缘是怎样接起来的。'],
  ['云顶路球场', '沿路拍球场四周的挡墙、草坡和入口，最好能看到球坪与路面的高差。'],
  ['东门、东北门与天象馆旁蓝色球场', '从球场两端拍道路、校门和篮架，希望能数清场地并看出球场离路有多远。'],
  ['建军篮球馆和山上宿舍', '拍馆外球场的入口、边线，以及教工和男女宿舍的楼号、入户平台与上山路。'],
  ['新美术楼和艺术厅', '拍新美术楼与看台之间的通道，以及艺术厅至音乐教学楼连廊的门口和楼层。'],
  ['牌坊旁两层小楼', '拍正面、健身房入口和停放观光车的一侧。'],
  ['寿屏公园林中步道', '从入口双梯上平台开始，拍山路转折、围栏、山亭及公园远端的接路。'],
  ['逸仙堂与原膳堂', '补拍逸仙堂门前两方碑刻及其周围环境、孙中山浮雕正面近照，以及原膳堂靠逸仙堂一侧的完整外轮廓。'],
];

type ProjectAboutProps = { open: boolean; onClose: () => void; onContribute?: () => void };

export function ProjectAbout({ open, onClose, onContribute }: ProjectAboutProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (open && dialog && !dialog.open) {
      dialog.showModal();
    } else if (!open && dialog?.open) {
      dialog.close();
    }
  }, [open]);

  return (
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

          <section className="atlas-project-photo-requests" aria-labelledby="atlas-project-photo-title">
            <h3 id="atlas-project-photo-title">目前最缺的照片和资料</h3>
            <p>欢迎提供实拍，也欢迎用文字指出地图里需要修正的地方。</p>
            <ul>
              {PHOTO_REQUESTS.map(([place, details]) => (
                <li key={place}><strong>{place}</strong>　{details}</li>
              ))}
            </ul>
            {onContribute && (
              <button type="button" className="atlas-button" onClick={onContribute}>补充资料</button>
            )}
          </section>
        </>
      )}
    </dialog>
  );
}
