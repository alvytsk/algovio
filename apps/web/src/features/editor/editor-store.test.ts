import { beforeEach, describe, expect, it } from 'vitest';
import { migrateDrafts, useEditorStore } from './editor-store';

describe('draft storage', () => {
  beforeEach(() => {
    useEditorStore.setState({ drafts: {} });
  });

  it('keeps drafts for the same problem in different languages apart', () => {
    useEditorStore.getState().setDraft('two-sum', 'python', 'py');
    useEditorStore.getState().setDraft('two-sum', 'typescript', 'ts');

    expect(useEditorStore.getState().drafts['two-sum:python']).toBe('py');
    expect(useEditorStore.getState().drafts['two-sum:typescript']).toBe('ts');
  });

  it('clears only the language it was asked to clear', () => {
    useEditorStore.getState().setDraft('two-sum', 'python', 'py');
    useEditorStore.getState().setDraft('two-sum', 'typescript', 'ts');

    useEditorStore.getState().clearDraft('two-sum', 'python');

    expect(useEditorStore.getState().drafts['two-sum:python']).toBeUndefined();
    expect(useEditorStore.getState().drafts['two-sum:typescript']).toBe('ts');
  });

  it('re-keys v1 drafts as python', () => {
    expect(migrateDrafts({ drafts: { 'two-sum': 'old' } }, 1)).toEqual({
      drafts: { 'two-sum:python': 'old' },
    });
  });

  it('discards persisted values that are not strings', () => {
    expect(migrateDrafts({ drafts: { 'two-sum': 42, ok: 'kept' } }, 1)).toEqual({
      drafts: { 'ok:python': 'kept' },
    });
  });

  it('leaves an unrecognised persisted shape empty rather than throwing', () => {
    expect(migrateDrafts(null, 1)).toEqual({ drafts: {} });
    expect(migrateDrafts({ drafts: 'nope' }, 1)).toEqual({ drafts: {} });
  });
});
