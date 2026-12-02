# Offline site format samples

The `104/`, `yourator/`, and `cake/` JSON files are synthetic API responses
modeled on the inline adapter tests. Company names, job IDs, and URL paths are
invented; no live sites were fetched. Yourator's `search_*` files cover its
separate v3 search API; the other Yourator files include the v4 `payload` wrapper.

Each API has a valid page, a valid empty page, and a page with renamed fields.
The format detection tests also mutate these samples to cover individual missing
fields, malformed entities, and the strict majority failure threshold.

Required contracts:

- 104: `data` list and integer `metadata.pagination.lastPage`; each job needs
  `jobName` (or `jobNameSnippet`), `custName`, and `link.job`.
- Yourator v4: `payload` object with `jobs` list, boolean `hasMore`, and positive
  integer `nextPage` when more pages exist. Jobs need `name`, `company.brand`,
  and either `path` or both `company.path` and `id`.
- Yourator v3: `jobs` list; each job needs `name`, `company.brand`, `company.enName`,
  and `id` to construct the job URL.
- Cake: existing strict `data`, `total_pages`, and `current_page` checks; each
  job additionally needs `title`, `path`, `page.name`, and `page.path`.

Required text must be nonblank strings. Container types that would prevent
parsing (`pcSkills`, Yourator tags/category/location objects, and Cake salary)
are also checked. Invalid entities are skipped unless more than half of a
nonempty page is invalid, in which case parsing raises `RuntimeError`
with the site name, failing fields, and a format change hint. Validation runs
before keyword filtering, so valid nonmatching jobs do not count as failures.
