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
      <p>第一次来，可以先在平面图找楼或选一条步行路线，再进入三维。三维中可切换「鸟瞰」「步行」「巡游」，顶部「设置」可调光照、画质和步行速度。</p>
      <dl>
        <div><dt>电脑步行</dt><dd>用 WASD 或方向键移动，按住 Shift 疾跑，按空格跳跃。点「自由环顾」后，直接移动鼠标就能转头，按 Esc 退出。也可以按住鼠标拖动视角。</dd></div>
        <div><dt>手机步行</dt><dd>左下摇杆移动，推到外圈可疾跑。滑动右半屏看四周，右下按钮用于跳跃和回正。</dd></div>
        <div><dt>找路</dt><dd>用「地标」找楼。打开「平面图」可沿步行导览查看途经点，再从路线起点进入三维。</dd></div>
        <div><dt>看地势</dt><dd>在平面图打开「等高线」，放大后可查看海拔标注。切到三维可查看台阶、挡墙与道路的高低关系。</dd></div>
        <div><dt>反馈纠错</dt><dd>发现地图或模型有出入，可以点「补充资料」，用文字说明实际情况。照片选填。</dd></div>
      </dl>
    </dialog>
  );
}
