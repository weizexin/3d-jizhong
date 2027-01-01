import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';

const { values } = parseArgs({
  options: {
    origin: { type: 'string' },
    output: { type: 'string' },
    playwright: { type: 'string' },
    chromium: { type: 'string' },
  },
});
const { origin, output } = values;
assert(origin && output, '用法：npm run verify:ui -- --origin 站点地址 --output 截图目录');
await mkdir(output, { recursive: true });
const desktop = { width: 1440, height: 900 };
const mobile = { width: 320, height: 568 };
const require = createRequire(import.meta.url);
const { chromium } = values.playwright
  ? await import(pathToFileURL(resolve(values.playwright)).href)
  : require('playwright-core');
const browser = await chromium.launch({
  executablePath: values.chromium,
  args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--disable-dev-shm-usage'],
});

function visitResponse(page, view) {
  return page.waitForResponse((response) => {
    const url = new URL(response.url());
    return url.pathname.endsWith('/api/visits') && url.search === `?view=${view}`
      && response.request().method() === 'POST';
  });
}

async function verifyTextContribution(page, dialog) {
  const endpoint = /\/api\/contributions(?:\/.*)?$/;
  const requests = [];
  const correction = '这段道路在楼的北侧，接二楼入口。';
  const receipt = 'test-text-feedback';
  await page.route(endpoint, async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const createDraft = request.method() === 'POST' && path.endsWith('/api/contributions');
    requests.push({ method: request.method(), path, payload: createDraft ? request.postDataJSON() : null });
    if (createDraft) {
      await route.fulfill({ json: { id: receipt, token: 'test-token' } });
    } else if (request.method() === 'POST' && path.endsWith(`/api/contributions/${receipt}/complete`)) {
      await route.fulfill({ json: { id: receipt } });
    } else {
      await route.fulfill({ status: 400, json: { error: '意外的投稿请求' } });
    }
  });
  try {
    await dialog.getByText('可以只提交文字，照片选填。', { exact: false }).waitFor();
    await dialog.getByRole('button', { name: '提交反馈' }).click();
    await dialog.getByRole('alert').filter({ hasText: '请填写纠错或补充说明' }).waitFor();
    assert.deepEqual(requests, []);
    await dialog.getByRole('textbox', { name: '纠错或补充说明' }).fill(correction);
    await dialog.getByRole('button', { name: '提交反馈' }).click();
    await dialog.getByRole('heading', { name: '反馈已提交' }).waitFor();
    await dialog.getByText(receipt, { exact: true }).waitFor();
    assert.equal(requests.length, 2, '纯文字反馈只创建和完成稿件');
    const [created, completed] = requests;
    assert.equal(created.payload.location, '学生第二餐厅');
    assert.equal(created.payload.landmarkId, 'student_canteen_two');
    assert.equal(created.payload.details, correction);
    assert.equal(created.payload.photoCount, 0);
    assert.equal(created.payload.allowPhotoDisplay, false);
    assert(completed.path.endsWith(`/api/contributions/${receipt}/complete`));
    await dialog.getByRole('button', { name: '完成' }).click();
    await dialog.waitFor({ state: 'hidden' });
  } finally {
    await page.unroute(endpoint);
  }
}

async function testMap(name, viewport) {
  const isMobile = viewport === mobile;
  const context = await browser.newContext({ viewport, isMobile, hasTouch: isMobile });
  const page = await context.newPage();
  const session = await context.newCDPSession(page);
  if (isMobile) {
    await session.send('Network.enable');
    await session.send('Network.emulateNetworkConditions', {
      offline: false, latency: 300, downloadThroughput: 115000, uploadThroughput: 35000,
      connectionType: 'cellular3g',
    });
  }
  const requests = [];
  const errors = [];
  page.on('request', (request) => requests.push(request.url()));
  page.on('pageerror', (error) => errors.push(error.message));
  try {
    const openedAt = performance.now();
    const counted = visitResponse(page, 'map');
    await page.goto(new URL(isMobile ? '/project/3d-jizhong/?view=map' : '?view=map', origin).href);
    const receipt = await counted;
    assert.equal(receipt.status(), 204);
    assert.equal(new URL(receipt.url()).pathname, isMobile ? '/project/3d-jizhong/api/visits' : '/api/visits');
    await page.getByRole('heading', { name: '漫游纪中' }).waitFor();
    const search = page.getByRole('searchbox', { name: '搜索地点' });
    const searchReady = Math.round(performance.now() - openedAt);
    await search.fill('二饭');
    await page.getByRole('button', { name: '学生第二餐厅', exact: true }).click();
    const place = new URL(page.url()).searchParams.get('place');
    assert.equal(place, 'student_canteen_two');
    await page.getByRole('heading', { name: '学生第二餐厅' }).waitFor();
    await page.getByRole('button', { name: '分享地点' }).click();
    let dialog = page.getByRole('dialog', { name: '分享地点' });
    assert.equal(await dialog.getByRole('textbox').inputValue(), page.url());
    await dialog.getByRole('button', { name: '关闭分享' }).click();
    await page.getByRole('button', { name: '关于项目' }).click();
    dialog = page.getByRole('dialog', { name: '关于项目' });
    assert.match(await dialog.innerText(), /我是中山纪念中学的校友/);
    await dialog.getByRole('heading', { name: '目前最缺的照片和资料' }).waitFor();
    await dialog.getByRole('button', { name: '补充资料' }).click();
    dialog = page.getByRole('dialog', { name: '补充校园资料' });
    await page.waitForFunction(() => document.querySelector('input[placeholder="例如艺术厅侧门"]')?.value === '学生第二餐厅');
    assert.equal(await dialog.getByPlaceholder('例如艺术厅侧门').inputValue(), '学生第二餐厅');
    await verifyTextContribution(page, dialog);

    await page.getByRole('button', { name: '放大' }).click();
    await page.getByRole('button', { name: '查看全校范围' }).click();
    assert(!requests.some((url) => url.includes('terrain_contours.json')));
    await page.getByRole('button', { name: '等高线', exact: true }).click();
    await page.getByText('等高距 5 米', { exact: true }).waitFor();
    assert.equal(new URL(page.url()).searchParams.get('contours'), '1');
    await page.getByRole('button', { name: '步行导览' }).click();
    await page.getByRole('button', { name: /理科楼宽梯至男三广场/ }).click();
    await page.getByRole('link', { name: /理科楼侧梯脚/ }).waitFor();
    await page.getByRole('button', { name: '反向查看' }).click();
    const walkUrl = new URL(await page.getByRole('link', { name: '从起点开始走' }).getAttribute('href'));
    assert.equal(walkUrl.searchParams.get('direction'), 'reverse');
    assert.equal(walkUrl.searchParams.get('walk'), '1');
    assert.equal(walkUrl.searchParams.get('contours'), null);
    await page.getByRole('button', { name: '分享路线' }).click();
    dialog = page.getByRole('dialog', { name: '分享路线' });
    assert.equal(await dialog.getByRole('textbox').inputValue(), page.url());
    await dialog.getByRole('button', { name: '关闭分享' }).click();
    const guideUrl = page.url();
    await page.reload();
    assert.equal(await page.locator('.campus-flat-route-stops li a').first().innerText(), '男生三区上层广场');
    assert.equal(page.url(), guideUrl);
    await page.getByText('等高距 5 米', { exact: true }).waitFor();
    await page.locator('.campus-flat-map-status').waitFor({ state: 'hidden' });
    assert(requests.some((url) => url.includes('minimap_bg.webp')));
    const forbidden = requests.filter((url) => /(?:\.glb(?:\.gz)?(?:\?|$)|PhysicsWorld|\/App-|\/assets-manifest|\/draco\/)/.test(url));
    assert.deepEqual(forbidden, [], '轻量图不得加载三维资源');
    assert.equal(await page.locator('body').evaluate((body) => body.scrollWidth <= window.innerWidth), true);
    assert.deepEqual(errors, []);
    await page.screenshot({ path: resolve(output, `平面导览-${name}.png`) });
    if (isMobile) {
      await page.setViewportSize({ width: 568, height: 320 });
      assert(await page.getByRole('button', { name: '放大' }).isVisible());
      await page.screenshot({ path: resolve(output, '平面导览-横屏.png') });
    }
    console.log(JSON.stringify({ name, searchReadyMs: searchReady, noThreeDRequests: true, cachedReload: true, searchAlias: true, share: true, contributionContext: true, textCorrection: true, routeDirection: true, onDemandContours: true, sharedContours: true }));
    return walkUrl;
  } finally {
    await context.close();
  }
}

try {
  await testMap('桌面', desktop);
  const routeUrl = await testMap('弱网窄屏', mobile);
  const contourPage = await browser.newPage({ viewport: mobile, isMobile: true, hasTouch: true });
  try {
    await contourPage.route('**/terrain_contours.json?*', (route) => route.abort(), { times: 1 });
    await contourPage.goto(new URL('?view=map&place=yunding_basketball&contours=1', origin).href);
    await contourPage.getByText('加载失败，点等高线重试', { exact: true }).waitFor();
    assert(await contourPage.getByRole('link', { name: '进入三维', exact: true }).evaluate((button) => {
      const bounds = button.getBoundingClientRect();
      return bounds.right <= window.innerWidth && bounds.width >= 44 && bounds.height >= 44;
    }), '320px 平面图的三维入口应完整可见');
    await contourPage.getByRole('button', { name: '使用攻略' }).click();
    const guide = contourPage.getByRole('dialog', { name: '使用攻略' });
    await guide.getByText('看地势', { exact: true }).waitFor();
    await guide.getByRole('button', { name: '关闭使用攻略' }).click();
    const toggle = contourPage.getByRole('button', { name: '等高线', exact: true });
    await toggle.click();
    await contourPage.getByText('等高距 5 米', { exact: true }).waitFor();
    const elevation = contourPage.locator('.campus-flat-contour-label').filter({ hasText: '25 米' }).first();
    await elevation.waitFor();
    assert(await elevation.evaluate((label) => label.getBoundingClientRect().height >= 11),
      '窄屏等高线标高应可读');
    await contourPage.screenshot({ path: resolve(output, '平面图-等高线标高.png') });
    await contourPage.getByRole('button', { name: '查看全校范围' }).click();
    assert.equal(await contourPage.locator('.campus-flat-contour-label').count(), 0);
    assert(await contourPage.locator('.campus-flat-contours polyline').first().isVisible());
    await toggle.click();
    assert.equal(await contourPage.locator('.campus-flat-contours').count(), 0);
    console.log(JSON.stringify({ name: '等高线专项', retries: true, zoomLabels: true, enabledAtWholeCampus: true }));
  } finally {
    await contourPage.close();
  }
  const park = await browser.newPage({ viewport: desktop });
  try {
    await park.goto(new URL('?view=map', origin).href);
    const search = park.getByRole('searchbox', { name: '搜索地点' });
    await search.fill('寿平公园');
    await park.getByRole('button', { name: '寿屏公园入口', exact: true }).click();
    await park.getByRole('heading', { name: '寿屏公园入口', exact: true }).waitFor();
    assert.equal(new URL(park.url()).searchParams.get('place'), 'shouping_park_entrance');
    const map = park.locator('svg[role="img"]');
    const nearView = await map.getAttribute('viewBox');
    await park.getByRole('button', { name: '查看公园范围' }).click();
    assert.notEqual(await map.getAttribute('viewBox'), nearView);
    await park.locator('.campus-flat-park-outline').waitFor();
    await park.screenshot({ path: resolve(output, '寿屏公园参考范围.png') });
    await search.fill('女生四区');
    await park.getByRole('button', { name: '女生宿舍四区', exact: true }).click();
    await park.getByRole('heading', { name: '女生宿舍四区', exact: true }).waitFor();
    assert.equal(new URL(park.url()).searchParams.get('place'), 'boys_dorm_two');
    await park.goto(new URL('?view=map&place=boys_dorm_two', origin).href);
    await park.getByRole('heading', { name: '女生宿舍四区', exact: true }).waitFor();
    await search.fill('旧香山书房');
    await park.getByRole('button', { name: '香山书房（书香园旁）', exact: true }).click();
    assert.equal(new URL(park.url()).searchParams.get('place'), 'xiangshan_reading');
    console.log(JSON.stringify({ name: '宿舍与书房地标', girlsDormFour: true, oldDormLink: true, gardenLibrary: true }));
    const landmarkResponse = await fetch(new URL('assets/landmarks.json', origin));
    assert(landmarkResponse.ok);
    const { landmarks } = await landmarkResponse.json();
    if (landmarks.some(({ id }) => id === 'new_fine_arts_27')) {
      await search.fill('新美术馆');
      await park.getByRole('button', { name: '新美术楼', exact: true }).click();
      assert.equal(new URL(park.url()).searchParams.get('place'), 'new_fine_arts_27');
      await park.getByRole('heading', { name: '新美术楼', exact: true }).waitFor();
      console.log(JSON.stringify({ name: '新美术楼', artBuildingAlias: true }));
    }

    await park.getByRole('button', { name: '步行导览' }).click();
    await park.getByRole('button', { name: /逸仙堂(?:左侧|侧边)到寿屏公园/ }).click();
    await park.getByRole('link', { name: /寿屏公园入口/ }).waitFor();
    const portal = new URL(await park.getByRole('link', { name: '从起点开始走' }).getAttribute('href'));
    assert.equal(portal.searchParams.get('route'), 'shouping-park-entry');
    await park.goto(portal.href, { waitUntil: 'domcontentloaded' });
    await park.locator('button[aria-pressed=true]').filter({ hasText: '步行' }).waitFor({ timeout: 90000 });
    console.log(JSON.stringify({ name: '寿屏公园与宿舍', parkGuide: true, parkOutline: true, buildingSearch: true }));
  } finally {
    await park.close();
  }

  const context = await browser.newContext({ viewport: desktop });
  try {
    const page = await context.newPage();
    const expected = [13.051, 7.8, 68.99, 13.051, 0.06, 0];
    const link = new URL(origin);
    link.searchParams.set('place', 'gate_paifang');
    link.searchParams.set('camera', expected.join(','));
    link.searchParams.set('mode', 'orbit');
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const counted = visitResponse(page, '3d');
    await page.goto(link.href, { waitUntil: 'domcontentloaded' });
    assert.equal((await counted).status(), 204);
    const settings = page.getByRole('button', { name: '场景设置', exact: true });
    await settings.waitFor({ timeout: 90000 });
    await page.getByRole('heading', { name: '校门牌坊' }).waitFor();
    await settings.click();
    await page.getByRole('button', { name: '分享当前机位' }).click();
    const sharing = page.getByRole('dialog', { name: '分享当前机位' });
    const shared = new URL(await sharing.getByRole('textbox').inputValue());
    const coords = shared.searchParams.get('camera').split(',').map(Number);
    assert(coords.every((value, index) => Math.abs(value - expected[index]) < 0.01));
    await sharing.getByRole('button', { name: '关闭分享' }).click();
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '对照本地实拍' }).click();
    await (await chooser).setFiles({
      name: 'test.png', mimeType: 'image/png',
      buffer: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+bSAwAAAAASUVORK5CYII=', 'base64'),
    });
    const overlay = page.getByRole('img', { name: '用于对照的本地实拍' });
    await overlay.waitFor();
    await page.getByRole('slider', { name: '实拍叠加' }).fill('65');
    assert.equal(await overlay.evaluate((element) => element.style.opacity), '0.65');
    await page.getByRole('button', { name: '关闭实拍对照' }).click();
    await overlay.waitFor({ state: 'hidden' });
    await page.goto(routeUrl.href, { waitUntil: 'domcontentloaded' });
    const walking = page.getByRole('button', { name: '步行', exact: true });
    await walking.waitFor({ timeout: 90000 });
    await page.locator('button[aria-pressed=true]').filter({ hasText: '步行' }).waitFor({ timeout: 60000 });
    const freeLook = page.getByRole('button', { name: '启动自由环顾' });
    await freeLook.click();
    const exitHint = page.getByText('退出环顾', { exact: false });
    await exitHint.waitFor();
    assert(await page.evaluate(() => document.pointerLockElement?.tagName === 'CANVAS'));
    await page.screenshot({ path: resolve(output, '步行-自由环顾退出提示.png') });
    await page.keyboard.press('Escape');
    let nativeEscape = true;
    try {
      await exitHint.waitFor({ state: 'hidden', timeout: 2000 });
    } catch {
      nativeEscape = false;
      await page.evaluate(() => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape' })));
      await exitHint.waitFor({ state: 'hidden' });
    }
    assert(await page.evaluate(() => !document.pointerLockElement));
    await page.getByRole('button', { name: '恢复拖动' }).click();
    assert(await freeLook.isVisible());
    assert.equal(await page.getByRole('button', { name: '恢复拖动' }).count(), 0);
    console.log(JSON.stringify({ name: '步行自由环顾', shortcut: true, unlock: true, nativeEscape, restoreDrag: true }));
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({ name: '三维', reproducibleViewpoint: true, photoOpacity: true, routeStartWalk: true }));
  } finally {
    await context.close();
  }
} finally {
  await browser.close();
}
