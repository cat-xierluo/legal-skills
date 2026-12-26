import assert from "node:assert/strict";
import test from "node:test";
import vm from "node:vm";
import { exportEms } from "./export_ems.mjs";

const id = "0000000000001";
const track = "邮件号：" + id + "\n2026-12-01 09:05 已收寄\n2026-12-02 11:00 已签收";

// 仅在内存执行实际页面函数，打印与写入都是计数替身。
function fixture(value = track) {
  const state = { banners: [], prints: 0, saved: [], region: {
    innerText: value, getClientRects: () => [{}], closest: () => null, querySelector: () => null,
  } };
  const document = {
    readyState: "complete",
    body: { innerText: "输入标签 " + id, appendChild: el => state.banners.push(el) },
    querySelectorAll: () => [state.region],
    getElementById: key => state.banners.find(el => el.id === key),
    createElement: () => ({
      style: {}, append(...children) { this.children = children; },
      remove() { state.banners.splice(state.banners.indexOf(this), 1); },
    }),
  };
  const location = { protocol: "https:", hostname: "www.11183.com.cn", href: "synthetic" };
  const evaluate = expr => vm.runInNewContext(expr, { document, location });
  state.page = document;
  state.export = () => exportEms(id, evaluate, () => {
    state.prints++;
    assert.equal(state.banners.length, 1);
    assert.ok(state.banners[0].children[0].textContent.includes(id));
    state.onPrint?.();
    return { data: "synthetic text" };
  }, data => {
    state.onSave?.();
    state.saved.push(data);
  });
  return state;
}

test("同号可见轨迹只保存一次", async () => {
  const x = fixture();
  await x.export();
  assert.equal(x.prints, 1);
  assert.deepEqual(x.saved, ["synthetic text"]);
  assert.equal(x.banners.length, 0);
});

test("验证、旧单、空白、单号前缀、混单、隐藏和输入区域均拒绝", async () => {
  const old = track.replace(id, "0000000000002");
  for (const alter of [
    x => x.page.body.innerText += "安全验证",
    x => x.page.readyState = "loading",
    x => x.page.body.innerText += "展开全部轨迹",
    x => x.region.innerText = old,
    x => x.region.innerText = "",
    x => x.region.innerText = "邮件号：" + id + "\n物流轨迹",
    x => x.region.innerText = track.replace(id, id + "0"),
    x => x.region.innerText = track + "\n" + old,
    x => x.region.innerText = track.replace("邮件号", "联系电话"),
    x => x.region.getClientRects = () => [],
    x => x.region.checkVisibility = () => false,
    x => x.region.querySelector = () => ({}),
  ]) {
    const x = fixture();
    alter(x);
    await assert.rejects(x.export());
    assert.deepEqual([x.prints, x.saved.length, x.banners.length], [0, 0, 0]);
  }
});

test("打印异常清除自己的水印，重试不叠加", async () => {
  const x = fixture();
  x.onPrint = () => { throw new Error("计数替身故障"); };
  await assert.rejects(x.export(), /计数替身故障/);
  assert.equal(x.banners.length, 0);
  x.onPrint = null;
  await x.export();
  assert.deepEqual([x.prints, x.saved.length, x.banners.length], [2, 1, 0]);
});

test("打印期间轨迹改变不落盘", async () => {
  const x = fixture();
  x.onPrint = () => { x.region.innerText += "\n追加事件"; };
  await assert.rejects(x.export(), /变化/);
  assert.deepEqual([x.saved.length, x.banners.length], [0, 0]);
});

test("写入失败无水印残留，已有他人水印保持原样", async () => {
  const x = fixture();
  x.onSave = () => { throw new Error("写入异常"); };
  await assert.rejects(x.export(), /写入异常/);
  assert.equal(x.banners.length, 0);
  const old = { id: "__track_wm__" };
  x.banners.push(old);
  await assert.rejects(x.export(), /已有留痕/);
  assert.deepEqual(x.banners, [old]);
});
