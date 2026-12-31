import { X } from 'lucide-react';
import { useEffect, useState } from 'react';

export function PhotoComparison({ photo, onClose }: { photo: File; onClose: () => void }) {
  const [src, setSrc] = useState('');
  const [opacity, setOpacity] = useState(50);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const url = URL.createObjectURL(photo);
    setSrc(url);
    setFailed(false);
    return () => URL.revokeObjectURL(url);
  }, [photo]);

  return (
    <section aria-label="实拍机位对照">
      {src && !failed ? (
        <img
          src={src} alt="用于对照的本地实拍"
          className="pointer-events-none absolute inset-0 z-[12] h-full w-full object-contain"
          style={{ opacity: opacity / 100 }}
          onError={() => setFailed(true)}
        />
      ) : null}
      <div className="atlas-surface fixed left-1/2 top-[calc(var(--atlas-below-header)_+_6px)] z-[34] grid w-max max-w-[calc(100vw-26px)] -translate-x-1/2 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-2 rounded-lg px-3 py-1.5">
        {failed ? <p className="text-sm" role="status">这张照片无法打开</p> : (
          <label className="flex flex-wrap items-center gap-x-3 text-sm font-semibold">
            实拍叠加
            <input
              type="range" min={0} max={100} value={opacity} aria-valuetext={`${opacity}%`}
              className="w-24 accent-[#276459]"
              onChange={(event) => setOpacity(event.currentTarget.valueAsNumber)}
            />
          </label>
        )}
        <button type="button" className="atlas-button atlas-icon-button" aria-label="关闭实拍对照" onClick={onClose}>
          <X size={17} aria-hidden="true" />
        </button>
      </div>
    </section>
  );
}
