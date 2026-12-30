import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { createHash } from 'node:crypto';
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

test('component cards expose verified entrypoints and preview only manifest sources', async t => {
  const { a, get } = setup(t);
  const dir = join(a, 'libraries/general/shop');
  mkdirSync(join(dir, 'components/item'), { recursive: true });
  mkdirSync(join(dir, 'audit'));
  const files = ['components/item/main.py', 'components/item/link.py', 'audit/not-source.py'];
  writeFileSync(join(dir, 'manifest.json'), JSON.stringify({ components: [{
    bundle_id: 'item', component_root: 'components/item', audit_file: 'audit/item.json', files,
  }] }));
  writeFileSync(join(dir, 'audit/item.json'), JSON.stringify({
    name: '请求重试', language: 'python', evidence: [{file_id: 'src/api.py'}],
    entrypoints: [{ qualified_name: 'retry', validation_status: 'validated' }, { name: 'other' }],
  }));
  writeFileSync(join(dir, files[0]), 'def retry(): pass');
  writeFileSync(join(dir, files[2]), 'unrelated');
  symlinkSync(join(dir, files[2]), join(dir, files[1]));
  const [card] = (await get('a')).data.components;
  assert.equal(card.verified, 1);
  assert.deepEqual(card.entrypoints, ['retry', 'other']);
  assert.deepEqual(card.sources, ['src/api.py']);
  const detail = (await get('a', 'components/general%3Ashop/item')).data;
  assert.deepEqual(detail.sources, [{ name: 'main.py', content: 'def retry(): pass' }]);
});

test('process evidence shows observed intermediate stages without exposing raw tool data', async t => {
  const { a, get } = setup(t);
  const put = (path, data) => {
    mkdirSync(join(a, path, '..'), { recursive: true });
    writeFileSync(join(a, path), JSON.stringify(data));
  };
  const live = { steps: 2, calls: 3, returns: 2, input: 'private', result: 'private' };
  const read = async path => {
    const response = await get('a', `activity/process/${path}`);
    assert.equal(response.statusCode, 200);
    assert.doesNotMatch(JSON.stringify(response.data), /private/);
    assert.equal((await get('b', `activity/process/${path}`)).statusCode, 404);
    return response.data.entries.map(r => [r.label, r.detail].join(' ')).join('\n');
  };
  const source = '.agent/tasks/source-demo-1';
  put(`${source}/summary.json`, { project: 'demo', status: 'extracting' });
  put(`${source}/runs/build/extraction/a/agent-progress.json`, live);
  assert.match(await read('source-demo-1'), /抽取组件.*工具调用 3 次，返回 2 次/);
  put(`${source}/runs/build/components/a/example/initial/validation.json`, { status: 'failed', case_results: [{}] });
  assert.match(await read('source-demo-1'), /组件验证未通过.*1 个测试记录/);
  const id = 'a'.repeat(32), base = `.agent/migration/port/runs/${id}`;
  put(`${base}/scan.json`, { example_count: 2 });
  put(`${base}/extract/example/agent-progress.json`, live);
  put(`${base}/reviews/example/review.json`, { verdict: 'rework', review: 'private' });
  assert.match(await read(`${id}/port`), /首轮审核.*要求修订/);
  const task = `.agent/tasks/${id}`, check = 'b'.repeat(32);
  put(`${task}/status.json`, { run_id: id, scenario: 'port', task: 'app', status: 'running' });
  put(`${task}/task.json`, { strategy: 'component_assisted' });
  put(`${task}/agent/agent-progress.json`, live);
  assert.match(await read(id), /执行项目迁移.*已结束 2 步/);
  mkdirSync(join(a, task, 'checks', check), { recursive: true });
  assert.match(await read(id), /尚未读取到验证报告/);
  put(`reports/migrations/port/app/${id}/checks/${check}/report.json`, { run_id: id, check_id: check, status: 'passed' });
  assert.match(await read(id), /独立验证 通过/);
});

test('migration extraction distinguishes case scan, rule review, failure and active publication', async t => {
  const { a, get } = setup(t);
  const id = 'a'.repeat(32), base = join(a, '.agent/migration/port/runs', id);
  const put = (path, data) => {
    mkdirSync(join(base, path, '..'), { recursive: true });
    writeFileSync(join(base, path), JSON.stringify(data));
  };
  const row = async () => (await get('a', 'activity')).data.scans[0];
  put('scan.json', { example_count: 1, examples: [{ task_id: 'pair' }] });
  put('../scan.json', { run_id: id });
  assert.equal((await row()).status, 'scanned');
  put('progress.json', { status: 'running' });
  put('run_manifest.json', { status: 'completed' });
  put('extract/summary.json', { succeeded: 1 });
  put('reviews/summary.json', { reviewed_count: 2, verdict_counts: { rework: 1 } });
  const pending = await row();
  assert.equal(pending.status, 'running');
  assert.deepEqual(pending.cases, ['pair']);
  assert.deepEqual([pending.extracted, pending.reviewed, pending.rework, pending.published], [1, 2, 1, undefined]);
  put('progress.json', { status: 'failed' });
  assert.equal((await row()).status, 'failed');
  put('progress.json', { status: 'published', published_count: 2 });
  assert.equal((await row()).published, 2);
  assert.equal((await row()).active, false);
  mkdirSync(join(a, 'libraries/migration/port'), { recursive: true });
  writeFileSync(join(a, 'libraries/migration/port/current.json'), JSON.stringify({ version: id }));
  assert.equal((await row()).active, true);
  assert.deepEqual((await get('b', 'activity')).data.scans, []);
});

test('offline rehearsal is isolated from production, preserves failures and shows only a scoped diff', async t => {
  const { a, get } = setup(t);
  const id = 'replay-' + '2'.repeat(32);
  const root = join(a, '.agent/replays', id);
  mkdirSync(join(root, 'after'), { recursive: true });
  writeFileSync(join(root, 'after/main.cpp'), 'demo');
  writeFileSync(join(root, 'report.json'), JSON.stringify({ format: 'offline-replay-v1', id,
    scenario: 'demo', task: 'sample', title: '示例', scope: 'CPU only', returncode: 1 }));
  writeFileSync(join(root, 'snapshot.json'), JSON.stringify({ before: {}, after: {
    'main.cpp': createHash('sha256').update('demo').digest('hex') } }));
  const [row] = (await get('a', 'activity')).data.runs;
  assert.equal(row.status, 'local_failed');
  assert.equal(row.mode, 'replay');
  assert.equal((await get('a', `activity/${id}`)).data.scope, 'CPU only');
  assert.equal((await get('a', `activity/${id}/diff/0`)).data.chunks[0].value, 'demo');
  assert.equal((await get('b', `activity/${id}`)).statusCode, 404);
  assert.deepEqual((await get('a', 'tasks')).data.tasks, []);
});

test('activity reads scoped snapshots, real check status, incremental versions and scan evidence', async t => {
  const { a, get } = setup(t);
  const id = '1'.repeat(32), path = `activity/${id}`, task = `.agent/tasks/${id}`;
  const write = (file, data) => {
    mkdirSync(join(a, file, '..'), { recursive: true });
    writeFileSync(join(a, file), typeof data === 'string' ? data : JSON.stringify(data));
  };
  const sha = s => createHash('sha256').update(s).digest('hex');
  const base = `migrations/port/demo/${id}`;
  write(`${task}/status.json`, { run_id: id, task: 'demo', scenario: 'port', status: 'failed' });
  write(`${task}/task.json`, { strategy: 'component_assisted', version: 'v1', mode: 'batch' });
  write(`${task}/migration-plan.json`, [['a.py'], ['b.py']]);
  write(`${task}/checkpoint.json`, { completed: 2 });
  write(`${task}/before/a.py`, 'old\n');
  write(`results/${base}/a.py`, 'new\n');
  write(`results/${base}/b.py`, 'added\n');
  write(`${task}/before/c.py`, 'deleted\n');
  write(`${task}/snapshot.json`, { before: { 'a.py': sha('old\n'), 'c.py': sha('deleted\n') },
    after: { 'a.py': sha('new\n'), 'b.py': sha('added\n') } });
  write(`reports/${base}/run.json`, { latest_check: 'last', result: `results/${base}` });
  write(`reports/${base}/checks/last/report.json`, { status: 'failed', command: 'pytest', process: { returncode: 1, stderr: 'failed' } });
  assert.equal((await get('b', path)).statusCode, 404);
  assert.equal((await get('b', `${path}/diff/0`)).statusCode, 404);
  assert.equal((await get('a', 'activity')).data.runs[0].strategy, 'component_assisted');
  const detail = (await get('a', path)).data;
  assert.equal(detail.checkStatus, 'failed');
  assert.equal(detail.totalBatches, 2);
  assert.equal(detail.returncode, 1);
  assert.deepEqual(detail.files.map(f => f.change), ['modified', 'added', 'deleted']);
  assert.equal((await get('a', `${path}/diff/0`)).data.chunks[0].removed, true);
  assert.equal((await get('a', `${path}/diff/1`)).data.chunks[0].added, true);
  assert.equal((await get('a', `${path}/diff/2`)).data.chunks[0].value, 'deleted\n');
  assert.equal((await get('a', `${path}/diff/3`)).statusCode, 404);
  write(`results/${base}/a.py`, 'changed externally');
  assert.match((await get('a', `${path}/diff/0`)).data.message, /已变化/);
  write(`${task}/maintenance.json`, { status: 'completed', version: 'v2', added_ids: ['new'] });
  write('libraries/migration/port/current.json', { version: 'v2' });
  write('libraries/migration/port/versions/v2/manifest.json', { components: [{bundle_id: 'old'}, {bundle_id: 'new', title: '新增规则'}] });
  const version = (await get('a', 'activity/versions')).data.versions[0];
  assert.equal(version.current, true);
  assert.deepEqual(version.added, [{ id: 'new', title: '新增规则' }]);
  write('.agent/tasks/source-demo-1/summary.json', { project: 'demo', status: 'scanned', files: 2, candidates: 1 });
  write('.agent/tasks/source-demo-1/candidates/protocol_candidates_v2.json', { candidates: [{ members: ['a.py', 'b.py'], signals_hit: ['clone'] }] });
  assert.equal((await get('a', 'activity')).data.scans[0].files, 2);
  assert.deepEqual((await get('a', 'activity/scans/source-demo-1')).data.candidates[0].files, ['a.py', 'b.py']);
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


test('pi-ai deepseek inherits the catalog endpoint for an empty tool input and preserves explicit overrides', async t => {
  const deepseek = { models: [{ id: 'deepseek-flash' }], apiKeyEnv: 'SAVED_REF' };
  const { a, call, job } = setup(t, {
    settings: { describe: () => [{ ns: 'llm-pi-ai', value: { providers: { deepseek } } }] },
    credentials: { resolve: async ref => { assert.equal(ref, 'SAVED_REF'); return { value: 'fixture-only' }; } },
  });
  mkdirSync(join(a, '.git'), { recursive: true });
  const model = { current: () => ({ provider: 'deepseek', model: 'deepseek-flash' }) };
  // Capture only routing facts from a local fake worker, without any HTTP requests.
  const worker = join(a, 'worker');
  writeFileSync(worker, '#!/bin/sh\nprintf "%s %s" "$MODEL_NAME" "$OPENAI_API_BASE"\n', { mode: 0o700 });
  const old = process.env.COMPONENT_DSH_PYTHON_BIN;
  t.after(() => {
    if (old === undefined) delete process.env.COMPONENT_DSH_PYTHON_BIN;
    else process.env.COMPONENT_DSH_PYTHON_BIN = old;
  });
  process.env.COMPONENT_DSH_PYTHON_BIN = worker;
  for (const url of [undefined, 'https://example.invalid/v1']) {
    if (url) deepseek.baseURL = url;
    await call('a', 'component_extract', {}, model);
    let output = '';
    const result = await job().run({ append: data => { output += data; } }).done;
    assert.equal(result.status, 'completed');
    assert.equal(output, `deepseek-flash ${url ?? 'https://api.deepseek.com'}`);
  }
  deepseek.api = 'other';
  await assert.rejects(call('a', 'component_extract', {}, model), /不支持后台任务/);
});

test('official DeepSeek accepts the current repository and routes all three jobs through its own key reference', async t => {
  const official = {};
  const refs = [];
  const { a, call, job } = setup(t, {
    settings: { describe: () => [{ ns: 'llm-deepseek', value: official }] },
    launchEnvironment: { get: () => undefined },
    credentials: { resolve: async ref => { refs.push(ref); return { value: 'fixture-only' }; } },
  });
  mkdirSync(join(a, '.git'), { recursive: true });
  mkdirSync(join(a, 'migrations/port/history/examples/sample'), { recursive: true });
  writeFileSync(join(a, 'migrations/port/history/index.json'), '{}');
  const model = { current: () => ({ provider: 'deepseek-official', model: 'deepseek-v4-pro' }) };
  const result = await call('a', 'component_extract', { project: '' }, model);
  assert.equal(JSON.parse(result.result).project, 'a');
  assert.ok(!JSON.stringify([result, job()]).includes('fixture-only'));
  official.apiKeyEnv = 'OFFICIAL_TEST_REF';
  official.baseURL = 'https://api.deepseek.com/anthropic/';
  await call('a', 'migration_extract', { scenario: 'port' }, model);
  await call('a', 'migration_run', { scenario: 'port', project: '' }, model);
  assert.deepEqual(refs, ['DEEPSEEK_API_KEY', 'OFFICIAL_TEST_REF', 'OFFICIAL_TEST_REF']);
});

test('DeepSeek does not reuse an account token or redirect a proxy credential', async t => {
  let override = 'https://example.invalid/anthropic';
  const refs = [];
  const { a, call, job } = setup(t, {
    settings: { describe: () => [{ ns: 'llm-deepseek', value: {} }] },
    launchEnvironment: { get: () => ({ value: override }) },
    credentials: { resolve: async ref => { refs.push(ref); } },
  });
  mkdirSync(join(a, '.git'), { recursive: true });
  const submit = provider => call('a', 'component_extract', { project: '' }, {
    current: () => ({ provider, model: 'deepseek-v4-pro' }),
  });
  await assert.rejects(submit('deepseek-account'), /账号登录/);
  await assert.rejects(submit('deepseek-official'), /官方地址/);
  assert.deepEqual(refs, []);
  override = undefined;
  await assert.rejects(submit('deepseek-official'), /保存当前提供商的 API 密钥/);
  assert.deepEqual(refs, ['DEEPSEEK_API_KEY']);
  assert.equal(job(), undefined);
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
