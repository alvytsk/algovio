import { z } from 'zod';
import { executionStatusSchema, sseEventTypeSchema, verdictSchema } from './enums.ts';
import { submissionDetailSchema } from './submissions.ts';

/**
 * A single event on `GET /api/v1/submissions/{id}/events`.
 *
 * Terminal events (`execution.completed` / `execution.failed`) embed the whole
 * submission so the client can render the verdict without a follow-up request.
 */
export const sseEventSchema = z.object({
  type: sseEventTypeSchema,
  emittedAt: z.iso.datetime({ offset: true }),
  submissionId: z.uuid().nullish(),
  executionId: z.uuid().nullish(),
  status: executionStatusSchema.nullish(),
  verdict: verdictSchema.nullish(),
  submission: submissionDetailSchema.nullish(),
});
export type SseEvent = z.infer<typeof sseEventSchema>;

export function isTerminalEvent(event: SseEvent): boolean {
  return event.type === 'execution.completed' || event.type === 'execution.failed';
}
