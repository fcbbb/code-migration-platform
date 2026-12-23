import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync, realpathSync, rmSync, symlinkSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import {
  apply,
  allowedCwd,
  canonicalResult,
  decodeDockerStream,
  containsCompletionMarker,
  cwdOrFallback,
  execUser,
  firstEffectiveLine,
  submissionCheckerCommand,
} from "../dist/index.js";


test("cwd must stay inside the controller allowlist", () => {
  process.env.COMPONENT_DSH_ALLOWED_CWDS = JSON.stringify(["/testbed"]);
  assert.equal(allowedCwd("/testbed"), "/testbed");
  assert.equal(allowedCwd("/testbed/src/"), "/testbed/src");
  assert.throws(() => allowedCwd("/testbed-other"), /outside the allowed/);
  assert.throws(() => allowedCwd("/testbed/../etc"), /outside the allowed/);
  assert.throws(() => allowedCwd("testbed"), /absolute container path/);
});

test("completion marker is detected as a standalone output line", () => {
  assert.equal(
    firstEffectiveLine(Buffer.from("\n COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT \nextra\n")),
    "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT",
  );
  assert.equal(containsCompletionMarker(Buffer.from("ordinary\nCOMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT\n")), true);
  assert.equal(containsCompletionMarker(Buffer.from("ordinary output\n")), false);
});

test("large output keeps its head and tail and reports original bytes", () => {
  process.env.COMPONENT_DSH_OUTPUT_LIMIT = "2000";
  const output = Buffer.from(`HEAD${"x".repeat(3000)}TAIL`);
  const result = canonicalResult({ exitCode: 0, output, durationMs: 12 });
  assert.equal(result.output_bytes, output.byteLength);
  assert.equal(result.truncated, true);
  assert.match(result.output, /^HEAD/);
  assert.match(result.output, /TAIL$/);
  assert.match(result.output, /output truncated/);
});

test("Docker multiplexed stdout and stderr frames are decoded", () => {
  const frame = (stream, text) => {
    const body = Buffer.from(text);
    const header = Buffer.alloc(8);
    header[0] = stream;
    header.writeUInt32BE(body.byteLength, 4);
    return Buffer.concat([header, body]);
  };
  assert.equal(
    decodeDockerStream(Buffer.concat([frame(1, "stdout"), frame(2, "stderr")])).toString(),
    "stdoutstderr",
  );
});

test("a controller-supplied checker command is parsed and shell quoted", () => {
  process.env.COMPONENT_DSH_CHECKER_COMMAND_JSON = JSON.stringify([
    "python",
    "/retrieval-tools/check_selection.py",
    "--task-id",
    "task with spaces",
    "--submit",
  ]);
  assert.equal(
    submissionCheckerCommand("retrieval"),
    "'python' '/retrieval-tools/check_selection.py' '--task-id' 'task with spaces' '--submit'",
  );
  delete process.env.COMPONENT_DSH_CHECKER_COMMAND_JSON;
});

test("the default checker runs with python3, which migration images actually ship", () => {
  delete process.env.COMPONENT_DSH_CHECKER_COMMAND_JSON;
  delete process.env.COMPONENT_DSH_CHECKER_PYTHON;
  delete process.env.COMPONENT_DSH_CHECKER_PATH;
  delete process.env.COMPONENT_DSH_OUTPUT_DIRECTORY;
  assert.equal(
    submissionCheckerCommand("extraction"),
    "python3 '/component-tools/check_output.py' --role 'extraction' --output '/component-output'",
  );

  process.env.COMPONENT_DSH_CHECKER_PYTHON = "python";
  assert.match(submissionCheckerCommand("extraction"), /^python '\//);
  delete process.env.COMPONENT_DSH_CHECKER_PYTHON;
});


test("invalid cwd can fall back explicitly to the configured container cwd", () => {
  process.env.COMPONENT_DSH_ALLOWED_CWDS = JSON.stringify(["/testbed"]);
  process.env.COMPONENT_DSH_DEFAULT_CWD = "/testbed";
  assert.equal(cwdOrFallback("/host/workspace/dsh"), "/testbed");
  assert.equal(cwdOrFallback("/testbed/component_bundle"), "/testbed/component_bundle");
  delete process.env.COMPONENT_DSH_DEFAULT_CWD;
  assert.throws(() => cwdOrFallback("/host/workspace/dsh"), /outside the allowed/);
});


test('migration exec identity must match the non-root container, other tasks keep default', t => {
  const previous = process.env.COMPONENT_DSH_EXEC_USER;
  t.after(() => {
    if (previous === undefined) delete process.env.COMPONENT_DSH_EXEC_USER;
    else process.env.COMPONENT_DSH_EXEC_USER = previous;
  });
  delete process.env.COMPONENT_DSH_EXEC_USER;
  assert.equal(execUser('501:501'), '10001:10001');
  process.env.COMPONENT_DSH_EXEC_USER = '501:501';
  assert.equal(execUser('501:501'), '501:501');
  assert.throws(() => execUser('502:502'), /must match/);
  process.env.COMPONENT_DSH_EXEC_USER = '0:0';
  assert.throws(() => execUser('0:0'), /non-root/);
});


test("host migration runs with controller environment, bounded cwd and timeout", {
  skip: process.getuid?.() === 0 || process.getgid?.() === 0,
}, async t => {
  const dir = realpathSync(mkdtempSync(join(tmpdir(), "host migration-")));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  symlinkSync(tmpdir(), join(dir, "outside"));
  const settings = {
    COMPONENT_DSH_ALLOWED_CWDS: JSON.stringify([dir]), COMPONENT_DSH_CONTAINER_NAME: "host-migration",
    COMPONENT_DSH_HOST_COMMAND_ENV: JSON.stringify({ PATH: "/bin:/usr/bin", TOOL_TEST: "ready" }),
    COMPONENT_DSH_SUBMISSION_MODE: "none", COMPONENT_DSH_SUBMISSION_ROLE: "task",
    COMPONENT_DSH_COMMAND_TIMEOUT: "1", OPENAI_API_KEY: "not-for-child",
  };
  for (const [key, value] of Object.entries(settings)) {
    const saved = process.env[key];
    t.after(() => { if (saved === undefined) delete process.env[key]; else process.env[key] = saved; });
    process.env[key] = value;
  }
  let tool;
  apply({ tools: { register: value => { tool = value; } } });
  const run = (command, cwd = dir) => tool.execute({ command, cwd, timeout_seconds: 5 },
    { signal: new AbortController().signal });
  const result = await run('printf "%s:%s:%s" "$PWD" "$TOOL_TEST" "$OPENAI_API_KEY"');
  assert.equal(result.output, `${dir}:ready:`);
  await assert.rejects(run("pwd", join(dir, "outside")), /outside the allowed/);
  assert.equal((await run("sleep 10")).exit_code, 124);
  process.env.COMPONENT_DSH_SUBMISSION_MODE = "files";
  await assert.rejects(run("pwd"), /non-root migration controller/);
});

test('display GBK source output', () => {
  const output = Buffer.from('2f2fd6d0cec4', 'hex');
  assert.equal(canonicalResult({ exitCode: 0, output, durationMs: 1 }).output, '//中文');
});
