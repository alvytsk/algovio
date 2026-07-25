import type { TestCaseResult } from '@algovio/contracts';
import type { ReactNode } from 'react';
import { Badge } from '@/components/ui/badge';
import { formatBytes, formatMs } from '@/lib/format';
import type { ExecutionUiState } from './execution-state';
import { VERDICT_PRESENTATION } from './verdict';

export function ResultPanel({ state }: { state: ExecutionUiState }) {
  if (state.phase === 'error') {
    return (
      <Message tone="fail" title="Something went wrong">
        {state.error ?? 'Unknown error.'}
      </Message>
    );
  }

  if (state.phase === 'initial') {
    return (
      <Message tone="neutral" title="No results yet">
        <span className="font-mono text-solder-400">Run</span> checks your solution against the
        public examples. <span className="font-mono text-solder-400">Submit</span> runs the full
        hidden test suite.
      </Message>
    );
  }

  if (state.phase !== 'completed') {
    return <RunningState phase={state.phase} />;
  }

  return <CompletedResult state={state} />;
}

function CompletedResult({ state }: { state: ExecutionUiState }) {
  const submission = state.submission;
  const verdict = state.verdict;

  return (
    <div className="space-y-4">
      {verdict ? (
        <p className="text-sm text-graphite-300">{VERDICT_PRESENTATION[verdict].hint}</p>
      ) : null}

      {submission ? (
        <>
          <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-sm border border-graphite-800 bg-graphite-800 sm:grid-cols-4">
            <Stat label="Tests" value={`${submission.testsPassed}/${submission.testsTotal}`} />
            <Stat label="Wall time" value={formatMs(submission.wallTimeMs)} />
            <Stat label="CPU time" value={formatMs(submission.cpuTimeMs)} />
            <Stat label="Memory" value={formatBytes(submission.memoryBytes)} />
          </dl>

          {submission.cases.length > 0 ? <CaseList cases={submission.cases} /> : null}

          <Stream label="stdout" content={submission.stdoutPreview} />
          <Stream label="stderr" content={submission.stderrPreview} />
        </>
      ) : null}
    </div>
  );
}

function RunningState({ phase }: { phase: 'submitting' | 'queued' | 'running' }) {
  const copy = {
    submitting: 'Sending your solution…',
    queued: 'Waiting for a sandbox…',
    running: 'Running your solution in the sandbox…',
  }[phase];

  return (
    <div className="space-y-3" aria-live="polite">
      <p className="font-mono text-xs text-graphite-400">{copy}</p>
      <div className="space-y-2">
        {[0, 1, 2].map((row) => (
          <div
            key={row}
            className="h-2 animate-pulse rounded-full bg-graphite-800"
            style={{ width: `${70 - row * 15}%`, animationDelay: `${row * 120}ms` }}
          />
        ))}
      </div>
    </div>
  );
}

function CaseList({ cases }: { cases: TestCaseResult[] }) {
  return (
    <ol className="divide-y divide-graphite-800 overflow-hidden rounded-sm border border-graphite-800">
      {cases.map((testCase) => (
        <li key={testCase.caseId} className="bg-graphite-900 px-3 py-2">
          <div className="flex items-center justify-between gap-3">
            <span className="flex items-center gap-2 font-mono text-xs text-graphite-200">
              <span
                aria-hidden="true"
                className={
                  testCase.passed
                    ? 'inline-block h-1.5 w-1.5 rounded-full bg-pass-400'
                    : 'inline-block h-1.5 w-1.5 rounded-full bg-fail-400'
                }
              />
              {testCase.caseId}
              <span className="sr-only">{testCase.passed ? 'passed' : 'failed'}</span>
            </span>
            <span className="tabular font-mono text-[11px] text-graphite-500">
              {formatMs(testCase.durationMs)}
            </span>
          </div>
          {testCase.message ? (
            <pre className="mt-1.5 overflow-x-auto whitespace-pre-wrap font-mono text-[11px] text-graphite-400">
              {testCase.message}
            </pre>
          ) : null}
        </li>
      ))}
    </ol>
  );
}

function Stream({ label, content }: { label: string; content: string }) {
  if (!content.trim()) return null;
  return (
    <div>
      <p className="mb-1 font-mono text-[11px] uppercase tracking-[0.18em] text-graphite-500">
        {label}
      </p>
      <pre className="max-h-52 overflow-auto rounded-sm border border-graphite-800 bg-graphite-950 p-3 font-mono text-[11px] whitespace-pre-wrap text-graphite-300">
        {content}
      </pre>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-graphite-900 px-3 py-2">
      <dt className="font-mono text-[10px] uppercase tracking-[0.16em] text-graphite-500">
        {label}
      </dt>
      <dd className="tabular mt-0.5 font-mono text-sm text-graphite-100">{value}</dd>
    </div>
  );
}

function Message({
  tone,
  title,
  children,
}: {
  tone: 'neutral' | 'fail';
  title: string;
  children: ReactNode;
}) {
  return (
    <div className="space-y-2">
      <Badge tone={tone}>{title}</Badge>
      <p className="text-sm text-graphite-400">{children}</p>
    </div>
  );
}
