/**
 * Turning a stream of server events into something a screen can render.
 *
 * This is a pure reducer on purpose. The interesting behaviour of the whole
 * feature — what happens when events arrive out of order, when the stream dies
 * mid-execution, when a heartbeat lands between two real events — is decided
 * here and can be tested without a browser, a server or a fake EventSource.
 */
import type {
  ExecutionMode,
  ExecutionStatus,
  SseEvent,
  SubmissionDetail,
  Verdict,
} from '@algovio/contracts';
import { isTerminalStatus } from '@algovio/contracts';

/** What the right-hand panel is showing. */
export type UiPhase = 'initial' | 'submitting' | 'queued' | 'running' | 'completed' | 'error';

export interface ExecutionUiState {
  phase: UiPhase;
  /** Which button started this: `run` (public tests) or `submit` (hidden). */
  mode: ExecutionMode | null;
  submissionId: string | null;
  executionId: string | null;
  status: ExecutionStatus | null;
  verdict: Verdict | null;
  /** Present once a terminal event arrives; carries stdout, cases and timings. */
  submission: SubmissionDetail | null;
  /** Human-readable explanation for the `error` phase. */
  error: string | null;
  /**
   * Whether the client should stop listening. Set by terminal events and by
   * transport failures, so exactly one place decides when to close the stream.
   */
  streamClosed: boolean;
}

export const initialExecutionState: ExecutionUiState = {
  phase: 'initial',
  mode: null,
  submissionId: null,
  executionId: null,
  status: null,
  verdict: null,
  submission: null,
  error: null,
  streamClosed: true,
};

export type ExecutionAction =
  | { type: 'start'; mode: ExecutionMode }
  | { type: 'accepted'; submissionId: string; executionId: string; status: ExecutionStatus }
  | { type: 'event'; event: SseEvent }
  | { type: 'failed'; error: string }
  | { type: 'reset' };

/** Phases in the order they may advance. A later phase never goes back. */
const PHASE_ORDER: UiPhase[] = ['initial', 'submitting', 'queued', 'running', 'completed'];

function isRegression(from: UiPhase, to: UiPhase): boolean {
  return PHASE_ORDER.indexOf(to) < PHASE_ORDER.indexOf(from);
}

function phaseForStatus(status: ExecutionStatus): UiPhase {
  if (isTerminalStatus(status)) return 'completed';
  if (status === 'running' || status === 'preparing' || status === 'leased') return 'running';
  return 'queued';
}

export function executionReducer(
  state: ExecutionUiState,
  action: ExecutionAction,
): ExecutionUiState {
  switch (action.type) {
    case 'start':
      return {
        ...initialExecutionState,
        phase: 'submitting',
        mode: action.mode,
        streamClosed: true,
      };

    case 'accepted':
      return {
        ...state,
        phase: 'queued',
        submissionId: action.submissionId,
        executionId: action.executionId,
        status: action.status,
        streamClosed: false,
      };

    case 'event': {
      const { event } = action;
      // Heartbeats exist to keep proxies from closing an idle connection.
      // They carry no state.
      if (event.type === 'heartbeat') return state;

      // A late event from a previous submission must not overwrite the
      // current one — the stream is reopened per submission, but a socket can
      // outlive the click that created it.
      if (
        state.submissionId !== null &&
        event.submissionId != null &&
        event.submissionId !== state.submissionId
      ) {
        return state;
      }

      const status = event.status ?? state.status;
      const nextPhase = status ? phaseForStatus(status) : state.phase;

      return {
        ...state,
        phase: isRegression(state.phase, nextPhase) ? state.phase : nextPhase,
        submissionId: event.submissionId ?? state.submissionId,
        executionId: event.executionId ?? state.executionId,
        status: status ?? null,
        verdict: event.verdict ?? state.verdict,
        submission: event.submission ?? state.submission,
        streamClosed: status ? isTerminalStatus(status) : state.streamClosed,
      };
    }

    case 'failed':
      return { ...state, phase: 'error', error: action.error, streamClosed: true };

    case 'reset':
      return initialExecutionState;
  }
}

/** Whether the run/submit buttons should be disabled. */
export function isBusy(state: ExecutionUiState): boolean {
  return state.phase === 'submitting' || state.phase === 'queued' || state.phase === 'running';
}
