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
  if (contains(root, system) || contains(system, root) || contains(root, home)) {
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

export function inspectWorkspace(root) {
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
  return {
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
    publishedProjects, legacy,
    generalLibraries: [...publishedProjects, ...legacy],
    migrationLibraries: folders(root, 'libraries', 'migration').filter(name => publishedLibrary(root, 'migration', name)),
  };
}

function migrationBase(root, scenario) {
  if (typeof scenario !== 'string' || !scenario.trim() || ['.', '..'].includes(scenario) || /[/\\]/.test(scenario)) throw new Error('未知迁移场景');
  return ['-m', 'component_method.workflow.workspace_migration', '--workspace', root, `--scenario=${scenario}`];
}

export function migrationArgs(root, scenario, scanOnly, source) {
  const args = migrationBase(root, scenario);
  const info = inspectWorkspace(root).migrations.find(item => item.scenario === scenario);
  if (!info) throw new Error('缺少迁移示例：可先直接执行 migration_run');
  const frozen = info.indexed && info.examples.length;
  const pairs = info.pairedExamples.length;
  if (!source && info.corpus.length) source = 'corpus';
  if (!source && pairs && frozen) throw new Error('同时存在 history 和 examples，请询问用户选择 source');
  source ||= pairs ? 'examples' : 'history';
  if (!(source === 'history' && frozen || source === 'examples' && pairs || source === 'corpus' && info.corpus.length)) {
    throw new Error('缺少迁移示例：请提供 examples/<示例>/before 和 after 或完整 history，不能使用待迁移任务代替');
  }
  args.push(`--source=${source}`);
  if (scanOnly) args.push('--scan-only');
  return args;
}

async function modelEnvironment(ctx, agent, scanOnly) {
  if (scanOnly) return {};
  const current = agent.model?.current();
  if (!current) throw new Error('请先在 DSH 会话中选择模型');
  const { provider, model } = current;
  const settings = ctx.get('settings')?.describe({ redactSecrets: true });
  const profile = settings?.find(item => item.ns === 'llm-pi-ai')?.value?.providers?.[provider];
  if (profile?.api !== 'openai-completions' || !profile.baseURL || !profile.apiKeyEnv) {
    throw new Error('请在 DSH 设置中配置并选择 OpenAI Chat Completions 提供商，填写 API 地址和密钥');
  }
  const url = new URL(profile.baseURL);
  if (!['http:', 'https:'].includes(url.protocol)) throw new Error('模型 API 地址无效');
  const credential = await ctx.get('credentials')?.resolve(profile.apiKeyEnv);
  if (!credential?.value) throw new Error('请在 DSH 模型设置中保存当前提供商的 API 密钥');
  return { MODEL_NAME: model, COMPONENT_DSH_MODEL: model, OPENAI_API_BASE: profile.baseURL,
    OPENAI_BASE_URL: profile.baseURL, OPENAI_API_KEY: credential.value };
}

function runPipeline(root, args, cwd, handle, modelEnv) {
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
  const output = { schema: { type: 'object', additionalProperties: false, properties: { result: { type: 'string', required: true } } },
    render: (_, value) => [{ type: 'text', text: value.result }] };
  ctx.tools.register(defineTool({
    name: 'component_workspace_inspect', description: '列出当前 DSH 工作区的源码项目、迁移示例、待迁移任务、普通组件库和迁移库。',
    parameters: {}, output,
    async execute(_, exec) {
      return { result: JSON.stringify(inspectWorkspace(sessionWorkspace(ctx.workspaceRegistry, exec.agent.id))) };
    },
  }));
  ctx.tools.register(defineTool({
    name: 'component_extract',
    description: '用户要求“对工作仓库提取共性组件”“提取当前仓库公共组件”或普通组件抽取时调用此工具，默认审核、验证并发布。当前仓库或唯一项目省略 project 或传空字符串；多项目未指定目标时先用 component_workspace_inspect 并询问用户。除非用户明确限定语言，否则省略 languages 或传 []，由后端自动发现所有支持的源码语言（python、cpp、java），不要猜测。scan_only=true 只扫描候选，不调用模型。用 job_output 查看结果。',
    parameters: {
      project: { type: 'string' },
      languages: { type: 'array', items: { type: 'string', enum: ['python', 'cpp', 'java'] } },
      scan_only: { type: 'boolean' },
    }, output,
    async execute({ project, languages, scan_only }, exec) {
      const owner = exec.agent.id;
      const root = sessionWorkspace(ctx.workspaceRegistry, owner);
      // Some providers fill optional tool arguments with empty strings and arrays.
      const target = projectName(root, project?.trim() === '' ? undefined : project);
      project = target === '.' ? basename(root) : target;
      const args = ['-m', 'component_method.workflow.workspace_extract', '--workspace', root, `--project=${target}`];
      for (const language of new Set(languages ?? [])) args.push('--language', language);
      if (scan_only) args.push('--scan-only');
      const modelEnv = { ...await modelEnvironment(ctx, exec.agent, scan_only), COMPONENT_JOB_PROGRESS: '1' };
      const jobId = ctx.jobs.start({ kind: 'method-stage', owner, label: `${scan_only ? '扫描' : '抽取'}普通组件 ${project}`,
        toolCall: { callId: exec.callId, rootCallId: exec.rootCallId }, outputLimitBytes: 16384,
        run: handle => runPipeline(root, args, methodRoot(), handle, modelEnv) });
      return { result: JSON.stringify({ jobId, project }) };
    },
  }));
  ctx.tools.register(defineTool({
    name: 'migration_extract', description: '从已验证迁移案例 corpus（优先）、用户 examples 或冻结 history 抽取、审核并发布迁移组件。scan_only 只扫描。首次迁移无需先抽取。',
    parameters: { scenario: { type: 'string', required: true }, source: { type: 'string', enum: ['history', 'examples', 'corpus'] }, scan_only: { type: 'boolean' } }, output,
    async execute({ scenario, source, scan_only }, exec) {
      const owner = exec.agent.id;
      const root = sessionWorkspace(ctx.workspaceRegistry, owner);
      const args = migrationArgs(root, scenario, scan_only, source);
      const modelEnv = await modelEnvironment(ctx, exec.agent, scan_only);
      const jobId = ctx.jobs.start({ kind: 'method-stage', owner, label: `${scan_only ? '校验' : '抽取'}迁移示例 ${scenario}`,
        toolCall: { callId: exec.callId, rootCallId: exec.rootCallId }, outputLimitBytes: 16384,
        run: handle => runPipeline(root, args, methodRoot(), handle, modelEnv) });
      return { result: JSON.stringify({ jobId, scenario }) };
    },
  }));
  for (const validate of [false, true]) {
    ctx.tools.register(defineTool({
      name: validate ? 'migration_validate' : 'migration_run',
      description: validate ? '手动复验或补验。按 task 和 run_id 在新副本中沿用原执行环境验证，指定 image 改用 Docker，可指定测试命令 command；通过后自动收录案例。'
        : '直接迁移当前仓库或 projects 下的项目。默认在宿主环境执行，仅用于可信项目。根据用户意图填写 scenario（如 cuda_to_musa）和 instructions。无需现有场景、案例、镜像配置或组件库。仅对已有 migrations 任务填写 task，否则省略 task，单项目也省略 project。仅复用当前工作区组件，自动验证并在通过后后台维护本工作区组件库，无需另调抽取工具。仅当用户要求不验证时设 skip_validation=true。mode 默认 auto，大仓库自动分批；batch 强制分批，direct 单次执行。分批由后端管理，无需提供运行 ID。用 job_output 查看进度。',
      parameters: { scenario: { type: 'string', required: true }, task: validate ? { type: 'string', required: true } : { type: 'string' },
        ...(validate ? { run_id: { type: 'string', required: true }, image: { type: 'string' }, command: { type: 'string' } }
          : { project: { type: 'string' }, instructions: { type: 'string' }, skip_validation: { type: 'boolean' },
              mode: { type: 'string' } }) }, output,
      async execute({ scenario, task, project, instructions, skip_validation, mode, run_id, image, command }, exec) {
        const owner = exec.agent.id;
        const root = sessionWorkspace(ctx.workspaceRegistry, owner);
        const args = migrationBase(root, scenario);
        if (validate) {
          if (!/^[a-f0-9]{32}$/.test(run_id) || !task) throw new Error('无效任务或运行 ID');
          localPath(root, 'reports', 'migrations', scenario, task, run_id);
          args.push(`--validate-run=${run_id}`);
          if (image) args.push(`--image=${image}`);
          if (command) args.push(`--command=${command}`);
        } else {
          if (task && !project && folders(root, 'migrations', scenario, 'tasks').includes(task)) {
            localPath(root, 'migrations', scenario, 'tasks', task, 'source');
          } else {
            const target = projectName(root, project || undefined);
            task ||= target === '.' ? basename(root) : target;
            args.push(`--project=${target}`);
          }
          if (mode && !['auto', 'direct', 'batch'].includes(mode)) throw new Error('无效迁移模式');
          if (mode) args.push(`--mode=${mode}`);
          if (skip_validation) args.push('--skip-validation');
          if (instructions) args.push(`--instructions=${instructions}`);
          const library = publishedLibrary(root, 'migration', scenario);
          if (library) {
            const version = library === localPath(root, 'libraries', 'migration', scenario) ? 'legacy' : basename(library);
            args.push(`--version=${version}`);
          }
        }
        localPath(root, 'results', 'migrations', scenario, task);
        args.push(`--task=${task}`);
        // Manual revalidation remains available offline without an extraction model.
        const modelEnv = validate ? await modelEnvironment(ctx, exec.agent, false).catch(() => ({}))
          : await modelEnvironment(ctx, exec.agent, false);
        const jobId = ctx.jobs.start({ kind: 'method-stage', owner, label: `${validate ? '验证' : '迁移'} ${scenario}/${task}`,
          toolCall: { callId: exec.callId, rootCallId: exec.rootCallId }, outputLimitBytes: 16384,
          run: handle => runPipeline(root, args, methodRoot(), handle, modelEnv) });
        return { result: JSON.stringify({ jobId, scenario, task }) };
      },
    }));
  }
}
