/**
 * The REST client.
 *
 * Every response is parsed with the shared Zod contracts rather than cast, so
 * a backend change that the frontend has not caught up with fails loudly here
 * instead of silently rendering `undefined` three components deep.
 */
import {
  type Language,
  type ProblemDetail,
  type ProblemSummary,
  problemDetailSchema,
  problemSummarySchema,
  type SubmissionAccepted,
  type SubmissionDetail,
  type SubmissionSummary,
  submissionAcceptedSchema,
  submissionDetailSchema,
  submissionSummarySchema,
} from '@algovio/contracts';
import type { z } from 'zod';

/** Empty by default: the dev server proxies `/api` to the backend. */
export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '';

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly detail?: unknown,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

async function request<T>(
  path: string,
  schema: z.ZodType<T>,
  init?: RequestInit & { json?: unknown },
): Promise<T> {
  const { json, ...rest } = init ?? {};
  const response = await fetch(`${API_BASE_URL}/api/v1${path}`, {
    ...rest,
    headers: {
      accept: 'application/json',
      ...(json === undefined ? {} : { 'content-type': 'application/json' }),
      ...rest.headers,
    },
    ...(json === undefined ? {} : { body: JSON.stringify(json) }),
  });

  const body: unknown = await response.json().catch(() => null);

  if (!response.ok) {
    const message =
      body && typeof body === 'object' && 'detail' in body && typeof body.detail === 'string'
        ? body.detail
        : `Request failed with status ${response.status}`;
    throw new ApiError(response.status, message, body);
  }

  return schema.parse(body);
}

export const api = {
  listProblems: (language?: Language) =>
    request(
      language ? `/problems?language=${language}` : '/problems',
      problemSummarySchema.array(),
    ),

  getProblem: (slug: string) => request(`/problems/${slug}`, problemDetailSchema),

  run: (slug: string, sourceCode: string, language: Language) =>
    request(`/problems/${slug}/run`, submissionAcceptedSchema, {
      method: 'POST',
      json: { sourceCode, language },
    }),

  submit: (slug: string, sourceCode: string, language: Language) =>
    request(`/problems/${slug}/submit`, submissionAcceptedSchema, {
      method: 'POST',
      json: { sourceCode, language },
    }),

  getSubmission: (submissionId: string) =>
    request(`/submissions/${submissionId}`, submissionDetailSchema),

  listSubmissions: (slug: string) =>
    request(`/problems/${slug}/submissions`, submissionSummarySchema.array()),
};

export function submissionEventsUrl(submissionId: string): string {
  return `${API_BASE_URL}/api/v1/submissions/${submissionId}/events`;
}

export type {
  Language,
  ProblemDetail,
  ProblemSummary,
  SubmissionAccepted,
  SubmissionDetail,
  SubmissionSummary,
};
