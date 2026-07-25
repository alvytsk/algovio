import { z } from 'zod';
import { verdictSchema } from './enums.ts';

/**
 * Result of a single test case.
 *
 * `args`, `expected` and `actual` are present only for public test cases. For
 * hidden tests the backend strips them, so the frontend must treat them as
 * optional rather than assuming they exist.
 */
export const testCaseResultSchema = z.object({
  caseId: z.string(),
  passed: z.boolean(),
  durationMs: z.number().int().nonnegative().default(0),
  message: z.string().nullish(),
  args: z.record(z.string(), z.unknown()).nullish(),
  expected: z.unknown().nullish(),
  actual: z.unknown().nullish(),
});
export type TestCaseResult = z.infer<typeof testCaseResultSchema>;

/** Resource ceilings applied to an execution. Server-controlled. */
export const executionLimitsSchema = z.object({
  cpuTimeMs: z.number().int().positive(),
  wallTimeMs: z.number().int().positive(),
  memoryBytes: z.number().int().positive(),
  outputBytes: z.number().int().positive(),
  processes: z.number().int().positive(),
});
export type ExecutionLimits = z.infer<typeof executionLimitsSchema>;

export { verdictSchema };

/** Version of the dispatcher <-> sandbox contract. */
export const EXECUTION_CONTRACT_VERSION = 'execution-contract/v1';
