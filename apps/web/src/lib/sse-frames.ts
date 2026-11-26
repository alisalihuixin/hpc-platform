/**
 * Pure SSE framing (extracted from the transport so it can be unit-tested).
 *
 * A stream chunk can split a frame anywhere - mid-header, mid-payload, or in the
 * middle of a CRLF - so parsing must keep the unfinished tail and prepend it to
 * the next read.
 */

export interface SseChunk {
  /** Complete `data:` payloads found in the buffer, in stream order. */
  events: string[];
  /** Unfinished tail to carry into the next read. */
  rest: string;
}

/**
 * Consume every complete frame in `buffer` and return the leftover tail.
 *
 * Comment frames (`: ping`) carry no `data:` line and are dropped; multi-line
 * `data:` fields are concatenated per the SSE spec.
 */
export function takeSseEvents(buffer: string): SseChunk {
  // Normalise once per read: a trailing "\r" stays in `rest` and is completed
  // by the next chunk, so a CRLF split across reads still collapses.
  const normalized = buffer.replace(/\r\n/g, '\n');
  const events: string[] = [];
  let rest = normalized;

  for (;;) {
    const boundary = rest.indexOf('\n\n');
    if (boundary < 0) break;

    const frame = rest.slice(0, boundary);
    rest = rest.slice(boundary + 2);

    const data = frame
      .split('\n')
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).trim())
      .join('');

    if (data) events.push(data);
  }

  return { events, rest };
}
