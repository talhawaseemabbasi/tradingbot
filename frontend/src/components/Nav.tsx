import { PAGES, hashForPage, type PageId } from '../routing';

/**
 * Page navigation: plain links to "#/<page>" (hash routing). A 3-column grid on narrow screens (5 from
 * `sm`) so every page is visible at 375 px without horizontal scrolling; a single row from `lg`.
 */
export function Nav({ active }: { active: PageId }) {
  return (
    <nav aria-label="Pages" className="border-b border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
      <ul className="mx-auto grid max-w-[1600px] grid-cols-3 gap-1 sm:grid-cols-5 px-2 py-1.5 sm:px-4 lg:flex lg:flex-wrap lg:gap-1.5 lg:px-6">
        {PAGES.map((p) => {
          const current = p.id === active;
          return (
            <li key={p.id} className="min-w-0">
              <a
                href={hashForPage(p.id)}
                aria-current={current ? 'page' : undefined}
                className={`block truncate rounded-md px-2 py-1.5 text-center text-xs font-medium outline-none focus-visible:ring-2 focus-visible:ring-blue-500 lg:px-3 lg:text-sm ${
                  current
                    ? 'bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900'
                    : 'text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900 dark:text-zinc-300 dark:hover:bg-zinc-800 dark:hover:text-white'
                }`}
                title={p.label}
              >
                <span className="lg:hidden">{p.short}</span>
                <span className="hidden lg:inline">{p.label}</span>
              </a>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
