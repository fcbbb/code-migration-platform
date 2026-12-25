import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, readdirSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { once } from 'node:events';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { terminal } from '../src/terminal.js';

const repo = fileURLToPath(new URL('../../../../', import.meta.url));
process.env.COMPONENT_DSH_METHOD_ROOT = repo;
process.env.PYTHONPATH = join(repo, 'src');

function workspace(t) {
  const home = mkdtempSync(join(tmpdir(), 'terminal-'));
  t.after(() => rmSync(home, { recursive: true, force: true }));
  mkdirSync(join(home, 'default'));
  mkdirSync(join(home, 'other', 'projects', 'demo'), { recursive: true });
  return home;
}

async function chat(home, answers, defaults) {
  const lines = [];
  await terminal({ home, write: line => lines.push(line), defaults, signal: new AbortController().signal,
    async ask(prompt, hidden) {
      assert.ok(answers.length, `unexpected prompt ${prompt}`);
      const answer = answers.shift();
      assert.equal(!!hidden, answer === 'test-key');
      return answer;
    } });
  assert.equal(answers.length, 0);
  return lines.join('\n');
}

async function provider(t, replies) {
  const requests = [];
  const server = createServer(async (req, res) => {
    let body = '';
    for await (const data of req) body += data;
    requests.push({ path: req.url, auth: req.headers.authorization, ...JSON.parse(body) });
    const reply = replies.shift();
    if (!reply) return res.writeHead(401).end('test-key');
    res.end(JSON.stringify({ choices: [{ message: { role: 'assistant', ...reply } }] }));
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => server.close());
  return { requests, url: `http://127.0.0.1:${server.address().port}/v1` };
}

function call(name, args) {
  return { tool_calls: [{ id: name, type: 'function', function: { name, arguments: JSON.stringify(args) } }] };
}

test('terminal uses the local workspace without an API key and refuses paths and links', async t => {
  const home = workspace(t);
  symlinkSync(join(home, 'other'), join(home, 'alias'));
  const output = await chat(home, ['/workspace ../', '/workspace alias', '/workspace other', '/inspect', '/exit']);
  assert.equal(output.match(/请选择/g).length, 2);
  assert.match(output, /demo/);
});

test('terminal handles tool calls, confirms a real scan, and resets context on workspace change', async t => {
  const home = workspace(t);
  writeFileSync(join(home, 'other/projects/demo/a.py'), 'def fn(): return 1\n');
  const { requests, url } = await provider(t, [call('component_workspace_inspect', {}), { content: '项目 demo' },
    call('component_extract', { scan_only: true }), { content: '扫描完毕' }, { content: '新会话' }]);
  const output = await chat(home, ['/workspace other', '项目有哪些？', url, 'openai/mock', 'test-key',
    '扫描它', 'y', '/workspace default', '你好', '/exit']);
  assert.match(output, /扫描完毕/);
  assert.doesNotMatch(output, /test-key/);
  assert.equal(requests[0].model, 'mock');
  assert.equal(requests[0].max_tokens, 32_768);
  assert.equal(requests[0].path, '/v1/chat/completions');
  assert.equal(requests[0].auth, 'Bearer test-key');
  assert.deepEqual(JSON.parse(requests[1].messages.at(-1).content).projects, ['demo']);
  assert.ok(requests[2].messages.some(m => m.content === '项目 demo'));
  const result = JSON.parse(requests[3].messages.at(-1).content);
  assert.equal(result.status, 'completed', output);
  assert.match(result.output, /no_candidates|scanned/);
  assert.equal(readdirSync(join(home, 'other/.agent/tasks')).length, 1);
  assert.deepEqual(requests[4].messages.map(m => m.role), ['system', 'user']);
});

test('terminal checks the human prompt before offering an unrelated job for confirmation', async t => {
  const home = workspace(t);
  const { requests, url } = await provider(t, [call('component_extract', {}),
    call('migration_run', { scenario: 'port' }), { content: '请提供迁移案例' }]);
  await chat(home, ['提取迁移共性组件', '/exit'],
    { OPENAI_API_BASE: url, MODEL_NAME: 'mock', OPENAI_API_KEY: 'test-key' });
  for (const req of requests.slice(1)) assert.match(req.messages.at(-1).content, /只能使用 migration_extract/);
  assert.deepEqual(readdirSync(join(home, 'default')), []);
});

test('denial, unknown tools and model errors leave the workspace untouched', async t => {
  const home = workspace(t);
  const { requests, url } = await provider(t, [call('migration_run', { scenario: 'upgrade' }),
    call('bash', { command: 'pwd' }), { content: '未执行' }]);
  const output = await chat(home, ['迁移', '', '再试', '/exit'],
    { OPENAI_API_BASE: url, MODEL_NAME: 'mock', OPENAI_API_KEY: 'test-key' });
  assert.match(requests[1].messages.at(-1).content, /已取消/);
  assert.match(requests[2].messages.at(-1).content, /不支持的工具/);
  assert.match(output, /HTTP 401/);
  assert.doesNotMatch(output, /test-key/);
  assert.deepEqual(readdirSync(join(home, 'default')), []);
});


test('CodeMeepo terminal supports local status, offline validation and confirmed migration commands', async t => {
  const home = workspace(t);
  const id = 'a'.repeat(32);
  const root = join(home,'other');
  mkdirSync(join(root,'.agent/tasks',id),{recursive:true});
  mkdirSync(join(root,'.agent/codemeepo'),{recursive:true});
  writeFileSync(join(root,'.agent/tasks',id,'status.json'),JSON.stringify({mode:'codemeepo',run_id:id,milestone:'M2',cases:'private-oracle'}));
  writeFileSync(join(root,'.agent/codemeepo/upgrade.json'),'{"cases":"private-oracle"}');
  const output = await chat(home,['/workspace other',`/codemeepo status ${id}`,`/codemeepo validate upgrade demo ${id}`,'n',
    '/codemeepo run upgrade demo upgrade','http://127.0.0.1:1','mock','test-key','n','/exit']);
  assert.match(output,/M2/);
  assert.match(output,/--validate-run=/);
  assert.match(output,/--mode=codemeepo/);
  assert.match(output,/--config-ref=upgrade/);
  assert.doesNotMatch(output,/private-oracle|test-key/);
});
