import { useEffect, useState } from 'react';
import { useIsMobile } from '../hooks/useIsMobile';
import { useAppStore } from '../store/useAppStore';

export function WalkHints() {
  const isMobile = useIsMobile();
  const mode = useAppStore((state) => state.mode);
  const engine = useAppStore((state) => state.engine);
  const freeLook = useAppStore((state) => state.freeLook);
  const setFreeLook = useAppStore((state) => state.setFreeLook);
  const [locked, setLocked] = useState(false);
  const [lockFailed, setLockFailed] = useState(false);

  useEffect(() => {
    if (isMobile || mode !== 'walk') return;
    const syncLock = () => setLocked(engine?.isFreeLookActive() ?? false);
    const reportError = () => setLockFailed(true);
    syncLock();
    document.addEventListener('pointerlockchange', syncLock);
    document.addEventListener('pointerlockerror', reportError);
    return () => {
      document.removeEventListener('pointerlockchange', syncLock);
      document.removeEventListener('pointerlockerror', reportError);
    };
  }, [engine, isMobile, mode]);

  if (isMobile) return null;

  return (
    <div className="atlas-surface atlas-walk-hints">
      {mode === 'walk' ? (
        <>
          <span><kbd>WASD</kbd> 移动</span>
          <span><kbd>Shift</kbd> 疾跑</span>
          <span><kbd>空格</kbd> 跳跃</span>
          {locked ? (
            <span className="atlas-freelook-active" role="status"><kbd>Esc</kbd> 退出环顾</span>
          ) : (
            <button type="button" className="atlas-button atlas-freelook-button" aria-label="启动自由环顾"
              onClick={() => {
                setLockFailed(false);
                setFreeLook(true);
                if (!engine?.activateFreeLook()) {
                  setFreeLook(false);
                  setLockFailed(true);
                }
              }}>自由环顾</button>
          )}
          {freeLook && !locked ? (
            <button type="button" className="atlas-button atlas-freelook-button" onClick={() => {
              setFreeLook(false);
              setLockFailed(false);
            }}>恢复拖动</button>
          ) : null}
          {!locked && lockFailed ? <span role="status">鼠标锁定未成功，可按住拖动</span> : null}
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
