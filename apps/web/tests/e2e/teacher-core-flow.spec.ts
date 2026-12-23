import { expect, test } from '@playwright/test'

test.describe('TeacherCopilot-AI Live E2E Regression', () => {
  test('login -> dashboard -> dark mode -> student 360 profile -> 6 AI vendor presets', async ({ page }) => {
    const pageErrors: string[] = []
    page.on('pageerror', (err) => pageErrors.push(err.message))

    await page.goto('/login')
    await expect(page.getByRole('heading', { name: 'TeacherCopilot' })).toBeVisible()

    await page.getByPlaceholder('请输入用户名或邮箱').fill('admin')
    await page.getByPlaceholder('请输入密码').fill('AdminPass2026')
    await page.getByRole('button', { name: '登录工作台' }).click()

    await expect(page).toHaveURL(/\/dashboard/)
    await expect(page.getByRole('heading', { name: '教师工作台' })).toBeVisible()
    await expect(page.getByText('已同步')).toBeVisible()

    // Toggle Dark Mode and verify html.dark class
    await page.getByRole('button', { name: '切换深色' }).click()
    await expect(page.locator('html')).toHaveClass(/dark/)
    await page.getByRole('button', { name: '切换浅色' }).click()
    await expect(page.locator('html')).not.toHaveClass(/dark/)

    // Navigate to Classes & Students and open 360° Student Profile Drawer
    await page.getByRole('link', { name: '班级与学生' }).click()
    await expect(page).toHaveURL(/\/classes/)
    await page.locator('.class-select').click()
    await page.getByRole('option', { name: '三年级1班' }).click()
    await expect(page.getByText('林小明')).toBeVisible()
    await page.getByRole('button', { name: '全景画像' }).first().click()
    await expect(page.getByText('学生 360° 全景成长画像')).toBeVisible()
    await page.keyboard.press('Escape')

    // Navigate to AI Assistant & verify 6 multi-vendor preset cards
    await page.getByRole('link', { name: 'AI 助理与模型' }).click()
    await expect(page).toHaveURL(/\/ai-assistant/)
    await page.getByRole('tab', { name: '多厂商模型配置' }).click()
    for (const label of ['Anthropic Claude', '通义千问 Qwen', 'Google Gemini', 'DeepSeek', 'OpenAI', '本地 Ollama']) {
      await expect(page.getByText(label, { exact: false }).first()).toBeVisible()
    }

    expect(pageErrors).toEqual([])
  })
})
