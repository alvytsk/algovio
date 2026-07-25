import { QueryClient } from '@tanstack/react-query';

export const queryKeys = {
  problems: () => ['problems'] as const,
  problem: (slug: string) => ['problems', slug] as const,
  submissions: (slug: string) => ['problems', slug, 'submissions'] as const,
  submission: (submissionId: string) => ['submissions', submissionId] as const,
};

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        // Problems change when content is re-seeded, not while you are reading
        // them; submissions are refreshed explicitly when a run finishes.
        staleTime: 30_000,
        retry: 1,
        refetchOnWindowFocus: false,
      },
    },
  });
}
