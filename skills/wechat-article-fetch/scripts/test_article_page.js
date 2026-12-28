// 只调用两条路线共用的保存前检查，不启动浏览器、网络或写盘。
import test from 'node:test';
import assert from 'node:assert/strict';
import { prepareArticle } from './fetch.js';

const url = 'https://example.invalid/article';
const page = (content, extra = '') =>
  '<html><head><title>合成报道</title></head><body>' +
  '<h1 id="activity-name">合成报道</h1>' + extra +
  '<div id="js_content">' + content + '</div></body></html>';

for (const engine of ['http', 'playwright']) {
  const parse = (raw, text) => prepareArticle(raw, url, engine === 'http' ? null : {
    title: '合成报道', content: text, images: [],
  });

  test(engine + ' 正文可引用异常提示，忽略脚本内提示', () => {
    const text = '报道引用“该内容已被发布者删除”，并解释页面为何显示“环境异常，请稍后重试”。';
    const raw = page('<p>' + text + '</p>', '<script>var notice = "去验证";</script>');
    const article = parse(raw, text);
    assert.equal(article.content, text);
    assert.equal(article.rawHtml, raw);
  });

  test(engine + ' 标题正常也拒绝纯错误提示', () => {
    for (const text of ['该内容已被发布者删除', '环境异常', '访问异常', '此内容无法查看',
      '当前环境异常，完成验证后即可继续访问。去验证', '环境异常，完成验证后即可继续访问。',
      '参数错误', '去验证', '环境异常，请稍后重试', '当前环境异常，请稍后再试。',
      '访问异常，请稍后重试！', '环境异常，请稍后再试', '访问异常，请刷新后重试']) {
      assert.throws(() => parse(page('<p>' + text + '</p>'), text), /异常页面/);
    }
    assert.throws(() => parse(page('该内容已被<span>发布者</span>删&nbsp;除'), '提示'), /异常页面/);
  });

  test(engine + ' 拒绝缺失、空白和伪造正文容器', () => {
    assert.throws(() => parse('<body>只有导航</body>', '只有导航'), /未找到正文/);
    assert.throws(() => parse('<div data-id="js_content">导航</div>', '导航'), /未找到正文/);
    assert.throws(() => parse(page('<style>p {}</style>&nbsp;'), ''), /正文为空/);
  });

  test(engine + ' 独立的异常提示区不能被正常正文掩盖', () => {
    assert.throws(() => parse(page('旧正文', '<p>环境异常，请去验证</p>'), '旧正文'), /异常页面/);
  });

  test(engine + ' 兼容独立 class 并限定正文边界', () => {
    const raw = "<title>合成报道</title><div class='article rich_media_content'><div>正文</div></div><footer>页脚</footer>";
    assert.equal(parse(raw, '正文').content, '正文');
  });
}

test('浏览器公用提示标题不能被页面中的其他标题替代', () => {
  const raw = page('原文');
  const rendered = { title: '微信公众平台', content: '原文', images: [] };
  assert.throws(() => prepareArticle(raw, url, rendered), /异常页面/);
});

test('浏览器提取结果与完整页面任一异常即停止', () => {
  const rendered = { title: '合成报道', content: '该内容已被发布者删除', images: [] };
  assert.throws(() => prepareArticle(page('旧正文'), url, rendered), /异常页面/);
});
