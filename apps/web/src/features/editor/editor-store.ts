/**
 * Unsent code, kept per problem and per language.
 *
 * Losing half an hour of work to an accidental reload is the fastest way to
 * make someone distrust a practice tool, so drafts survive in localStorage
 * until the user explicitly resets them.
 *
 * The key includes the language: keying by slug alone would hand someone their
 * Python draft the moment they switched to TypeScript.
 */
import type { Language } from '@algovio/contracts';
import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export const DRAFTS_VERSION = 2;

export function draftKey(slug: string, language: Language): string {
  return `${slug}:${language}`;
}

interface EditorStore {
  drafts: Record<string, string>;
  setDraft: (slug: string, language: Language, code: string) => void;
  clearDraft: (slug: string, language: Language) => void;
}

/**
 * v1 keyed drafts by slug alone, and every one of them was Python.
 *
 * Persisted state is untrusted input — it survives across deploys and can be
 * edited by hand — so only string values are carried over.
 */
export function migrateDrafts(
  persisted: unknown,
  version: number,
): { drafts: Record<string, string> } {
  if (version >= DRAFTS_VERSION) {
    return persisted as { drafts: Record<string, string> };
  }
  const drafts: Record<string, string> = {};
  if (persisted && typeof persisted === 'object' && 'drafts' in persisted) {
    const previous = (persisted as { drafts: unknown }).drafts;
    if (previous && typeof previous === 'object' && !Array.isArray(previous)) {
      for (const [slug, code] of Object.entries(previous as Record<string, unknown>)) {
        if (typeof code === 'string') drafts[draftKey(slug, 'python')] = code;
      }
    }
  }
  return { drafts };
}

export const useEditorStore = create<EditorStore>()(
  persist(
    (set) => ({
      drafts: {},
      setDraft: (slug, language, code) =>
        set((state) => ({ drafts: { ...state.drafts, [draftKey(slug, language)]: code } })),
      clearDraft: (slug, language) =>
        set((state) => {
          const { [draftKey(slug, language)]: _removed, ...rest } = state.drafts;
          return { drafts: rest };
        }),
    }),
    { name: 'algovio.drafts', version: DRAFTS_VERSION, migrate: migrateDrafts },
  ),
);
