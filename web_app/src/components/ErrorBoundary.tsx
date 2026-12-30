import { RotateCcw } from 'lucide-react';
import { Component, type ErrorInfo, type ReactNode } from 'react';

export function CampusRecovery({ title, description }: { title: string; description: string }) {
  return (
    <div className="fixed inset-0 z-[60] grid place-items-center bg-slate-950/50 p-4">
      <section role="alert" className="atlas-surface w-full max-w-sm rounded-xl p-5">
        <h2 className="text-lg font-semibold">{title}</h2>
        <p className="mb-4 mt-2 text-sm">{description}</p>
        <button type="button" className="atlas-button atlas-primary-button" onClick={() => window.location.reload()}>
          <RotateCcw size={17} aria-hidden="true" /> 重新加载校园
        </button>
      </section>
    </div>
  );
}

export class ErrorBoundary extends Component<{ children: ReactNode }, { hasError: boolean }> {
  state = { hasError: false };

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('[Campus UI] 界面渲染失败', error, info.componentStack);
  }

  render(): ReactNode {
    if (!this.state.hasError) return this.props.children;

    return (
      <CampusRecovery title="校园页面暂时中断" description="重新加载即可再次进入校园。" />
    );
  }
}
