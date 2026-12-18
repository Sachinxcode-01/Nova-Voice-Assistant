import { For, Show, createMemo, createSignal, onCleanup, type JSX } from 'solid-js';
import { Dynamic } from 'solid-js/web';
import { Check, Copy } from 'lucide-solid';
import { copyText } from '../../lib/clipboard';

type InlineNode =
  | { type: 'text'; value: string }
  | { type: 'br' }
  | { type: 'code'; value: string }
  | { type: 'bold'; children: InlineNode[] }
  | { type: 'italic'; children: InlineNode[] }
  | { type: 'strike'; children: InlineNode[] }
  | { type: 'link'; href: string; children: InlineNode[] };

type BlockNode =
  | { type: 'code'; lang: string; code: string }
  | { type: 'heading'; level: number; children: InlineNode[] }
  | { type: 'paragraph'; children: InlineNode[] }
  | { type: 'list'; ordered: boolean; items: InlineNode[][] }
  | { type: 'blockquote'; children: InlineNode[] }
  | { type: 'hr' };

function parseInline(input: string): InlineNode[] {
  const nodes: InlineNode[] = [];
  let text = '';
  let i = 0;

  const flush = () => {
    if (text) {
      nodes.push({ type: 'text', value: text });
      text = '';
    }
  };

  while (i < input.length) {
    const ch = input[i];

    if (ch === '\n') {
      flush();
      nodes.push({ type: 'br' });
      i += 1;
      continue;
    }

    if (ch === '\\' && i + 1 < input.length) {
      text += input[i + 1];
      i += 2;
      continue;
    }

    if (ch === '`') {
      const end = input.indexOf('`', i + 1);
      if (end !== -1) {
        flush();
        nodes.push({ type: 'code', value: input.slice(i + 1, end) });
        i = end + 1;
        continue;
      }
    }

    if ((ch === '*' || ch === '_') && input[i + 1] === ch) {
      const marker = ch + ch;
      const end = input.indexOf(marker, i + 2);
      if (end !== -1 && end > i + 2) {
        flush();
        nodes.push({ type: 'bold', children: parseInline(input.slice(i + 2, end)) });
        i = end + 2;
        continue;
      }
    }

    if (ch === '~' && input[i + 1] === '~') {
      const end = input.indexOf('~~', i + 2);
      if (end !== -1 && end > i + 2) {
        flush();
        nodes.push({ type: 'strike', children: parseInline(input.slice(i + 2, end)) });
        i = end + 2;
        continue;
      }
    }

    if (ch === '*' || ch === '_') {
      const prev = i === 0 ? '' : input[i - 1];
      const next = input[i + 1] ?? '';
      const insideWord = ch === '_' && /\w/.test(prev) && /\w/.test(next);
      if (!insideWord) {
        const end = input.indexOf(ch, i + 1);
        if (end !== -1 && end > i + 1) {
          flush();
          nodes.push({ type: 'italic', children: parseInline(input.slice(i + 1, end)) });
          i = end + 1;
          continue;
        }
      }
    }

    if (ch === '[') {
      const closeBracket = input.indexOf(']', i + 1);
      if (closeBracket !== -1 && input[closeBracket + 1] === '(') {
        const closeParen = input.indexOf(')', closeBracket + 2);
        if (closeParen !== -1) {
          const label = input.slice(i + 1, closeBracket);
          const href = input.slice(closeBracket + 2, closeParen).trim();
          if (/^(https?:|mailto:)/i.test(href)) {
            flush();
            nodes.push({ type: 'link', href, children: parseInline(label) });
            i = closeParen + 1;
            continue;
          }
        }
      }
    }

    text += ch;
    i += 1;
  }

  flush();
  return nodes;
}

const FENCE_RE = /^\s*```\s*([\w+#.-]*)\s*$/;
const HEADING_RE = /^\s{0,3}(#{1,6})\s+(.*)$/;
const HR_RE = /^\s*(---+|\*\*\*+|___+)\s*$/;
const QUOTE_RE = /^\s*>\s?/;
const UL_RE = /^\s*[-*+]\s+/;
const OL_RE = /^\s*\d+[.)]\s+/;

function isBlockStart(line: string): boolean {
  return (
    FENCE_RE.test(line) ||
    HEADING_RE.test(line) ||
    HR_RE.test(line) ||
    QUOTE_RE.test(line) ||
    UL_RE.test(line) ||
    OL_RE.test(line)
  );
}

function parseBlocks(source: string): BlockNode[] {
  const lines = source.replace(/\r\n?/g, '\n').split('\n');
  const blocks: BlockNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    if (!line.trim()) {
      i += 1;
      continue;
    }

    const fence = line.match(FENCE_RE);
    if (fence) {
      const lang = fence[1] || '';
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) {
        codeLines.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) i += 1;
      blocks.push({ type: 'code', lang, code: codeLines.join('\n') });
      continue;
    }

    const heading = line.match(HEADING_RE);
    if (heading) {
      blocks.push({
        type: 'heading',
        level: heading[1].length,
        children: parseInline(heading[2].trim()),
      });
      i += 1;
      continue;
    }

    if (HR_RE.test(line)) {
      blocks.push({ type: 'hr' });
      i += 1;
      continue;
    }

    if (QUOTE_RE.test(line)) {
      const quoteLines: string[] = [];
      while (i < lines.length && QUOTE_RE.test(lines[i])) {
        quoteLines.push(lines[i].replace(QUOTE_RE, ''));
        i += 1;
      }
      blocks.push({ type: 'blockquote', children: parseInline(quoteLines.join('\n')) });
      continue;
    }

    if (UL_RE.test(line)) {
      const items: InlineNode[][] = [];
      while (i < lines.length && UL_RE.test(lines[i])) {
        items.push(parseInline(lines[i].replace(UL_RE, '')));
        i += 1;
      }
      blocks.push({ type: 'list', ordered: false, items });
      continue;
    }

    if (OL_RE.test(line)) {
      const items: InlineNode[][] = [];
      while (i < lines.length && OL_RE.test(lines[i])) {
        items.push(parseInline(lines[i].replace(OL_RE, '')));
        i += 1;
      }
      blocks.push({ type: 'list', ordered: true, items });
      continue;
    }

    const paraLines: string[] = [];
    while (i < lines.length && lines[i].trim() && !isBlockStart(lines[i])) {
      paraLines.push(lines[i]);
      i += 1;
    }
    blocks.push({ type: 'paragraph', children: parseInline(paraLines.join('\n')) });
  }

  return blocks;
}

function renderInline(nodes: InlineNode[]): JSX.Element {
  return (
    <For each={nodes}>
      {(node) => {
        switch (node.type) {
          case 'text':
            return node.value;
          case 'br':
            return <br />;
          case 'code':
            return <code class="md-inline-code">{node.value}</code>;
          case 'bold':
            return <strong>{renderInline(node.children)}</strong>;
          case 'italic':
            return <em>{renderInline(node.children)}</em>;
          case 'strike':
            return <del>{renderInline(node.children)}</del>;
          case 'link':
            return (
              <a class="md-link" href={node.href} target="_blank" rel="noopener noreferrer">
                {renderInline(node.children)}
              </a>
            );
        }
      }}
    </For>
  );
}

function CodeBlock(props: { lang: string; code: string }) {
  const [copied, setCopied] = createSignal(false);
  let timer: number | undefined;

  onCleanup(() => window.clearTimeout(timer));

  const handleCopy = async () => {
    const ok = await copyText(props.code);
    if (!ok) return;
    setCopied(true);
    window.clearTimeout(timer);
    timer = window.setTimeout(() => setCopied(false), 1600);
  };

  return (
    <div class="md-code">
      <div class="md-code__bar">
        <span class="md-code__lang">{props.lang || 'code'}</span>
        <button
          type="button"
          class="md-copy-btn"
          onClick={handleCopy}
          aria-label={copied() ? 'Code copied' : 'Copy code'}
        >
          <Show when={copied()} fallback={<Copy size={13} />}>
            <Check size={13} />
          </Show>
          <span>{copied() ? 'Copied' : 'Copy'}</span>
        </button>
      </div>
      <pre class="md-code__pre">
        <code>{props.code}</code>
      </pre>
    </div>
  );
}

export function MarkdownMessage(props: { text: string }) {
  const blocks = createMemo(() => parseBlocks(props.text ?? ''));

  return (
    <div class="md-body">
      <For each={blocks()}>
        {(block) => {
          switch (block.type) {
            case 'code':
              return <CodeBlock lang={block.lang} code={block.code} />;
            case 'heading': {
              const level = Math.min(6, Math.max(1, block.level));
              return (
                <Dynamic
                  component={`h${level}`}
                  class={`md-heading md-heading--${level}`}
                >
                  {renderInline(block.children)}
                </Dynamic>
              );
            }
            case 'paragraph':
              return <p class="md-paragraph">{renderInline(block.children)}</p>;
            case 'list':
              return block.ordered ? (
                <ol class="md-list md-list--ordered">
                  <For each={block.items}>{(item) => <li>{renderInline(item)}</li>}</For>
                </ol>
              ) : (
                <ul class="md-list">
                  <For each={block.items}>{(item) => <li>{renderInline(item)}</li>}</For>
                </ul>
              );
            case 'blockquote':
              return <blockquote class="md-quote">{renderInline(block.children)}</blockquote>;
            case 'hr':
              return <hr class="md-hr" />;
          }
        }}
      </For>
    </div>
  );
}
