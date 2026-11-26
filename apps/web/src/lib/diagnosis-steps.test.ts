import { describe, expect, it } from 'vitest';

import type { DiagnosisStepRead } from './api/types';
import { mergeStep } from './diagnosis-steps';

function step(id: number, seq: number): DiagnosisStepRead {
  return {
    id,
    seq,
    node: 'plan',
    tool_name: null,
    args: null,
    result: null,
    latency_ms: 0,
    created_at: '2026-11-26T00:00:00Z',
  };
}

describe('mergeStep', () => {
  it('appends a new step', () => {
    const merged = mergeStep([step(1, 1)], step(2, 2));
    expect(merged.map((item) => item.seq)).toEqual([1, 2]);
  });

  it('ignores a replayed step with the same id', () => {
    const original = [step(1, 1), step(2, 2)];
    expect(mergeStep(original, step(2, 2))).toBe(original);
  });

  it('inserts out-of-order frames in seq order', () => {
    const merged = mergeStep([step(1, 1), step(3, 3)], step(2, 2));
    expect(merged.map((item) => item.seq)).toEqual([1, 2, 3]);
  });

  it('does not mutate the list it was given', () => {
    const original = [step(1, 1)];
    mergeStep(original, step(2, 2));
    expect(original).toHaveLength(1);
  });
});
