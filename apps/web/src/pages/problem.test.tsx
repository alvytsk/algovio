/**
 * Smoke test for the problem page.
 *
 * Renders the real route through the real router and query client, with only
 * two seams: `fetch` and the Monaco editor (which needs a canvas and web
 * workers jsdom does not have). If this passes, the page wires the API, the
 * store, the editor and the action buttons together correctly.
 */
import { QueryClientProvider } from '@tanstack/react-query';
import { createMemoryHistory, createRouter, RouterProvider } from '@tanstack/react-router';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useEditorStore } from '@/features/editor/editor-store';
import { createQueryClient } from '@/lib/query';
import { routeTree } from '@/router';

vi.mock('@/features/editor/code-editor', () => ({
  CodeEditor: ({ value, onChange }: { value: string; onChange: (next: string) => void }) => (
    <textarea aria-label="Solution" value={value} onChange={(e) => onChange(e.target.value)} />
  ),
}));

const PROBLEM = {
  id: '11111111-1111-4111-8111-111111111111',
  slug: 'two-sum',
  title: 'Two Sum',
  difficulty: 'easy',
  status: 'published',
  topics: ['array', 'hash-table'],
  patterns: ['hash-map-lookup'],
  available: true,
  statement: 'Return the **indices** of the two numbers that add up to `target`.',
  examples: [{ input: 'nums = [2, 7], target = 9', output: '[0, 1]', explanation: null }],
  constraints: ['2 <= len(nums) <= 10^4'],
  problemVersionId: '22222222-2222-4222-8222-222222222222',
  version: 1,
  signature: 'def two_sum(self, nums: list[int], target: int) -> list[int]',
  starterCode: 'class Solution:\n    def two_sum(self, nums, target):\n        pass\n',
  languages: ['python'],
  publicTestCount: 3,
};

const ACCEPTED = {
  submissionId: '33333333-3333-4333-8333-333333333333',
  executionId: '44444444-4444-4444-8444-444444444444',
  status: 'pending',
};

let posted: { url: string; body: unknown }[] = [];

function stubFetch() {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const json = (body: unknown) =>
        new Response(JSON.stringify(body), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        });

      if (init?.method === 'POST') {
        posted.push({ url, body: JSON.parse(String(init.body)) });
        return json(ACCEPTED);
      }
      if (url.endsWith('/problems/two-sum')) return json(PROBLEM);
      if (url.endsWith('/problems/two-sum/submissions')) return json([]);
      throw new Error(`unexpected request: ${url}`);
    }),
  );
}

function renderProblemPage() {
  const router = createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: ['/problems/two-sum'] }),
  });

  return render(
    <QueryClientProvider client={createQueryClient()}>
      {/* biome-ignore lint/suspicious/noExplicitAny: the test router is structurally identical */}
      <RouterProvider router={router as any} />
    </QueryClientProvider>,
  );
}

describe('problem page', () => {
  beforeEach(() => {
    posted = [];
    // Each test starts from the problem's starter code, not a saved draft.
    useEditorStore.setState({ drafts: {} });
    stubFetch();
  });

  it('renders the statement, examples and constraints', async () => {
    renderProblemPage();

    expect(await screen.findByRole('heading', { name: 'Two Sum' })).toBeInTheDocument();
    expect(screen.getByText('easy')).toBeInTheDocument();
    expect(screen.getByText('hash-map-lookup')).toBeInTheDocument();
    expect(screen.getByText('nums = [2, 7], target = 9')).toBeInTheDocument();
    expect(screen.getByText('2 <= len(nums) <= 10^4')).toBeInTheDocument();
  });

  it('loads the starter code into the editor', async () => {
    renderProblemPage();

    const editor = await screen.findByLabelText('Solution');
    await waitFor(() => expect(editor).toHaveValue(PROBLEM.starterCode));
  });

  it('offers Python only, with both actions available', async () => {
    renderProblemPage();

    await screen.findByRole('heading', { name: 'Two Sum' });
    expect(screen.getByRole('combobox')).toBeDisabled();
    expect(screen.getByRole('option', { name: 'Python 3.13' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Run' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Submit' })).toBeEnabled();
  });

  it('sends the edited source on submit and reports that it is queued', async () => {
    const user = userEvent.setup();
    renderProblemPage();

    const editor = await screen.findByLabelText('Solution');
    await user.clear(editor);
    await user.type(editor, 'print(1)');

    await user.click(screen.getByRole('button', { name: 'Submit' }));

    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0]?.url).toContain('/problems/two-sum/submit');
    expect(posted[0]?.body).toEqual({ sourceCode: 'print(1)' });

    expect(await screen.findByTestId('status-queued')).toHaveTextContent('Queued');
  });

  it('starts with no results and no verdict', async () => {
    renderProblemPage();

    expect(await screen.findByText('No results yet')).toBeInTheDocument();
  });
});
