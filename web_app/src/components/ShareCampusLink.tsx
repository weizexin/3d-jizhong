import { Link2, X } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';

export function ShareCampusLink({ label, href }: { label: string; href: () => string | null }) {
  const [link, setLink] = useState('');
  const [copied, setCopied] = useState(false);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    if (link && !dialogRef.current?.open) dialogRef.current?.showModal();
  }, [link]);

  const open = () => {
    const value = href();
    if (!value) return;
    setCopied(false);
    setLink(value);
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link);
      setCopied(true);
    } catch {
      dialogRef.current?.querySelector('input')?.select();
    }
  };

  return (
    <>
      <button type="button" className="atlas-button" onClick={open} aria-haspopup="dialog" aria-label={label} title={label}>
        <Link2 size={16} aria-hidden="true" /> <span>{label}</span>
      </button>
      <dialog
        ref={dialogRef}
        className="atlas-surface atlas-project-dialog"
        aria-labelledby={titleId}
        onClose={() => setLink('')}
        onKeyDown={(event) => event.stopPropagation()}
      >
        <div className="atlas-panel-heading">
          <h2 id={titleId}>{label}</h2>
          <button type="button" className="atlas-button atlas-icon-button" onClick={() => dialogRef.current?.close()} aria-label="关闭分享">
            <X size={17} aria-hidden="true" />
          </button>
        </div>
        <input
          className="mt-4 w-full select-all rounded-md border border-[#a8bcaf] bg-white px-3 py-2.5 text-base"
          aria-label="分享链接"
          type="text"
          value={link}
          readOnly
          onFocus={(event) => event.currentTarget.select()}
        />
        <button type="button" className="atlas-button atlas-primary-button mt-3" onClick={() => void copy()}>复制链接</button>
        <span className="ml-3 text-sm" role="status">{copied ? '已复制' : ''}</span>
      </dialog>
    </>
  );
}
