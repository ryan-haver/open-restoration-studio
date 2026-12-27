// Evaluate only isolated, generated fixtures. No network injection or production dependency.
'use strict';
const assert = require('node:assert/strict');
const source = require('axe-core').source;
module.exports = async function audit(page, label) {
  assert.match(page.url(), /^http:\/\/127\.0\.0\.1:\d+\//);
  if (!await page.evaluate(() => Boolean(window.axe))) await page.evaluate(source);
  const failures = await page.evaluate(async () => {
    const result = await window.axe.run(document, {
      runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']},
    });
    return result.violations.map(({id, nodes}) => [id, nodes.map(n => n.target.join(' ')), nodes[0].failureSummary]);
  });
  assert.deepEqual(failures, [], label + ' accessibility ' + JSON.stringify(failures));
};
