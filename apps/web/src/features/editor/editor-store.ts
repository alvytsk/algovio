/**
 * Unsent code, kept per problem.
 *
 * Losing half an hour of work to an accidental reload is the fastest way to
 * make someone distrust a practice tool, so drafts survive in localStorage
 * until the user explicitly resets them.
 */
import { create } from 'zustand';
import { persist } from 'zustand/middleware';

interface EditorStore {
  drafts: Record<string, string>;
  setDraft: (slug: string, code: string) => void;
  clearDraft: (slug: string) => void;
}

export const useEditorStore = create<EditorStore>()(
  persist(
    (set) => ({
      drafts: {},
      setDraft: (slug, code) => set((state) => ({ drafts: { ...state.drafts, [slug]: code } })),
      clearDraft: (slug) =>
        set((state) => {
          const { [slug]: _removed, ...rest } = state.drafts;
          return { drafts: rest };
        }),
    }),
    { name: 'algovio.drafts' },
  ),
);
