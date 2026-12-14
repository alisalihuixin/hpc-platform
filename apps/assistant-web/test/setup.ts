/**
 * Vitest setup shim.
 *
 * jsdom 25+ exposes ``globalThis.localStorage`` as a Storage-like object but
 * its methods come through as non-function getters in some vitest runs, so
 * ``localStorage.clear()`` throws ``is not a function``.  Replace it with a
 * plain in-memory object that behaves like a tiny Storage instance.
 */
class MemoryStorage implements Storage {
  private store = new Map<string, string>()
  get length(): number {
    return this.store.size
  }
  clear(): void {
    this.store.clear()
  }
  getItem(key: string): string | null {
    return this.store.has(key) ? this.store.get(key)! : null
  }
  key(index: number): string | null {
    return [...this.store.keys()][index] ?? null
  }
  removeItem(key: string): void {
    this.store.delete(key)
  }
  setItem(key: string, value: string): void {
    this.store.set(key, value)
  }
}

Object.defineProperty(globalThis, 'localStorage', {
  value: new MemoryStorage(),
  writable: true,
  configurable: true,
})
