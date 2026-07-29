import type { Language } from '@algovio/contracts';
import Editor from '@monaco-editor/react';
import { useEffect } from 'react';
import { configureMonaco, EDITOR_THEME } from './monaco';

const MONACO_LANGUAGE: Record<Language, string> = {
  python: 'python',
  typescript: 'typescript',
};

interface CodeEditorProps {
  value: string;
  onChange: (value: string) => void;
  language: Language;
  /**
   * A stable per-language model path.
   *
   * This is what keeps undo history separate. Mutating one model's value and
   * language instead would let Ctrl-Z restore Python source into the
   * TypeScript editor.
   */
  path: string;
  readOnly?: boolean;
}

export function CodeEditor({ value, onChange, language, path, readOnly = false }: CodeEditorProps) {
  useEffect(configureMonaco, []);

  return (
    <Editor
      language={MONACO_LANGUAGE[language]}
      path={path}
      theme={EDITOR_THEME}
      value={value}
      onChange={(next) => onChange(next ?? '')}
      loading={<div className="p-4 font-mono text-xs text-graphite-400">Loading editor…</div>}
      options={{
        readOnly,
        fontFamily: "'JetBrains Mono Variable', ui-monospace, monospace",
        fontSize: 13,
        lineHeight: 21,
        minimap: { enabled: false },
        scrollBeyondLastLine: false,
        automaticLayout: true,
        tabSize: language === 'typescript' ? 2 : 4,
        insertSpaces: true,
        renderLineHighlight: 'gutter',
        smoothScrolling: true,
        padding: { top: 12, bottom: 12 },
        scrollbar: { verticalScrollbarSize: 10, horizontalScrollbarSize: 10 },
      }}
    />
  );
}
