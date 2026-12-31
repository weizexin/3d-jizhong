import ReactDOM from 'react-dom/client';
import { lazy, Suspense } from 'react';
import { resolveAssetUrl } from './engine/assetUrl';
import { ErrorBoundary } from './components/ErrorBoundary';
import { readCampusLink } from './utils/campusLink';
import './index.css';

const isMap = readCampusLink(window.location.href).view === 'map';
const Campus = isMap
  ? lazy(() => import('./components/CampusMap'))
  : lazy(() => import('./App'));

const rootElement = document.getElementById('root');
if (!rootElement) {
  throw new Error('找不到 #root 挂载节点');
}

ReactDOM.createRoot(rootElement).render(
  <ErrorBoundary>
    <Suspense fallback={<p className="grid h-full place-items-center" role="status">正在打开漫游纪中…</p>}>
      <Campus />
    </Suspense>
  </ErrorBoundary>,
);


function countPageView(): void {
  if (document.visibilityState !== 'visible') return;
  document.removeEventListener('visibilitychange', countPageView);
  const url = resolveAssetUrl(isMap ? 'api/visits?view=map' : 'api/visits?view=3d');
  void fetch(url, { method: 'POST', credentials: 'omit', keepalive: true, cache: 'no-store' })
    .catch(() => {});
}

if (import.meta.env.PROD) {
  document.addEventListener('visibilitychange', countPageView);
  countPageView();
}
