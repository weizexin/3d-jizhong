import { BookOpen, X } from 'lucide-react';
import { useEffect, useRef } from 'react';
import './CampusGuide.css';

export function CampusGuide({ open, onClose }: { open: boolean; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    if (open && !element?.open) element?.showModal();
    if (!open && element?.open) element.close();
  }, [open]);

  return (
    <dialog ref={dialog} className="atlas-surface atlas-project-dialog campus-guide" aria-labelledby="campus-guide-title"
      onCancel={(event) => { event.preventDefault(); onClose(); }}
      onClick={(event) => { if (event.target === dialog.current) onClose(); }}>
      <div className="atlas-panel-heading">
        <h2 id="campus-guide-title"><BookOpen size={21} aria-hidden="true" /> 使用攻略</h2>
        <button className="atlas-button atlas-icon-button" type="button" aria-label="关闭使用攻略" onClick={onClose}>
          <X size={19} aria-hidden="true" />
        </button>
      </div>
      <p>第一次来，可以先用「平面图」找楼或选一条步行导览，再切到三维。用「鸟瞰」「步行」「巡游」切换视角，顶部「设置」可以换光照、调画质和步行速度。</p>
      <dl>
        <div><dt>电脑步行</dt><dd>W A S D 或方向键移动，Shift 疾跑，空格跳跃。点击步行界面的「自由环顾」，移动鼠标即可转头，按 Esc 退出。也可以按住鼠标拖动环顾。</dd></div>
        <div><dt>手机步行</dt><dd>左下摇杆移动，推到外圈可疾跑。滑动右半屏看四周，右下按钮用于跳跃和回正。</dd></div>
        <div><dt>找路</dt><dd>用「地标」找楼。打开「平面图」可沿步行导览查看途经点，再从路线起点进入三维。</dd></div>
        <div><dt>看地势</dt><dd>在平面图打开「等高线」，放大后可看部分粗线的海拔。台阶和挡墙的高差可切到三维看。</dd></div>
      </dl>
    </dialog>
  );
}
