import Editor from '@monaco-editor/react';
import { useEffect } from 'react';
import { configureMonaco, EDITOR_THEME } from './monaco';

interface CodeEditorProps {
  value: string;
  onChange: (value: string) => void;
  readOnly?: boolean;
}

export function CodeEditor({ value, onChange, readOnly = false }: CodeEditorProps) {
  useEffect(configureMonaco, []);

  return (
    <Editor
      language="python"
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
        tabSize: 4,
        insertSpaces: true,
        renderLineHighlight: 'gutter',
        smoothScrolling: true,
        padding: { top: 12, bottom: 12 },
        scrollbar: { verticalScrollbarSize: 10, horizontalScrollbarSize: 10 },
      }}
    />
  );
}
