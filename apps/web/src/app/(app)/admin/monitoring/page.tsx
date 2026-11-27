'use client';

import { useCallback, useEffect, useState } from 'react';

import { Alert } from '@/components/ui/Alert';
import { emptyState, panel, tableFooter, tableHead, tableShell, th } from '@/components/ui/styles';
import { ApiError, telemetryApi } from '@/lib/api/client';
import type { TelemetrySummary } from '@/lib/api/types';

const VITAL_LABEL: Record<string, string> = {
  FCP: '首次内容绘制',
  LCP: '最大内容绘制',
  CLS: '布局偏移',
  INP: '交互延迟',
  TTFB: '首字节时间',
};

function formatValue(name: string, value: number): string {
  return name === 'CLS' ? value.toFixed(3) : `${Math.round(value)} ms`;
}

export default function MonitoringPage() {
  const [data, setData] = useState<TelemetrySummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await telemetryApi.summary(24));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '加载失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const samples = data?.vitals.reduce((total, row) => total + row.count, 0) ?? 0;
  const errorCount = data ? Object.values(data.errors).reduce((total, n) => total + n, 0) : 0;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold">前端监控</h1>
          <p className="mt-1 text-sm text-slate-500">
            浏览器上报的 Core Web Vitals 与未捕获异常，统计窗口为最近 {data?.window_hours ?? 24} 小时。
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-50"
        >
          刷新
        </button>
      </header>

      {error ? <Alert>{error}</Alert> : null}

      {loading ? (
        <p className="text-sm text-slate-400">加载中…</p>
      ) : !data || (data.vitals.length === 0 && errorCount === 0) ? (
        <div className={emptyState}>还没有上报数据，打开几个页面后再来看。</div>
      ) : (
        <>
          <section className="grid gap-3 sm:grid-cols-2">
            <div className={panel}>
              <div className="text-xs uppercase tracking-wide text-slate-400">指标样本</div>
              <div className="mt-1 text-2xl font-semibold text-slate-900">{samples}</div>
            </div>
            <div className={panel}>
              <div className="text-xs uppercase tracking-wide text-slate-400">未捕获异常</div>
              <div className="mt-1 text-2xl font-semibold text-slate-900">{errorCount}</div>
            </div>
          </section>

          <section>
            <h2 className="text-sm font-semibold text-slate-700">Core Web Vitals</h2>
            {data.vitals.length === 0 ? (
              <div className={`${emptyState} mt-3`}>窗口内没有指标上报。</div>
            ) : (
              <div className={`${tableShell} mt-3`}>
                <table className="w-full text-left text-sm">
                  <thead className={tableHead}>
                    <tr>
                      <th className={th}>指标</th>
                      <th className={th}>样本数</th>
                      <th className={th}>p75</th>
                      <th className={th}>p95</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.vitals.map((row) => (
                      <tr key={row.name}>
                        <td className="px-4 py-3">
                          <span className="font-mono text-slate-800">{row.name}</span>
                          <span className="ml-2 text-xs text-slate-400">
                            {VITAL_LABEL[row.name] ?? ''}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-slate-600">{row.count}</td>
                        <td className="px-4 py-3 font-medium text-slate-800">
                          {formatValue(row.name, row.p75)}
                        </td>
                        <td className="px-4 py-3 text-slate-600">
                          {formatValue(row.name, row.p95)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <div className={tableFooter}>p75 是 Google 判定「良好」的分位口径</div>
              </div>
            )}
          </section>

          <section>
            <h2 className="text-sm font-semibold text-slate-700">异常分布</h2>
            {Object.keys(data.errors).length === 0 ? (
              <div className={`${emptyState} mt-3`}>窗口内没有未捕获异常。</div>
            ) : (
              <div className={`${tableShell} mt-3`}>
                <table className="w-full text-left text-sm">
                  <thead className={tableHead}>
                    <tr>
                      <th className={th}>异常</th>
                      <th className={th}>次数</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {Object.entries(data.errors).map(([name, count]) => (
                      <tr key={name}>
                        <td className="px-4 py-3 font-mono text-slate-800">{name}</td>
                        <td className="px-4 py-3 text-slate-600">{count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
