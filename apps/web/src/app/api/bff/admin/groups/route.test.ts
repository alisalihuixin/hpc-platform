import { afterEach, describe, expect, it, vi } from 'vitest';

import { GET } from './route';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('GET /api/bff/admin/groups', () => {
  it('rejects a request without a bearer token', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);

    const response = await GET(new Request('http://localhost/api/bff/admin/groups'));

    expect(response.status).toBe(401);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('merges both upstream calls and trims the user payload', async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (url.includes('/groups')) {
        return jsonResponse({ items: [{ id: 1, name: 'team-alpha' }], total: 1 });
      }
      return jsonResponse({
        items: [{ id: 7, username: 'bob', email: 'bob@hpc.local', roles: [{ id: 1 }] }],
        total: 1,
      });
    });
    vi.stubGlobal('fetch', fetchMock);

    const response = await GET(
      new Request('http://localhost/api/bff/admin/groups', {
        headers: { authorization: 'Bearer token-1' },
      }),
    );

    expect(response.status).toBe(200);
    const body = await response.json();
    expect(body.groups).toEqual([{ id: 1, name: 'team-alpha' }]);
    expect(body.total).toBe(1);
    // `roles` is dropped: the picker only renders id / username / email.
    expect(body.users).toEqual([{ id: 7, username: 'bob', email: 'bob@hpc.local' }]);

    const [, init] = fetchMock.mock.calls[1] as unknown as [string, RequestInit];
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer token-1');
  });

  it('passes an upstream failure through with its status', async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (url.includes('/groups')) return jsonResponse({ detail: 'Not enough permissions' }, 403);
      return jsonResponse({ items: [], total: 0 });
    });
    vi.stubGlobal('fetch', fetchMock);

    const response = await GET(
      new Request('http://localhost/api/bff/admin/groups', {
        headers: { authorization: 'Bearer token-1' },
      }),
    );

    expect(response.status).toBe(403);
    expect(await response.json()).toEqual({ detail: 'Not enough permissions' });
  });
});
