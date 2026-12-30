// Execute actual dashboard frontend functions in an in-memory DOM, no server or calendar.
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
    FOCUS = {
      red_deadlines: [{case_id:'261208',case_short:'正常合成案',name:'有效期限',end_date:'2028-02-29',days_left:7,level:'red'}],
      pending_deadlines: [{case_id:'261207-A',case_short:'存量合成案',name:'月级期限',end_date:'2028-02',days_left:null,level:'pending',date_pending:true}],
      pending_deadline_count:1
    };
    renderFocus();
`, context);
assert.match(elements['focus-pending-cnt']?.textContent || '', /1 项/);
const pending = elements['focus-pending-deadlines']?.innerHTML || '';
assert.match(pending, /日期待核/);
assert.match(pending, /2028-02/);
assert.match(pending, /showCase\('261207-A'\)/);
assert.doesNotMatch(pending, /剩 null|2028-02-01|deadline-item green/);
assert.match(elements['deadline-bar'].innerHTML, /有效期限/);

const card = vm.runInContext(`caseCardHtml({
    id:'261207-A', display_name:'合成案', task_counts:{todo:0,in_progress:0,done:0},
    pending_deadline_count:1, nearest_deadline:null
  }, false)`, context);
assert.match(card, /1 项期限日期待核/);

vm.runInContext(`
    CAL = {today:'2028-02-22',pending_deadline_count:1,days:{'2028-02-29':[
      {kind:'deadline',case_id:'261208',case_short:'正常合成案',name:'有效期限',level:'red',days_left:7}
    ]}};
    calY=2028; calM=2; renderCal();
`, context);
assert.match(elements['cal-pending-deadlines']?.textContent || '', /1 项期限日期待核/);
assert.match(elements['cal-grid'].innerHTML, /有效期限/);
assert.doesNotMatch(elements['cal-grid'].innerHTML, /月级期限|存量合成案/);

context.fakeCase = {display_name:'合成卷', deadlines:[
    {name:'月级期限',end_date:'2028-02',days_left:null,level:'pending',date_pending:true,status:'todo'},
    {name:'已完成月级',end_date:'2028-02',days_left:null,level:'none',date_pending:false,status:'done'},
    {name:'抵消月级',end_date:'2028-02',days_left:null,level:'none',date_pending:false,status:'todo',offset:true}
]};
context.fakeOverview = {totals:{todo:0,in_progress:0,done:0,pending_deadlines:1},
    kanban:{todo:[],in_progress:[],done:[]}};
(async () => {
  vm.runInContext('api = async () => fakeOverview; renderTodoBoard = () => {}', context);
  await vm.runInContext("loadOverview()", context);
  assert.match(elements['stat-pending-deadlines'].textContent, /期限日期待核 1 项/);
  vm.runInContext('api = async () => fakeCase', context);
  await vm.runInContext("renderDetail('261207-A')", context);
  const detail = elements['panel-detail'].innerHTML;
  assert.match(detail, /日期待核/);
  assert.match(detail, /2028-02/);
  assert.match(detail, /已抵消/);
  assert.doesNotMatch(detail, /d-dlcard green|剩 null/);
  console.log('pending deadlines visible without invented day or green status');
})().catch(error => { console.error(error); process.exitCode = 1; });
