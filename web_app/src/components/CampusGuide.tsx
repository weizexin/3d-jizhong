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
      <p>从底部选「鸟瞰」「步行」或「巡游」。顶部「设置」里可以换光照、调画质、开环境音或改步行速度。</p>
      <dl>
        <div><dt>电脑步行</dt><dd>W A S D 或方向键移动，Shift 疾跑，空格跳跃。按住鼠标拖动可环顾。也可以在设置里选「鼠标自由环顾」，点击画面后移动鼠标就能转头，按 Esc 释放。</dd></div>
        <div><dt>手机步行</dt><dd>左下摇杆移动，推到外圈可疾跑。滑动右半屏看四周，右下按钮用于跳跃和回正。</dd></div>
        <div><dt>找路</dt><dd>用「地标」找楼。打开「平面图」可沿步行导览查看途经点，再从路线起点进入三维。</dd></div>
      </dl>
    </dialog>
  );
}
