/**
 * Client telemetry (JD: 线上监控 + 真实用户指标).
 *
 * Collects Core Web Vitals and uncaught errors, then posts them to the backend
 * with `keepalive` so the last measurement survives a page close. Failures are
 * swallowed: telemetry must never break the page it observes.
 */
import { onCLS, onFCP, onINP, onLCP, onTTFB, type Metric } from 'web-vitals';

import { apiBase, getAccessToken } from './api/client';

const ENDPOINT = '/api/v1/telemetry/events';
/** An error firing in a loop must not flood the endpoint. */
const ERROR_DEDUPE_MS = 10_000;

interface Payload {
  kind: 'vital' | 'error';
  name: string;
  value: number;
  rating?: string;
  path?: string;
  detail?: string;
}

let installed = false;
const reportedErrors = new Map<string, number>();

function send(payload: Payload): void {
  const token = getAccessToken();
  if (!token) return; // only authenticated pages report; avoids 401 churn
  void fetch(`${apiBase}${ENDPOINT}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: JSON.stringify({ ...payload, path: payload.path ?? window.location.pathname }),
    keepalive: true,
  }).catch(() => {
    // A dropped beacon is not worth an error in the console.
  });
}

function reportMetric(metric: Metric): void {
  send({
    kind: 'vital',
    name: metric.name,
    value: Math.round(metric.value * 100) / 100,
    rating: metric.rating,
  });
}

function reportError(name: string, detail: string): void {
  const now = Date.now();
  const last = reportedErrors.get(name) ?? 0;
  if (now - last < ERROR_DEDUPE_MS) return;
  reportedErrors.set(name, now);
  send({ kind: 'error', name, value: 0, detail: detail.slice(0, 500) });
}

/** Install listeners once per page load; safe to call from every render. */
export function installTelemetry(): void {
  if (installed || typeof window === 'undefined') return;
  installed = true;

  onFCP(reportMetric);
  onLCP(reportMetric);
  onCLS(reportMetric);
  onINP(reportMetric);
  onTTFB(reportMetric);

  window.addEventListener('error', (event) => {
    reportError(event.error?.name ?? event.message.slice(0, 32) ?? 'Error', event.message);
  });
  window.addEventListener('unhandledrejection', (event) => {
    const reason = event.reason;
    const detail =
      reason instanceof Error ? `${reason.name}: ${reason.message}` : String(reason);
    reportError('UnhandledRejection', detail);
  });
}
