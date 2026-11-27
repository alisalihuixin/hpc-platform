'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect } from 'react';

import { useAuth } from '@/components/AuthProvider';
import { installTelemetry } from '@/lib/telemetry';

const NAV_ITEMS = [
  { href: '/dashboard', label: '概览', adminOnly: false },
  { href: '/jobs', label: '作业', adminOnly: false },
  { href: '/jobs/new', label: '提交作业', adminOnly: false },
  { href: '/nodes', label: '节点', adminOnly: false },
  { href: '/usage', label: '我的用量', adminOnly: false },
  { href: '/reports', label: '月结报表', adminOnly: false },
  { href: '/diagnosis', label: '故障诊断', adminOnly: false },
  { href: '/admin/nodes', label: '节点管理', adminOnly: true },
  { href: '/admin/quotas', label: '配额管理', adminOnly: true },
  { href: '/admin/groups', label: '资源组', adminOnly: true },
  { href: '/admin/users', label: '用户管理', adminOnly: true },
  { href: '/admin/audit', label: '审计日志', adminOnly: true },
  { href: '/admin/monitoring', label: '前端监控', adminOnly: true },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, status, isAdmin, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();

  useEffect(() => {
    if (status === 'anonymous') {
      // Remember the intended page so login can return there.
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    }
  }, [status, router, pathname]);

  // Web vitals + uncaught errors; installs once per page load.
  useEffect(() => {
    installTelemetry();
  }, []);

  if (status !== 'authenticated' || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        正在校验登录状态…
      </div>
    );
  }

  const items = NAV_ITEMS.filter((item) => !item.adminOnly || isAdmin);

  // Longest matching prefix wins so /jobs/new does not also light up /jobs.
  const activeHref = items
    .filter((item) => pathname === item.href || pathname.startsWith(`${item.href}/`))
    .sort((a, b) => b.href.length - a.href.length)[0]?.href;

  return (
    <div className="flex min-h-screen">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-white focus:px-3 focus:py-2 focus:text-sm focus:shadow"
      >
        跳到主要内容
      </a>
      <aside className="hidden w-60 flex-col border-r border-slate-200 bg-white md:flex">
        <div className="flex h-16 items-center gap-2 border-b border-slate-200 px-5">
          <span className="grid h-8 w-8 place-items-center rounded-lg bg-brand-600 text-sm font-bold text-white">
            H
          </span>
          <span className="font-semibold">HPC Platform</span>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {items.map((item) => {
            const active = item.href === activeHref;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`block rounded-lg px-3 py-2 text-sm transition ${
                  active
                    ? 'bg-brand-50 font-medium text-brand-700'
                    : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="border-t border-slate-200 p-4 text-xs text-slate-500">
          M2 · 资源 / 配额 / 作业 / 计量
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-16 items-center justify-between border-b border-slate-200 bg-white px-6">
          <div className="text-sm text-slate-500">HPC 作业调度与计费管理平台</div>
          <div className="flex items-center gap-4">
            <div className="text-right text-sm leading-tight">
              <div className="font-medium">{user.full_name ?? user.username}</div>
              <div className="text-xs text-slate-500">
                {user.roles.map((role) => role.name).join(' / ')}
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                void logout().then(() => router.replace('/login'));
              }}
              className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm text-slate-600 transition hover:bg-slate-50"
            >
              退出登录
            </button>
          </div>
        </header>

        {/* Narrow viewports hide the sidebar; give them a scrollable nav bar. */}
        <nav className="flex gap-1 overflow-x-auto border-b border-slate-200 bg-white px-3 py-2 md:hidden">
          {items.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className={`whitespace-nowrap rounded-lg px-3 py-1.5 text-sm ${
                item.href === activeHref
                  ? 'bg-brand-50 font-medium text-brand-700'
                  : 'text-slate-600 hover:bg-slate-50'
              }`}
            >
              {item.label}
            </Link>
          ))}
        </nav>

        <main id="main" className="flex-1 p-6">
          {children}
        </main>
      </div>
    </div>
  );
}
