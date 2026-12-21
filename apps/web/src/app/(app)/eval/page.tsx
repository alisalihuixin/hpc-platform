'use client';

import { useCallback, useEffect, useState } from 'react';

import { ApiError, diagnosisApi } from '@/lib/api/client';

type EvalReport = {
  mode: string;
  model: string;
  prompt_version: string;
  generated_at: string;
  summary: EvalSummary;
  cases: unknown[];
};

type EvalSummary = {
  total: number;
  hits: number;
  hit_rate: number;
  trap_total: number;
  trap_hits: number;
  trap_hit_rate: number;
  avg_tool_calls: number;
  avg_tokens: number;
  p95_latency_ms: number;
  errors: number;
  skipped: number;
  reviewed_summary?: {
    reviewed_total: number;
    human_correct: number;
    human_wrong: number;
    agreement: number;
    agreement_rate: number;
    per_case: Record<string, { human_verdict: string; model_hit: boolean }>;
  };
};

type Mode = 'scripted' | 'deepseek';

export default function EvalPage() {
  const [mode, setMode] = useState<Mode>('scripted');
  const [report, setReport] = useState<EvalReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = useCallback(async (m: Mode) => {
    setLoading(true);
    setError(null);
    try {
      const data = (await diagnosisApi.runEval({
        mode: m,
        model: 'chat',
        merge_reviews: true,
      })) as EvalReport;
      setReport(data);
    } catch (err) {
      setError(
        err instanceof ApiError ? `${err.status}: ${err.message}` : (err as Error).message,
      );
    } finally {
      setLoading(false);
    }
  }, []);

  // 进页默认跑 scripted（ms 级）
  useEffect(() => {
    void run('scripted');
  }, [run]);

  return (
    <main className="mx-auto max-w-6xl px-6 py-8">
      <header className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">故障诊断 · 评估面板</h1>
          <p className="mt-1 text-sm text-slate-500">
            20 case harness — prompt d62-v4 · D64 人工复核回流合并
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => {
              setMode('scripted');
              void run('scripted');
            }}
            disabled={loading}
            className={[
              'rounded-lg px-4 py-1.5 text-sm font-medium transition-colors',
              mode === 'scripted'
                ? 'bg-brand-600 text-white'
                : 'bg-white text-slate-600 hover:border-brand-300 border border-slate-200',
            ].join(' ')}
          >
            {loading && mode === 'scripted' ? '跑离线基线…' : '离线 harness'}
          </button>
          <button
            type="button"
            onClick={() => {
              setMode('deepseek');
              void run('deepseek');
            }}
            disabled={loading}
            className={[
              'rounded-lg px-4 py-1.5 text-sm font-medium transition-colors',
              mode === 'deepseek'
                ? 'bg-indigo-600 text-white'
                : 'bg-white text-slate-600 hover:border-indigo-300 border border-slate-200',
            ].join(' ')}
          >
            {loading && mode === 'deepseek' ? '调 LLM 中…（~180s）' : '真实模型（deepseek-chat）'}
          </button>
        </div>
      </header>

      {error ? (
        <div className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2 text-sm text-rose-700">
          {error}
        </div>
      ) : null}

      {loading && !report ? (
        <p className="py-12 text-center text-slate-500">
          {mode === 'scripted' ? 'Harness 离线跑…（毫秒级）' : 'DeepSeek 真实评估跑…（预计 10-15 秒）'}
        </p>
      ) : null}

      {report ? <SummaryGrid report={report} /> : null}
      {report ? <ReviewedBanner report={report} /> : null}
      {report ? <CasesTable report={report} /> : null}
    </main>
  );
}

function SummaryGrid({ report }: { report: EvalReport }) {
  const s = report.summary;
  const hitRatePct = Math.round(s.hit_rate * 100);
  const trapHitRatePct = Math.round(
    s.trap_total ? (s.trap_hits / s.trap_total) * 100 : 0,
  );

  return (
    <section className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-4">
      <StatCard
        label="命中率"
        value={`${s.hits}/${s.total}`}
        sub={`${hitRatePct}%`}
        tone={hitRatePct >= 80 ? 'good' : hitRatePct >= 50 ? 'warn' : 'bad'}
      />
      <StatCard
        label="陷阱命中率"
        value={`${s.trap_hits}/${s.trap_total}`}
        sub={`${trapHitRatePct}%`}
        tone={trapHitRatePct >= 80 ? 'good' : trapHitRatePct >= 50 ? 'warn' : 'bad'}
      />
      <StatCard
        label="P95 延迟"
        value={`${s.p95_latency_ms} ms`}
        sub={`avg tokens ${s.avg_tokens}`}
      />
      <StatCard
        label="平均工具调用"
        value={`${s.avg_tool_calls}`}
        sub={`errors ${s.errors} / skipped ${s.skipped}`}
      />
      <p className="col-span-2 text-xs text-slate-400 md:col-span-4">
        {report.mode === 'scripted'
          ? '离线 harness：ground-truth 回放，必中（用来确认 judge 没退化）'
          : '真实模型评估：每次重新调用 LLM，结果可能波动'}
        {' · '}prompt_version <code className="rounded bg-slate-100 px-1 py-0.5 text-[11px] text-slate-700">{report.prompt_version}</code>
        {' · '}generated <span className="tabular-nums">{report.generated_at?.slice(0, 19)}</span>
      </p>
    </section>
  );
}

function StatCard({
  label,
  value,
  sub,
  tone,
}: {
  label: string;
  value: string;
  sub?: string;
  tone?: 'good' | 'warn' | 'bad';
}) {
  const toneClass =
    tone === 'good'
      ? 'text-emerald-600'
      : tone === 'warn'
        ? 'text-amber-600'
        : tone === 'bad'
          ? 'text-rose-600'
          : 'text-slate-900';
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="text-xs font-medium text-slate-500">{label}</div>
      <div className={`mt-1 text-2xl font-semibold tabular-nums ${toneClass}`}>{value}</div>
      {sub ? <div className="mt-0.5 text-xs text-slate-400">{sub}</div> : null}
    </div>
  );
}

function ReviewedBanner({ report }: { report: EvalReport }) {
  const rev = report.summary.reviewed_summary;
  if (!rev) return null;
  return (
    <section className="mb-6 rounded-xl border border-indigo-200 bg-indigo-50 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold text-indigo-900">人工复核合并</h3>
          <p className="mt-0.5 text-xs text-indigo-700">
            来自 diagnosis_reviews 表（<span className="tabular-nums">{rev.reviewed_total}</span> 条已复核）
          </p>
        </div>
        <div className="flex gap-3 text-sm">
          <Chip tone="good">人工正确 {rev.human_correct}</Chip>
          <Chip tone="bad">人工修正 {rev.human_wrong}</Chip>
          <Chip tone={rev.agreement_rate >= 0.8 ? 'good' : rev.agreement_rate >= 0.5 ? 'warn' : 'bad'}>
            模型↔人工 一致 {Math.round(rev.agreement_rate * 100)}% ({rev.agreement}/{rev.reviewed_total})
          </Chip>
        </div>
      </div>
    </section>
  );
}

function Chip({
  tone,
  children,
}: {
  tone: 'good' | 'warn' | 'bad' | 'neutral';
  children: React.ReactNode;
}) {
  const cls = {
    good: 'bg-emerald-100 text-emerald-800',
    warn: 'bg-amber-100 text-amber-800',
    bad: 'bg-rose-100 text-rose-800',
    neutral: 'bg-slate-100 text-slate-700',
  }[tone];
  return <span className={`rounded-full px-3 py-0.5 text-xs font-medium ${cls}`}>{children}</span>;
}

function CasesTable({ report }: { report: EvalReport }) {
  const revMap = report.summary.reviewed_summary?.per_case ?? {};
  return (
    <section className="overflow-hidden rounded-xl border border-slate-200 bg-white">
      <div className="border-b border-slate-200 px-4 py-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
        每 case 明细（{report.cases.length} 条）
      </div>
      <table className="w-full text-sm">
        <thead className="bg-slate-50 text-xs text-slate-500">
          <tr>
            <th className="px-3 py-2 text-left font-medium">script_key</th>
            <th className="px-3 py-2 text-center font-medium">模型命中</th>
            <th className="px-3 py-2 text-center font-medium">陷阱</th>
            <th className="px-3 py-2 text-center font-medium">steps</th>
            <th className="px-3 py-2 text-center font-medium">tokens</th>
            <th className="px-3 py-2 text-center font-medium">ms</th>
            <th className="px-3 py-2 text-center font-medium">人工复核</th>
          </tr>
        </thead>
        <tbody>
          {report.cases.map((raw: unknown) => {
            const c = raw as {
              script_key: string;
              trap: boolean;
              hit: boolean;
              tool_calls: number;
              tokens: number;
              latency_ms: number;
              status: string;
              error?: string | null;
            };
            const rv = revMap[c.script_key];
            return (
              <tr key={c.script_key} className="border-t border-slate-100 hover:bg-slate-50">
                <td className="px-3 py-2 font-mono text-xs text-slate-700">{c.script_key}</td>
                <td className="px-3 py-2 text-center">
                  {c.status !== 'succeeded' ? (
                    <span className="text-xs text-slate-400">error</span>
                  ) : c.hit ? (
                    <span className="text-emerald-600">✔</span>
                  ) : (
                    <span className="text-rose-600">✘</span>
                  )}
                </td>
                <td className="px-3 py-2 text-center">
                  {c.trap ? <span className="rounded bg-amber-100 px-1.5 text-[10px] text-amber-700">陷阱</span> : null}
                </td>
                <td className="px-3 py-2 text-center tabular-nums text-slate-600">{c.tool_calls}</td>
                <td className="px-3 py-2 text-center tabular-nums text-slate-600">{c.tokens}</td>
                <td className="px-3 py-2 text-center tabular-nums text-slate-600">{c.latency_ms}</td>
                <td className="px-3 py-2 text-center">
                  {rv ? (
                    rv.human_verdict === 'correct' ? (
                      <span className="text-xs text-emerald-600">人工✔</span>
                    ) : (
                      <span className="text-xs text-rose-600">人工修正</span>
                    )
                  ) : (
                    <span className="text-xs text-slate-300">—</span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}
