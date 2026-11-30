'use client';

import { useEffect, useMemo, useRef, useState } from 'react';

import type { NodeRead } from '@/lib/api/types';
import { hitTest, layoutCells, utilizationColor, utilizationOf } from '@/lib/heatmap';

const CELL_SIZE = 18;
const GAP = 4;
/** Nodes that cannot take work are drawn faded instead of a second palette. */
const OFFLINE_ALPHA = 0.35;

const LEGEND = [
  { ratio: 0, label: '空闲' },
  { ratio: 0.5, label: '半载' },
  { ratio: 1, label: '满载' },
];

/**
 * One canvas instead of one DOM node per machine: a 1000-node fleet would be
 * 1000 boxes to lay out on every refresh, while this is a single paint pass.
 */
export function GpuHeatmap({ nodes }: { nodes: NodeRead[] }) {
  const holderRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [width, setWidth] = useState(0);
  const [hover, setHover] = useState<{ index: number; x: number; y: number } | null>(null);

  useEffect(() => {
    const holder = holderRef.current;
    if (!holder) return;
    setWidth(holder.clientWidth);
    const observer = new ResizeObserver((entries) => setWidth(entries[0].contentRect.width));
    observer.observe(holder);
    return () => observer.disconnect();
  }, []);

  const columns = Math.max(1, Math.floor((width + GAP) / (CELL_SIZE + GAP)));
  const layout = useMemo(
    () => layoutCells(nodes.length, columns, CELL_SIZE, GAP),
    [nodes.length, columns],
  );

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || layout.width === 0 || layout.height === 0) return;

    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(layout.width * dpr);
    canvas.height = Math.round(layout.height * dpr);
    canvas.style.width = `${layout.width}px`;
    canvas.style.height = `${layout.height}px`;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, layout.width, layout.height);

    for (const cell of layout.cells) {
      const node = nodes[cell.index];
      ctx.globalAlpha = node.status === 'online' ? 1 : OFFLINE_ALPHA;
      ctx.fillStyle = utilizationColor(utilizationOf(node));
      ctx.fillRect(cell.x, cell.y, cell.size, cell.size);
    }
    ctx.globalAlpha = 1;
  }, [layout, nodes]);

  function handleMove(event: React.MouseEvent<HTMLCanvasElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    const index = hitTest(layout.cells, event.clientX - rect.left, event.clientY - rect.top);
    setHover(index === null ? null : { index, x: event.clientX - rect.left, y: event.clientY - rect.top });
  }

  const idle = nodes.filter((node) => utilizationOf(node) === 0).length;
  const saturated = nodes.filter((node) => utilizationOf(node) === 1).length;
  const hovered = hover ? nodes[hover.index] : null;

  return (
    <div
      ref={holderRef}
      className="relative mt-4"
      onMouseLeave={() => setHover(null)}
    >
      <div className="mb-3 flex items-center gap-4 text-xs text-slate-500">
        {LEGEND.map((item) => (
          <span key={item.label} className="flex items-center gap-1.5">
            <span
              className="inline-block h-3 w-3 rounded-sm"
              style={{ backgroundColor: utilizationColor(item.ratio) }}
            />
            {item.label}
          </span>
        ))}
        <span className="ml-auto">淡色 = 非在线节点；单元格按 GPU 占用着色</span>
      </div>

      {/* Reserve room under the canvas so the tooltip never covers anything. */}
      <div className="relative pb-12">
        <canvas
          ref={canvasRef}
          role="img"
          aria-label={`GPU 利用率热力图：共 ${nodes.length} 个节点，${idle} 个空闲，${saturated} 个满载`}
          onMouseMove={handleMove}
        />

        {hover && hovered ? (
          <div
            className="pointer-events-none absolute z-10 whitespace-nowrap rounded-lg bg-slate-900 px-2.5 py-1.5 text-xs text-white shadow"
            style={{ left: hover.x + 12, top: hover.y + 12 }}
          >
            <div className="font-medium">{hovered.hostname}</div>
            <div className="text-slate-300">
              {hovered.gpu_used}/{hovered.gpu_total} 卡 · {hovered.status}
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}
