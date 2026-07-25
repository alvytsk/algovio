import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach, vi } from 'vitest';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

/**
 * A real `Storage`.
 *
 * Recent Node versions expose a global `localStorage` that jsdom does not
 * replace and that throws unless the process was started with
 * `--localstorage-file`. The draft store persists through `localStorage`, so
 * tests get a working in-memory implementation instead.
 */
class MemoryStorage implements Storage {
  private entries = new Map<string, string>();

  get length(): number {
    return this.entries.size;
  }

  clear(): void {
    this.entries.clear();
  }

  getItem(key: string): string | null {
    return this.entries.get(key) ?? null;
  }

  key(index: number): string | null {
    return [...this.entries.keys()][index] ?? null;
  }

  removeItem(key: string): void {
    this.entries.delete(key);
  }

  setItem(key: string, value: string): void {
    this.entries.set(key, String(value));
  }
}

Object.defineProperty(globalThis, 'localStorage', {
  value: new MemoryStorage(),
  writable: true,
  configurable: true,
});

// jsdom has no EventSource. Component code opens one; these tests never assert
// on it, so a stub is enough to keep the page from throwing.
if (!('EventSource' in globalThis)) {
  class NoopEventSource {
    addEventListener(): void {}
    removeEventListener(): void {}
    close(): void {}
    onerror: ((event: Event) => void) | null = null;
  }
  Object.defineProperty(globalThis, 'EventSource', { value: NoopEventSource, writable: true });
}
