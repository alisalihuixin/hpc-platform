/**
 * Pure math for the GPU-utilization heatmap.
 *
 * Drawing is Canvas because the fleet can reach thousands of nodes: one DOM
 * element per node would be thousands of boxes to lay out and repaint, while a
 * Canvas redraw is a single paint pass. Everything that can be reasoned about
 * without a canvas (ratio, colour, layout, hit testing) lives here and is
 * unit-tested.
 */

export interface HeatmapCell {
  index: number;
  x: number;
  y: number;
  size: number;
}

export interface HeatmapLayout {
  cells: HeatmapCell[];
  width: number;
  height: number;
}

export function utilizationOf(node: { gpu_used: number; gpu_total: number }): number {
  if (node.gpu_total <= 0) return 0;
  return Math.min(1, Math.max(0, node.gpu_used / node.gpu_total));
}

type Rgb = [number, number, number];

const STOPS: { at: number; rgb: Rgb }[] = [
  { at: 0, rgb: [187, 247, 208] }, // green-200: idle
  { at: 0.5, rgb: [252, 211, 77] }, // amber-300: half
  { at: 1, rgb: [248, 113, 113] }, // red-400: saturated
];

function toHex([r, g, b]: Rgb): string {
  return `#${[r, g, b].map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')}`;
}

/** Linear interpolation across the three stops; input is clamped to [0, 1]. */
export function utilizationColor(ratio: number): string {
  const value = Math.min(1, Math.max(0, ratio));
  for (let i = 0; i < STOPS.length - 1; i += 1) {
    const left = STOPS[i];
    const right = STOPS[i + 1];
    if (value <= right.at) {
      const span = right.at - left.at;
      const t = span === 0 ? 0 : (value - left.at) / span;
      const rgb = left.rgb.map((channel, idx) => channel + (right.rgb[idx] - channel) * t) as Rgb;
      return toHex(rgb);
    }
  }
  return toHex(STOPS[STOPS.length - 1].rgb);
}

/** Grid layout in CSS pixels; `columns` is clamped to at least one. */
export function layoutCells(
  count: number,
  columns: number,
  cellSize: number,
  gap: number,
): HeatmapLayout {
  if (count <= 0) return { cells: [], width: 0, height: 0 };
  const cols = Math.max(1, Math.floor(columns));
  const cells: HeatmapCell[] = [];
  for (let index = 0; index < count; index += 1) {
    const col = index % cols;
    const row = Math.floor(index / cols);
    cells.push({
      index,
      x: col * (cellSize + gap),
      y: row * (cellSize + gap),
      size: cellSize,
    });
  }
  const rows = Math.ceil(count / cols);
  return {
    cells,
    width: cols * cellSize + (cols - 1) * gap,
    height: Math.max(0, rows * cellSize + (rows - 1) * gap),
  };
}

/** Index of the cell under a point, or null when the point lands in a gap. */
export function hitTest(cells: HeatmapCell[], x: number, y: number): number | null {
  for (const cell of cells) {
    if (x >= cell.x && x < cell.x + cell.size && y >= cell.y && y < cell.y + cell.size) {
      return cell.index;
    }
  }
  return null;
}
