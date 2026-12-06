/**
 * Source doc client — fetch from backend when available, fall back to
 * static corpus.ts (used by the Vite mock middleware when no backend is up).
 *
 * This keeps dev and production on the same code path: backend lives at
 * VITE_API_BASE_URL (or relative `/api/v1/assistant/docs/*` when unset).
 */

import { API, isBackendConfigured } from './config'
import { SOURCE_DOCS, type SourceDoc } from '@shared/corpus'

const PARAGRAPH_SPLIT = /\n\s*\n/

export interface SourceDocAPI {
  id: number
  doc_id: string
  title: string
  body: string
  tags: string
  created_at: string
}

function apiToSourceDoc(d: SourceDocAPI): SourceDoc {
  const paragraphs = d.body
    .trim()
    .split(PARAGRAPH_SPLIT)
    .filter((p) => p.length > 0)
    .map((text: string, i: number) => ({
      anchor: `p-${i + 1}`,
      heading: `第 ${i + 1} 段`,
      text: text.trim(),
    }))
  return {
    id: d.doc_id,
    title: d.title,
    category: d.tags.split(',').map((t) => t.trim()).filter(Boolean)[0] ?? '原文库',
    updatedAt: d.created_at.slice(0, 10),
    paragraphs,
  }
}

const memo = new Map<string, SourceDoc>()
const inflight = new Map<string, Promise<SourceDoc | undefined>>()

async function fetchDocFromBackend(docId: string): Promise<SourceDoc | undefined> {
  if (inflight.has(docId)) return inflight.get(docId)
  const p = (async () => {
    try {
      const resp = await fetch(API.doc(docId))
      if (!resp.ok) return undefined
      const data = (await resp.json()) as SourceDocAPI
      const doc = apiToSourceDoc(data)
      memo.set(docId, doc)
      return doc
    } catch {
      return undefined
    }
  })()
  inflight.set(docId, p)
  try {
    return await p
  } finally {
    inflight.delete(docId)
  }
}

function findStatic(docId: string): SourceDoc | undefined {
  return SOURCE_DOCS.find((d) => d.id === docId)
}

export async function fetchSourceDoc(docId: string): Promise<SourceDoc | undefined> {
  if (memo.has(docId)) return memo.get(docId)
  const backend = await fetchDocFromBackend(docId)
  if (backend) return backend
  const staticDoc = findStatic(docId)
  if (staticDoc) memo.set(docId, staticDoc)
  return staticDoc
}

/**
 * Synchronous version — only consults static corpus + memo.
 * Used for the SourceSheet which opens instantly and prefers fast fallbacks.
 */
export function findDocSync(docId: string): SourceDoc | undefined {
  return memo.get(docId) ?? findStatic(docId)
}

export { isBackendConfigured }
export type { SourceDoc } from '@shared/corpus'
