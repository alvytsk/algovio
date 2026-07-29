import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/card';
import { ResultPanel } from '@/features/submissions/result-panel';
import { VerdictBadge } from '@/features/submissions/verdict';
import { api } from '@/lib/api';
import { formatTimestamp } from '@/lib/format';
import { queryKeys } from '@/lib/query';

export function SubmissionPage({ submissionId }: { submissionId: string }) {
  const submission = useQuery({
    queryKey: queryKeys.submission(submissionId),
    queryFn: () => api.getSubmission(submissionId),
  });

  if (submission.isPending) {
    return <p className="px-6 py-10 font-mono text-xs text-graphite-500">Loading submission…</p>;
  }

  if (submission.isError || !submission.data) {
    return <p className="px-6 py-10 text-sm text-fail-400">Submission not found.</p>;
  }

  const detail = submission.data;

  return (
    <div className="mx-auto max-w-4xl space-y-5 px-4 py-8 sm:px-6">
      <header className="flex flex-wrap items-center gap-3">
        <Link
          to="/problems/$slug"
          params={{ slug: detail.problemSlug }}
          className="font-mono text-xs text-graphite-500 hover:text-solder-400"
        >
          ← {detail.problemSlug}
        </Link>
        <span className="ml-auto font-mono text-[11px] text-graphite-600">
          {formatTimestamp(detail.createdAt)}
        </span>
        {detail.verdict ? <VerdictBadge verdict={detail.verdict} /> : null}
      </header>

      <Card>
        <CardHeader>
          <CardTitle>Result</CardTitle>
          <span className="font-mono text-[11px] text-graphite-600">
            {detail.mode} · attempt {detail.attemptNumber}
          </span>
        </CardHeader>
        <CardBody>
          <ResultPanel
            state={{
              phase: 'completed',
              mode: detail.mode,
              submissionId: detail.id,
              executionId: detail.executionId,
              status: detail.status,
              verdict: detail.verdict ?? null,
              submission: detail,
              error: null,
              streamClosed: true,
            }}
          />
        </CardBody>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Source</CardTitle>
          {/* Without this a standalone submission page shows source with no
              indication of what language it is. */}
          <span className="font-mono text-[11px] text-graphite-600">{detail.language}</span>
        </CardHeader>
        <pre className="overflow-x-auto px-4 py-3 font-mono text-xs leading-relaxed text-graphite-200">
          {detail.sourceCode}
        </pre>
      </Card>
    </div>
  );
}
