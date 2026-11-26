import { describe, expect, it } from 'vitest';

import { takeSseEvents } from './sse-frames';

describe('takeSseEvents', () => {
  it('extracts one complete frame and leaves nothing behind', () => {
    const { events, rest } = takeSseEvents('event: job.updated\ndata: {"job_id":1}\n\n');
    expect(events).toEqual(['{"job_id":1}']);
    expect(rest).toBe('');
  });

  it('keeps a half-received frame until the remainder arrives', () => {
    const first = takeSseEvents('event: job.updated\ndata: {"job');
    expect(first.events).toEqual([]);
    expect(first.rest).toBe('event: job.updated\ndata: {"job');

    const second = takeSseEvents(`${first.rest}_id":7}\n\n`);
    expect(second.events).toEqual(['{"job_id":7}']);
    expect(second.rest).toBe('');
  });

  it('parses several frames delivered in one chunk', () => {
    const { events } = takeSseEvents(
      'data: {"seq":1}\n\ndata: {"seq":2}\n\ndata: {"seq":3}\n\n',
    );
    expect(events).toEqual(['{"seq":1}', '{"seq":2}', '{"seq":3}']);
  });

  it('normalises CRLF and joins multi-line data', () => {
    const { events, rest } = takeSseEvents('data: {"a":1,\r\ndata: "b":2}\r\n\r\n');
    expect(events).toEqual(['{"a":1,"b":2}']);
    expect(rest).toBe('');
  });

  it('survives a CRLF split across two reads', () => {
    const first = takeSseEvents('data: {"seq":1}\r');
    expect(first.events).toEqual([]);
    const second = takeSseEvents(`${first.rest}\n\n`);
    expect(second.events).toEqual(['{"seq":1}']);
  });

  it('drops heartbeat comments that carry no data', () => {
    const { events, rest } = takeSseEvents(': ping\n\n: connected\n\n');
    expect(events).toEqual([]);
    expect(rest).toBe('');
  });
});
