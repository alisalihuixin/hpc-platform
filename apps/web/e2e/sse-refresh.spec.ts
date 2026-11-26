import { expect, test, type Page } from '@playwright/test';

const ADMIN = { username: 'admin', password: 'admin12345' };

async function login(page: Page): Promise<void> {
  await page.goto('/login');
  await page.getByLabel('邮箱 / 用户名').fill(ADMIN.username);
  await page.getByLabel('密码').fill(ADMIN.password);
  await page.getByRole('button', { name: '登录' }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

test('提交作业后另一个标签页无需刷新即可看到', async ({ browser }) => {
  const tabA = await (await browser.newContext()).newPage();
  const tabB = await (await browser.newContext()).newPage();

  await login(tabA);
  await login(tabB);

  // Tab B stays on the list; this is the observer whose socket must receive
  // the event. Give the stream a moment to connect before submitting.
  await tabB.goto('/jobs');
  await expect(tabB.getByRole('heading', { name: '作业', exact: true })).toBeVisible();
  await tabB.waitForTimeout(1000);

  const jobName = `e2e-sse-${Date.now()}`;
  await tabA.goto('/jobs/new');
  await tabA.getByLabel('作业名称').fill(jobName);

  const startedAt = Date.now();
  await tabA.getByRole('button', { name: '提交作业' }).click();
  await expect(tabA).toHaveURL(/\/jobs\/\d+/);
  const submittedAt = Date.now();

  // The acceptance number: how long until the *other* tab shows the job
  // without any interaction on that tab. Measured after the submit response,
  // so the request round trip is reported separately instead of hiding in it.
  await expect(tabB.getByText(jobName, { exact: true })).toBeVisible({
    timeout: 10_000,
  });
  const refreshedAt = Date.now();
  console.log(
    `submit round trip: ${submittedAt - startedAt}ms, ` +
      `SSE refresh on the second tab: ${refreshedAt - submittedAt}ms`,
  );
  expect(refreshedAt - submittedAt).toBeLessThan(2000);
});
