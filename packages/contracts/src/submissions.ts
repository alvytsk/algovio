import { z } from 'zod';
import {
  executionModeSchema,
  executionStatusSchema,
  languageSchema,
  verdictSchema,
} from './enums.ts';
import { testCaseResultSchema } from './execution.ts';

/** `202 Accepted` body returned by run and submit. */
export const submissionAcceptedSchema = z.object({
  submissionId: z.uuid(),
  executionId: z.uuid(),
  status: executionStatusSchema,
});
export type SubmissionAccepted = z.infer<typeof submissionAcceptedSchema>;

export const submissionSummarySchema = z.object({
  id: z.uuid(),
  problemSlug: z.string(),
  mode: executionModeSchema,
  language: languageSchema,
  status: executionStatusSchema,
  verdict: verdictSchema.nullish(),
  testsPassed: z.number().int().nonnegative().default(0),
  testsTotal: z.number().int().nonnegative().default(0),
  wallTimeMs: z.number().int().nonnegative().nullish(),
  createdAt: z.iso.datetime({ offset: true }),
  completedAt: z.iso.datetime({ offset: true }).nullish(),
});
export type SubmissionSummary = z.infer<typeof submissionSummarySchema>;

export const submissionDetailSchema = submissionSummarySchema.extend({
  executionId: z.uuid(),
  sourceCode: z.string(),
  attemptNumber: z.number().int().positive().default(1),
  memoryBytes: z.number().int().nonnegative().nullish(),
  cpuTimeMs: z.number().int().nonnegative().nullish(),
  stdoutPreview: z.string().default(''),
  stderrPreview: z.string().default(''),
  errorCode: z.string().nullish(),
  cases: z.array(testCaseResultSchema).default([]),
});
export type SubmissionDetail = z.infer<typeof submissionDetailSchema>;
