import { ArrowUpRight, GitFork, X } from 'lucide-react';
import { useEffect, useRef } from 'react';

const FORK_URL = 'https://github.com/weizexin/3d-jizhong';
const SOURCE_PROJECTS = [
  { name: 'Candy-985/modeling', url: 'https://github.com/Candy-985/modeling', contribution: '校园 Blender 底模' },
  { name: 'Sulflower314/3d-jizhong', url: 'https://github.com/Sulflower314/3d-jizhong', contribution: '网页模型与漫游引擎' },
];

const PHOTO_REQUESTS = [
  ['升旗台体育区', '从女生宿舍一侧拍球场、校道和器材室，最好能看到足球场交界与房后坡脚。'],
  ['男生三区和云顶路球场', '沿路拍球场四周、挡墙和草坡，也欢迎能同时看到宽梯与上层广场的照片。'],
  ['建军篮球馆和山上宿舍', '拍馆外球场的入口、边线，以及教工和男女宿舍的楼号、入户平台与上山路。'],
  ['新美术楼和艺术厅', '拍新美术楼与看台之间的通道，以及艺术厅至音乐教学楼连廊的门口和楼层。'],
  ['牌坊旁两层小楼', '拍正面、健身房入口和停放观光车的一侧。'],
  ['寿屏公园与校园接壤处', '能辨认入口、道路和围墙位置的航拍、平面图或现场照片。'],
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
            我是中山纪念中学的校友。受 Candy-985 的校园模型和 Sulflower314 的网页版启发，我从原网页项目创建了这个 fork，和校友一起用实拍、地图与记忆把校园一点点补回来。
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
