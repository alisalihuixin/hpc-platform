import { describe, expect, it } from 'vitest';

import { hitTest, layoutCells, utilizationColor, utilizationOf } from './heatmap';

describe('utilizationOf', () => {
  it('computes the used fraction', () => {
    expect(utilizationOf({ gpu_used: 2, gpu_total: 8 })).toBe(0.25);
  });

  it('treats a node without GPUs as idle instead of dividing by zero', () => {
    expect(utilizationOf({ gpu_used: 0, gpu_total: 0 })).toBe(0);
  });

  it('clamps out-of-range values', () => {
    expect(utilizationOf({ gpu_used: 12, gpu_total: 8 })).toBe(1);
    expect(utilizationOf({ gpu_used: -1, gpu_total: 8 })).toBe(0);
  });
});

describe('utilizationColor', () => {
  it('returns the exact stop colours at 0, 0.5 and 1', () => {
    expect(utilizationColor(0)).toBe('#bbf7d0');
    expect(utilizationColor(0.5)).toBe('#fcd34d');
    expect(utilizationColor(1)).toBe('#f87171');
  });

  it('interpolates between stops', () => {
    const quarter = utilizationColor(0.25);
    expect(quarter).toMatch(/^#[0-9a-f]{6}$/);
    expect(quarter).not.toBe(utilizationColor(0));
    expect(quarter).not.toBe(utilizationColor(0.5));
  });

  it('clamps values outside 0-1', () => {
    expect(utilizationColor(-2)).toBe(utilizationColor(0));
    expect(utilizationColor(7)).toBe(utilizationColor(1));
  });
});

describe('layoutCells', () => {
  it('lays cells out row by row', () => {
    const { cells, width, height } = layoutCells(5, 3, 20, 4);
    expect(cells.map((cell) => [cell.x, cell.y])).toEqual([
      [0, 0],
      [24, 0],
      [48, 0],
      [0, 24],
      [24, 24],
    ]);
    expect(width).toBe(68); // 3 * 20 + 2 * 4
    expect(height).toBe(44); // 2 * 20 + 1 * 4
  });

  it('never produces zero columns', () => {
    const { cells, width } = layoutCells(2, 0, 10, 2);
    expect(cells.map((cell) => cell.y)).toEqual([0, 12]);
    expect(width).toBe(10);
  });

  it('returns an empty layout for no nodes', () => {
    expect(layoutCells(0, 5, 10, 2)).toEqual({ cells: [], width: 0, height: 0 });
  });
});

describe('hitTest', () => {
  const { cells } = layoutCells(4, 2, 20, 4);

  it('finds the cell under a point', () => {
    expect(hitTest(cells, 0, 0)).toBe(0);
    expect(hitTest(cells, 30, 30)).toBe(3);
  });

  it('returns null in the gap between cells', () => {
    expect(hitTest(cells, 22, 5)).toBeNull();
    expect(hitTest(cells, -1, -1)).toBeNull();
  });
});
