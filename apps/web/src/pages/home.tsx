import { Link } from '@tanstack/react-router';
import { TAGLINE } from '@/components/layout';
import { Button } from '@/components/ui/button';

const STEPS = [
  ['01', 'Read the pattern', 'Every problem names the pattern it drills, not just the puzzle.'],
  ['02', 'Write and run', 'Public examples run in a sandbox in seconds, with real output.'],
  ['03', 'Submit', 'The hidden suite decides the verdict — including the cases you forgot.'],
] as const;

export function HomePage() {
  return (
    <div className="mx-auto max-w-5xl px-4 py-16 sm:px-6 sm:py-24">
      <p className="font-mono text-[11px] uppercase tracking-[0.3em] text-solder-500">
        Interview preparation
      </p>

      <h1 className="mt-5 max-w-3xl font-display text-4xl leading-[1.05] font-semibold tracking-tight text-graphite-100 sm:text-6xl">
        {TAGLINE}
      </h1>

      <p className="mt-6 max-w-xl text-base leading-relaxed text-graphite-400">
        Algovio runs your Python in an isolated sandbox and tells you exactly what happened — which
        case failed, how long it took, what it printed. No guessing.
      </p>

      <div className="mt-9 flex flex-wrap items-center gap-3">
        <Link to="/problems">
          <Button size="lg">Browse problems</Button>
        </Link>
        <Link to="/problems/$slug" params={{ slug: 'two-sum' }}>
          <Button size="lg" variant="outline">
            Start with Two Sum
          </Button>
        </Link>
      </div>

      <ol className="mt-20 grid gap-px overflow-hidden rounded-md border border-graphite-800 bg-graphite-800 sm:grid-cols-3">
        {STEPS.map(([index, title, description]) => (
          <li key={index} className="bg-graphite-900 p-5">
            <span className="font-mono text-[11px] tracking-[0.2em] text-solder-500">{index}</span>
            <h2 className="mt-3 font-display text-base font-medium text-graphite-100">{title}</h2>
            <p className="mt-2 text-sm leading-relaxed text-graphite-400">{description}</p>
          </li>
        ))}
      </ol>
    </div>
  );
}
