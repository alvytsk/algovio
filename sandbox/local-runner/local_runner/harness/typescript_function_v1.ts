/**
 * Test harness `typescript-function-v1`.
 *
 * Copied into the sandbox workspace and executed there as a standalone script.
 * It must therefore import nothing outside `node:` builtins, import nothing
 * from the runner, and never throw out of `main` — every outcome is a
 * structured JSON result.
 *
 * Contract with the executor:
 *
 *     node --disable-warning=ExperimentalWarning --max-old-space-size=<mb> \
 *          harness.ts payload.json
 *
 * The harness writes `result.json` next to the payload and exits 0 for every
 * *user* outcome, including a wrong answer. A non-zero exit means the harness
 * itself failed and the executor reports `sandbox_error`.
 *
 * Node runs this file directly, so the harness itself must use only erasable
 * TypeScript — no enums, no namespaces, no constructor parameter properties.
 */
import { readFileSync, writeFileSync } from 'node:fs';
import { stripTypeScriptTypes } from 'node:module';
import { dirname, resolve } from 'node:path';
import { createContext, Script } from 'node:vm';

const HARNESS_VERSION = 'typescript-function-v1';

const VERDICT_ACCEPTED = 'accepted';
const VERDICT_WRONG_ANSWER = 'wrong_answer';
const VERDICT_COMPILATION_ERROR = 'compilation_error';
const VERDICT_RUNTIME_ERROR = 'runtime_error';
const VERDICT_OUTPUT_LIMIT_EXCEEDED = 'output_limit_exceeded';

const MAX_MESSAGE_CHARS = 2000;
const MAX_VALUE_REPR_CHARS = 400;
const MAX_DEPTH = 64;

/** A binding name safe to interpolate into the script we compile. */
const IDENTIFIER = /^[A-Za-z_$][A-Za-z0-9_$]*$/;

/**
 * A text sink that stops storing data past `limit` bytes.
 *
 * User code that prints in a loop must not exhaust the sandbox's memory before
 * the wall-clock timeout fires, so the buffer is capped as it fills rather
 * than truncated at the end.
 */
class BoundedWriter {
  private chunks: string[] = [];
  private size = 0;
  private readonly limit: number;
  truncated = false;

  constructor(limit: number) {
    this.limit = limit;
  }

  write(text: string): void {
    const encoded = Buffer.byteLength(text, 'utf8');
    const remaining = this.limit - this.size;
    if (remaining <= 0) {
      this.truncated = true;
      return;
    }
    let slice = text;
    if (encoded > remaining) {
      this.truncated = true;
      slice = text.slice(0, remaining);
    }
    this.chunks.push(slice);
    this.size += Buffer.byteLength(slice, 'utf8');
  }

  value(): string {
    return this.chunks.join('');
  }
}

/**
 * Reduce a value to plain data using harness-realm operations only.
 *
 * User code runs in its own vm context and can replace its own intrinsics, so
 * a returned object's own `map`/`sort`/`toJSON` are never called. Index access
 * and harness-realm `Array.isArray`/`Object.keys` are cross-realm safe.
 */
function normalise(value: unknown, depth = 0): unknown {
  if (depth > MAX_DEPTH) return '<too deep>';
  if (value === null) return null;
  const type = typeof value;
  if (type === 'number' || type === 'boolean' || type === 'string') return value;
  if (type === 'bigint') return String(value);
  if (type === 'undefined' || type === 'function' || type === 'symbol') return null;
  if (Array.isArray(value)) {
    const source = value as unknown[];
    const out: unknown[] = [];
    for (let i = 0; i < source.length; i++) out.push(normalise(source[i], depth + 1));
    return out;
  }
  if (type === 'object') {
    const out: Record<string, unknown> = {};
    for (const key of Object.keys(value as object)) {
      out[key] = normalise((value as Record<string, unknown>)[key], depth + 1);
    }
    return out;
  }
  return null;
}

function short(value: unknown): string {
  let text: string;
  try {
    text = JSON.stringify(normalise(value)) ?? String(value);
  } catch {
    return '<unrepresentable>';
  }
  return text.length > MAX_VALUE_REPR_CHARS ? `${text.slice(0, MAX_VALUE_REPR_CHARS)}…` : text;
}

/** What `console.log` shows: a string prints as itself, anything else as data. */
function display(value: unknown): string {
  return typeof value === 'string' ? value : short(value);
}

function deepEqual(a: unknown, b: unknown): boolean {
  return JSON.stringify(normalise(a)) === JSON.stringify(normalise(b));
}

type CheckResult = [boolean, string | null];
type Checker = (args: Record<string, unknown>, expected: unknown, actual: unknown) => CheckResult;

// Checkers are referenced by identifier from the test bundle. Content never
// supplies executable code — see ADR-0003.
const CHECKERS: Record<string, Checker> = {
  exact(_args, expected, actual) {
    if (deepEqual(expected, actual)) return [true, null];
    return [false, `expected ${short(expected)}, got ${short(actual)}`];
  },

  unordered(_args, expected, actual) {
    if (!Array.isArray(actual)) return [false, `expected a sequence, got ${typeof actual}`];
    const key = (items: unknown): string[] =>
      (normalise(items) as unknown[]).map((item) => JSON.stringify(item)).sort();
    if (deepEqual(key(expected), key(actual))) return [true, null];
    return [false, `expected the elements of ${short(expected)}, got ${short(actual)}`];
  },

  two_sum_indices(args, _expected, actual) {
    const nums = normalise(args.nums);
    const target = args.target;
    if (!Array.isArray(nums) || typeof target !== 'number') {
      return [false, "malformed test case: expected 'nums' and 'target' arguments"];
    }
    const got = normalise(actual);
    if (!Array.isArray(got)) return [false, `expected a list of two indices, got ${typeof actual}`];
    if (got.length !== 2) return [false, `expected exactly 2 indices, got ${got.length}`];
    const values = nums as number[];
    const [first, second] = got as number[];
    if (!Number.isInteger(first) || !Number.isInteger(second)) {
      return [false, `indices must be integers, got ${short(actual)}`];
    }
    if (first === second) return [false, `indices must be distinct, got ${short(actual)}`];
    if (first < 0 || first >= values.length || second < 0 || second >= values.length) {
      return [
        false,
        `indices out of range for an array of length ${values.length}: ${short(actual)}`,
      ];
    }
    const total = values[first] + values[second];
    if (total !== target) {
      return [
        false,
        `nums[${first}] + nums[${second}] == ${values[first]} + ${values[second]} == ` +
          `${total}, expected ${target}`,
      ];
    }
    return [true, null];
  },
};

/** Read a property that may live in the user's realm and may throw. */
function property(value: unknown, key: string): unknown {
  if (value === null || (typeof value !== 'object' && typeof value !== 'function'))
    return undefined;
  try {
    return (value as Record<string, unknown>)[key];
  } catch {
    return undefined;
  }
}

/**
 * The error's constructor name, read structurally.
 *
 * `instanceof` is useless here: user code throws from its own vm context, so
 * its `Error` is a different intrinsic than the harness's.
 */
function errorName(error: unknown): string {
  const name = property(error, 'name');
  return typeof name === 'string' ? name : '';
}

/** Format an error with harness frames stripped — the user sees their stack. */
function formatError(error: unknown): string {
  const stack = property(error, 'stack');
  const message = property(error, 'message');
  let text: string;
  if (typeof stack === 'string') {
    text = stack;
  } else if (typeof message === 'string') {
    text = errorName(error) ? `${errorName(error)}: ${message}` : message;
  } else {
    return short(error);
  }
  const kept = text
    .split('\n')
    .filter((line) => !line.includes('harness.ts') && !line.includes('node:'))
    .join('\n')
    .trim();
  const final = kept || text;
  return final.length > MAX_MESSAGE_CHARS ? final.slice(-MAX_MESSAGE_CHARS) : final;
}

interface Entrypoint {
  class: string;
  method: string;
  params: string[];
}

interface Payload {
  sourceCode: string;
  entrypoint: Entrypoint;
  testBundle: { checker: string; cases: Array<Record<string, unknown>> };
  limits: { outputBytes: number };
}

async function run(payload: Payload): Promise<Record<string, unknown>> {
  const outputLimit = payload.limits.outputBytes;
  const stdout = new BoundedWriter(outputLimit);
  const stderr = new BoundedWriter(outputLimit);
  const started = process.hrtime.bigint();

  const bundle = payload.testBundle;
  const checker = CHECKERS[bundle.checker];
  const cases: Array<Record<string, unknown>> = [];

  const finish = (verdict: string, errorCode: string | null = null): Record<string, unknown> => {
    const truncated = stdout.truncated || stderr.truncated;
    // An output-limit violation outranks a correctness verdict, but not a
    // compilation or runtime error, which explain themselves.
    let final = verdict;
    let code = errorCode;
    if (truncated && (verdict === VERDICT_ACCEPTED || verdict === VERDICT_WRONG_ANSWER)) {
      final = VERDICT_OUTPUT_LIMIT_EXCEEDED;
      code = code ?? 'output_limit';
    }
    const cpu = process.cpuUsage();
    return {
      harnessVersion: HARNESS_VERSION,
      verdict: final,
      errorCode: code,
      testsTotal: bundle.cases.length,
      testsPassed: cases.filter((entry) => entry.passed).length,
      cases,
      stdout: stdout.value(),
      stderr: stderr.value(),
      outputTruncated: truncated,
      wallTimeMs: Number((process.hrtime.bigint() - started) / 1_000_000n),
      cpuTimeMs: Math.round((cpu.user + cpu.system) / 1000),
      memoryBytes: process.memoryUsage().rss,
    };
  };

  if (checker === undefined) {
    return finish(VERDICT_RUNTIME_ERROR, `unknown_checker:${bundle.checker}`);
  }

  const className = payload.entrypoint.class;
  if (!IDENTIFIER.test(className)) {
    stderr.write(`'${className}' is not a valid class name\n`);
    return finish(VERDICT_RUNTIME_ERROR, 'missing_entrypoint');
  }

  // Strip types. A SyntaxError here is a genuine compilation failure — either
  // unparseable source, or syntax that cannot be erased (enum, namespace,
  // parameter properties), which Node refuses by design.
  let js: string;
  try {
    js = stripTypeScriptTypes(payload.sourceCode, { mode: 'strip' });
  } catch (error) {
    stderr.write(`${formatError(error)}\n`);
    return finish(VERDICT_COMPILATION_ERROR, 'syntax_error');
  }

  // A fresh context, not runInThisContext: user code gets its own intrinsics
  // and globals, so replacing Array.prototype.map cannot corrupt the checker.
  // This is harness integrity, NOT a security boundary — see ADR-0005.
  const context = createContext(
    {
      console: Object.freeze({
        log: (...parts: unknown[]) => stdout.write(`${parts.map(display).join(' ')}\n`),
        error: (...parts: unknown[]) => stderr.write(`${parts.map(display).join(' ')}\n`),
        warn: (...parts: unknown[]) => stderr.write(`${parts.map(display).join(' ')}\n`),
        info: (...parts: unknown[]) => stdout.write(`${parts.map(display).join(' ')}\n`),
        debug: (...parts: unknown[]) => stdout.write(`${parts.map(display).join(' ')}\n`),
      }),
    },
    // No eval or new Function: an algorithm solution needs neither, and
    // disabling them removes a whole class of surprise from the context.
    { codeGeneration: { strings: false, wasm: false } },
  );

  let SolutionClass: unknown;
  try {
    // `filename` is what makes a thrown error report solution.ts:<line>. Type
    // stripping replaces types with spaces, so positions stay accurate.
    //
    // `typeof` rather than a bare reference: a solution that never declares
    // the class must reach the missing-entrypoint branch below, not a
    // ReferenceError that reads like a crash.
    SolutionClass = new Script(
      `${js}\n;(typeof ${className} === 'undefined' ? undefined : ${className});`,
      { filename: 'solution.ts' },
    ).runInContext(context);
  } catch (error) {
    stderr.write(`${formatError(error)}\n`);
    if (errorName(error) === 'SyntaxError') {
      return finish(VERDICT_COMPILATION_ERROR, 'syntax_error');
    }
    return finish(VERDICT_RUNTIME_ERROR, 'import_error');
  }

  if (typeof SolutionClass !== 'function') {
    stderr.write(`no class named '${className}' was defined\n`);
    return finish(VERDICT_RUNTIME_ERROR, 'missing_entrypoint');
  }

  const { method, params } = payload.entrypoint;

  for (const testCase of bundle.cases) {
    const hidden = Boolean(testCase.hidden);
    const args = (testCase.args ?? {}) as Record<string, unknown>;
    const caseStarted = process.hrtime.bigint();
    let actual: unknown;
    try {
      const instance = new (SolutionClass as new () => Record<string, unknown>)();
      const fn = instance[method];
      if (typeof fn !== 'function') {
        stderr.write(`'${className}' has no method '${method}'\n`);
        return finish(VERDICT_RUNTIME_ERROR, 'missing_entrypoint');
      }
      // Awaited, so an `async` method works rather than returning a Promise
      // the checker would reject.
      actual = await (fn as (...a: unknown[]) => unknown).apply(
        instance,
        params.map((name) => args[name]),
      );
    } catch (error) {
      cases.push(caseResult(testCase, hidden, false, formatError(error), caseStarted));
      return finish(VERDICT_RUNTIME_ERROR, 'exception');
    }

    const [passed, message] = checker(args, testCase.expected, actual);
    cases.push(caseResult(testCase, hidden, passed, message, caseStarted, actual));
    if (!passed) return finish(VERDICT_WRONG_ANSWER);
  }

  return finish(VERDICT_ACCEPTED);
}

function caseResult(
  testCase: Record<string, unknown>,
  hidden: boolean,
  passed: boolean,
  message: string | null,
  started: bigint,
  actual?: unknown,
): Record<string, unknown> {
  const result: Record<string, unknown> = {
    caseId: testCase.id,
    passed,
    durationMs: Number((process.hrtime.bigint() - started) / 1_000_000n),
    message,
  };
  // Hidden cases must never leak their inputs back to the client.
  if (!hidden) {
    result.args = normalise(testCase.args ?? {});
    result.expected = normalise(testCase.expected);
    result.actual = normalise(actual);
  }
  return result;
}

async function main(argv: string[]): Promise<number> {
  if (argv.length !== 3) {
    process.stderr.write('usage: harness.ts <payload.json>\n');
    return 2;
  }
  const payloadPath = resolve(argv[2]);
  const payload = JSON.parse(readFileSync(payloadPath, 'utf8')) as Payload;
  const result = await run(payload);
  writeFileSync(resolve(dirname(payloadPath), 'result.json'), JSON.stringify(result), 'utf8');
  return 0;
}

main(process.argv).then(
  (code) => process.exit(code),
  (error) => {
    process.stderr.write(`harness failure: ${String(error)}\n`);
    process.exit(1);
  },
);
