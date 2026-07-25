/**
 * How a verdict is shown.
 *
 * One table, so the wording and the colour of "time limit exceeded" cannot
 * drift between the result panel, the history list and the submission page.
 */
import type { Verdict } from '@algovio/contracts';
import { Badge, type BadgeTone } from '@/components/ui/badge';
import type { ExecutionUiState, UiPhase } from './execution-state';

interface Presentation {
  label: string;
  tone: BadgeTone;
  /** One sentence telling the user what to do next. */
  hint: string;
}

export const VERDICT_PRESENTATION: Record<Verdict, Presentation> = {
  accepted: {
    label: 'Accepted',
    tone: 'pass',
    hint: 'All tests passed.',
  },
  wrong_answer: {
    label: 'Wrong answer',
    tone: 'fail',
    hint: 'The solution ran but returned the wrong result for at least one case.',
  },
  compilation_error: {
    label: 'Compilation error',
    tone: 'fail',
    hint: 'The file could not be parsed. Check the traceback below.',
  },
  runtime_error: {
    label: 'Runtime error',
    tone: 'fail',
    hint: 'The solution raised an exception before it could finish.',
  },
  time_limit_exceeded: {
    label: 'Time limit exceeded',
    tone: 'warn',
    hint: 'The solution ran out of time. Look for a faster approach.',
  },
  memory_limit_exceeded: {
    label: 'Memory limit exceeded',
    tone: 'warn',
    hint: 'The solution allocated more memory than the limit allows.',
  },
  output_limit_exceeded: {
    label: 'Output limit exceeded',
    tone: 'warn',
    hint: 'The solution printed too much. Remove debugging output.',
  },
  sandbox_error: {
    label: 'Sandbox error',
    tone: 'info',
    hint: 'Something went wrong on our side, not in your solution. Try again.',
  },
};

const PHASE_LABEL: Record<UiPhase, string> = {
  initial: 'Ready',
  submitting: 'Submitting',
  queued: 'Queued',
  running: 'Running',
  completed: 'Completed',
  error: 'Connection error',
};

export function VerdictBadge({ verdict }: { verdict: Verdict }) {
  const presentation = VERDICT_PRESENTATION[verdict];
  return (
    <Badge tone={presentation.tone} data-testid={`verdict-${verdict}`}>
      {presentation.label}
    </Badge>
  );
}

/**
 * The status readout: one line that always says what the platform is doing,
 * whether or not a verdict exists yet.
 */
export function StatusReadout({ state }: { state: ExecutionUiState }) {
  if (state.phase === 'completed' && state.verdict) {
    return <VerdictBadge verdict={state.verdict} />;
  }

  if (state.phase === 'error') {
    return (
      <Badge tone="fail" data-testid="status-error">
        {PHASE_LABEL.error}
      </Badge>
    );
  }

  const busy =
    state.phase === 'submitting' || state.phase === 'queued' || state.phase === 'running';

  return (
    <Badge
      tone={busy ? 'brand' : 'neutral'}
      data-testid={`status-${state.phase}`}
      aria-live="polite"
    >
      {busy ? <PulseDot /> : null}
      {PHASE_LABEL[state.phase]}
    </Badge>
  );
}

/** The only animation in the app: proof that something is still happening. */
function PulseDot() {
  return (
    <span className="relative flex h-1.5 w-1.5" aria-hidden="true">
      <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-solder-400 opacity-75" />
      <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-solder-500" />
    </span>
  );
}
