import type { Language } from '@algovio/contracts';
import { cn } from '@/lib/cn';

const LABELS: Record<Language, string> = {
  python: 'Python',
  typescript: 'TypeScript',
};

interface LanguageSwitcherProps {
  languages: readonly Language[];
  value: Language;
  onChange: (language: Language) => void;
  disabled?: boolean;
}

/**
 * A problem offers whichever languages it was authored in, so a single-option
 * switcher is a real state rather than a degenerate one.
 */
export function LanguageSwitcher({
  languages,
  value,
  onChange,
  disabled = false,
}: LanguageSwitcherProps) {
  return (
    <fieldset className="flex gap-1" aria-label="Solution language">
      {languages.map((language) => (
        <button
          key={language}
          type="button"
          // Switching mid-execution would show one language's source beside
          // another language's pending result.
          disabled={disabled}
          aria-pressed={language === value}
          onClick={() => onChange(language)}
          className={cn(
            'rounded-sm px-2 py-1 font-mono text-[11px] transition-colors',
            language === value
              ? 'bg-graphite-800 text-graphite-100'
              : 'text-graphite-500 hover:text-graphite-300',
            disabled && 'cursor-not-allowed opacity-50',
          )}
        >
          {LABELS[language]}
        </button>
      ))}
    </fieldset>
  );
}
