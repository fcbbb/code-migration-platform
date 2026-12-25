import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { apply, installSourceReader } from '../src/index.js';

const repo = fileURLToPath(new URL('../../../../', import.meta.url));

function setup(t, services = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'dsh-scope-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const workspaces = ['a', 'b'].map(id => ({ path: join(dir, id), sessionIds: [id] }));
  const tools = new Map();
  let handler, job;
  apply({
    get: name => services[name],
    workspaceRegistry: { list: () => workspaces },
    tools: { register: tool => tools.set(tool.name, tool) },
    jobs: { start(spec) { job = spec; return 'job-1'; } },
    effect: fn => fn(), connection: { requestRejection: () => undefined },
    webServer: { register(route) { handler = route.handler; } },
  });
  async function get(id, path = 'components') {
    const response = { setHeader() {}, end(value) { this.data = JSON.parse(value); } };
    await handler({ method: 'GET', url: `/component-method/api/${path}?sessionId=${id}` }, response);
    return response;
  }
  const call = (id, name, args = {}, model) => tools.get(name).execute(args, { agent: { id, model } });
  return { a: workspaces[0].path, b: workspaces[1].path, get, call, job: () => job };
}

test('session scoped lists, details and discovery do not fall back to the global directory', async t => {
  const { a, b, get, call } = setup(t);
  mkdirSync(join(a, 'projects', 'alpha'), { recursive: true });
  mkdirSync(join(b, 'migrations', 'port', 'tasks', 'pending'), { recursive: true });
  const lib = join(a, 'libraries', 'migration', 'port');
  mkdirSync(lib, { recursive: true });
  writeFileSync(join(lib, 'manifest.json'), JSON.stringify({ components: [{ bundle_id: 'one' }] }));
  const [first, second] = await Promise.all([get('a'), get('b')]);
  assert.equal(first.data.total, 1);
  assert.equal(second.data.total, 0);
  assert.equal((await get('a', 'components/migration%3Aport/one')).statusCode, 200);
  assert.equal((await get('b', 'components/migration%3Aport/one')).statusCode, 404);
  assert.equal((await get('missing')).statusCode, 404);
  assert.deepEqual(JSON.parse((await call('a', 'component_workspace_inspect')).result).projects, ['alpha']);
  await assert.rejects(call('b', 'migration_extract', { scenario: 'port' }), /缺少迁移示例/);
  await assert.rejects(call('a', 'migration_extract', { scenario: '../b' }), /未知迁移场景/);
  symlinkSync(a, join(b, '.agent'));
  assert.equal((await get('b')).statusCode, 500);
});

test('a queued DSH scan keeps its original session and validates synthetic example pairs offline', async t => {
  const { a, call, job } = setup(t);
  for (const role of ['before', 'after']) {
    const dest = join(a, 'migrations/demo/examples/first', role);
    mkdirSync(dest, { recursive: true });
    writeFileSync(join(dest, 'main.py'), `def value(): return '${role}'\n`);
  }
  process.env.COMPONENT_DSH_METHOD_ROOT = resolve(repo);
  process.env.PYTHONPATH = join(repo, 'src');
  await call('a', 'migration_extract', { scenario: 'demo', scan_only: true });
  await call('b', 'component_workspace_inspect');
  assert.equal(job().owner, 'a');
  let output = '';
  const result = await job().run({ append: text => { output += text; } }).done;
  assert.equal(result.status, 'completed', output);
  const scan = JSON.parse(readFileSync(join(a, '.agent/migration/demo/runs/scan.json'), 'utf8'));
  assert.equal(scan.example_count, 1);
});


test('component_extract scans projects in the owning session and exposes the task in its panel', async t => {
  const { a, b, get, call, job } = setup(t);
  const project = join(a, 'projects', 'demo app');
  mkdirSync(project, { recursive: true });
  mkdirSync(b, { recursive: true });
  for (const name of ['left', 'right']) {
    writeFileSync(join(project, `${name}.py`), `def ${name}(values):
    total = 0
    count = 0
    for value in values:
        if value is not None and value > 0:
            total += value * value
            count += 1
    if count == 0:
        return None
    return total / count
`);
  }
  process.env.COMPONENT_DSH_METHOD_ROOT = resolve(repo);
  process.env.PYTHONPATH = join(repo, 'src');
  const args = { project: 'demo app', languages: ['python'], scan_only: true };
  await assert.rejects(call('b', 'component_extract', args), /未知源码项目/);
  await assert.rejects(call('a', 'component_extract', { project: '../b' }), /未知源码项目/);
  await call('a', 'component_extract', args);
  let output = '';
  const result = await job().run({ append: text => { output += text; } }).done;
  assert.equal(result.status, 'completed', output);
  const summary = JSON.parse(output);
  assert.equal(summary.candidates, 1);
  assert.equal(summary.status, 'scanned');
  assert.equal((await get('a', 'tasks')).data.tasks[0].taskId, summary.task_id);
  assert.equal((await get('b', 'tasks')).data.tasks.length, 0);
  const lib = join(a, '.agent/tasks', summary.task_id, 'outputs/full_library');
  mkdirSync(join(lib, 'audit'), { recursive: true });
  writeFileSync(join(lib, 'manifest.json'), JSON.stringify({ components: [{ bundle_id: 'one', audit_file: 'audit/one.json' }] }));
  writeFileSync(join(lib, 'audit/one.json'), JSON.stringify({ name: 'Mean square' }));
  assert.equal((await get('a')).data.components[0].title, 'Mean square');
  assert.deepEqual(JSON.parse((await call('a', 'component_workspace_inspect')).result).generalLibraries, [summary.task_id]);
});


test('direct checkout uses the session model for both workflows, not the model tool arguments', async t => {
  const profile = { api: 'openai-completions', baseURL: 'https://example.invalid/v1', apiKeyEnv: 'TEST_REF' };
  const lookups = [];
  const { a, call, job } = setup(t, {
    settings: { describe: () => [{ ns: 'llm-pi-ai', value: { providers: { demo: profile } } }] },
    credentials: { resolve: async ref => { lookups.push(ref); return { value: 'fixture-only' }; } },
  });
  mkdirSync(join(a, '.git'), { recursive: true });
  const history = join(a, 'migrations/port/history');
  mkdirSync(join(history, 'examples/first'), { recursive: true });
  writeFileSync(join(history, 'index.json'), '{}');
  const model = { current: () => ({ provider: 'demo', model: 'test-model' }) };
  assert.equal(JSON.parse((await call('a', 'component_workspace_inspect')).result).currentProject, 'a');
  await call('a', 'component_extract', { scan_only: true });
  assert.deepEqual(lookups, []);
  const response = await call('a', 'component_extract', { project: '', languages: [], scan_only: false }, model);
  assert.equal(JSON.parse(response.result).project, 'a');
  assert.ok(!JSON.stringify([response, job()]).includes('fixture-only'));
  await call('a', 'migration_extract', { scenario: 'port' }, model);
  assert.deepEqual(lookups, ['TEST_REF', 'TEST_REF']);
  profile.api = 'other';
  await assert.rejects(call('a', 'component_extract', {}, model), /OpenAI Chat Completions/);
  await assert.rejects(call('a', 'component_extract', {}), /选择模型/);
});


test('empty model arguments select current or sole project and auto-discover languages', async t => {
  const { a, b, call, job } = setup(t);
  const args = { project: '', languages: [], scan_only: true };
  mkdirSync(join(a, '.git'), { recursive: true });
  mkdirSync(join(b, 'projects', 'demo'), { recursive: true });
  writeFileSync(join(a, 'main.py'), 'def main(): return 42');
  const response = await call('a', 'component_extract', args);
  assert.equal(JSON.parse(response.result).project, 'a');
  let output = '';
  const result = await job().run({ append: text => { output += text; } }).done;
  assert.equal(result.status, 'completed', output);
  assert.deepEqual(JSON.parse(output).languages, ['python']);
  assert.equal(JSON.parse((await call('b', 'component_extract', args)).result).project, 'demo');
  mkdirSync(join(b, 'projects', 'other'));
  await assert.rejects(call('b', 'component_extract', args), /未知源码项目/);
  await assert.rejects(call('a', 'component_extract', { ...args, project: 'wrong' }), /未知源码项目/);
});

test('migration_run registers and queues a project without a predefined task', async t => {
  const { call, a, job } = setup(t, {
    settings: { describe: () => [{ ns: 'llm-pi-ai', value: { providers: {
      demo: { api: 'openai-completions', baseURL: 'https://example.test', apiKeyEnv: 'REF' },
    } } }] }, credentials: { resolve: async () => ({ value: 'fixture' }) },
  });
  mkdirSync(join(a, '.git'), { recursive: true });
  const model = { current: () => ({ provider: 'demo', model: 'test' }) };
  const args = { scenario: 'c_to_cpp17' };
  await call('a', 'migration_run', args, model);
  assert.equal(job().owner, 'a');
  await assert.rejects(call('a', 'migration_run', { ...args, mode: 'unknown' }, model), /无效迁移模式/);
  await call('a', 'migration_run', { ...args, mode: '', resume_run_id: '' }, model);

  const probe = join(a, 'print-args');
  writeFileSync(probe, '#!/bin/sh\nprintf "%s\\n" "$@"\n', { mode: 0o755 });
  const previous = process.env.COMPONENT_DSH_PYTHON_BIN;
  t.after(() => {
    if (previous === undefined) delete process.env.COMPONENT_DSH_PYTHON_BIN;
    else process.env.COMPONENT_DSH_PYTHON_BIN = previous;
  });
  process.env.COMPONENT_DSH_PYTHON_BIN = probe;
  await call('a', 'migration_run', { ...args, mode: 'batch' }, model);
  let output = '';
  const result = await job().run({ append: text => { output += text; } }).done;
  assert.equal(result.status, 'completed', output);
  assert.ok(output.split('\n').includes('--mode=batch'));
  assert.ok(!output.includes('--resume-run'));
});


test('shared library is visible across sessions without shadowing private components', async t => {
  const { a, b, get, call } = setup(t);
  const old = process.env.COMPONENT_WORKSPACES_ROOT;
  t.after(() => { if (old === undefined) delete process.env.COMPONENT_WORKSPACES_ROOT; else process.env.COMPONENT_WORKSPACES_ROOT = old; });
  process.env.COMPONENT_WORKSPACES_ROOT = resolve(a, '..');
  const root = join(a, '..', '_shared/libraries/migration/port');
  mkdirSync(join(root, 'versions/v1'), { recursive: true });
  writeFileSync(join(root, 'current.json'), '{"version":"v1"}');
  writeFileSync(join(root, 'versions/v1/manifest.json'), '{"components":[{"bundle_id":"one"}]}');
  mkdirSync(join(b, 'libraries/migration/port'), { recursive: true });
  writeFileSync(join(b, 'libraries/migration/port/manifest.json'), '{"components":[{"bundle_id":"one"}]}');
  assert.equal((await get('a')).data.total, 1);
  assert.equal((await get('b')).data.total, 2);
  assert.equal((await get('b', 'components/shared%3Amigration%3Aport/one')).statusCode, 200);
  assert.deepEqual(JSON.parse((await call('a', 'component_workspace_inspect')).result).sharedLibraries.migration, ['port']);
});

test('Web source reader decodes GBK and preserves binary and permission failures', async () => {
  const target = { displayPath: 'src/main.cpp' };
  const error = Object.assign(new Error('not text'), {code: 'FS_NOT_TEXT'});
  const fs = { async readText() { throw error; }, async readBytes() { return Buffer.from('d6d0cec4', 'hex'); },
    async stat() { return {size: 4}; } };
  const restore = installSourceReader(fs);
  assert.equal(await fs.readText(target), '中文');
  assert.deepEqual(await Array.fromAsync(await fs.streamText(target)), ['中文']);
  fs.readBytes = async () => Buffer.from([0, 1]);
  await assert.rejects(fs.readText(target), error);
  error.code = 'FS_DENIED';
  fs.readBytes = () => assert.fail('must not retry denied reads');
  await assert.rejects(fs.readText(target), error);
  restore();
});


test('CodeMeepo Web scopes profiles and runs to this session and forwards only the profile name', async t => {
  const { a, b, get, call, job } = setup(t, {
    settings: { describe: () => [{ ns: 'llm-pi-ai', value: { providers: {
      demo: { api: 'openai-completions', baseURL: 'https://example.test', apiKeyEnv: 'REF' },
    } } }] }, credentials: { resolve: async () => ({ value: 'fixture' }) },
  });
  const model = { current: () => ({ provider: 'demo', model: 'mock' }) };
  const id = 'c'.repeat(32);
  for (const path of [join(a,'.agent/codemeepo'), join(a,'.agent/tasks', id), join(a,'projects/demo'), b]) mkdirSync(path, { recursive: true });
  writeFileSync(join(a,'.agent/codemeepo/upgrade.json'), '{"cases":"private-oracle"}');
  writeFileSync(join(a,'.agent/tasks',id,'status.json'), JSON.stringify({ run_id:id, mode:'codemeepo', status:'running', milestone:'M2', cases:'private-oracle' }));
  const page = (await get('a')).data;
  assert.deepEqual(page.codemeepoConfigs,['upgrade']);
  assert.equal(page.codemeepoRuns[0].milestone,'M2');
  assert.deepEqual((await get('b')).data.codemeepoRuns, []);
  assert.ok(!JSON.stringify(page).includes('private-oracle'));
  assert.ok(!(await call('a','codemeepo_status',{run_id:id})).result.includes('private-oracle'));
  await assert.rejects(call('b','codemeepo_status',{run_id:id}), /未找到/);
  const args={scenario:'upgrade',mode:'codemeepo',project:'demo',config_ref:'upgrade',resume_run_id:id};
  await assert.rejects(call('a','migration_run',{...args,config_ref:'../bad'},model), /config_ref/);
  await assert.rejects(call('a','migration_run',{...args,skip_validation:true},model), /跳过验证/);
  const probe=join(a,'print-args');
  writeFileSync(probe, '#!/bin/sh\nprintf "%s\\n" "$@"\n', {mode:0o755});
  const previous=process.env.COMPONENT_DSH_PYTHON_BIN;
  t.after(()=>{ if (previous===undefined) delete process.env.COMPONENT_DSH_PYTHON_BIN; else process.env.COMPONENT_DSH_PYTHON_BIN=previous; });
  process.env.COMPONENT_DSH_PYTHON_BIN=probe;
  await call('a','migration_run',args,model);
  let output='';
  const result = await job().run({ append: text => { output += text; } }).done;
  assert.equal(result.status,'completed');
  for (const flag of ['--mode=codemeepo','--config-ref=upgrade',`--resume-run=${id}`]) assert.ok(output.split('\n').includes(flag));
  assert.ok(!output.includes('private-oracle'));
});
