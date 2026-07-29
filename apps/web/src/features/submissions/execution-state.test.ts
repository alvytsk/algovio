/**
 * The SSE-to-UI state machine.
 *
 * This is where the frontend's correctness lives: everything the user sees
 * during an execution is derived from these transitions.
 */
import type { SseEvent, SubmissionDetail } from '@algovio/contracts';
import { describe, expect, it } from 'vitest';
import {
  type ExecutionUiState,
  executionReducer,
  initialExecutionState,
  isBusy,
} from './execution-state';

function event(partial: Partial<SseEvent> & Pick<SseEvent, 'type'>): SseEvent {
  return {
    emittedAt: '2026-01-01T00:00:00+00:00',
    submissionId: 'sub-1',
    executionId: 'exec-1',
    status: null,
    verdict: null,
    submission: null,
    ...partial,
  } as SseEvent;
}

const acceptedSubmission = {
  id: 'sub-1',
  problemSlug: 'two-sum',
  mode: 'submit',
  language: 'python',
  status: 'completed',
  verdict: 'accepted',
  testsPassed: 10,
  testsTotal: 10,
  wallTimeMs: 120,
  createdAt: '2026-01-01T00:00:00+00:00',
  completedAt: '2026-01-01T00:00:02+00:00',
  executionId: 'exec-1',
  sourceCode: 'def two_sum(nums, target): ...',
  attemptNumber: 1,
  memoryBytes: 1024,
  cpuTimeMs: 90,
  stdoutPreview: '',
  stderrPreview: '',
  errorCode: null,
  cases: [],
} as unknown as SubmissionDetail;

function started(): ExecutionUiState {
  const submitting = executionReducer(initialExecutionState, { type: 'start', mode: 'submit' });
  return executionReducer(submitting, {
    type: 'accepted',
    submissionId: 'sub-1',
    executionId: 'exec-1',
    status: 'pending',
  });
}

describe('executionReducer', () => {
  it('starts idle with no stream open', () => {
    expect(initialExecutionState.phase).toBe('initial');
    expect(initialExecutionState.streamClosed).toBe(true);
    expect(isBusy(initialExecutionState)).toBe(false);
  });

  it('moves to submitting and remembers which button was pressed', () => {
    const state = executionReducer(initialExecutionState, { type: 'start', mode: 'run' });

    expect(state.phase).toBe('submitting');
    expect(state.mode).toBe('run');
    expect(isBusy(state)).toBe(true);
  });

  it('opens the stream once the API accepts the submission', () => {
    const state = started();

    expect(state.phase).toBe('queued');
    expect(state.submissionId).toBe('sub-1');
    expect(state.streamClosed).toBe(false);
  });

  it('advances through queued → running → completed', () => {
    let state = started();

    state = executionReducer(state, {
      type: 'event',
      event: event({ type: 'execution.queued', status: 'queued' }),
    });
    expect(state.phase).toBe('queued');

    state = executionReducer(state, {
      type: 'event',
      event: event({ type: 'execution.running', status: 'running' }),
    });
    expect(state.phase).toBe('running');
    expect(isBusy(state)).toBe(true);

    state = executionReducer(state, {
      type: 'event',
      event: event({
        type: 'execution.completed',
        status: 'completed',
        verdict: 'accepted',
        submission: acceptedSubmission,
      }),
    });
    expect(state.phase).toBe('completed');
    expect(state.verdict).toBe('accepted');
    expect(state.submission?.testsPassed).toBe(10);
  });

  it('closes the stream on a terminal event and only then', () => {
    let state = started();

    state = executionReducer(state, {
      type: 'event',
      event: event({ type: 'execution.running', status: 'running' }),
    });
    expect(state.streamClosed).toBe(false);

    state = executionReducer(state, {
      type: 'event',
      event: event({ type: 'execution.failed', status: 'failed', verdict: 'sandbox_error' }),
    });
    expect(state.streamClosed).toBe(true);
    expect(state.phase).toBe('completed');
    expect(state.verdict).toBe('sandbox_error');
  });

  it('ignores heartbeats', () => {
    const running = executionReducer(started(), {
      type: 'event',
      event: event({ type: 'execution.running', status: 'running' }),
    });

    const afterBeat = executionReducer(running, {
      type: 'event',
      event: event({ type: 'heartbeat', submissionId: null, executionId: null }),
    });

    expect(afterBeat).toBe(running);
  });

  it('never moves backwards when events arrive out of order', () => {
    const running = executionReducer(started(), {
      type: 'event',
      event: event({ type: 'execution.running', status: 'running' }),
    });

    // A delayed `queued` event must not make a running execution look pending.
    const reordered = executionReducer(running, {
      type: 'event',
      event: event({ type: 'execution.queued', status: 'queued' }),
    });

    expect(reordered.phase).toBe('running');
  });

  it('ignores events belonging to a different submission', () => {
    const state = started();

    const other = executionReducer(state, {
      type: 'event',
      event: event({
        type: 'execution.completed',
        submissionId: 'sub-2',
        status: 'completed',
        verdict: 'wrong_answer',
      }),
    });

    expect(other).toBe(state);
    expect(other.verdict).toBeNull();
  });

  it('reports a transport failure without inventing a verdict', () => {
    const state = executionReducer(started(), { type: 'failed', error: 'stream died' });

    expect(state.phase).toBe('error');
    expect(state.error).toBe('stream died');
    expect(state.verdict).toBeNull();
    expect(state.streamClosed).toBe(true);
    expect(isBusy(state)).toBe(false);
  });

  it('a second run clears the previous result', () => {
    const completed = executionReducer(started(), {
      type: 'event',
      event: event({
        type: 'execution.completed',
        status: 'completed',
        verdict: 'wrong_answer',
        submission: acceptedSubmission,
      }),
    });

    const again = executionReducer(completed, { type: 'start', mode: 'run' });

    expect(again.verdict).toBeNull();
    expect(again.submission).toBeNull();
    expect(again.phase).toBe('submitting');
  });
});
