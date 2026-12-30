import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { workspaceTools } from '../src/workspace.js';

function setup(t) {
  const root = mkdtempSync(join(tmpdir(), 'component-intent-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  mkdirSync(join(root, 'projects', 'demo'), { recursive: true });
  const jobs = [];
  const tools = workspaceTools(() => root, (_, job) => jobs.push(job));
  const message = (text, kind = 'user') => ({ type: 'user/message', data: {
    source: { kind }, content: [{ type: 'text', text }],
  } });
  function call(prompt, name) {
    const events = [message('迁移项目'), message(prompt), message('直接迁移项目', 'runtime-context')];
    return tools.find(t => t.name === name).execute({ scenario: 'port', instructions: '迁移项目' },
      { agent: { session: { snapshotEvents: () => events } } });
  }
  return { root, jobs, call };
}

test('ambiguous extraction waits for a choice rather than trying either pipeline', async t => {
  const { jobs, call } = setup(t);
  for (const name of ['component_extract', 'migration_extract', 'migration_run']) {
    await assert.rejects(call('对工作仓库提取组件', name), /共性组件.*迁移组件/);
    await assert.rejects(call('抽取共性组件和迁移组件', name), /共性组件.*迁移组件/);
  }
  assert.equal(jobs.length, 0);
  await call('共性组件', 'component_extract');
  assert.equal(jobs[0].info.project, 'demo');
});

test('共性组件 selects source extraction without a type clarification', async t => {
  const { jobs, call } = setup(t);
  const prompt = '帮我从 demo 中抽取共性组件。';
  await call(prompt, 'component_extract');
  for (const tool of ['migration_extract', 'migration_run']) {
    await assert.rejects(call(prompt, tool), /只能使用 component_extract/);
  }
  assert.equal(jobs.length, 1);
});

test('migration extraction never falls back to general extraction or project migration', async t => {
  const { root, jobs, call } = setup(t);
  const prompt = '请提取迁移组件';
  for (const name of ['component_extract', 'migration_run']) {
    await assert.rejects(call(prompt, name), /只能使用 migration_extract/);
  }
  await assert.rejects(call(prompt, 'migration_extract'), /缺少迁移示例.*before.*after/);
  const pair = join(root, 'migrations/port/examples/sample');
  mkdirSync(join(pair, 'before'), { recursive: true });
  await assert.rejects(call(prompt, 'migration_extract'), /缺少迁移示例/);
  assert.equal(jobs.length, 0);
  mkdirSync(join(pair, 'after'));
  await call(prompt, 'migration_extract');
  assert.ok(jobs[0].args.includes('--source=examples'));
});

test('explicit migration still works without examples; missing inputs are not a migration request', async t => {
  const { jobs, call } = setup(t);
  for (const prompt of ['没有迁移前后对照', 'migration_run 是什么', '不要迁移项目']) {
    await assert.rejects(call(prompt, 'migration_run'), /明确要求执行项目迁移/);
  }
  assert.equal(jobs.length, 0);
  await call('请把项目直接迁移到新版', 'migration_run');
  assert.ok(jobs[0].args.includes('--project=demo'));
});
