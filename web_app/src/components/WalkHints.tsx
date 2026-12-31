import { useIsMobile } from '../hooks/useIsMobile';
import { useAppStore } from '../store/useAppStore';

export function WalkHints() {
  const isMobile = useIsMobile();
  const mode = useAppStore((state) => state.mode);

  const freeLook = useAppStore((state) => state.freeLook);

  if (isMobile) return null;

  return (
    <div className="atlas-surface atlas-walk-hints">
      {mode === 'walk' ? (
        <>
          <span><kbd>WASD</kbd> 移动</span>
          <span><kbd>空格</kbd> 跳跃</span>
          <span>{freeLook ? '点击画面自由环顾，Esc 释放鼠标' : '拖动环视'}</span>
        </>
      ) : mode === 'tour' ? (
        <span>拖动或切换模式可退出巡游</span>
      ) : (
        <>
          <span>拖动旋转</span>
          <span>右键平移</span>
          <span>滚轮缩放</span>
        </>
      )}
    </div>
  );
}
