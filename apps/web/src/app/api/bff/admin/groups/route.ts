/**
 * BFF: one round trip for the admin group workspace.
 *
 * The page needs both the group list and the user directory to render member
 * pickers. Two API calls become one, the user payload is trimmed to the three
 * fields the picker renders, and the bearer token is forwarded instead of being
 * re-implemented here - this layer never holds credentials itself.
 */
import { NextResponse } from 'next/server';

const API_BASE = process.env.API_PROXY_TARGET ?? 'http://localhost:8000';

interface GroupListResponse {
  items: unknown[];
  total: number;
}

interface UserListResponse {
  items: { id: number; username: string; email: string }[];
  total: number;
}

export async function GET(request: Request): Promise<NextResponse> {
  const authorization = request.headers.get('authorization');
  if (!authorization) {
    return NextResponse.json({ detail: 'Not authenticated' }, { status: 401 });
  }

  const headers = { Authorization: authorization };
  const [groupsResponse, usersResponse] = await Promise.all([
    fetch(`${API_BASE}/api/v1/groups?skip=0&limit=200`, { headers, cache: 'no-store' }),
    fetch(`${API_BASE}/api/v1/users?skip=0&limit=200`, { headers, cache: 'no-store' }),
  ]);

  // Surface the first upstream failure unchanged: the page already knows how to
  // render 403 and 401, so the BFF must not invent a new error shape.
  const failed = !groupsResponse.ok ? groupsResponse : !usersResponse.ok ? usersResponse : null;
  if (failed) {
    const detail = await failed.json().catch(() => ({ detail: 'upstream request failed' }));
    return NextResponse.json(detail, { status: failed.status });
  }

  const groups = (await groupsResponse.json()) as GroupListResponse;
  const users = (await usersResponse.json()) as UserListResponse;

  return NextResponse.json({
    groups: groups.items,
    total: groups.total,
    users: users.items.map(({ id, username, email }) => ({ id, username, email })),
  });
}
