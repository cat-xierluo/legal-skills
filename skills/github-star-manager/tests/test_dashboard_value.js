// Run the template's filter in isolation, without loading a page or project data.
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');
const vm = require('node:vm');

const html = readFileSync(join(__dirname, '../assets/dashboard.example.html'), 'utf8');
const filter = html.match(/function filterProjects\(\) \{[\s\S]*?\n        \}/)[0];

test('value selector defaults to all and triggers filtering', () => {
    const select = html.match(/<select id="valueFilter"[^>]*>([\s\S]*?)<\/select>/)[1];
    assert.match(select, /<option value="all" selected>/);
    assert.deepEqual(Array.from(select.matchAll(/value="(\w+)"/g), m => m[1]),
        ['all', 'high', 'medium', 'low']);
    assert.match(html, /getElementById\('valueFilter'\)\.addEventListener\('change', filterProjects\)/);
});

function matches(value, category = 'all') {
    const fields = {valueFilter: value, categoryFilter: category, searchInput: ''};
    const context = {
        document: {getElementById: id => ({value: fields[id]})},
        projects: [
            {full_name: 'a', value: 'high', categories: ['web']},
            {full_name: 'b', value: 'medium', categories: ['ai']},
            {full_name: 'c', value: 'low'}, {full_name: 'd'}, {full_name: 'e', value: 'other'}
        ],
        activeTag: 'all', activeActivity: 'all', activeStarFilter: 'all',
        currentPage: 3, renderProjects() {}, updateStats() {}
    };
    vm.runInNewContext(filter + '\nfilterProjects();', context);
    assert.equal(context.currentPage, 1);
    return context.filteredProjects.map(p => p.full_name);
}

test('only exact ratings match and all includes missing and unknown ratings', () => {
    assert.deepEqual(matches('high'), ['a']);
    assert.deepEqual(matches('medium'), ['b']);
    assert.deepEqual(matches('low'), ['c']);
    assert.deepEqual(matches('all'), ['a', 'b', 'c', 'd', 'e']);
});

test('value and category must both match', () => {
    assert.deepEqual(matches('high', 'ai'), []);
    assert.deepEqual(matches('high', 'web'), ['a']);
});
