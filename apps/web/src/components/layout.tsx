import { Link } from '@tanstack/react-router';
import type { ReactNode } from 'react';

export const TAGLINE = 'Master patterns. Explain solutions. Pass interviews.';

/**
 * The shell.
 *
 * The left rail is the app's signature: a narrow monospace gutter, like an
 * editor's line numbers, that runs the full height of every page.
 */
export function AppShell({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-full">
      <aside
        className="rail hidden w-10 shrink-0 flex-col items-center pt-4 md:flex"
        aria-hidden="true"
      >
        <span className="rotate-180 font-mono text-[10px] tracking-[0.35em] text-graphite-700 [writing-mode:vertical-rl]">
          ALGOVIO
        </span>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <Header />
        <main className="min-w-0 flex-1">{children}</main>
      </div>
    </div>
  );
}

function Header() {
  return (
    <header className="sticky top-0 z-20 border-b border-graphite-800 bg-graphite-950/85 backdrop-blur">
      <div className="flex h-14 items-center gap-6 px-4 sm:px-6">
        <Link to="/" className="group flex items-baseline gap-2">
          <span className="font-display text-lg font-semibold tracking-tight text-graphite-100">
            Algovio
          </span>
          <span className="h-1.5 w-1.5 rounded-full bg-solder-500 transition-transform group-hover:scale-125" />
        </Link>

        <nav className="flex items-center gap-1 font-mono text-xs">
          <NavLink to="/problems">problems</NavLink>
        </nav>

        <p className="ml-auto hidden font-mono text-[11px] text-graphite-600 lg:block">{TAGLINE}</p>
      </div>
    </header>
  );
}

function NavLink({ to, children }: { to: string; children: ReactNode }) {
  return (
    <Link
      to={to}
      className="rounded-sm px-2 py-1 text-graphite-400 transition-colors hover:bg-graphite-850 hover:text-graphite-100"
      activeProps={{ className: 'bg-graphite-850 text-solder-400' }}
    >
      {children}
    </Link>
  );
}
