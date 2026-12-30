// Read-only projections of workspace artifacts. Never accept a file path from the UI.
import { createHash } from 'node:crypto';
import { lstatSync, readFileSync, readdirSync } from 'node:fs';
import { diffLines } from 'diff';
import { localPath } from './workspace.js';

const runId = /^[a-f0-9]{32}$/;
const sourceLimit = 256 * 1024;
const text = value => typeof value === 'string' ? value.slice(0, 4096) : '';
const list = value => Array.isArray(value) ? value : [];
const folderName = value => typeof value === 'string' && value && !/[/\\\0]/.test(value) && !['.', '..'].includes(value);

function folders(root, ...parts) {
  try {
    return readdirSync(localPath(root, ...parts), { withFileTypes: true })
      .filter(entry => entry.isDirectory() && !entry.name.startsWith('.') && folderName(entry.name))
      .map(entry => entry.name);
  } catch { return []; }
}

function record(root, ...parts) {
  try {
    const path = localPath(root, ...parts);
    const stat = lstatSync(path, { throwIfNoEntry: false });
    if (!stat?.isFile() || stat.size > 16 * 1024 * 1024) return null;
    const value = JSON.parse(readFileSync(path, 'utf8'));
    if (!value || typeof value !== 'object') return null;
    return Object.defineProperty(value, 'mtime', { value: stat.mtimeMs });
  } catch { return null; } // A task may still be writing the file.
}

// Optional reading notes; never mutate or translate an audited component in place.
export function readingNotes(root, rows) {
  const notes = record(root, '.agent', 'component-notes.json');
  if (!notes) return;
  for (const row of rows) {
    const item = notes[`${row.taskId}/${row.bundleId}`];
    if (item && item.original === row.title && text(item.title)) {
      row.guide = { title: text(item.title), summary: text(item.summary), points: list(item.points).map(text) };
    }
  }
}

// Offline checks are not agent runs. Keep their data outside tasks, reports and the corpus.
function replayInfo(root, id) {
  if (!/^replay-[a-f0-9]{32}$/.test(id)) return null;
  const report = record(root, '.agent', 'replays', id, 'report.json');
  if (report?.format !== 'offline-replay-v1' || report.id !== id || !Number.isInteger(report.returncode)
      || !folderName(report.scenario) || !/^[A-Za-z0-9_][\w-]*$/.test(report.task) || !folderName(report.task)) return null;
  return { id, scenario: report.scenario, task: report.task, title: text(report.title), mode: 'replay',
    status: report.returncode === 0 ? 'local_passed' : 'local_failed', updated: report.mtime,
    origin: text(report.origin), scope: text(report.scope), platform: text(report.platform),
    points: list(report.points).map(text), focus: text(report.focus) };
}

function runInfo(root, id) {
  if (id.startsWith('replay-')) return replayInfo(root, id);
  if (!runId.test(id)) return null;
  const read = name => record(root, '.agent', 'tasks', id, name);
  const status = read('status.json');
  if (status?.run_id !== id || !folderName(status.scenario) || !folderName(status.task)) return null;
  const { scenario, task } = status;
  const spec = read('task.json');
  const maintenance = read('maintenance.json');
  return {
    id, scenario, task, status: text(status.status), phase: text(status.phase), milestone: text(status.milestone),
    updated: Math.max(status.mtime, maintenance?.mtime || 0), mode: text(spec?.mode || status.mode),
    strategy: text(spec?.strategy), version: text(spec?.version), shared: spec?.shared_library === true,
    maintenance: text(maintenance?.status), nextVersion: text(maintenance?.version),
    added: Array.isArray(maintenance?.added_ids) ? maintenance.added_ids.filter(folderName) : null,
  };
}

function versions(root, runs) {
  const rows = [];
  for (const kind of ['general', 'migration']) {
    for (const name of folders(root, 'libraries', kind)) {
      const base = ['libraries', kind, name];
      const current = record(root, ...base, 'current.json');
      for (const id of ['legacy', ...folders(root, ...base, 'versions')]) {
        const manifest = record(root, ...base, ...(id === 'legacy' ? [] : ['versions', id]), 'manifest.json');
        if (!Array.isArray(manifest?.components)) continue;
        const run = kind === 'migration' && runs.find(r => r.scenario === name && r.nextVersion === id && r.maintenance === 'completed');
        const added = run?.added && new Set(run.added);
        rows.push({ kind, name, id, current: (current?.version ?? 'legacy') === id,
          updated: Date.parse(manifest.generated_at) || manifest.mtime, count: manifest.components.length,
          run: run?.id, task: run?.task, added: added ? manifest.components.filter(c => added.has(c?.bundle_id))
            .map(c => ({ id: c.bundle_id, title: text(c.title) || c.bundle_id })) : null });
      }
    }
  }
  return rows.sort((a, b) => b.updated - a.updated);
}

// run_manifest marks the extraction step only, not review or publication.
function migrationScans(root) {
  const rows = [];
  const count = n => Number.isSafeInteger(n) && n >= 0 ? n : undefined;
  for (const scenario of folders(root, '.agent', 'migration')) {
    const base = ['.agent', 'migration', scenario, 'runs'];
    const library = ['libraries', 'migration', scenario];
    const active = record(root, ...library, 'current.json')?.version;
    const lastScan = record(root, ...base, 'scan.json')?.run_id;
    for (const id of folders(root, ...base)) {
      if (!runId.test(id)) continue;
      const read = (...path) => record(root, ...base, id, ...path);
      const progress = read('progress.json');
      // Older runs have no progress file. Only show confirmed scan or active version evidence.
      if (!progress && id !== active && id !== lastScan) continue;
      const scan = read('scan.json');
      if (!progress && !scan) continue;
      const manifest = !progress && id === active && !read('addition', 'manifest.json')
        ? record(root, ...library, 'versions', id, 'manifest.json') : null;
      const published = count(progress?.published_count ?? manifest?.components?.length);
      const status = text(progress?.status) || (published ? 'published' : id === lastScan ? 'scanned' : '');
      if (!status) continue;
      const extraction = read('run_manifest.json');
      const summary = read('extract', 'summary.json');
      const review = read('reviews', 'summary.json');
      const final = read('final', 'summary.json');
      rows.push({ kind: 'migration', id, scenario, status, active: id === active,
        updated: Math.max(...[progress, scan, extraction, summary, review, final, manifest].map(r => r?.mtime || 0)),
        examples: count(scan?.example_count), extracted: count(summary?.succeeded),
        reviewed: count(review?.reviewed_count), rework: count(review?.verdict_counts?.rework),
        published: status === 'published' ? published : undefined,
        extracting: extraction?.status === 'running',
        cases: list(scan?.examples).slice(0, 40).map(e => text(e?.task_id)).filter(Boolean) });
    }
  }
  return rows;
}

export function activity(root, includeVersions = false) {
  const runs = [], scans = migrationScans(root);
  for (const id of folders(root, '.agent', 'tasks')) {
    if (id.startsWith('source-')) {
      const summary = record(root, '.agent', 'tasks', id, 'summary.json');
      if (summary) scans.push({ id, project: text(summary.project), updated: summary.mtime, status: text(summary.status),
        files: summary.files, candidates: summary.candidates, packets: summary.packets, published: summary.published_count,
        failures: summary.validation_failures, languages: list(summary.languages).map(text), reused: text(summary.reused_scan) });
    } else {
      const run = runInfo(root, id);
      if (run) runs.push(run);
    }
  }
  // Retain every snapshot on disk but show only the latest rehearsal per case.
  const replays = new Map();
  for (const id of folders(root, '.agent', 'replays')) {
    const row = replayInfo(root, id);
    if (!row) continue;
    const key = `${row.scenario}/${row.task}`;
    if (!replays.has(key) || replays.get(key).updated < row.updated) replays.set(key, row);
  }
  runs.push(...replays.values());
  const latest = (a, b) => b.updated - a.updated;
  return { runs: runs.sort(latest), scans: scans.sort(latest), versions: includeVersions ? versions(root, runs) : undefined };
}

// Read stage evidence only when a viewer opens one job. Never serve raw agent logs.
export function processEvidence(root, id, scenario) {
  const general = /^source-[\w-]+$/.test(id);
  if (scenario !== undefined && (!folderName(scenario) || !runId.test(id))) return null;
  if (!general && !runId.test(id)) return null;
  const base = scenario ? ['.agent', 'migration', scenario, 'runs', id] : ['.agent', 'tasks', id];
  const read = (...parts) => record(root, ...base, ...parts);
  const entries = [];
  const add = (label, marker, detail = '') => {
    if (marker) entries.push({ label, time: marker.mtime, detail });
  };
  const count = n => Number.isSafeInteger(n) && n >= 0 ? n : 0;
  const agent = (path, label) => {
    const stats = read(...path, 'agent-progress.json');
    if (stats) add(label, stats, `已结束 ${count(stats.steps)} 步 · 工具调用 ${count(stats.calls)} 次，返回 ${count(stats.returns)} 次`);
    else add(label, read(...path, 'dsh_session.json'), '有会话记录');
  };
  // Bound directory traversal for large workspaces. A missing file isn't a failed step.
  let remaining = 100;
  const dirs = (...path) => {
    if (!remaining) return [];
    const names = folders(root, ...base, ...path).slice(0, remaining);
    remaining -= names.length;
    return names;
  };
  if (scenario) {
    const scan = read('scan.json');
    if (!scan && !read('progress.json')) return null;
    add('核对学习案例', scan, `${count(scan?.example_count)} 个案例`);
    for (const name of dirs('extract')) {
      agent(['extract', name], `分析案例 · ${name}`);
      add('收到规则草稿', read('extract', name, 'extraction_response.json'), name);
    }
    const curated = read('curated', 'summary.json');
    add('筛选规则', curated, `保留 ${count(curated?.accepted_count)} 条，排除 ${count(curated?.rejected_count)} 条`);
    for (const name of dirs('reviews')) {
      agent(['reviews', name], `审核规则 · ${name}`);
      const review = read('reviews', name, 'review.json');
      const verdict = new Map([['publish', '建议发布'], ['rework', '要求修订'], ['discard', '不采纳']]);
      add('首轮审核', review, `${name} · ${verdict.get(review?.verdict) || '已有记录'}`);
    }
    for (const name of dirs('rework', 'r1')) agent(['rework', 'r1', name], `修订规则 · ${name}`);
    for (const name of dirs('final', 'work')) agent(['final', 'work', name], `复核规则 · ${name}`);
    add('定稿记录已生成', read('final', 'summary.json'));
    const progress = read('progress.json');
    if (progress?.status === 'published') add('迁移组件已发布', progress, `${count(progress.published_count)} 个`);
  } else if (general) {
    const summary = read('summary.json');
    if (!summary) return null;
    add('生成源码清单', read('inputs', 'source_manifest.json'), text(summary.project));
    add(summary.reused_scan ? '复用候选和上下文' : '整理候选和上下文', read('inputs', 'focus_context_packets.json'),
      `${count(summary.candidates)} 个候选，${count(summary.packets)} 个上下文包`);
    add('验证环境已准备', read('inputs', 'runtime.json'));
    const build = ['runs', 'build'];
    for (const packet of dirs(...build, 'extraction')) {
      const path = [...build, 'extraction', packet];
      agent(path, `抽取组件 · ${packet}`);
      add('收到组件草稿', read(...path, 'extraction_response.json'), packet);
    }
    for (const packet of dirs(...build, 'components')) {
      const path = [...build, 'components', packet];
      for (const name of dirs(...path)) {
        for (const phase of dirs(...path, name)) {
          const stage = [...path, name, phase];
          if (phase.startsWith('repair-')) agent(stage, `修复组件 · ${name}`);
          else {
            agent([...stage, 'review'], `审核组件 · ${name}`);
            add('审核意见已生成', read(...stage, 'review', 'review.json'), name);
            const result = read(...stage, 'validation.json');
            add(result?.status === 'validated' ? '组件验证通过' : '组件验证未通过', result,
              `${name} · ${list(result?.case_results).length} 个测试记录`);
          }
        }
      }
    }
    if (summary.status === 'published' && summary.published_library) add('共性组件已入库', summary, `${count(summary.published_count)} 个`);
  } else {
    const spec = read('task.json');
    const run = runInfo(root, id);
    if (!run) return null;
    add('准备迁移任务', spec, spec?.strategy === 'component_assisted' ? '已指定参考组件库' : '已记录任务配置');
    agent(['agent'], '执行项目迁移');
    for (const name of dirs().filter(n => n.startsWith('batch-'))) agent([name], `分批迁移 · ${name}`);
    const snapshot = read('snapshot.json');
    add('生成交付快照', snapshot, snapshotFiles(snapshot).slice(0, 8).map(f => f.name).join('、'));
    for (const name of dirs('checks').filter(n => runId.test(n))) {
      const check = record(root, 'reports', 'migrations', run.scenario, run.task, id, 'checks', name, 'report.json');
      if (check?.run_id === id && check.check_id === name) add('独立验证', check, check.status === 'passed' ? '通过' : '未通过');
      else add('已建立独立验证目录', { mtime: lstatSync(localPath(root, ...base, 'checks', name)).mtimeMs }, '尚未读取到验证报告');
    }
  }
  return { entries: entries.sort((a, b) => b.time - a.time).slice(0, 60), limited: !remaining || entries.length > 60 };
}

export function scanEvidence(root, id) {
  if (!/^source-[\w-]+$/.test(id)) return null;
  const data = record(root, '.agent', 'tasks', id, 'candidates', 'protocol_candidates_v2.json');
  if (!Array.isArray(data?.candidates)) return null;
  return { candidates: data.candidates.slice(0, 40).map(c => ({
    id: text(c?.candidate_id), files: list(c?.members).map(text), language: text(c?.language),
    units: list(c?.units).length, signals: list(c?.signals_hit).map(text),
    relations: list(c?.relation_kinds).map(text),
  })) };
}

function snapshotFiles(snapshot) {
  if (!snapshot?.before || !snapshot.after) return [];
  const names = new Set([...Object.keys(snapshot.before), ...Object.keys(snapshot.after)]);
  return [...names].filter(name => snapshot.before[name] !== snapshot.after[name]).sort().map(name => ({
    name, change: !Object.hasOwn(snapshot.before, name) ? 'added' : !Object.hasOwn(snapshot.after, name) ? 'deleted' : 'modified',
  }));
}

export function runDetail(root, id) {
  const row = runInfo(root, id);
  if (!row) return null;
  const { scenario, task } = row;
  if (row.mode === 'replay' && id.startsWith('replay-')) {
    const read = name => record(root, '.agent', 'replays', id, name);
    const check = read('report.json');
    if (!check) return null;
    return { ...row, files: snapshotFiles(read('snapshot.json')), cases: [], checkStatus: row.status,
      command: text(check.command), returncode: check.returncode, output: text(check.output),
      report: `.agent/replays/${id}/report.json` };
  }
  const read = name => record(root, '.agent', 'tasks', id, name);
  const report = (...parts) => record(root, 'reports', 'migrations', scenario, task, id, ...parts);
  const status = read('status.json'), spec = read('task.json'), result = report('run.json');
  const check = folderName(result?.latest_check) && report('checks', result.latest_check, 'report.json');
  const process = check?.process, maintenance = read('maintenance.json');
  const snapshot = result?.result && read('snapshot.json');
  const plan = row.mode === 'batch' ? read('migration-plan.json') : null;
  const archived = record(root, '.agent', 'corpus', 'migrations', scenario, id, 'validation.json');
  return { ...row, prepared: !!spec, backend: text(spec?.backend), cases: list(spec?.cases).map(text),
    reason: text(status?.error || status?.reason || (row.status === 'unverified' && result?.reason)),
    totalBatches: plan?.length ?? null, completedBatches: plan ? read('checkpoint.json')?.completed ?? 0 : null,
    files: snapshotFiles(snapshot), published: !!result?.result, archived: archived?.status === 'passed',
    maintenanceNote: text(maintenance?.error || maintenance?.reason),
    command: text(check?.command || spec?.validate), checkId: text(result?.latest_check),
    checkStatus: text(check?.status), returncode: process?.returncode, timedOut: process?.timed_out,
    output: [process?.stdout, process?.stderr].filter(v => typeof v === 'string').join('\n').slice(-12000),
    report: result ? `reports/migrations/${scenario}/${task}/${id}/run.json` : '',
    result: result?.result ? `results/migrations/${scenario}/${task}/${id}/` : '',
  };
}

function source(root, parts, hash) {
  const path = localPath(root, ...parts);
  const stat = lstatSync(path, { throwIfNoEntry: false });
  if (!stat && !hash) return '';
  if (!stat?.isFile() || !hash || stat.size > sourceLimit) throw new Error();
  const bytes = readFileSync(path);
  if (bytes.includes(0) || createHash('sha256').update(bytes).digest('hex') !== hash) throw new Error();
  try { return new TextDecoder('utf-8', { fatal: true }).decode(bytes); }
  catch { return new TextDecoder('gb18030', { fatal: true }).decode(bytes); }
}

export function migrationDiff(root, id, index) {
  const row = runInfo(root, id);
  if (!row || !/^\d+$/.test(index)) return null;
  const { scenario, task } = row;
  const replay = id.startsWith('replay-');
  if (!replay && !record(root, 'reports', 'migrations', scenario, task, id, 'run.json')?.result) return null;
  const base = ['.agent', replay ? 'replays' : 'tasks', id];
  const output = replay ? [...base, 'after'] : ['results', 'migrations', scenario, task, id];
  const snapshot = record(root, ...base, 'snapshot.json');
  const file = snapshotFiles(snapshot)[Number(index)];
  if (!file) return null;
  try {
    const parts = file.name.split('/');
    const before = source(root, [...base, 'before', ...parts], snapshot.before[file.name]);
    const after = source(root, [...output, ...parts], snapshot.after[file.name]);
    const chunks = diffLines(before, after, { timeout: 80, maxEditLength: 2000 });
    if (!chunks || chunks.reduce((n, c) => n + c.count, 0) > 6000) return { message: '改动规模较大，请在本地编辑器对比。' };
    return { name: file.name, chunks };
  } catch { return { message: '无法对比：快照缺失或已变化、文件非文本或超过 256 KiB。' }; }
}

// Only preview source files listed for this exact published component, never the input repository.
export function componentSources(library, id, entry) {
  if (!entry || !folderName(id) || entry.component_root !== `components/${id}`) return [];
  let remaining = 128 * 1024;
  const files = [];
  for (const name of list(entry.files)) {
    if (typeof name !== 'string' || !name.startsWith(`components/${id}/`) || !/\.(pyi?|java|cpp|cc|c|cu|cuh|h|hpp)$/i.test(name)) continue;
    try {
      const path = localPath(library, ...name.split('/'));
      const stat = lstatSync(path);
      if (!stat.isFile() || stat.size > remaining) continue;
      remaining -= stat.size;
      files.push({ name: name.slice(entry.component_root.length + 1), content: readFileSync(path, 'utf8') });
      if (files.length === 20) break;
    } catch { /* An incomplete artifact should not hide the metadata. */ }
  }
  return files;
}
