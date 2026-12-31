import ReactDOM from 'react-dom/client';
import { lazy, Suspense } from 'react';
import { ErrorBoundary } from './components/ErrorBoundary';
import { readCampusLink } from './utils/campusLink';
import './index.css';

const Campus = readCampusLink(window.location.href).view === 'map'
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
