import type { Difficulty } from '@algovio/contracts';
import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { Badge, type BadgeTone } from '@/components/ui/badge';
import { api } from '@/lib/api';
import { queryKeys } from '@/lib/query';

export const DIFFICULTY_TONE: Record<Difficulty, BadgeTone> = {
  easy: 'pass',
  medium: 'warn',
  hard: 'fail',
};

export function ProblemsPage() {
  // Wrapped, not passed by reference: `listProblems` takes an optional
  // language, and react-query would hand it the query context as that argument.
  const problems = useQuery({ queryKey: queryKeys.problems(), queryFn: () => api.listProblems() });

  return (
    <div className="mx-auto max-w-4xl px-4 py-10 sm:px-6">
      <header className="mb-8">
        <h1 className="font-display text-2xl font-semibold text-graphite-100">Problems</h1>
        <p className="mt-1.5 text-sm text-graphite-400">One pattern per problem. Start anywhere.</p>
      </header>

      {problems.isPending ? <ListSkeleton /> : null}

      {problems.isError ? (
        <p className="rounded-sm border border-fail-600 bg-fail-600/10 px-4 py-3 text-sm text-fail-400">
          Could not load problems. Is the API running on{' '}
          <span className="font-mono">localhost:8000</span>?
        </p>
      ) : null}

      {problems.data?.length === 0 ? (
        <p className="text-sm text-graphite-400">
          No problems yet. Run <span className="font-mono text-solder-400">make seed</span> to load
          the content in <span className="font-mono">content/problems</span>.
        </p>
      ) : null}

      <ul className="divide-y divide-graphite-800 overflow-hidden rounded-md border border-graphite-800">
        {problems.data?.map((problem, index) => (
          <li key={problem.id}>
            <Link
              to="/problems/$slug"
              params={{ slug: problem.slug }}
              className="group flex items-center gap-4 bg-graphite-900 px-4 py-3.5 transition-colors hover:bg-graphite-850"
            >
              <span className="tabular w-6 font-mono text-xs text-graphite-600">
                {String(index + 1).padStart(2, '0')}
              </span>

              <div className="min-w-0 flex-1">
                <p className="font-display text-sm font-medium text-graphite-100 group-hover:text-solder-400">
                  {problem.title}
                </p>
                <p className="mt-1 truncate font-mono text-[11px] text-graphite-500">
                  {problem.patterns.join(' · ') || problem.topics.join(' · ')}
                </p>
              </div>

              <Badge tone={DIFFICULTY_TONE[problem.difficulty]}>{problem.difficulty}</Badge>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ListSkeleton() {
  return (
    <ul className="divide-y divide-graphite-800 overflow-hidden rounded-md border border-graphite-800">
      {[0, 1, 2].map((row) => (
        <li key={row} className="flex items-center gap-4 bg-graphite-900 px-4 py-4">
          <div className="h-3 w-full animate-pulse rounded-full bg-graphite-800" />
        </li>
      ))}
    </ul>
  );
}
