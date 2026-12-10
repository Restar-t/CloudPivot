// UI regression with explicit API fixtures; does not replace real service integration tests.
// node scripts/ui-smoke.cjs <path-to-playwright-module>
const { chromium } = require(process.argv[2] || 'playwright');
const { spawn } = require('node:child_process');
const { mkdirSync } = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const digest = (buffer) => createHash('sha256').update(buffer).digest('hex');
const uploadBytes = Buffer.from('ui fixture upload');
const parts = new Map();
let retriedPart = false;
const output = path.resolve(__dirname, '../../docs/evidence/ui');
const appRoot = path.resolve(__dirname, '..');
const origin = 'http://127.0.0.1:5187';
const server = spawn(process.execPath, [path.join(appRoot, 'node_modules/vite/bin/vite.js'), '--host', '127.0.0.1', '--port', '5187', '--strictPort'], { cwd: appRoot, windowsHide: true, stdio: 'pipe' });
let browser;
let activePage;
let serverLog = '';
server.stderr.on('data', (data) => serverLog += data);
const stamp = '2026-12-07T08:00:00';
const file = (id, name, folder = false) => ({ id, name, is_folder: folder, size: folder ? 0 : 10240, status: 'NORMAL', created_at: stamp, updated_at: stamp });
const personal = [file(1, '课程资料', true), file(2, '项目设计.md'), file(3, '界面参考.pdf'), file(4, '数据分析.csv')];
const spaces = [{ id: 10, name: '个人空间', type: 'PERSONAL', role: 'OWNER', used_bytes: 30720, quota_bytes: 10737418240 }, { id: 20, name: '设计团队', type: 'TEAM', role: 'VIEWER', used_bytes: 10240, quota_bytes: 10737418240 }];
spaces.push({ id: 30, name: '开发团队', type: 'TEAM', role: 'OWNER', used_bytes: 10240, quota_bytes: 10737418240 });
const requests = [];
let failFiles = false;
async function visible(locator) { await locator.waitFor({ state: 'visible' }); }
async function noOverflow(page) { assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false); }
(async () => {
  mkdirSync(output, { recursive: true });
  for (let i = 0; i < 100; i++) {
    try { if ((await fetch(origin)).ok) break; } catch {}
    if (i === 99) throw Error('Vite did not start: ' + serverLog);
    await new Promise((r) => setTimeout(r, 200));
  }
  browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const page = await browser.newPage({ viewport: { width: 1440, height: 960 }, reducedMotion: 'reduce' });
  activePage = page;
  const errors = [];
  page.on('pageerror', (error) => { errors.push(error.message); console.error('Page error:', error.message); });
  await page.route(origin + '/api/**', async (route) => {
    const request = route.request(), url = new URL(request.url()), pathname = url.pathname;
    requests.push({ path: pathname, query: url.search, body: request.postData() });
    const ok = (data) => route.fulfill({ json: { code: 0, message: 'ok', data } });
    if (pathname === '/api/alerts/access') return ok({ allowed: false });
    if (pathname === '/api/spaces') return ok({ items: spaces });
    if (pathname === '/api/users/me/quota') return ok({ used_bytes: 30720, quota_bytes: 10737418240, remaining_bytes: 10737387520 });
    if (pathname.endsWith('/children')) {
      if (failFiles) return route.fulfill({ status: 503, json: { code: 9004, message: '服务暂不可用' } });
      const entries = url.searchParams.get('space_id') === '20' ? [file(5, '团队只读文档.md')] : pathname.includes('/1/') ? [file(6, '实验记录.txt')] : personal;
      const visibleEntries = url.searchParams.get('folder_only') === 'true' ? entries.filter((entry) => entry.is_folder) : entries;
      return ok({ items: visibleEntries, total: visibleEntries.length, page: 1, page_size: 20 });
    }
    if (pathname.endsWith('/path')) return ok({ items: pathname.includes('/1/') ? [{ id: 0, name: '根目录' }, { id: 1, name: '课程资料' }] : [{ id: 0, name: '根目录' }] });
    if (pathname.endsWith('/preview')) return route.fulfill({ contentType: 'text/plain; charset=utf-8', body: '# 项目设计\n文件、版本与权限。' });
    if (pathname.endsWith('/versions')) return ok({ file_id: 2, file_name: '设计说明.md', current_version_id: 1, total_size: 10240, items: [{ version_no: 1, version_id: 1, size: 10240, created_at: stamp, created_by: 1, current: true }] });
    if (pathname === '/api/folders' && request.method() === 'POST') { const body = request.postDataJSON(); personal.push(file(99, body.name, true)); return ok(personal.at(-1)); }
    if (pathname.endsWith('/rename')) { const item = personal.find((x) => pathname.includes(`/${x.id}/`)); item.name = request.postDataJSON().new_name; return ok(item); }
    if (pathname === '/api/files/search') return ok({ items: personal.filter((x) => x.name.includes(url.searchParams.get('q'))), total: 1, page: 1, page_size: 20 });
    if (pathname === '/api/trash') return ok({ items: [], total: 0 });
    if (pathname === '/api/shares') return ok(request.method() === 'POST' ? { token: 'fixture-share', extract_code: 'ABCD' } : { items: [] });
    if (pathname === '/api/files/copy' || pathname === '/api/files/move') return ok({ results: [{ id: 2, ok: true }] });
    if (pathname === '/api/uploads/init') {
      assert.equal(request.postDataJSON().declared_sha256, digest(uploadBytes));
      return ok(request.postDataJSON().file_name === '秒传验证.txt' ? { instant: true, file: personal[1], version_no: 2 } : { instant: false, upload_id: 'fixture-upload', chunk_size: 8, chunk_count: Math.ceil(uploadBytes.length / 8) });
    }
    if (pathname.includes('/uploads/fixture-upload/parts/')) {
      const number = Number(pathname.split('/').at(-1));
      const bytes = request.postDataBuffer();
      assert.equal(url.searchParams.get('sha256'), digest(bytes));
      if (number === 2 && !retriedPart) { retriedPart = true; return route.fulfill({ status: 503, json: { code: 9004, message: '模拟分片重试' } }); }
      parts.set(number, bytes);
      return ok({ part_no: number, received: bytes.length, etag: 'fixture' });
    }
    if (pathname === '/api/uploads/fixture-upload/complete') {
      const merged = Buffer.concat([...parts.entries()].sort((a,b) => a[0]-b[0]).map((entry) => entry[1]));
      assert.deepEqual(merged, uploadBytes);
      return ok({ completed: true, file: personal[1], version_no: 2, sha256: digest(merged) });
    }
    errors.push('Unmocked API: ' + pathname);
    return route.fulfill({ status: 500, json: { code: 9999, message: 'Unmocked API' } });
  });
  await page.goto(origin + '/login');
  await visible(page.getByRole('button', { name: '登录', exact: true }));
  await noOverflow(page);
  await page.screenshot({ path: path.join(output, 'login.png') });
  await page.evaluate(() => localStorage.setItem('nd_auth', JSON.stringify({ user: { id: 1, username: 'demo', quota_bytes: 10737418240, created_at: '2026-12-07' }, accessToken: 'ui-fixture', refreshToken: 'ui-fixture-refresh' })));
  await page.goto(origin);
  await visible(page.getByRole('button', { name: '项目设计.md', exact: true }));
  await noOverflow(page);
  await page.screenshot({ path: path.join(output, 'files-desktop.png') });
  await page.getByRole('button', { name: '项目设计.md', exact: true }).click();
  await visible(page.locator('pre').filter({ hasText: '文件、版本与权限' }));
  await page.getByRole('button', { name: 'Close', exact: true }).click();
  await page.getByRole('button', { name: '新建文件夹', exact: true }).click();
  await page.getByLabel('文件夹名称').fill('新建资料');
  await page.getByRole('button', { name: '创建', exact: true }).click();
  await visible(page.getByRole('button', { name: '新建资料', exact: true }));
  await page.getByRole('button', { name: '更多操作 项目设计.md', exact: true }).click();
  await page.getByRole('menuitem', { name: '重命名' }).click();
  await page.getByLabel('新名称').fill('设计说明.md');
  await page.getByRole('button', { name: '确认', exact: true }).click();
  await visible(page.getByRole('button', { name: '设计说明.md', exact: true }));
  await page.getByRole('button', { name: '课程资料', exact: true }).click();
  await visible(page.getByRole('button', { name: '实验记录.txt', exact: true }));
  await page.getByRole('link', { name: '全部文件', exact: true }).click();
  await visible(page.getByRole('button', { name: '设计说明.md', exact: true }));
  await page.locator('tr[data-row-key="2"] input[type=checkbox]').check();
  await visible(page.getByRole('region', { name: '已选文件操作' }));
  await page.getByRole('button', { name: '复制到…', exact: true }).click();
  await page.getByRole('combobox', { name: '目标空间' }).selectOption('30');
  await page.getByRole('dialog').locator('.ant-tree-title').filter({ hasText: '开发团队' }).click();
  await page.getByRole('button', { name: '复制', exact: true }).click();
  await page.getByRole('dialog').waitFor({ state: 'hidden' });
  assert(requests.some((r) => r.path === '/api/files/copy' && r.query.includes('space_id=30') && JSON.parse(r.body).target_folder_id === 0));
  await page.locator('tr[data-row-key="2"] input[type=checkbox]').check();
  await page.getByRole('button', { name: '移动到…', exact: true }).click();
  await page.getByRole('dialog').locator('.ant-tree-title').filter({ hasText: '个人空间' }).click();
  await page.getByRole('button', { name: '移动', exact: true }).click();
  await page.getByRole('dialog').waitFor({ state: 'hidden' });
  assert(requests.some((r) => r.path === '/api/files/move' && r.query.includes('space_id=10')));
  await Promise.all([
    page.waitForResponse((response) => response.url().includes('sort=uploaded_at')),
    page.getByRole('columnheader', { name: '修改时间' }).click(),
  ]);
  await page.getByRole('combobox', { name: '当前空间' }).selectOption('20');
  await visible(page.getByRole('button', { name: '团队只读文档.md', exact: true }));
  assert.equal(await page.getByRole('button', { name: '上传', exact: true }).isDisabled(), true);
  await page.reload();
  await visible(page.getByRole('button', { name: '团队只读文档.md', exact: true }));
  await page.goto(origin);
  await visible(page.getByRole('button', { name: '设计说明.md', exact: true }));
  await page.setViewportSize({ width: 390, height: 844 });
  await noOverflow(page);
  await page.screenshot({ path: path.join(output, 'files-mobile.png'), fullPage: true });
  await page.getByRole('button', { name: '更多操作 设计说明.md', exact: true }).click();
  await visible(page.getByRole('menuitem', { name: '版本历史' }));
  await page.keyboard.press('Escape');
  failFiles = true;
  await page.getByRole('button', { name: '刷新文件', exact: true }).click();
  await visible(page.getByText('文件加载失败', { exact: true }));
  failFiles = false;
  await page.getByRole('button', { name: '重试', exact: true }).click();
  await visible(page.getByRole('button', { name: '设计说明.md', exact: true }));
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.getByRole('button', { name: '更多操作 设计说明.md', exact: true }).click();
  await page.getByRole('menuitem', { name: '版本历史' }).click();
  await visible(page.getByText('共 1 个版本', { exact: false }));
  await page.getByRole('button', { name: 'Close', exact: true }).click();
  await page.getByRole('button', { name: '更多操作 设计说明.md', exact: true }).click();
  await page.getByRole('menuitem').filter({ hasText: '分享' }).click();
  await page.getByRole('button', { name: '创建链接', exact: true }).click();
  await visible(page.locator('input[value="ABCD"]'));
  await page.getByRole('button', { name: 'Close', exact: true }).click();
  await page.getByRole('button', { name: '更多操作 设计说明.md', exact: true }).click();
  await page.getByRole('menuitem').filter({ hasText: '移到回收站' }).click();
  await visible(page.getByText('可在回收站还原。', { exact: true }));
  await page.getByRole('button', { name: '取消', exact: true }).click();
  await visible(page.getByRole('button', { name: '设计说明.md', exact: true }));
  await page.locator('input[type="file"]').setInputFiles({ name: '上传验证.txt', mimeType: 'text/plain', buffer: Buffer.from('ui fixture upload') });
  await visible(page.locator('.upload-panel .ant-progress-status-success'));
  assert.equal(parts.size, 3);
  assert.equal(retriedPart, true);
  await page.locator('input[type="file"]').setInputFiles({ name: '秒传验证.txt', mimeType: 'text/plain', buffer: uploadBytes });
  await visible(page.getByText('已完成', { exact: false }).first());
  assert(requests.some((request) => request.path === '/api/uploads/init'));
  await page.getByRole('link', { name: '搜索', exact: true }).click();
  await page.getByRole('textbox', { name: '搜索文件' }).fill('设计说明');
  await page.getByRole('textbox', { name: '搜索文件' }).press('Enter');
  await visible(page.getByRole('button', { name: '设计说明.md', exact: true }));
  await page.getByRole('link', { name: '回收站', exact: true }).click();
  await visible(page.getByText('回收站为空', { exact: true }));
  await page.getByRole('link', { name: '分享', exact: true }).click();
  await visible(page.getByText('还没有创建过分享', { exact: true }));
  assert.deepEqual(errors, []);
  console.log('PASS: desktop/mobile layout, preview, create, rename, breadcrumbs, selection, sorting, space switch/reload, read-only controls, error recovery, versions, share creation, delete confirmation, upload worker/3 parts/retry/byte comparison/instant completion, search, trash/share navigation; API fixtures only.');
})().catch(async (error) => {
  console.error(error);
  if (activePage) {
    console.error((await activePage.locator('body').innerText()).slice(0, 1500));
    console.error(await activePage.locator('.ant-dropdown').evaluateAll((nodes) => nodes.map((node) => ({ style: node.getAttribute('style'), class: node.className, rect: node.getBoundingClientRect().toJSON() }))));
    await activePage.screenshot({ path: path.join(output, 'failure.png'), fullPage: true });
  }
  process.exitCode = 1;
}).finally(async () => { if (browser) await browser.close(); server.kill(); });
