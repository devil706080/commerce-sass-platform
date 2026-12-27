import { useState } from "react";
import { paginate } from "../../../../../packages/ui/pagination";

export function usePagination<T>(items: T[], filter = "") {
  const [selection, select] = useState({ filter, page: 1 });
  const { page, pages, start, end, numbers, rows } = paginate(items, selection.filter === filter ? selection.page : 1);
  if (selection.filter !== filter || page !== selection.page) select({ filter, page });
  function go(next: number) {
    select({ filter, page: next });
    document.querySelector(".catalogue-list")?.scrollIntoView({ block: "start" });
  }
  const navigation = pages > 1 && <nav className="list-pages" aria-label="Catalogue pages">
    <span aria-live="polite">{start + 1}&ndash;{end} of {items.length}</span>
    <div>
      <button type="button" disabled={page === 1} onClick={() => go(page - 1)}>Previous</button>
      {numbers.map(number =>
        <button type="button" key={number} aria-current={page === number ? "page" : undefined}
          aria-label={`Page ${number}`} onClick={() => go(number)}>{number}</button>)}
      <button type="button" disabled={page === pages} onClick={() => go(page + 1)}>Next</button>
    </div>
  </nav>;
  return { rows, navigation };
}
