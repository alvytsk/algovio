/**
 * Routes, defined in code.
 *
 * TanStack Router also supports file-based routing with a generator step. Four
 * routes do not justify a code-generation pipeline in the build, so they are
 * declared here where they can be read in one screen.
 */
import { createRootRoute, createRoute, createRouter, Outlet } from '@tanstack/react-router';
import { AppShell } from '@/components/layout';
import { HomePage } from '@/pages/home';
import { ProblemPage } from '@/pages/problem';
import { ProblemsPage } from '@/pages/problems';
import { SubmissionPage } from '@/pages/submission';

const rootRoute = createRootRoute({
  component: () => (
    <AppShell>
      <Outlet />
    </AppShell>
  ),
  notFoundComponent: () => (
    <p className="px-6 py-10 font-mono text-sm text-graphite-400">404 — no such page.</p>
  ),
});

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: HomePage,
});

const problemsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/problems',
  component: ProblemsPage,
});

const problemRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/problems/$slug',
  component: function ProblemRoute() {
    const { slug } = problemRoute.useParams();
    return <ProblemPage slug={slug} />;
  },
});

const submissionRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/submissions/$submissionId',
  component: function SubmissionRoute() {
    const { submissionId } = submissionRoute.useParams();
    return <SubmissionPage submissionId={submissionId} />;
  },
});

export const routeTree = rootRoute.addChildren([
  indexRoute,
  problemsRoute,
  problemRoute,
  submissionRoute,
]);

export const router = createRouter({ routeTree, defaultPreload: 'intent' });

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router;
  }
}
