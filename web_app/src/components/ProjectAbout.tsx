import { ArrowUpRight, GitFork, X } from 'lucide-react';
import { useEffect, useRef } from 'react';

const FORK_URL = 'https://github.com/weizexin/3d-jizhong';
const SOURCE_PROJECTS = [
  { name: 'Candy-985/modeling', url: 'https://github.com/Candy-985/modeling', contribution: '校园 Blender 底模' },
  { name: 'Sulflower314/3d-jizhong', url: 'https://github.com/Sulflower314/3d-jizhong', contribution: '网页模型与漫游引擎' },
];

export function ProjectAbout({ open, onClose }: { open: boolean; onClose: () => void }) {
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
            这个校园漫游受 Candy-985 和 Sulflower314 的作品启发。我从 Sulflower314 的网页版创建了这个 fork，继续对照校园实拍、地图和校友提供的资料，补全地形、道路与建筑细节，也让浏览器里的校园漫游更好用。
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

          <details className="atlas-source-details">
            <summary>模型与地图资料</summary>
            <p>教学楼修订来自 v50 校园工程。兰溪湖和桥线依据已有的校位资料。地图底稿包含 <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap 贡献者</a>的数据。</p>
            <p>小地图等高线来自随附的地形格网。第三饭堂与理科楼的相对高程按校友核对值用于三维场坪和石阶。</p>
          </details>
        </>
      )}
    </dialog>
  );
}
