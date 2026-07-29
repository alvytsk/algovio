import { z } from 'zod';

/**
 * Internal lifecycle of one execution attempt. Mirrors
 * `algovio_contracts.enums.ExecutionStatus` on the backend.
 */
export const executionStatusSchema = z.enum([
  'pending',
  'queued',
  'leased',
  'preparing',
  'running',
  'completed',
  'failed',
  'cancelled',
]);
export type ExecutionStatus = z.infer<typeof executionStatusSchema>;

/** User-facing outcome of an execution. */
export const verdictSchema = z.enum([
  'accepted',
  'wrong_answer',
  'compilation_error',
  'runtime_error',
  'time_limit_exceeded',
  'memory_limit_exceeded',
  'output_limit_exceeded',
  'sandbox_error',
]);
export type Verdict = z.infer<typeof verdictSchema>;

/** `run` uses public tests, `submit` uses hidden tests. */
export const executionModeSchema = z.enum(['run', 'submit']);
export type ExecutionMode = z.infer<typeof executionModeSchema>;

export const languageSchema = z.enum(['python', 'typescript']);
export type Language = z.infer<typeof languageSchema>;

export const difficultySchema = z.enum(['easy', 'medium', 'hard']);
export type Difficulty = z.infer<typeof difficultySchema>;

export const problemStatusSchema = z.enum(['draft', 'published', 'archived']);
export type ProblemStatus = z.infer<typeof problemStatusSchema>;

export const sseEventTypeSchema = z.enum([
  'submission.created',
  'execution.queued',
  'execution.running',
  'execution.completed',
  'execution.failed',
  'heartbeat',
]);
export type SseEventType = z.infer<typeof sseEventTypeSchema>;

/** Statuses that admit no further transition. */
export const TERMINAL_EXECUTION_STATUSES = [
  'completed',
  'failed',
  'cancelled',
] as const satisfies readonly ExecutionStatus[];

export function isTerminalStatus(status: ExecutionStatus): boolean {
  return (TERMINAL_EXECUTION_STATUSES as readonly ExecutionStatus[]).includes(status);
}
