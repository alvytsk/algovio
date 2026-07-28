/**
 * Monaco, bundled locally.
 *
 * `@monaco-editor/react` loads the editor from a CDN by default. That would
 * make the app unusable offline and on a locked-down network, so the real
 * `monaco-editor` package is handed to the loader instead and its worker is
 * built by Vite.
 */
import { loader } from '@monaco-editor/react';
// The editor API plus the two languages we offer, rather than the
// `monaco-editor` barrel: that barrel pulls in every bundled language and
// their CSS, HTML and JSON workers — several megabytes we would never use.
import * as monaco from 'monaco-editor/editor/editor.api.js';
import 'monaco-editor/languages/definitions/python/register.js';
import 'monaco-editor/languages/definitions/typescript/register.js';
import editorWorker from 'monaco-editor/editor/editor.worker.js?worker';
// The TypeScript language service lives in its own entry point; importing it
// is what makes diagnostics, completion and `typescriptDefaults` exist.
import {
  ScriptTarget,
  typescriptDefaults,
} from 'monaco-editor/languages/features/typescript/register.js';
// Fetched lazily by Monaco, and only when a TypeScript model exists — a
// Python-only user never downloads it.
import tsWorker from 'monaco-editor/languages/features/typescript/ts.worker.js?worker';

declare global {
  interface Window {
    MonacoEnvironment?: monaco.Environment;
  }
}

export const EDITOR_THEME = 'algovio-dark';

let configured = false;

export function configureMonaco(): void {
  if (configured) return;
  configured = true;

  window.MonacoEnvironment = {
    // Python needs no language server, only the core editor worker.
    getWorker: (_id, label) =>
      label === 'typescript' || label === 'javascript' ? new tsWorker() : new editorWorker(),
  };

  typescriptDefaults.setCompilerOptions({
    target: ScriptTarget.ESNext,
    // Not `es2023.full`: the full libs declare the DOM, and advertising APIs
    // the sandbox's vm context does not have would be a lie the user only
    // discovers at submit time.
    lib: ['ES2023'],
    strict: true,
    noEmit: true,
    // The option that actually aligns the editor with the runtime: Node's type
    // stripping refuses enums, namespaces and parameter properties, which
    // strict/target/noEmit accept happily. Without this a user would only
    // learn at submit time. Requires TypeScript 5.8+; monaco 0.56 ships 5.9.3.
    erasableSyntaxOnly: true,
    verbatimModuleSyntax: true,
  } as Parameters<typeof typescriptDefaults.setCompilerOptions>[0]);

  // With lib: ["ES2023"] alone Monaco does not know `console`. Declaring just
  // the bounded console the sandbox provides is honest; pulling in the DOM lib
  // would advertise APIs the vm context does not have.
  typescriptDefaults.addExtraLib(
    `declare const console: {
       log(...data: unknown[]): void;
       error(...data: unknown[]): void;
       warn(...data: unknown[]): void;
       info(...data: unknown[]): void;
       debug(...data: unknown[]): void;
     };`,
    'algovio-sandbox-globals.d.ts',
  );

  monaco.editor.defineTheme(EDITOR_THEME, {
    base: 'vs-dark',
    inherit: true,
    rules: [
      { token: 'comment', foreground: '4d5768', fontStyle: 'italic' },
      { token: 'keyword', foreground: 'f0b429' },
      { token: 'string', foreground: '7dd3fc' },
      { token: 'number', foreground: '4ade80' },
    ],
    colors: {
      'editor.background': '#0c0e13',
      'editor.foreground': '#e6e9ef',
      'editorLineNumber.foreground': '#333c4a',
      'editorLineNumber.activeForeground': '#98a2b3',
      'editor.lineHighlightBackground': '#11141a',
      'editorCursor.foreground': '#f0b429',
      'editor.selectionBackground': '#222833',
      'editorIndentGuide.background1': '#171b22',
    },
  });

  loader.config({ monaco });
}
