import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { Badge } from '@/components/ui/badge';
import { api } from '@/lib/api';
import { formatMs, formatTimestamp } from '@/lib/format';
import { queryKeys } from '@/lib/query';
import { VERDICT_PRESENTATION } from './verdict';

export function SubmissionHistory({ slug }: { slug: string }) {
  const submissions = useQuery({
    queryKey: queryKeys.submissions(slug),
    queryFn: () => api.listSubmissions(slug),
  });

  if (submissions.isPending) {
    return <p className="px-4 py-3 font-mono text-[11px] text-graphite-600">Loading history…</p>;
  }

  if (!submissions.data?.length) {
    return (
      <p className="px-4 py-3 text-xs text-graphite-500">
        Nothing submitted yet. Your attempts will appear here.
      </p>
    );
  }

  return (
    <ol className="divide-y divide-graphite-800">
      {submissions.data.map((submission) => {
        const presentation = submission.verdict
          ? VERDICT_PRESENTATION[submission.verdict]
          : undefined;
        return (
          <li key={submission.id}>
            <Link
              to="/submissions/$submissionId"
              params={{ submissionId: submission.id }}
              className="flex items-center gap-3 px-4 py-2.5 transition-colors hover:bg-graphite-850"
            >
              <Badge tone={presentation?.tone ?? 'neutral'}>
                {presentation?.label ?? submission.status}
              </Badge>
              <span className="tabular font-mono text-[11px] text-graphite-500">
                {submission.testsPassed}/{submission.testsTotal}
              </span>
              <span className="font-mono text-[11px] text-graphite-600">{submission.mode}</span>
              <span className="font-mono text-[11px] text-graphite-600">{submission.language}</span>
              <span className="tabular ml-auto font-mono text-[11px] text-graphite-600">
                {formatMs(submission.wallTimeMs)}
              </span>
              <span className="hidden font-mono text-[11px] text-graphite-600 sm:inline">
                {formatTimestamp(submission.createdAt)}
              </span>
            </Link>
          </li>
        );
      })}
    </ol>
  );
}
