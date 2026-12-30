import { spawn } from 'node:child_process';
import { existsSync, readFileSync, readdirSync, lstatSync, realpathSync } from 'node:fs';
import { basename, join, resolve, sep } from 'node:path';
import { defineTool } from '@deepseek-ai/dsh-tools';

export function sessionWorkspace(registry, sessionId) {
  const workspace = registry.list().find(item => item.sessionIds.includes(sessionId));
  if (!workspace) throw new Error('请先在 DSH 工作区中打开会话');
  const canonical = path => existsSync(path) ? realpathSync(path) : resolve(path);
  const root = canonical(workspace.path);
  const system = canonical(process.env.COMPONENT_DSH_METHOD_ROOT || new URL('../../../../', import.meta.url).pathname);
  const home = canonical(process.env.COMPONENT_WORKSPACES_ROOT || join(system, '..', 'workspaces'));
  const contains = (parent, path) => parent === path || path.startsWith(parent.endsWith(sep) ? parent : parent + sep);
  if (contains(root, system) || contains(system, root) || contains(root, home) || contains(join(home, '_shared'), root)) {
    throw new Error('请打开独立的项目工作区，不要打开系统仓库或工作区集合');
  }
  return root;
}

export function localPath(root, ...parts) {
  let path = root;
  for (const part of parts) {
    if (!part || part === '.' || part === '..' || /[/\\]/.test(part)) throw new Error('Invalid workspace path');
    path = join(path, part);
    if (lstatSync(path, { throwIfNoEntry: false })?.isSymbolicLink()) throw new Error('Workspace links are not supported');
  }
  return path;
}

function folders(root, ...parts) {
  const dir = localPath(root, ...parts);
  if (!existsSync(dir)) return [];
  return readdirSync(dir, { withFileTypes: true }).filter(entry => entry.isDirectory()).map(entry => entry.name).sort();
}

function projectLayout(root) {
  const children = folders(root, 'projects');
  const repository = ['.git', 'pyproject.toml', 'pom.xml', 'CMakeLists.txt', 'setup.py', 'build.gradle', 'build.gradle.kts', 'Makefile', 'compile_commands.json'].some(
    marker => existsSync(join(root, marker)));
  const direct = (repository && !children.length) || (!existsSync(join(root, 'projects')) && !existsSync(join(root, 'migrations')));
  return { direct, children };
}

function projectName(root, requested) {
  const { direct, children } = projectLayout(root);
  if (direct && (requested === undefined || requested === '.' || requested === basename(root))) return '.';
  if (children.includes(requested)) return requested;
  if (requested === undefined && children.length === 1) return children[0];
  throw new Error('未知源码项目，请先用 component_workspace_inspect 确认项目名');
}

export function publishedLibrary(root, kind, name) {
  const base = localPath(root, 'libraries', kind, name);
  const pointer = localPath(base, 'current.json');
  let path = base;
  if (existsSync(pointer)) {
    const { version } = JSON.parse(readFileSync(pointer, 'utf8'));
    if (typeof version !== 'string') throw new Error('组件库版本无效');
    path = localPath(base, 'versions', version);
  }
  return existsSync(localPath(path, 'manifest.json')) ? path : null;
}

export function sharedRoot() {
  const system = process.env.COMPONENT_DSH_METHOD_ROOT || new URL('../../../../', import.meta.url).pathname;
  return localPath(resolve(process.env.COMPONENT_WORKSPACES_ROOT || join(system, '..', 'workspaces')), '_shared');
}

export function inspectWorkspace(root) {
  const shared = sharedRoot();
  const sharedLibraries = Object.fromEntries(['general', 'migration'].map(kind => [kind,
    folders(shared, 'libraries', kind).filter(name =>
      existsSync(localPath(shared, 'libraries', kind, name, 'current.json')) && publishedLibrary(shared, kind, name)),
  ]));
  const { direct, children } = projectLayout(root);
  const publishedProjects = folders(root, 'libraries', 'general').filter(name => publishedLibrary(root, 'general', name));
  const legacy = folders(root, '.agent', 'tasks').filter(id => {
    const task = localPath(root, '.agent', 'tasks', id);
    if (!existsSync(localPath(task, 'outputs', 'full_library', 'manifest.json'))) return false;
    const summary = localPath(task, 'summary.json');
    if (!existsSync(summary)) return true;
    try { return !publishedProjects.includes(JSON.parse(readFileSync(summary, 'utf8')).project); }
    catch { return true; }
  });
  const profiles = localPath(root, '.agent', 'codemeepo');
  const codemeepoConfigs = existsSync(profiles) ? readdirSync(profiles, { withFileTypes: true })
    .filter(entry => entry.isFile() && /^[A-Za-z0-9_-]{1,64}\.json$/.test(entry.name))
    .map(entry => entry.name.slice(0, -5)).sort() : [];
  return {
    codemeepoConfigs,
    currentProject: direct ? basename(root) : null,
    projects: direct ? [basename(root), ...children] : children,
    migrations: [...new Set([
      ...folders(root, 'migrations'), ...folders(root, 'reports', 'migrations'),
      ...folders(root, '.agent', 'corpus', 'migrations'), ...folders(root, 'libraries', 'migration'),
    ])].sort().map(scenario => {
      const base = ['migrations', scenario];
      const tasks = folders(root, ...base, 'tasks');
      const runs = folders(root, 'reports', 'migrations', scenario);
      return {
        scenario,
        examples: folders(root, ...base, 'history', 'examples'),
        pairedExamples: folders(root, ...base, 'examples').filter(name => !name.startsWith('.')),
        indexed: existsSync(localPath(root, ...base, 'history', 'index.json')),
        tasks,
        corpus: folders(root, '.agent', 'corpus', 'migrations', scenario).filter(id => /^[a-f0-9]{32}$/.test(id)),
        runs: [...new Set([...tasks, ...runs])].map(task => ({ task, versions: folders(root, 'reports', 'migrations', scenario, task) })),
      };
    }),
    publishedProjects, legacy, sharedLibraries,
    generalLibraries: [...publishedProjects, ...legacy],
    migrationLibraries: folders(root, 'libraries', 'migration').filter(name => publishedLibrary(root, 'migration', name)),
  };
}

function meepoStatus(root, run_id) {
  const path = localPath(root, '.agent', 'tasks', run_id, 'status.json');
  if (!existsSync(path)) throw new Error('未找到 CodeMeepo 运行');
  const status = JSON.parse(readFileSync(path, 'utf8'));
  if (status.mode !== 'codemeepo' || status.run_id !== run_id) throw new Error('不是 CodeMeepo 运行');
  const keys = ['scenario', 'task', 'project', 'config_ref', 'run_id', 'status', 'phase', 'milestone', 'attempt',
    'milestones', 'attempts', 'deferred', 'skipped', 'hits', 'hot_rules', 'parity_round', 'gaps', 'parity_complete', 'reason', 'result', 'latest_check'];
  return Object.fromEntries(keys.filter(k => ['string', 'number', 'boolean'].includes(typeof status[k])).map(k => [k, status[k]]));
}

export function meepoRuns(root) {
  const runs = [];
  for (const id of folders(root, '.agent', 'tasks')) {
    if (!/^[a-f0-9]{32}$/.test(id)) continue;
    try {
      const path = localPath(root, '.agent', 'tasks', id, 'status.json');
      const stat = lstatSync(path, { throwIfNoEntry: false });
      if (stat?.isFile()) runs.push({ ...meepoStatus(root, id), updated: stat.mtimeMs });
    } catch { /* Other workflows or incomplete status files are not CodeMeepo runs. */ }
  }
  return runs.sort((a, b) => b.updated - a.updated).slice(0, 10);
}

function migrationBase(root, scenario) {
  if (typeof scenario !== 'string' || !scenario.trim() || ['.', '..'].includes(scenario) || /[/\\]/.test(scenario)) throw new Error('未知迁移场景');
  return ['-m', 'component_method.workflow.workspace_migration', '--workspace', root, `--scenario=${scenario}`];
}

export function migrationArgs(root, scenario, scanOnly, source) {
  const args = migrationBase(root, scenario);
  const info = inspectWorkspace(root).migrations.find(item => item.scenario === scenario);
  const missing = '缺少迁移示例：请用户提供 migrations/<场景>/examples/<示例>/before 和 after，或选择已有完整 history、已验证案例 corpus 的场景。停止抽取，不要改做共性组件抽取或执行项目迁移。';
  if (!info) throw new Error(missing);
  const frozen = info.indexed && info.examples.length;
  const pairs = info.pairedExamples.length && info.pairedExamples.every(name =>
    ['before', 'after'].every(role => lstatSync(localPath(root, 'migrations', scenario, 'examples', name, role),
      { throwIfNoEntry: false })?.isDirectory()));
  if (!source && info.corpus.length) source = 'corpus';
  if (!source && pairs && frozen) throw new Error('同时存在 history 和 examples，请询问用户选择 source');
  source ||= pairs ? 'examples' : 'history';
  if (!(source === 'history' && frozen || source === 'examples' && pairs || source === 'corpus' && info.corpus.length)) {
    throw new Error(missing);
  }
  args.push(`--source=${source}`);
  if (scanOnly) args.push('--scan-only');
  return args;
}

// DSH's built-in DeepSeek chat uses Messages. Workers use the same official
// API key and model via Chat Completions, never an account token or proxy key.
function workerProfile(ctx, settings, provider) {
  if (provider === 'deepseek-account') {
    throw new Error('后台任务不支持 DeepSeek 账号登录，请在会话中选择使用 API 密钥的 DeepSeek 模型');
  }
  if (provider === 'deepseek-official') {
    const official = settings?.find(item => item.ns === 'llm-deepseek' || item.ns === 'llm-deepseek-api-key')?.value;
    if (!official) throw new Error('无法读取 DeepSeek 官方配置，请在「设置 → 模型」确认 DeepSeek API 密钥提供商已启用');
    const launch = ctx.get('launchEnvironment');
    const override = launch ? launch.get('DEEPSEEK_BASE_URL')?.value : process.env.DEEPSEEK_BASE_URL;
    const address = official.baseURL ?? override ?? 'https://api.deepseek.com/anthropic';
    const url = URL.canParse(address) && new URL(address);
    if (!url || url.origin !== 'https://api.deepseek.com' || url.username || url.password || url.search || url.hash
        || !/^\/(?:anthropic(?:\/v1)?|v1)?\/?$/.test(url.pathname)) {
      throw new Error('当前 DeepSeek 地址不是支持的官方地址。使用代理时，请单独配置并选择对应的 OpenAI Chat Completions 兼容提供商');
    }
    return { baseURL: 'https://api.deepseek.com/v1', apiKeyEnv: official.apiKeyEnv ?? 'DEEPSEEK_API_KEY' };
  }
  const configured = settings?.find(item => item.ns === 'llm-pi-ai')?.value?.providers?.[provider];
  // pi-ai's deepseek route inherits its protocol and URL from the installed
  // catalog. Keep its own credential reference and any explicit overrides.
  const profile = provider === 'deepseek' && configured ? {
    api: configured.api ?? 'openai-completions',
    baseURL: configured.baseURL ?? 'https://api.deepseek.com',
    apiKeyEnv: configured.apiKeyEnv,
  } : configured;
  if (profile?.api !== 'openai-completions' || !profile.baseURL || !profile.apiKeyEnv) {
    throw new Error(`当前提供商「${provider}」不支持后台任务或配置不完整，请在会话中选择官方 DeepSeek（API 密钥）或已配置的 OpenAI Chat Completions 兼容模型`);
  }
  return profile;
}

async function modelEnvironment(ctx, agent, scanOnly) {
  if (scanOnly) return {};
  const current = agent.model?.current();
  if (!current) throw new Error('请先在 DSH 会话中选择模型');
  const { provider, model } = current;
  const settings = ctx.get('settings')?.describe({ redactSecrets: true });
  const profile = workerProfile(ctx, settings, provider);
  const url = new URL(profile.baseURL);
  if (!['http:', 'https:'].includes(url.protocol)) throw new Error('模型 API 地址无效');
  const credential = await ctx.get('credentials')?.resolve(profile.apiKeyEnv);
  if (!credential?.value) throw new Error('请在 DSH 模型设置中保存当前提供商的 API 密钥');
  return { MODEL_NAME: model, COMPONENT_DSH_MODEL: model, OPENAI_API_BASE: profile.baseURL,
    OPENAI_BASE_URL: profile.baseURL, OPENAI_API_KEY: credential.value };
}

export function runPipeline(root, args, cwd, handle, modelEnv) {
  const child = spawn(process.env.COMPONENT_DSH_PYTHON_BIN || 'python3', args, {
    cwd, stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, COMPONENT_METHOD_RUN_ROOT: join(root, '.agent'),
      ...modelEnv },
  });
  for (const channel of ['stdout', 'stderr']) {
    child[channel].setEncoding('utf8').on('data', text => handle.append(text, { channel }));
  }
  const done = new Promise(resolve => {
    child.once('error', error => resolve({ status: 'failed', detail: error.message }));
    child.once('close', (code, signal) => resolve({ status: signal ? 'killed' : code === 0 ? 'completed' : 'failed', detail: signal || `exit ${code}` }));
  });
  return { done, cancel() { child.kill('SIGTERM'); } };
}

export function registerWorkspaceTools(ctx, methodRoot) {
  const workspace = exec => sessionWorkspace(ctx.workspaceRegistry, exec.agent.id);
  async function submit(exec, { root, args, label, info, scanOnly, validate }) {
    // Manual revalidation remains available offline without an extraction model.
    const modelEnv = validate ? {} : await modelEnvironment(ctx, exec.agent, scanOnly);
    if (info.project) modelEnv.COMPONENT_JOB_PROGRESS = '1';
    const jobId = ctx.jobs.start({ kind: 'method-stage', owner: exec.agent.id, label,
      toolCall: { callId: exec.callId, rootCallId: exec.rootCallId }, outputLimitBytes: 16384,
      run: handle => runPipeline(root, args, methodRoot(), handle, modelEnv) });
    return { result: JSON.stringify({ jobId, ...info }) };
  }
  for (const tool of workspaceTools(workspace, submit, { background: true })) ctx.tools.register(tool);
}

// DSH also records plugin context as user/message. Only the human's own text
// may steer a job, never model-supplied arguments or workspace contents.
function userPrompt(exec) {
  if (exec.userPrompt !== undefined) return exec.userPrompt;
  const events = exec.agent?.session?.snapshotEvents?.();
  if (!events) return undefined;
  const message = events.findLast(e => e.type === 'user/message' && e.data.source?.kind === 'user');
  return message?.data.content.filter(block => block.type === 'text').map(block => block.text).join(' ') ?? '';
}

function checkIntent(exec, tool) {
  const prompt = userPrompt(exec)?.trim().toLowerCase();
  if (prompt === undefined) return; // Direct programmatic calls without a chat session.
  const extraction = /提取|抽取|萃取|提炼|extract/.test(prompt);
  const component = /组件|component/.test(prompt);
  const migrationType = /迁移(?:共性|公共)?组件/.test(prompt);
  const general = /普通|通用|general|component_extract|共性组件/.test(prompt.replace(/迁移(?:共性|公共)?组件/g, ''));
  const migration = migrationType || (!general && /迁移|migrat/.test(prompt));
  if ((component && (extraction || /扫描|scan/.test(prompt))) || /^(?:迁移|普通|通用|共性)(?:共性|公共)?组件[。！! ]*$/.test(prompt)) {
    if (migration === general) throw new Error('请询问用户要从源码抽取共性组件，还是从案例抽取迁移组件，等待用户确认后再执行。');
    const expected = migration ? 'migration_extract' : 'component_extract';
    if (tool !== expected) throw new Error(`用户要求提取组件，只能使用 ${expected}，不能改做其他任务。`);
  }
  if (tool === 'migration_run') {
    const direct = /迁移(?!前|后|案例|示例|对照|场景|(?:共性|公共)?组件)|\bmigrate\b|\b(?:run|start|perform) (?:a |the )?migration\b|migration_run/.test(prompt);
    const declined = /(?:不要|禁止|无需|不做|不执行|不想|别).{0,6}迁移|是什么|做什么|干啥|解释|what (?:is|does)/.test(prompt);
    if (extraction || !direct || declined) throw new Error('只有用户明确要求执行项目迁移时才能运行。缺少案例时请停止并询问用户。');
  }
}

// Both surfaces validate the same arguments and resolve projects and versions identically.
export function workspaceTools(workspace, submit, { background = false } = {}) {
  const jobHint = background ? '用 job_output 查看进度和结果。' : '';
  const tools = [];
  const output = { schema: { type: 'object', additionalProperties: false, properties: { result: { type: 'string', required: true } } },
    render: (_, value) => [{ type: 'text', text: value.result }] };
  tools.push(defineTool({
    name: 'component_workspace_inspect', description: '列出当前工作区的源码、CodeMeepo 配置名 codemeepoConfigs、迁移案例、任务、私有库及共享库 sharedLibraries。迁移优先使用本地库。',
    parameters: {}, output,
    async execute(_, exec) {
      return { result: JSON.stringify(inspectWorkspace(workspace(exec))) };
    },
  }));
  tools.push(defineTool({
    name: 'component_extract',
    description: '从源码抽取共性组件，默认审核、验证并发布。用户说“提取共性组件”时直接使用此工具，不再追问类型。只说“提取组件”且类型不明确时，先询问是共性组件还是迁移组件。抽取迁移组件只用 migration_extract。当前仓库或唯一项目省略 project 或传空字符串；多项目未指定目标时先用 component_workspace_inspect 并询问用户。除非用户明确限定语言，否则省略 languages 或传 []，由后端自动发现所有支持的源码语言（python、cpp、java），不要猜测。scan_only=true 只扫描候选，不调用模型。' + jobHint,
    parameters: {
      project: { type: 'string' },
      languages: { type: 'array', items: { type: 'string', enum: ['python', 'cpp', 'java'] } },
      scan_only: { type: 'boolean' },
    }, output,
    async execute({ project, languages, scan_only }, exec) {
      checkIntent(exec, 'component_extract');
      const root = workspace(exec);
      // Some providers fill optional tool arguments with empty strings and arrays.
      const target = projectName(root, project?.trim() === '' ? undefined : project);
      project = target === '.' ? basename(root) : target;
      const args = ['-m', 'component_method.workflow.workspace_extract', '--workspace', root, `--project=${target}`];
      for (const language of new Set(languages ?? [])) args.push('--language', language);
      if (scan_only) args.push('--scan-only');
      return submit(exec, { root, args, info: { project }, scanOnly: scan_only,
        label: `${scan_only ? '扫描' : '抽取'}共性组件 ${project}` });
    },
  }));
  tools.push(defineTool({
    name: 'migration_extract', description: '提取迁移组件只用此工具。先用 component_workspace_inspect 确认场景。从已验证案例 corpus（优先）、迁移前后对照 examples 或冻结 history 抽取、审核并发布。缺少案例时停止并请用户补充，不能改做共性组件抽取或迁移项目。scan_only 只扫描。' + jobHint,
    parameters: { scenario: { type: 'string', required: true }, source: { type: 'string', enum: ['history', 'examples', 'corpus'] }, scan_only: { type: 'boolean' } }, output,
    async execute({ scenario, source, scan_only }, exec) {
      checkIntent(exec, 'migration_extract');
      const root = workspace(exec);
      const args = migrationArgs(root, scenario, scan_only, source);
      return submit(exec, { root, args, info: { scenario }, scanOnly: scan_only,
        label: `${scan_only ? '校验迁移示例' : '抽取迁移组件'} ${scenario}` });
    },
  }));
  tools.push(defineTool({
    name: 'codemeepo_status', description: '只读查看本工作区 CodeMeepo 运行进度、审计和结果摘要，不执行迁移。',
    parameters: { run_id: { type: 'string', required: true } }, output,
    async execute({ run_id }, exec) {
      if (!/^[a-f0-9]{32}$/.test(run_id)) throw new Error('无效运行 ID');
      return { result: JSON.stringify(meepoStatus(workspace(exec), run_id)) };
    },
  }));
  for (const validate of [false, true]) {
    tools.push(defineTool({
      name: validate ? 'migration_validate' : 'migration_run',
      description: validate ? '手动复验或补验。按 task 和 run_id 在新副本中沿用原执行环境验证，指定 image 改用 Docker，可指定测试命令 command；通过后自动收录案例。CodeMeepo 只允许原配置全量复验，不传 image 或 command。'
        : '仅在用户明确要求执行项目迁移时调用。实际修改源码副本并默认在宿主环境运行验证，仅用于可信项目。不是抽取工具，禁止为补齐案例自动调用。可直接迁移当前仓库或 projects 下的项目。根据用户意图填写 scenario（如 cuda_to_musa）和 instructions。无需现有场景、案例、镜像配置或组件库。仅对已有 migrations 任务填写 task，否则省略 task，单项目也省略 project。优先使用本地迁移库，没有时复用同场景共享库，自动验证并在通过后后台维护本工作区组件库，无需另调抽取工具。仅当用户要求不验证时设 skip_validation=true。mode 默认 auto，大仓库自动分批；batch 强制分批，direct 单次执行。用户明确要求 CodeMeepo 迁移时设 mode=codemeepo，必须提供已登记的 config_ref（用 component_workspace_inspect 列出，缺少时询问用户），仅 Python 项目，使用 Docker，不传 instructions 或 skip_validation，续跑传原 resume_run_id 和相同配置。' + jobHint,
      parameters: { scenario: { type: 'string', required: true }, task: validate ? { type: 'string', required: true } : { type: 'string' },
        ...(validate ? { run_id: { type: 'string', required: true }, image: { type: 'string' }, command: { type: 'string' } }
          : { project: { type: 'string' }, instructions: { type: 'string' }, skip_validation: { type: 'boolean' },
              mode: { type: 'string' }, config_ref: { type: 'string' }, resume_run_id: { type: 'string' } }) }, output,
      async execute({ scenario, task, project, instructions, skip_validation, mode, config_ref, resume_run_id, run_id, image, command }, exec) {
        checkIntent(exec, validate ? 'migration_validate' : 'migration_run');
        const root = workspace(exec);
        const args = migrationBase(root, scenario);
        if (validate) {
          if (!/^[a-f0-9]{32}$/.test(run_id) || !task) throw new Error('无效任务或运行 ID');
          localPath(root, 'reports', 'migrations', scenario, task, run_id);
          args.push(`--validate-run=${run_id}`);
          if (image) args.push(`--image=${image}`);
          if (command) args.push(`--command=${command}`);
        } else {
          const meepo = mode === 'codemeepo';
          const prompt = userPrompt(exec);
          if (!meepo && /codemeepo/i.test(prompt || '')) throw new Error('请使用 CodeMeepo 模式，不要降级执行');
          if (meepo) {
            if (prompt !== undefined && !/codemeepo/i.test(prompt)) throw new Error('请明确要求 CodeMeepo 项目迁移');
            if (!/^[A-Za-z0-9_-]{1,64}$/.test(config_ref || '') ||
                !lstatSync(localPath(root, '.agent', 'codemeepo', `${config_ref}.json`), { throwIfNoEntry: false })?.isFile()) {
              throw new Error('请选择已登记的 CodeMeepo config_ref');
            }
            if (skip_validation || instructions) throw new Error('CodeMeepo 不允许跳过验证或覆盖迁移指令');
            args.push(`--config-ref=${config_ref}`);
          } else if (config_ref) throw new Error('config_ref 仅用于 CodeMeepo');
          if (resume_run_id) {
            if (!['codemeepo', 'batch'].includes(mode) || !/^[a-f0-9]{32}$/.test(resume_run_id)) throw new Error('无效续跑模式或运行 ID');
            args.push(`--resume-run=${resume_run_id}`);
          }
          if (!meepo && task && !project && folders(root, 'migrations', scenario, 'tasks').includes(task)) {
            localPath(root, 'migrations', scenario, 'tasks', task, 'source');
          } else {
            const target = projectName(root, project || undefined);
            task ||= target === '.' ? basename(root) : target;
            args.push(`--project=${target}`);
          }
          if (mode && !['auto', 'direct', 'batch', 'codemeepo'].includes(mode)) throw new Error('无效迁移模式');
          if (mode) args.push(`--mode=${mode}`);
          if (skip_validation) args.push('--skip-validation');
          if (instructions) args.push(`--instructions=${instructions}`);
          const library = !meepo && publishedLibrary(root, 'migration', scenario);
          if (library) {
            const version = library === localPath(root, 'libraries', 'migration', scenario) ? 'legacy' : basename(library);
            args.push(`--version=${version}`);
          }
        }
        localPath(root, 'results', 'migrations', scenario, task);
        args.push(`--task=${task}`);
        return submit(exec, { root, args, info: { scenario, task }, validate,
          label: `${validate ? '验证' : mode === 'codemeepo' ? 'CodeMeepo 迁移' : '迁移'} ${scenario}/${task}` });
      },
    }));
  }
  return tools;
}
