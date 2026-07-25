/** Every verdict must render, and must never render as another verdict. */
import type { Verdict } from '@algovio/contracts';
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { initialExecutionState } from './execution-state';
import { StatusReadout, VERDICT_PRESENTATION, VerdictBadge } from './verdict';

const ALL_VERDICTS = Object.keys(VERDICT_PRESENTATION) as Verdict[];

describe('VerdictBadge', () => {
  it.each(ALL_VERDICTS)('renders %s with its own label', (verdict) => {
    render(<VerdictBadge verdict={verdict} />);

    expect(screen.getByTestId(`verdict-${verdict}`)).toHaveTextContent(
      VERDICT_PRESENTATION[verdict].label,
    );
  });

  it('gives every verdict a distinct label', () => {
    const labels = ALL_VERDICTS.map((verdict) => VERDICT_PRESENTATION[verdict].label);

    expect(new Set(labels).size).toBe(labels.length);
  });

  it('separates failures from passes by colour as well as text', () => {
    expect(VERDICT_PRESENTATION.accepted.tone).toBe('pass');
    expect(VERDICT_PRESENTATION.wrong_answer.tone).toBe('fail');
    expect(VERDICT_PRESENTATION.time_limit_exceeded.tone).toBe('warn');
    // A platform failure is not the user's fault and must not read as one.
    expect(VERDICT_PRESENTATION.sandbox_error.tone).toBe('info');
  });
});

describe('StatusReadout', () => {
  it('shows the phase while no verdict exists yet', () => {
    render(<StatusReadout state={{ ...initialExecutionState, phase: 'running' }} />);

    expect(screen.getByTestId('status-running')).toHaveTextContent('Running');
  });

  it('shows the verdict once the execution completes', () => {
    render(
      <StatusReadout
        state={{ ...initialExecutionState, phase: 'completed', verdict: 'wrong_answer' }}
      />,
    );

    expect(screen.getByTestId('verdict-wrong_answer')).toHaveTextContent('Wrong answer');
  });

  it('shows a connection error without pretending the code failed', () => {
    render(
      <StatusReadout state={{ ...initialExecutionState, phase: 'error', error: 'stream died' }} />,
    );

    expect(screen.getByTestId('status-error')).toHaveTextContent('Connection error');
    expect(screen.queryByTestId('verdict-runtime_error')).not.toBeInTheDocument();
  });
});
