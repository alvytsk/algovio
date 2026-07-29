import { z } from 'zod';
import { difficultySchema, languageSchema, problemStatusSchema } from './enums.ts';

export const workedExampleSchema = z.object({
  input: z.string(),
  output: z.string(),
  explanation: z.string().nullish(),
});
export type WorkedExample = z.infer<typeof workedExampleSchema>;

export const problemSolutionSchema = z.object({
  language: languageSchema,
  signature: z.string(),
  starterCode: z.string(),
});
export type ProblemSolution = z.infer<typeof problemSolutionSchema>;

export const problemSummarySchema = z.object({
  id: z.uuid(),
  slug: z.string(),
  title: z.string(),
  difficulty: difficultySchema,
  status: problemStatusSchema,
  topics: z.array(z.string()).default([]),
  patterns: z.array(z.string()).default([]),
  available: z.boolean().default(true),
  /** Required, not defaulted: a default would mask a backend that forgot to
   * populate it, which is exactly what the old hardcoded `['python']` did. */
  languages: z.array(languageSchema),
});
export type ProblemSummary = z.infer<typeof problemSummarySchema>;

export const problemDetailSchema = problemSummarySchema.extend({
  statement: z.string(),
  examples: z.array(workedExampleSchema).default([]),
  constraints: z.array(z.string()).default([]),
  problemVersionId: z.uuid(),
  version: z.number().int().positive(),
  solutions: z.array(problemSolutionSchema).min(1),
  publicTestCount: z.number().int().nonnegative().default(0),
});
export type ProblemDetail = z.infer<typeof problemDetailSchema>;
