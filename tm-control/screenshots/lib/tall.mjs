// To picture a page taller than its window, Chromium makes the window 1 px wide for an instant. The app notices, and its
// menu starts to open as it does on a phone, over a dimmed page. In a window as tall as the page that doesn't happen.

const TRIES = 5

const pageHeight = (page) =>
  page.evaluate(() => Math.max(document.documentElement.scrollHeight, document.body.scrollHeight))

// Runs `fn` with the page's height while the window is that tall, then gives the page its own window back
export async function inTallWindow(page, fn) {
  const own = page.viewportSize()
  try {
    for (let i = 0; i < TRIES; i++) {
      const height = await pageHeight(page)
      if (height === page.viewportSize().height) return await fn(height)
      await page.setViewportSize({ width: own.width, height })
      await page.waitForTimeout(200)
    }
    throw new Error('The page grows each time its window does')
  } finally {
    if (page.viewportSize().height !== own.height) await page.setViewportSize(own)
  }
}
