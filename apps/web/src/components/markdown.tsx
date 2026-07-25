/**
 * A deliberately small Markdown renderer.
 *
 * Problem statements are authored in this repository, so the goal is not to
 * support all of CommonMark — it is to render *our* subset without ever
 * touching `dangerouslySetInnerHTML`. Everything below produces React
 * elements, so a statement can never inject markup.
 *
 * Supported: `##` headings, paragraphs, `-` lists, fenced code blocks, and
 * inline `code`, `**bold**` and `*italic*`.
 */
import { Fragment, type ReactNode } from 'react';

const INLINE = /(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*)/g;

function renderInline(text: string): ReactNode[] {
  return text.split(INLINE).map((part, index) => {
    const key = `${index}-${part}`;
    if (part.startsWith('`') && part.endsWith('`') && part.length > 1) {
      return (
        <code
          key={key}
          className="rounded-xs bg-graphite-800 px-1 py-0.5 font-mono text-[0.85em] text-solder-400"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    if (part.startsWith('**') && part.endsWith('**') && part.length > 3) {
      return (
        <strong key={key} className="font-semibold text-graphite-100">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return (
        <em key={key} className="text-graphite-200 italic">
          {part.slice(1, -1)}
        </em>
      );
    }
    return <Fragment key={key}>{part}</Fragment>;
  });
}

type Block =
  | { kind: 'heading'; level: 2 | 3; text: string }
  | { kind: 'paragraph'; text: string }
  | { kind: 'list'; items: string[] }
  | { kind: 'code'; code: string };

function parse(markdown: string): Block[] {
  const blocks: Block[] = [];
  const lines = markdown.replaceAll('\r\n', '\n').split('\n');

  let paragraph: string[] = [];
  let list: string[] = [];
  let code: string[] | null = null;

  const flushParagraph = () => {
    if (paragraph.length) blocks.push({ kind: 'paragraph', text: paragraph.join(' ') });
    paragraph = [];
  };
  const flushList = () => {
    if (list.length) blocks.push({ kind: 'list', items: list });
    list = [];
  };

  for (const line of lines) {
    if (line.startsWith('```')) {
      if (code === null) {
        flushParagraph();
        flushList();
        code = [];
      } else {
        blocks.push({ kind: 'code', code: code.join('\n') });
        code = null;
      }
      continue;
    }
    if (code !== null) {
      code.push(line);
      continue;
    }

    const heading = /^(#{2,3})\s+(.*)$/.exec(line);
    if (heading?.[1] && heading[2]) {
      flushParagraph();
      flushList();
      blocks.push({ kind: 'heading', level: heading[1].length === 2 ? 2 : 3, text: heading[2] });
      continue;
    }

    const item = /^[-*]\s+(.*)$/.exec(line);
    if (item?.[1]) {
      flushParagraph();
      list.push(item[1]);
      continue;
    }

    if (line.trim() === '') {
      flushParagraph();
      flushList();
      continue;
    }

    flushList();
    paragraph.push(line.trim());
  }

  flushParagraph();
  flushList();
  if (code !== null) blocks.push({ kind: 'code', code: code.join('\n') });

  return blocks;
}

export function Markdown({ children }: { children: string }) {
  return (
    <div className="space-y-4 text-sm leading-relaxed text-graphite-300">
      {parse(children).map((block, index) => {
        const key = `${block.kind}-${index}`;
        switch (block.kind) {
          case 'heading':
            return block.level === 2 ? (
              <h2
                key={key}
                className="pt-2 font-mono text-[11px] uppercase tracking-[0.18em] text-graphite-400"
              >
                {block.text}
              </h2>
            ) : (
              <h3 key={key} className="font-medium text-graphite-200">
                {block.text}
              </h3>
            );
          case 'list':
            return (
              <ul key={key} className="space-y-1.5 pl-4">
                {block.items.map((item) => (
                  <li key={item} className="list-disc marker:text-graphite-600">
                    {renderInline(item)}
                  </li>
                ))}
              </ul>
            );
          case 'code':
            return (
              <pre
                key={key}
                className="overflow-x-auto rounded-sm border border-graphite-800 bg-graphite-950 p-3 font-mono text-xs text-graphite-200"
              >
                {block.code}
              </pre>
            );
          default:
            return <p key={key}>{renderInline(block.text)}</p>;
        }
      })}
    </div>
  );
}
