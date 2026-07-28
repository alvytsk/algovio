import type { Language, ProblemDetail, ProblemSolution } from '@algovio/contracts';
import { useQuery } from '@tanstack/react-query';
import { lazy, Suspense, useEffect, useState } from 'react';
import { Markdown } from '@/components/markdown';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/card';
import { draftKey, useEditorStore } from '@/features/editor/editor-store';
import { LanguageSwitcher } from '@/features/editor/language-switcher';
import { ResultPanel } from '@/features/submissions/result-panel';
import { SubmissionHistory } from '@/features/submissions/submission-history';
import { useExecution } from '@/features/submissions/use-execution';
import { StatusReadout } from '@/features/submissions/verdict';
import { api } from '@/lib/api';
import { queryKeys } from '@/lib/query';
import { DIFFICULTY_TONE } from './problems';

// Monaco is the largest thing the app ships. Loading it only when a problem is
// opened keeps the catalogue and the landing page light.
const CodeEditor = lazy(() =>
  import('@/features/editor/code-editor').then((module) => ({ default: module.CodeEditor })),
);

export function ProblemPage({ slug }: { slug: string }) {
  const problem = useQuery({
    queryKey: queryKeys.problem(slug),
    queryFn: () => api.getProblem(slug),
  });

  if (problem.isPending) {
    return <p className="px-6 py-10 font-mono text-xs text-graphite-500">Loading problem…</p>;
  }

  if (problem.isError || !problem.data) {
    return (
      <p className="px-6 py-10 text-sm text-fail-400">
        Could not load <span className="font-mono">{slug}</span>.
      </p>
    );
  }

  // Split here rather than indexing inside the workspace: the contract says a
  // detail carries at least one solution, and this is where that becomes a
  // type the workspace can rely on instead of an assumption.
  const [first, ...rest] = problem.data.solutions;
  if (!first) {
    return (
      <p className="px-6 py-10 text-sm text-fail-400">
        <span className="font-mono">{slug}</span> has no solution configured.
      </p>
    );
  }

  return <ProblemWorkspace problem={problem.data} solutions={[first, ...rest]} />;
}

/** `.ts` and `.py` so Monaco's model path matches what the language is. */
const SOURCE_EXTENSION: Record<Language, string> = { python: 'py', typescript: 'ts' };

interface ProblemWorkspaceProps {
  problem: ProblemDetail;
  solutions: [ProblemSolution, ...ProblemSolution[]];
}

function ProblemWorkspace({ problem, solutions }: ProblemWorkspaceProps) {
  const [language, setLanguage] = useState<Language>(solutions[0].language);
  // Derived from the same rows the switcher offers, so the two cannot drift.
  const languages = solutions.map((candidate) => candidate.language);
  const solution = solutions.find((candidate) => candidate.language === language) ?? solutions[0];

  const draft = useEditorStore((state) => state.drafts[draftKey(problem.slug, language)]);
  const setDraft = useEditorStore((state) => state.setDraft);
  const clearDraft = useEditorStore((state) => state.clearDraft);
  const { state, busy, start } = useExecution(problem.slug);

  // First visit to a problem in a language starts from its starter code.
  useEffect(() => {
    if (draft === undefined) setDraft(problem.slug, language, solution.starterCode);
  }, [draft, problem.slug, language, solution.starterCode, setDraft]);

  const sourceCode = draft ?? solution.starterCode;

  return (
    <div className="grid min-h-[calc(100vh-3.5rem)] grid-cols-1 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
      <section className="min-w-0 overflow-y-auto border-graphite-800 px-5 py-6 lg:max-h-[calc(100vh-3.5rem)] lg:border-r">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={DIFFICULTY_TONE[problem.difficulty]}>{problem.difficulty}</Badge>
          {problem.patterns.map((pattern) => (
            <Badge key={pattern}>{pattern}</Badge>
          ))}
        </div>

        <h1 className="mt-4 font-display text-2xl font-semibold tracking-tight text-graphite-100">
          {problem.title}
        </h1>

        <div className="mt-5">
          <Markdown>{problem.statement}</Markdown>
        </div>

        {problem.examples.length > 0 ? (
          <section className="mt-8">
            <h2 className="font-mono text-[11px] uppercase tracking-[0.18em] text-graphite-400">
              Examples
            </h2>
            <ol className="mt-3 space-y-3">
              {problem.examples.map((example) => (
                <li
                  key={example.input}
                  className="rounded-sm border border-graphite-800 bg-graphite-900 p-3"
                >
                  <dl className="space-y-1 font-mono text-xs">
                    <div className="flex gap-2">
                      <dt className="text-graphite-500">in</dt>
                      <dd className="text-graphite-200">{example.input}</dd>
                    </div>
                    <div className="flex gap-2">
                      <dt className="text-graphite-500">out</dt>
                      <dd className="text-solder-400">{example.output}</dd>
                    </div>
                  </dl>
                  {example.explanation ? (
                    <p className="mt-2 text-xs leading-relaxed text-graphite-400">
                      {example.explanation}
                    </p>
                  ) : null}
                </li>
              ))}
            </ol>
          </section>
        ) : null}

        {problem.constraints.length > 0 ? (
          <section className="mt-8">
            <h2 className="font-mono text-[11px] uppercase tracking-[0.18em] text-graphite-400">
              Constraints
            </h2>
            <ul className="mt-3 space-y-1.5 font-mono text-xs text-graphite-400">
              {problem.constraints.map((constraint) => (
                <li key={constraint} className="flex gap-2">
                  <span className="text-graphite-700">·</span>
                  {constraint}
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        {problem.topics.length > 0 ? (
          <section className="mt-8">
            <h2 className="font-mono text-[11px] uppercase tracking-[0.18em] text-graphite-400">
              Topics
            </h2>
            <div className="mt-3 flex flex-wrap gap-2">
              {problem.topics.map((topic) => (
                <Badge key={topic}>{topic}</Badge>
              ))}
            </div>
          </section>
        ) : null}
      </section>

      <section className="flex min-w-0 flex-col lg:max-h-[calc(100vh-3.5rem)]">
        <div className="flex flex-wrap items-center gap-3 border-b border-graphite-800 px-4 py-2.5">
          <LanguageSwitcher
            languages={languages}
            value={language}
            onChange={setLanguage}
            disabled={busy}
          />

          <div className="ml-auto flex items-center gap-2">
            <StatusReadout state={state} />
            <Button
              variant="outline"
              size="sm"
              onClick={() => start('run', sourceCode, language)}
              disabled={busy}
            >
              Run
            </Button>
            <Button size="sm" onClick={() => start('submit', sourceCode, language)} disabled={busy}>
              Submit
            </Button>
          </div>
        </div>

        <p className="truncate border-b border-graphite-800 px-4 py-1.5 font-mono text-[11px] text-graphite-500">
          {solution.signature}
        </p>

        <div className="min-h-[320px] flex-1 border-b border-graphite-800">
          <Suspense
            fallback={<p className="p-4 font-mono text-xs text-graphite-500">Loading editor…</p>}
          >
            <CodeEditor
              value={sourceCode}
              onChange={(next) => setDraft(problem.slug, language, next)}
              language={language}
              path={`/problems/${problem.slug}/solution.${SOURCE_EXTENSION[language]}`}
              readOnly={busy}
            />
          </Suspense>
        </div>

        <div className="flex flex-col gap-4 overflow-y-auto px-4 py-4">
          <Card>
            <CardHeader>
              <CardTitle>Result</CardTitle>
              <button
                type="button"
                onClick={() => clearDraft(problem.slug, language)}
                className="font-mono text-[11px] text-graphite-500 hover:text-solder-400"
              >
                reset code
              </button>
            </CardHeader>
            <CardBody>
              <ResultPanel state={state} />
            </CardBody>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>History</CardTitle>
              <span className="font-mono text-[11px] text-graphite-600">
                {problem.publicTestCount} public tests
              </span>
            </CardHeader>
            <SubmissionHistory slug={problem.slug} />
          </Card>
        </div>
      </section>
    </div>
  );
}
