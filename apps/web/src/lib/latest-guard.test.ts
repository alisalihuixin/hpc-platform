import { describe, expect, it } from 'vitest';

import { createLatestGuard } from './latest-guard';

describe('createLatestGuard', () => {
  it('treats the first load as current', () => {
    const guard = createLatestGuard();
    expect(guard.isCurrent(guard.begin())).toBe(true);
  });

  it('invalidates the previous load when a new one starts', () => {
    const guard = createLatestGuard();
    const first = guard.begin();
    const second = guard.begin();
    expect(guard.isCurrent(first)).toBe(false);
    expect(guard.isCurrent(second)).toBe(true);
  });

  it('models out-of-order responses: the slow older load loses', () => {
    const guard = createLatestGuard();
    const older = guard.begin();
    const newer = guard.begin();

    // The newer request resolves first, then the stale one arrives late.
    const applied: string[] = [];
    if (guard.isCurrent(newer)) applied.push('newer');
    if (guard.isCurrent(older)) applied.push('older');

    expect(applied).toEqual(['newer']);
  });

  it('keeps the token valid until another load begins', () => {
    const guard = createLatestGuard();
    const token = guard.begin();
    expect(guard.isCurrent(token)).toBe(true);
    expect(guard.isCurrent(token)).toBe(true);
  });
});
