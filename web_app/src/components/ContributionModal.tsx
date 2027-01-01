import { Check, ImagePlus, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { CAMPUS_ASSET_REVISION, resolveAssetUrl } from '../engine/assetUrl';
import { useAppStore } from '../store/useAppStore';
import type { CameraViewpoint } from '../types';

const MAX_PHOTO_BYTES = 15 * 1024 * 1024;
const PHOTO_TYPES = 'image/jpeg,image/png,image/webp,image/gif,image/avif,image/heic,image/heif,.heic,.heif';

type Draft = { id: string; token: string; nextPhoto: number };
type Progress = { current: number; total: number } | 'saving';
type MapContext = { landmarkId?: string; viewpoint?: CameraViewpoint };

class SubmissionError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

function responseError(payload: unknown): string | undefined {
  if (payload && typeof payload === 'object' && 'error' in payload && typeof payload.error === 'string') {
    return payload.error;
  }
}

async function sendContribution(
  path: string,
  init: RequestInit,
  signal: AbortSignal,
  timeoutMs = 25_000,
): Promise<unknown> {
  const request = new AbortController();
  const abort = () => request.abort();
  if (signal.aborted) abort();
  else signal.addEventListener('abort', abort, { once: true });
  const timeout = window.setTimeout(abort, timeoutMs);
  try {
    const response = await fetch(resolveAssetUrl(`api/contributions${path}`), { ...init, signal: request.signal });
    const payload: unknown = await response.json().catch(() => null);
    if (!response.ok || payload === null) {
      const message = responseError(payload) ??
        (response.status === 413 ? '单张照片不能超过 15 MB。' : '提交暂时失败，请重试。');
      throw new SubmissionError(message, response.status);
    }
    return payload;
  } catch (error) {
    if (error instanceof SubmissionError) throw error;
    throw new Error(request.signal.aborted ? '连接超时，请重试。' : '无法连接提交服务，请检查网络后重试。');
  } finally {
    window.clearTimeout(timeout);
    signal.removeEventListener('abort', abort);
  }
}

function startDraft(payload: unknown): Draft {
  if (!payload || typeof payload !== 'object' || !('id' in payload) || !('token' in payload) ||
      typeof payload.id !== 'string' || !payload.id || typeof payload.token !== 'string' || !payload.token) {
    throw new Error('提交服务没有返回有效凭据，请重试。');
  }
  return { id: payload.id, token: payload.token, nextPhoto: 0 };
}

function fileSize(bytes: number): string {
  return bytes < 1024 * 1024 ? `${Math.ceil(bytes / 1024)} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function ContributionModal({ open, onClose, initialLocation, mapLandmarkId, requestHint }: {
  open: boolean;
  onClose: () => void;
  initialLocation: string;
  mapLandmarkId?: string;
  requestHint?: string;
}) {
  const [location, setLocation] = useState('');
  const [details, setDetails] = useState('');
  const [nickname, setNickname] = useState('');
  const [creditOnGithub, setCreditOnGithub] = useState(false);
  const [allowPhotoDisplay, setAllowPhotoDisplay] = useState(false);
  const [mapContext, setMapContext] = useState<MapContext>({});
  const [attachMapContext, setAttachMapContext] = useState(true);
  const [photos, setPhotos] = useState<File[]>([]);
  const [selectionError, setSelectionError] = useState('');
  const [error, setError] = useState('');
  const [progress, setProgress] = useState<Progress | null>(null);
  const [receipt, setReceipt] = useState('');
  const dialog = useRef<HTMLDialogElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const successHeading = useRef<HTMLHeadingElement>(null);
  const draft = useRef<Draft | null>(null);
  const operation = useRef<AbortController | null>(null);
  const rememberedLocation = useRef(initialLocation);

  useEffect(() => {
    const element = dialog.current;
    if (!open || !element) return;
    if (!element.open) element.showModal();
    closeButton.current?.focus();
    return () => element.close();
  }, [open]);

  useEffect(() => {
    return () => operation.current?.abort();
  }, []);

  useEffect(() => {
    if (receipt && open) successHeading.current?.focus();
  }, [receipt, open]);

  useEffect(() => {
    if (open && !receipt && !operation.current && !draft.current) {
      const previous = rememberedLocation.current;
      setLocation((value) => value === previous || value === '' ? initialLocation : value);
      rememberedLocation.current = initialLocation;
      const { engine, selectedLandmark } = useAppStore.getState();
      setMapContext(requestHint ? { landmarkId: mapLandmarkId } : {
        landmarkId: mapLandmarkId ?? selectedLandmark?.id,
        viewpoint: engine?.getCameraViewpoint() ?? undefined,
      });
    }
  }, [initialLocation, mapLandmarkId, open, receipt, requestHint]);

  const invalidateDraft = () => {
    draft.current = null;
    setError('');
  };

  const addPhotos = (files: FileList | null) => {
    if (!files?.length) return;
    const accepted: File[] = [];
    const rejected: string[] = [];
    for (const file of files) {
      if (file.size <= 0 || file.size > MAX_PHOTO_BYTES) rejected.push(file.name);
      else accepted.push(file);
    }
    if (accepted.length) {
      invalidateDraft();
      setAllowPhotoDisplay(false);
      setPhotos((current) => [...current, ...accepted]);
    }
    setSelectionError(rejected.length ?
      `未添加 ${rejected.join('、')}。请选择大小在 15 MB 以内的非空图片。` : '');
  };

  const close = () => {
    if (receipt) {
      setReceipt('');
      setLocation('');
      setDetails('');
      setNickname('');
      setCreditOnGithub(false);
      setAllowPhotoDisplay(false);
      setAttachMapContext(true);
      setPhotos([]);
      setSelectionError('');
    }
    onClose();
  };

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (operation.current) return;

    const note = details.trim();
    const submittedNickname = nickname.trim();
    if (!note && photos.length === 0) {
      setError('请填写纠错或补充说明，也可以直接添加照片。');
      return;
    }
    const controller = new AbortController();
    const { signal } = controller;
    operation.current = controller;
    setError('');
    const nextPhoto = draft.current?.nextPhoto ?? 0;
    setProgress(nextPhoto < photos.length ? { current: nextPhoto + 1, total: photos.length } : 'saving');
    try {
      if (!draft.current) {
        draft.current = startDraft(await sendContribution('', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            location: location.trim(),
            details: note,
            photoCount: photos.length,
            nickname: submittedNickname,
            creditOnGithub: Boolean(submittedNickname) && creditOnGithub,
            allowPhotoDisplay: Boolean(photos.length) && allowPhotoDisplay,
            modelVersion: CAMPUS_ASSET_REVISION,
            ...(attachMapContext ? mapContext : {}),
          }),
        }, signal));
      }
      const current = draft.current;
      const path = `/${encodeURIComponent(current.id)}`;
      const authorization = `Bearer ${current.token}`;
      while (current.nextPhoto < photos.length) {
        const index = current.nextPhoto;
        const photo = photos[index];
        setProgress({ current: index + 1, total: photos.length });
        await sendContribution(`${path}/photos/${index}`, {
          method: 'PUT',
          headers: { Authorization: authorization, 'X-Photo-Name': encodeURIComponent(photo.name) },
          body: photo,
        }, signal, 180_000);
        current.nextPhoto += 1;
      }
      setProgress('saving');
      await sendContribution(`${path}/complete`, { method: 'POST', headers: { Authorization: authorization } }, signal);
      setReceipt(current.id);
      draft.current = null;
      useAppStore.getState().showToast('反馈已提交');
    } catch (failure) {
      if (!signal.aborted) {
        const expired = draft.current && failure instanceof SubmissionError && [404, 410].includes(failure.status);
        if (expired) draft.current = null;
        setError(expired ? '提交已过期，请重新提交。' : failure instanceof Error ? failure.message : '提交失败，请重试。');
      }
    } finally {
      operation.current = null;
      if (!signal.aborted) setProgress(null);
    }
  };

  if (!open) return null;

  const progressText = progress === 'saving' ? '正在保存资料…' :
    progress ? `正在上传第 ${progress.current} 张，共 ${progress.total} 张…` : '';

  return (
    <dialog
      ref={dialog}
      className="atlas-surface atlas-contribution-dialog jz-sheet-scroll"
      aria-labelledby="atlas-contribution-title"
      onCancel={(event) => { event.preventDefault(); close(); }}
    >
      <div className="atlas-panel-heading">
        <h2 id="atlas-contribution-title">补充校园资料</h2>
        <button ref={closeButton} type="button" className="atlas-button atlas-icon-button" onClick={close} aria-label="关闭补充资料">
          <X size={18} aria-hidden="true" />
        </button>
      </div>
      {receipt ? (
        <section className="atlas-contribution-receipt">
          <Check size={24} aria-hidden="true" />
          <h3 ref={successHeading} tabIndex={-1}>反馈已提交</h3>
          <p>提交编号 <span className="break-all font-mono">{receipt}</span></p>
          <button type="button" className="atlas-button atlas-primary-button" onClick={close}>完成</button>
        </section>
      ) : (
        <form onSubmit={submit}>
          <p className="atlas-panel-note">{requestHint ?? '发现地点、楼名、楼层、道路走向或坡度有出入，欢迎告诉我们。可以只提交文字，照片选填。'}</p>
          <fieldset disabled={Boolean(progress)} className="atlas-contribution-fields">
            <label>
              <span>地点 <small>选填</small></span>
              <input value={location} maxLength={160} placeholder="例如艺术厅侧门" onChange={(event) => {
                setLocation(event.currentTarget.value);
                if (event.currentTarget.value.trim() !== initialLocation) setAttachMapContext(false);
                invalidateDraft();
              }} />
            </label>
            {mapContext.landmarkId || mapContext.viewpoint ? (
              <label className="atlas-contribution-credit">
                <input type="checkbox" checked={attachMapContext} onChange={(event) => {
                  setAttachMapContext(event.currentTarget.checked);
                  invalidateDraft();
                }} />
                <span>{mapContext.viewpoint ? '附上当前三维视角，方便定位' : requestHint ? '附上此征集地点的位置' : '附上当前地标的位置'}</span>
              </label>
            ) : null}
            <label>
              <span>纠错或补充说明</span>
              <textarea value={details} maxLength={6000} rows={4} placeholder="写下哪里有出入、实际是什么样" onChange={(event) => {
                setDetails(event.currentTarget.value);
                invalidateDraft();
              }} />
            </label>
            <div className="atlas-contribution-photos">
              <label className="atlas-button atlas-photo-picker">
                <ImagePlus size={17} aria-hidden="true" />
                添加照片
                <input type="file" className="sr-only" multiple accept={PHOTO_TYPES} aria-describedby="atlas-photo-limit" onChange={(event) => {
                  addPhotos(event.currentTarget.files);
                  event.currentTarget.value = '';
                }} />
              </label>
              <span id="atlas-photo-limit" className="atlas-panel-note">选填，可多选，每张最多 15 MB</span>
            </div>
            {selectionError ? <p className="atlas-contribution-error" role="alert">{selectionError}</p> : null}
            {photos.length ? (
              <>
                <ul className="atlas-attachment-list" aria-label="已添加的照片">
                  {photos.map((photo, index) => (
                    <li key={index}>
                      <span className="atlas-attachment-name" title={photo.name}>{photo.name}</span>
                      <span className="atlas-attachment-size">{fileSize(photo.size)}</span>
                      <button type="button" className="atlas-button atlas-icon-button" aria-label={`移除 ${photo.name}`} onClick={() => {
                        setPhotos((current) => current.filter((_, photoIndex) => photoIndex !== index));
                        setAllowPhotoDisplay(false);
                        setSelectionError('');
                        invalidateDraft();
                      }}>
                        <X size={15} aria-hidden="true" />
                      </button>
                    </li>
                  ))}
                </ul>
                <label className="atlas-contribution-credit">
                  <input type="checkbox" checked={allowPhotoDisplay} onChange={(event) => {
                    setAllowPhotoDisplay(event.currentTarget.checked);
                    invalidateDraft();
                  }} />
                  <span>同意这次上传的照片经审核后在校园地图公开展示</span>
                </label>
              </>
            ) : null}
            <label>
              <span>昵称 <small>选填</small></span>
              <input value={nickname} maxLength={40} onChange={(event) => {
                const value = event.currentTarget.value;
                setNickname(value);
                if (!value.trim()) setCreditOnGithub(false);
                invalidateDraft();
              }} />
            </label>
            <label className="atlas-contribution-credit">
              <input type="checkbox" checked={creditOnGithub} disabled={!nickname.trim()} onChange={(event) => {
                setCreditOnGithub(event.currentTarget.checked);
                invalidateDraft();
              }} />
              <span>同意在 GitHub 贡献者名单显示此昵称</span>
            </label>
          </fieldset>
          {error ? <p className="atlas-contribution-error" role="alert">{error}</p> : null}
          <footer className="atlas-contribution-actions">
            <p role="status" className="atlas-panel-note">{progressText}</p>
            <button type="submit" className="atlas-button atlas-primary-button" disabled={Boolean(progress)}>
              {progress ? '正在提交' : error ? '重新提交' : '提交反馈'}
            </button>
          </footer>
        </form>
      )}
    </dialog>
  );
}
