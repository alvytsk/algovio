/**
 * Shared Algovio contracts for TypeScript consumers.
 *
 * These mirror `packages/contracts/algovio_contracts` on the Python side. The
 * two are kept in sync by hand and by the backend contract tests; there is
 * deliberately no code-generation pipeline yet.
 */
export * from './enums.ts';
export * from './execution.ts';
export * from './problems.ts';
export * from './sse.ts';
export * from './submissions.ts';
