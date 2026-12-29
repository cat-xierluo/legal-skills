// Execute the actual frontend rendering functions with an in-memory DOM and fake API.
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const path = require('path');
const html = fs.readFileSync(path.join(__dirname, '../assets/dashboard.html'), 'utf8');
const script = html.split('<script>')[1].split('// 初始化')[0];
const elements = {};
const document = {
  getElementById(id) { return elements[id] ||= {innerHTML: '', textContent: '', style: {}}; },
  querySelectorAll() { return []; },
  addEventListener() {}
};
const context = vm.createContext({document, Date, console});
vm.runInContext(script, context);
vm.runInContext(`
  CAL = {today:'2026-12-29', days:{'2026-12-30':[
    {kind:'hearing', case_id:'260101', name:'合成庭期', status:'cancelled', date:'2026-12-30', days_left:1}
  ]}};
  calY = 2026; calM = 12; renderCal();
`, context);
assert.match(elements['cal-grid'].innerHTML, /已取消/);
assert.match(elements['cal-agenda'].innerHTML, /已取消/);
context.fakeCase = {display_name:'合成卷', hearings:[{
  date:'2026-12-30', type:'开庭', subject:'测试', status:'cancelled',
  history:[{action:'reschedule', previous:{'日期':'2026-12-01', '来源文件':'原通知.pdf'}}]
}]};
vm.runInContext('api = async () => fakeCase', context);
(async () => {
  await vm.runInContext("renderDetail('260101')", context);
  assert.match(elements['panel-detail'].innerHTML, /已取消/);
  assert.match(elements['panel-detail'].innerHTML, /原通知\.pdf/);
  assert.match(elements['panel-detail'].innerHTML, /2026-12-01/);
  console.log('frontend rendering: calendar status and historical notice OK');
})().catch(error => { console.error(error); process.exitCode = 1; });
