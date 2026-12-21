'use client';

import { useCallback, useEffect, useState } from 'react';

import { ApiError, diagnosisApi } from '@/lib/api/client';
import type { DiagnosisReviewCreate, DiagnosisReviewRead } from '@/lib/api/types';
import { formatDateTime } from '@/lib/format';

interface Props {
  runId: number;
}

type Verdict = DiagnosisReviewCreate['verdict'];

export function DiagnosisReviewForm({ runId }: Props) {
  const [existing, setExisting] = useState<DiagnosisReviewRead | null>(null);
  const [verdict, setVerdict] = useState<Verdict>('correct');
  const [correctedCause, setCorrectedCause] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedAt, setSavedAt] = useState<string | null>(null);

  // 初次拉当前 verdict（如果有）
  useEffect(() => {
    void diagnosisApi
      .getReview(runId)
      .then((review) => {
        if (review) {
          setExisting(review);
          setVerdict(review.verdict);
          setCorrectedCause(review.corrected_cause ?? '');
        }
      })
      .catch((err: unknown) => {
        // 404 / never reviewed → leave existing=null, 正常。其他网络错误静默。
        if (err instanceof ApiError && err.status !== 404) return;
      });
  }, [runId]);

  const canSubmit =
    verdict === 'correct' || correctedCause.trim().length > 0;

  const handleSubmit = useCallback(async () => {
    if (!canSubmit || submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      const payload: DiagnosisReviewCreate = {
        verdict,
        corrected_cause: verdict === 'wrong' ? correctedCause.trim() : null,
      };
      const result = await diagnosisApi.upsertReview(runId, payload);
      setExisting(result);
      setSavedAt(formatDateTime(result.created_at));
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.message || `HTTP ${err.status}`
          : err instanceof Error
            ? err.message
            : '提交失败';
      setError(typeof message === 'string' ? message : JSON.stringify(message));
    } finally {
      setSubmitting(false);
    }
  }, [canSubmit, submitting, verdict, correctedCause, runId]);

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold text-slate-700">人工复核</h3>
        {existing ? (
          <span className="text-xs text-slate-500">
            已提交 · {savedAt ?? formatDateTime(existing.created_at)}
          </span>
        ) : (
          <span className="text-xs text-slate-500">未复核</span>
        )}
      </div>

      <p className="mt-1 text-xs text-slate-500">
        评估模型结论是否正确；错误时给出你认为的根因。同一条 run 的复核会覆盖（不产生重复）。
      </p>

      {/* verdict radio */}
      <div className="mt-3 flex flex-wrap gap-2">
        {(
          [
            { value: 'correct', label: '✅ 结论正确', hint: '不需要修正' },
            { value: 'wrong', label: '❌ 结论错误', hint: '请在下方填写正确根因' },
          ] as const
        ).map((opt) => {
          const selected = verdict === opt.value;
          return (
            <button
              key={opt.value}
              type="button"
              onClick={() => {
                setVerdict(opt.value);
                setError(null);
              }}
              className={[
                'rounded-lg border px-3 py-1.5 text-sm transition-colors',
                selected
                  ? opt.value === 'correct'
                    ? 'border-emerald-400 bg-emerald-50 text-emerald-800'
                    : 'border-rose-400 bg-rose-50 text-rose-800'
                  : 'border-slate-200 bg-white text-slate-600 hover:border-slate-300',
              ].join(' ')}
              aria-pressed={selected}
            >
              {opt.label}
            </button>
          );
        })}
      </div>

      {/* corrected_cause —— 只有 verdict='wrong' 时出现 */}
      {verdict === 'wrong' ? (
        <div className="mt-3">
          <label htmlFor={`corrected-${runId}`} className="text-xs font-medium text-slate-600">
            正确根因（必填）
          </label>
          <textarea
            id={`corrected-${runId}`}
            value={correctedCause}
            onChange={(e) => {
              setCorrectedCause(e.target.value);
              setError(null);
            }}
            rows={2}
            maxLength={255}
            placeholder="例如：ib 链路抖动，不是 switch 分区"
            className={[
              'mt-1 w-full rounded-lg border px-3 py-2 text-sm text-slate-800',
              'focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-50',
              !canSubmit && correctedCause.length === 0 ? 'border-amber-300' : 'border-slate-200',
            ].join(' ')}
          />
          <p className="mt-1 text-xs text-slate-400">
            {correctedCause.length}/255
          </p>
        </div>
      ) : null}

      {error ? (
        <p className="mt-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs text-rose-700">
          {error}
        </p>
      ) : null}

      <div className="mt-4 flex items-center justify-between">
        <button
          type="button"
          onClick={handleSubmit}
          disabled={!canSubmit || submitting}
          className={[
            'rounded-lg px-4 py-1.5 text-sm font-medium text-white transition-colors',
            !canSubmit || submitting
              ? 'cursor-not-allowed bg-slate-300'
              : 'bg-brand-600 hover:bg-brand-700',
          ].join(' ')}
        >
          {submitting ? '提交中…' : existing ? '更新复核' : '提交复核'}
        </button>

        {existing?.reviewer_id ? (
          <span className="text-xs text-slate-400">
            reviewer_id={existing.reviewer_id}
          </span>
        ) : null}
      </div>
    </div>
  );
}
