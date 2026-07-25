import { cva, type VariantProps } from 'class-variance-authority';
import type { HTMLAttributes } from 'react';
import { cn } from '@/lib/cn';

const badge = cva(
  'inline-flex items-center gap-1.5 rounded-sm border px-2 py-0.5 font-mono text-[11px] ' +
    'uppercase tracking-[0.12em]',
  {
    variants: {
      tone: {
        neutral: 'border-graphite-700 bg-graphite-850 text-graphite-300',
        pass: 'border-pass-600 bg-pass-600/15 text-pass-400',
        fail: 'border-fail-600 bg-fail-600/15 text-fail-400',
        warn: 'border-warn-600 bg-warn-600/15 text-warn-400',
        info: 'border-info-600 bg-info-600/15 text-info-400',
        brand: 'border-solder-600 bg-solder-600/15 text-solder-400',
      },
    },
    defaultVariants: { tone: 'neutral' },
  },
);

export type BadgeTone = NonNullable<VariantProps<typeof badge>['tone']>;

export type BadgeProps = HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badge>;

export function Badge({ className, tone, ...props }: BadgeProps) {
  return <span className={cn(badge({ tone }), className)} {...props} />;
}
