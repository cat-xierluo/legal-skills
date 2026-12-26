// 导出独立于查询执行。以下页面函数由调用方送到当前标签页，不依赖查询时的旧状态。
import { randomUUID } from "node:crypto";

function checkTrack(number, owner, insert) {
  const fail = reason => { throw new Error(reason); };
  const text = document.body.innerText || "";
  if (location.protocol !== "https:" || !/^(?:www\.)?11183\.com\.cn$/i.test(location.hostname) ||
      document.readyState !== "complete" ||
      /安全验证|滑动验证|验证码|扫码登录|请登录后查看完整|查询中|加载中|查无结果|暂无(?:物流|轨迹|数据)|未查询到|展开全部轨迹/.test(text)) {
    fail("页面未就绪或轨迹不完整");
  }

  // 搜索框、标签和全页文本不能证明这条轨迹归属当前邮件。
  const regions = document.querySelectorAll(
    '[class*="track" i], [class*="trace" i], [class*="result" i], [class*="logistic" i], [aria-label*="轨迹"]'
  );
  const labelPattern = new RegExp("(?:邮件(?:编)?号|运单号|快递单号|单号)\\s*[:：]?\\s*" + number + "\\b", "i");
  const blocks = new Set();
  for (const region of regions) {
    if (!region.getClientRects().length || region.checkVisibility?.({ checkOpacity: true, checkVisibilityCSS: true }) === false ||
        region.closest('[hidden], [aria-hidden="true"]') ||
        region.querySelector('input, textarea, [contenteditable="true"]')) continue;
    const value = (region.innerText || "").trim();
    if (!/\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?\s+\d{1,2}:\d{2}/.test(value) ||
        !/揽收|收寄|已收件|离开|到达|投递|派送|已签收|退回|妥投/.test(value)) continue;
    const ids = value.toUpperCase().match(/\b(?:\d{10,20}|[A-Z]{2}\d{9}[A-Z]{2})\b/g) || [];
    if (ids.some(id => id !== number)) fail("轨迹中存在其他单号");
    if (labelPattern.test(value) || value.toUpperCase().split(/\r?\n/).some(row => row.trim() === number)) {
      blocks.add(value);
    }
  }
  if (!blocks.size) fail("未找到与单号对应的有效轨迹");
  const snapshot = JSON.stringify([location.href, ...blocks]);
  const current = document.getElementById("__track_wm__");
  if (!insert) {
    if (current?.trackOwner !== owner || current.trackSnapshot !== snapshot) fail("导出期间轨迹发生变化");
    return true;
  }
  if (current) fail("页面已有留痕，请核对后重试");
  const banner = document.createElement("div");
  banner.id = "__track_wm__";
  banner.trackOwner = owner;
  banner.trackSnapshot = snapshot;
  banner.style.cssText = "position:fixed;top:0;left:0;right:0;z-index:2147483647;" +
    "background:rgba(0,0,0,0.78);color:#fff;padding:6px 16px;font-size:12px;" +
    "display:flex;justify-content:space-between;pointer-events:none;";
  const label = document.createElement("span");
  label.textContent = "查询时间 " + new Date().toLocaleString("sv-SE") + "｜邮件号 " + number;
  const address = document.createElement("span");
  address.style.cssText = "opacity:.7;max-width:55%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap";
  address.textContent = location.href;
  banner.append(label, address);
  document.body.appendChild(banner);
  return true;
}

function removeBanner(owner) {
  const banner = document.getElementById("__track_wm__");
  if (banner?.trackOwner === owner) banner.remove();
}

export async function exportEms(number, evaluate, print, save) {
  const id = number.trim().toUpperCase();
  if (!/^(?:\d{10,20}|[A-Z]{2}\d{9}[A-Z]{2})$/.test(id)) throw new Error("请提供单个完整邮件号");
  const owner = randomUUID();
  const page = (fn, ...args) => evaluate("(" + fn.toString() + ")(..." + JSON.stringify(args) + ")");
  const check = async insert => {
    if (await page(checkTrack, id, owner, insert) !== true) throw new Error("未取得轨迹核对结果");
  };
  let pdf;
  try {
    await check(true);
    await new Promise(resolve => setTimeout(resolve, 400));
    await check(false);
    pdf = await print({
      printBackground: true, paperWidth: 8.27, paperHeight: 11.69,
      marginTop: 0.5, marginBottom: 0.3, marginLeft: 0.3, marginRight: 0.3,
    });
    if (!pdf?.data) throw new Error("未取得留痕数据");
    await check(false);
  } finally {
    await page(removeBanner, owner);
  }
  await save(pdf.data);
}
