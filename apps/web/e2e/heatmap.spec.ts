import { expect, test, type Page } from '@playwright/test';

async function login(page: Page): Promise<void> {
  await page.goto('/login');
  await page.getByLabel('邮箱 / 用户名').fill('admin');
  await page.getByLabel('密码').fill('admin12345');
  await page.getByRole('button', { name: '登录' }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

test('节点页热力图真实绘制并能悬停出节点信息', async ({ page }) => {
  await login(page);
  await page.goto('/nodes');
  await expect(page.getByRole('heading', { name: '节点', exact: true })).toBeVisible();

  const canvas = page.locator('canvas[role="img"]');
  await expect(canvas).toBeVisible();

  // A blank canvas would still be "visible" - sample the pixels instead so a
  // silently broken draw loop fails here rather than in a screenshot review.
  const painted = await canvas.evaluate((element) => {
    const surface = element as HTMLCanvasElement;
    const context = surface.getContext('2d');
    if (!context) return 0;
    const { data } = context.getImageData(0, 0, surface.width, surface.height);
    let opaque = 0;
    for (let i = 3; i < data.length; i += 4) {
      if (data[i] > 0) opaque += 1;
    }
    return opaque;
  });
  expect(painted).toBeGreaterThan(0);

  const box = await canvas.boundingBox();
  expect(box).not.toBeNull();
  await page.mouse.move(box!.x + 5, box!.y + 5);

  const tooltip = page.locator('[class*="pointer-events-none"]');
  await expect(tooltip).toBeVisible();
  await expect(tooltip).toContainText('卡');

  // Keep an artifact for the "before/after" story even though the assertion
  // above already fails on a blank canvas.
  await page.screenshot({ path: 'test-results/heatmap.png', fullPage: false });
});
