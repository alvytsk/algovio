import { cva, type VariantProps } from 'class-variance-authority';
import type { ButtonHTMLAttributes } from 'react';
import { cn } from '@/lib/cn';

const button = cva(
  'inline-flex items-center justify-center gap-2 rounded-sm font-medium transition-colors ' +
    'disabled:pointer-events-none disabled:opacity-40 focus-visible:outline-2 ' +
    'focus-visible:outline-offset-2 focus-visible:outline-solder-500',
  {
    variants: {
      variant: {
        primary: 'bg-solder-500 text-graphite-950 hover:bg-solder-400',
        outline:
          'border border-graphite-700 bg-graphite-850 text-graphite-100 hover:border-graphite-600 hover:bg-graphite-800',
        ghost: 'text-graphite-300 hover:bg-graphite-850 hover:text-graphite-100',
      },
      size: {
        sm: 'h-8 px-3 text-xs',
        md: 'h-9 px-4 text-sm',
        lg: 'h-11 px-6 text-sm',
      },
    },
    defaultVariants: { variant: 'primary', size: 'md' },
  },
);

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof button>;

export function Button({ className, variant, size, ...props }: ButtonProps) {
  return <button className={cn(button({ variant, size }), className)} {...props} />;
}
