import { useMemo, useState } from 'react';
import { Check, Copy } from 'lucide-react';

export type CodeLanguage = 'json' | 'typescript' | 'javascript' | 'python' | 'bash' | 'text';

interface CodeBlockProps {
  code: string;
  language?: CodeLanguage;
  /** Optional filename / caption shown in the header bar. */
  title?: string;
  showLineNumbers?: boolean;
  /** Max height before the block scrolls. */
  maxHeight?: string;
  /** Hide the copy button. */
  hideCopy?: boolean;
  className?: string;
}

interface Token {
  text: string;
  className: string;
}

const TOKEN_STYLES = {
  keyword: 'text-purple-400',
  string: 'text-green-400',
  number: 'text-amber-400',
  comment: 'text-gray-500 italic',
  property: 'text-sky-300',
  punctuation: 'text-gray-400',
  boolean: 'text-orange-400',
  plain: 'text-gray-200',
} as const;

const KEYWORDS: Record<CodeLanguage, string[]> = {
  json: [],
  typescript: [
    'import', 'from', 'export', 'default', 'const', 'let', 'var', 'function', 'return',
    'if', 'else', 'for', 'while', 'class', 'extends', 'new', 'await', 'async', 'try',
    'catch', 'finally', 'throw', 'type', 'interface', 'enum', 'as', 'of', 'in', 'typeof',
  ],
  javascript: [
    'import', 'from', 'export', 'default', 'const', 'let', 'var', 'function', 'return',
    'if', 'else', 'for', 'while', 'class', 'extends', 'new', 'await', 'async', 'try',
    'catch', 'finally', 'throw', 'typeof', 'of', 'in',
  ],
  python: [
    'import', 'from', 'def', 'class', 'return', 'if', 'elif', 'else', 'for', 'while',
    'try', 'except', 'finally', 'raise', 'with', 'as', 'lambda', 'yield', 'await',
    'async', 'pass', 'break', 'continue', 'not', 'and', 'or', 'is', 'in', 'None',
    'True', 'False', 'self',
  ],
  bash: [
    'echo', 'cd', 'ls', 'export', 'source', 'if', 'then', 'fi', 'for', 'do', 'done',
    'while', 'function', 'return', 'sudo', 'curl', 'git', 'npm', 'pip', 'python',
  ],
  text: [],
};

/**
 * Minimal single-pass tokenizer.
 *
 * Deliberately small: highlighting agent output and JSON payloads does not
 * justify pulling a full highlighter into the bundle.
 */
function tokenize(code: string, language: CodeLanguage): Token[] {
  if (language === 'text') return [{ text: code, className: TOKEN_STYLES.plain }];

  const keywords = new Set(KEYWORDS[language]);
  const commentPrefix = language === 'python' || language === 'bash' ? '#' : '//';
  const tokens: Token[] = [];

  let index = 0;
  let buffer = '';

  const flush = () => {
    if (!buffer) return;
    const isKeyword = keywords.has(buffer);
    const isNumber = /^-?\d+(\.\d+)?$/.test(buffer);
    const isBoolean = buffer === 'true' || buffer === 'false' || buffer === 'null';

    tokens.push({
      text: buffer,
      className: isKeyword
        ? TOKEN_STYLES.keyword
        : isNumber
          ? TOKEN_STYLES.number
          : isBoolean
            ? TOKEN_STYLES.boolean
            : TOKEN_STYLES.plain,
    });
    buffer = '';
  };

  while (index < code.length) {
    const char = code[index];

    // Comments run to end of line.
    if (code.startsWith(commentPrefix, index)) {
      flush();
      const end = code.indexOf('\n', index);
      const stop = end === -1 ? code.length : end;
      tokens.push({ text: code.slice(index, stop), className: TOKEN_STYLES.comment });
      index = stop;
      continue;
    }

    // Strings.
    if (char === '"' || char === "'" || char === '`') {
      flush();
      let end = index + 1;
      while (end < code.length) {
        if (code[end] === '\\') {
          end += 2;
          continue;
        }
        if (code[end] === char) break;
        end += 1;
      }
      const literal = code.slice(index, Math.min(end + 1, code.length));

      // In JSON a quoted token immediately followed by ':' is a key.
      const rest = code.slice(end + 1);
      const isProperty = language === 'json' && /^\s*:/.test(rest);

      tokens.push({
        text: literal,
        className: isProperty ? TOKEN_STYLES.property : TOKEN_STYLES.string,
      });
      index = end + 1;
      continue;
    }

    // Identifier / number characters accumulate into the buffer.
    if (/[A-Za-z0-9_$.-]/.test(char)) {
      buffer += char;
      index += 1;
      continue;
    }

    flush();
    tokens.push({
      text: char,
      className: /[{}[\]():,;=<>+*/|&!?]/.test(char) ? TOKEN_STYLES.punctuation : TOKEN_STYLES.plain,
    });
    index += 1;
  }

  flush();
  return tokens;
}

export default function CodeBlock({
  code,
  language = 'text',
  title,
  showLineNumbers = false,
  maxHeight = '420px',
  hideCopy = false,
  className = '',
}: CodeBlockProps) {
  const [copied, setCopied] = useState(false);

  const lines = useMemo(() => {
    const rawLines = code.replace(/\n$/, '').split('\n');
    return rawLines.map(line => tokenize(line, language));
  }, [code, language]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  }

  const gutterWidth = String(lines.length).length;

  return (
    <div
      className={`rounded-xl border border-gray-800 bg-gray-950 overflow-hidden ${className}`}
    >
      {(title || !hideCopy) && (
        <div className="flex items-center justify-between px-4 py-2 border-b border-gray-800 bg-gray-900">
          <span className="text-xs font-medium text-gray-400 font-mono truncate">
            {title ?? language}
          </span>

          {!hideCopy && (
            <button
              onClick={copy}
              className="flex items-center gap-1.5 px-2 py-1 rounded-md text-xs font-medium text-gray-400 hover:text-gray-200 hover:bg-gray-800 transition-colors"
            >
              {copied ? (
                <>
                  <Check className="w-3.5 h-3.5 text-green-400" />
                  Copied
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5" />
                  Copy
                </>
              )}
            </button>
          )}
        </div>
      )}

      <pre
        className="overflow-auto p-4 text-xs leading-relaxed font-mono"
        style={{ maxHeight }}
      >
        <code>
          {lines.map((tokens, lineIndex) => (
            <div key={lineIndex} className="whitespace-pre">
              {showLineNumbers && (
                <span
                  className="inline-block select-none text-gray-600 mr-4 text-right"
                  style={{ width: `${gutterWidth}ch` }}
                >
                  {lineIndex + 1}
                </span>
              )}
              {tokens.length === 0 ? (
                <span> </span>
              ) : (
                tokens.map((token, tokenIndex) => (
                  <span key={tokenIndex} className={token.className}>
                    {token.text}
                  </span>
                ))
              )}
            </div>
          ))}
        </code>
      </pre>
    </div>
  );
}
