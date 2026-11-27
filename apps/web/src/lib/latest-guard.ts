/**
 * "Latest request wins" guard (extracted so the race can be unit-tested).
 *
 * Filter changes fire overlapping loads; without a guard the *older* response
 * can resolve last and overwrite the newer one. Each load takes a token and
 * only commits if no newer load has started since.
 */
export interface LatestGuard {
  /** Start a load; returns the token it must present before committing. */
  begin(): number;
  /** True when `token` still belongs to the newest load. */
  isCurrent(token: number): boolean;
}

export function createLatestGuard(): LatestGuard {
  let latest = 0;
  return {
    begin(): number {
      latest += 1;
      return latest;
    },
    isCurrent(token: number): boolean {
      return token === latest;
    },
  };
}
