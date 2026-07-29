/**
 * Drives one run/submit cycle: POST, then follow the server-sent events.
 *
 * All the decisions live in `executionReducer`; this hook only owns the
 * effects — opening the stream, closing it exactly once, and telling the query
 * cache that the submission history changed.
 */
import {
  type ExecutionMode,
  type Language,
  type SseEvent,
  sseEventSchema,
} from '@algovio/contracts';
import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useReducer, useRef } from 'react';
import { ApiError, api, submissionEventsUrl } from '@/lib/api';
import { queryKeys } from '@/lib/query';
import {
  type ExecutionUiState,
  executionReducer,
  initialExecutionState,
  isBusy,
} from './execution-state';

/** Event names the server emits. `heartbeat` is included so it is consumed. */
const EVENT_NAMES = [
  'submission.created',
  'execution.queued',
  'execution.running',
  'execution.completed',
  'execution.failed',
  'heartbeat',
] as const;

/** EventSource reconnects on its own; give up only after it keeps failing. */
const MAX_STREAM_ERRORS = 3;

export interface UseExecution {
  state: ExecutionUiState;
  busy: boolean;
  start: (mode: ExecutionMode, sourceCode: string, language: Language) => Promise<void>;
  reset: () => void;
}

export function useExecution(slug: string): UseExecution {
  const [state, dispatch] = useReducer(executionReducer, initialExecutionState);
  const sourceRef = useRef<EventSource | null>(null);
  const errorsRef = useRef(0);
  const queryClient = useQueryClient();

  const closeStream = useCallback(() => {
    sourceRef.current?.close();
    sourceRef.current = null;
  }, []);

  // A stream must never outlive the component that opened it.
  useEffect(() => closeStream, [closeStream]);

  const openStream = useCallback(
    (submissionId: string) => {
      closeStream();
      errorsRef.current = 0;

      const source = new EventSource(submissionEventsUrl(submissionId));
      sourceRef.current = source;

      const onEvent = (message: MessageEvent<string>) => {
        errorsRef.current = 0;
        const parsed = sseEventSchema.safeParse(JSON.parse(message.data));
        if (!parsed.success) return;

        const event: SseEvent = parsed.data;
        dispatch({ type: 'event', event });

        if (event.type === 'execution.completed' || event.type === 'execution.failed') {
          closeStream();
          void queryClient.invalidateQueries({ queryKey: queryKeys.submissions(slug) });
          void queryClient.invalidateQueries({ queryKey: queryKeys.submission(submissionId) });
        }
      };

      for (const name of EVENT_NAMES) {
        source.addEventListener(name, onEvent as EventListener);
      }

      source.onerror = () => {
        errorsRef.current += 1;
        if (errorsRef.current >= MAX_STREAM_ERRORS) {
          closeStream();
          dispatch({
            type: 'failed',
            error: 'Lost the connection to the execution stream. Reload to see the result.',
          });
        }
      };
    },
    [closeStream, queryClient, slug],
  );

  const start = useCallback(
    async (mode: ExecutionMode, sourceCode: string, language: Language) => {
      closeStream();
      dispatch({ type: 'start', mode });
      try {
        const accepted =
          mode === 'run'
            ? await api.run(slug, sourceCode, language)
            : await api.submit(slug, sourceCode, language);
        dispatch({
          type: 'accepted',
          submissionId: accepted.submissionId,
          executionId: accepted.executionId,
          status: accepted.status,
        });
        void queryClient.invalidateQueries({ queryKey: queryKeys.submissions(slug) });
        openStream(accepted.submissionId);
      } catch (error) {
        dispatch({
          type: 'failed',
          error:
            error instanceof ApiError
              ? error.message
              : 'Could not reach the Algovio API. Is the stack running?',
        });
      }
    },
    [closeStream, openStream, queryClient, slug],
  );

  const reset = useCallback(() => {
    closeStream();
    dispatch({ type: 'reset' });
  }, [closeStream]);

  return { state, busy: isBusy(state), start, reset };
}
