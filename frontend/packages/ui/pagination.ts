export const pageSize = 10;

export function paginate<T>(items: T[], requested: number, size = pageSize) {
  const pages = Math.ceil(items.length / size);
  const page = Number.isSafeInteger(requested) ? Math.max(1, Math.min(requested, pages)) : 1;
  const start = (page - 1) * size;
  const end = Math.min(start + size, items.length);
  const first = Math.max(1, Math.min(page - 2, pages - 4));
  const numbers = Array.from({ length: Math.min(pages, 5) }, (_, index) => first + index);
  return { page, pages, start, end, numbers, rows: items.slice(start, end) };
}
