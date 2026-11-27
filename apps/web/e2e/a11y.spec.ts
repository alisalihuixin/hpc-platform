import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

/** Pages that must stay WCAG 2.0 A/AA clean (serious + critical). */
const PAGES = [
  { path: '/jobs', heading: '作业' },
  { path: '/jobs/new', heading: '提交作业' },
  { path: '/diagnosis', heading: '故障诊断' },
  { path: '/admin/nodes', heading: '管理 · 节点' },
  { path: '/admin/monitoring', heading: '前端监控' },
];

async function login(page: Page): Promise<void> {
  await page.goto('/login');
  await page.getByLabel('邮箱 / 用户名').fill('admin');
  await page.getByLabel('密码').fill('admin12345');
  await page.getByRole('button', { name: '登录' }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

test('核心页面无 WCAG A/AA 严重问题', async ({ page }) => {
  // One login for all pages: the sliding-window limiter allows 5 per 5 minutes.
  await login(page);

  const failures: string[] = [];
  for (const { path, heading } of PAGES) {
    await page.goto(path);
    await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible();

    const results = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa'])
      .analyze();

    const blocking = results.violations.filter(
      (violation) => violation.impact === 'serious' || violation.impact === 'critical',
    );
    console.log(
      `${path}: ${blocking.length} serious/critical ` +
        JSON.stringify(
          blocking.map((v) => ({
            id: v.id,
            nodes: v.nodes.length,
            targets: v.nodes.slice(0, 3).map((node) => node.target.join(' ')),
          })),
        ),
    );
    for (const violation of blocking) {
      failures.push(`${path} ${violation.id} (${violation.nodes.length} nodes)`);
    }
  }

  expect(failures).toEqual([]);
});
