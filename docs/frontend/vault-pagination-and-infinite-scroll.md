# Vault file lists — pagination + infinite scroll

**Audience:** frontend team
**TL;DR:** the API is paginated. Don't render page buttons — render an
infinite-scroll list. For large folders (1k+ files), use a virtualized
list. The pagination cursor we return is your building block.

## The bug we're seeing

Today the FE shows 50 files when a folder has 300. The 250 "missing"
files are in the database, indexed, and one extra API call away. The
backend returns:

```json
{
  "files": [ ...100 file objects... ],
  "has_more": true,
  "next_cursor": "MjAyNi0wNC0xNVQwODoxODozNS45Mzk5NzFafGJjNDg2OGQwLTk..."
}
```

The FE is reading `files` but ignoring `has_more` and `next_cursor`.
Result: the user uploads 300 CVs, scrolls through "their list" of
50, and assumes data loss.

## Why the API is paginated

Three options the backend could have taken:

| Approach | Why we didn't do it |
|---|---|
| Return everything in one response | A 5,000-file folder = ~3 MB JSON, multi-second response, broken on mobile, melts the worker memory |
| Offset pagination (`?page=3`) | Breaks under concurrent writes — if file #51 is added while you're on page 2, file #100 silently shifts and you see it twice or not at all. Also slow at high offsets in Postgres |
| **Cursor pagination** (what we do) | Stable under writes, O(1) at any depth, server stateless |

So cursor pagination is the right server primitive. The question
is what UX you build on top of it.

## Why NOT page buttons

A vault is a **file browser**, not a paginated table of records. The
user mental model is Google Drive / Dropbox / Finder — *scroll
through your files*, not "go to page 7 of your files."

If the UI ever renders `[1] [2] [3] [4] ...` page buttons in the
file list, that's wrong. It feels like 2003 forum software in a
modern file manager. Users will:

1. Not realise pagination exists (they expect to scroll).
2. If they do notice, get annoyed at the extra clicks.
3. Lose multi-select / drag-to-folder context every time they page.

## What to build instead

Three patterns, in increasing sophistication:

### Pattern 1 — "Load more" button (cheapest)

```
┌─────────────────────────────────────────┐
│  Vault > Candidate CV's                 │
├─────────────────────────────────────────┤
│  □ CV_001_Hennie_Smit.pdf      35 KB   │
│  ...                                    │
│  □ CV_100_Last_On_Page.pdf     29 KB   │
│  ┌─────────────────────────────────┐   │
│  │     Load more (200 of 300)      │   │  ← user clicks
│  └─────────────────────────────────┘   │
└─────────────────────────────────────────┘
```

Pros: zero JS magic, accessible by default, explicit user control.
Cons: extra click, breaks the "browse my files" flow.
**OK for v1 ship**, but not the long-term answer.

### Pattern 2 — Infinite scroll (what Drive / Dropbox do)

```
┌─────────────────────────────────────────┐
│  Vault > Candidate CV's                 │
├─────────────────────────────────────────┤
│  □ CV_001_Hennie_Smit.pdf      35 KB   │
│  ...                                    │
│  □ CV_100_Last_On_Page.pdf     29 KB   │
│  ┌─────────────────────────────────┐   │
│  │     Loading more…  (auto)       │   │  ← IntersectionObserver
│  └─────────────────────────────────┘   │     near bottom = fetch
└─────────────────────────────────────────┘
```

Pros: matches user expectation, no extra interaction.
Cons: "back button" UX is harder (browser scroll position).
**Recommended default.**

### Pattern 3 — Virtualized infinite scroll (5k+ files)

Same as Pattern 2 but only the rows currently in the viewport are
mounted in the DOM. Renders 100k files smoothly. **Required** for
power-user folders (deal rooms, full CV banks, contract repos).

Libraries:

* `react-window` — small, zero-deps, the classic
* `@tanstack/react-virtual` — modern, hooks-first, what most new
  React projects use

## Implementation

### Reusable hook

```ts
import { useCallback, useEffect, useState } from "react";

export type VaultFile = {
  file_id: string;
  filename: string;
  document_type: string;
  size_bytes: number;
  folder_id: string | null;
  folder: string | null;
  is_indexed: boolean;
  indexing_status: string;
  access_level: string;
  created_at: string;
};

type Page = {
  files: VaultFile[];
  has_more: boolean;
  next_cursor: string | null;
};

export function useVaultFiles(workspaceId: string, folderId: string | null) {
  const [files, setFiles] = useState<VaultFile[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(true);
  const [loading, setLoading] = useState(false);

  const fetchPage = useCallback(async (pageCursor: string | null) => {
    const url = new URL("/v1/vault/files", apiBase);
    url.searchParams.set("workspace_id", workspaceId);
    if (folderId) url.searchParams.set("folder_id", folderId);
    url.searchParams.set("limit", "200");                  // max page size
    if (pageCursor) url.searchParams.set("cursor", pageCursor);
    const r = await fetch(url.toString(), { headers: authHeaders() });
    if (r.status === 404) {
      // Folder was deleted while user was viewing it. Show empty + toast.
      return { files: [], has_more: false, next_cursor: null };
    }
    return (await r.json()) as Page;
  }, [workspaceId, folderId]);

  // Load first page when folder changes.
  useEffect(() => {
    let cancelled = false;
    setFiles([]); setCursor(null); setHasMore(true); setLoading(true);
    fetchPage(null).then(p => {
      if (cancelled) return;
      setFiles(p.files);
      setCursor(p.next_cursor);
      setHasMore(p.has_more);
      setLoading(false);
    });
    return () => { cancelled = true; };
  }, [workspaceId, folderId, fetchPage]);

  const loadMore = useCallback(async () => {
    if (loading || !hasMore) return;
    setLoading(true);
    const p = await fetchPage(cursor);
    setFiles(prev => [...prev, ...p.files]);
    setCursor(p.next_cursor);
    setHasMore(p.has_more);
    setLoading(false);
  }, [loading, hasMore, cursor, fetchPage]);

  return { files, loadMore, hasMore, loading };
}
```

### Wiring infinite scroll (Pattern 2)

```tsx
function VaultFolderView({ workspaceId, folderId }: Props) {
  const { files, loadMore, hasMore, loading } = useVaultFiles(workspaceId, folderId);
  const sentinelRef = useRef<HTMLDivElement>(null);

  // Trigger loadMore when the sentinel scrolls into view.
  useEffect(() => {
    if (!sentinelRef.current) return;
    const io = new IntersectionObserver(
      (entries) => {
        if (entries[0].isIntersecting && hasMore && !loading) {
          loadMore();
        }
      },
      { rootMargin: "300px" }   // start fetching 300px before the bottom
    );
    io.observe(sentinelRef.current);
    return () => io.disconnect();
  }, [hasMore, loading, loadMore]);

  return (
    <div className="vault-list">
      {files.map(f => <FileRow key={f.file_id} file={f} />)}
      {hasMore && (
        <div ref={sentinelRef} className="vault-list-sentinel">
          {loading ? "Loading…" : null}
        </div>
      )}
    </div>
  );
}
```

### Wiring virtualization (Pattern 3)

Using `@tanstack/react-virtual`:

```tsx
import { useVirtualizer } from "@tanstack/react-virtual";

function VaultFolderViewVirtualized({ workspaceId, folderId }: Props) {
  const { files, loadMore, hasMore, loading } = useVaultFiles(workspaceId, folderId);
  const parentRef = useRef<HTMLDivElement>(null);

  const rowVirtualizer = useVirtualizer({
    count: hasMore ? files.length + 1 : files.length,    // +1 for sentinel row
    getScrollElement: () => parentRef.current,
    estimateSize: () => 56,                              // row height in px
    overscan: 8,
  });

  // When the sentinel row becomes virtual-rendered, fetch more.
  useEffect(() => {
    const items = rowVirtualizer.getVirtualItems();
    const last = items[items.length - 1];
    if (last && last.index >= files.length - 1 && hasMore && !loading) {
      loadMore();
    }
  }, [rowVirtualizer.getVirtualItems(), files.length, hasMore, loading, loadMore]);

  return (
    <div ref={parentRef} className="vault-list" style={{ height: "100%", overflow: "auto" }}>
      <div style={{ height: rowVirtualizer.getTotalSize(), position: "relative" }}>
        {rowVirtualizer.getVirtualItems().map(virtualRow => {
          const f = files[virtualRow.index];
          return (
            <div
              key={virtualRow.key}
              style={{
                position: "absolute", top: 0, left: 0,
                transform: `translateY(${virtualRow.start}px)`,
                width: "100%", height: virtualRow.size,
              }}
            >
              {f ? <FileRow file={f} /> : (loading ? "Loading…" : null)}
            </div>
          );
        })}
      </div>
    </div>
  );
}
```

## Things to get right

### 1. Reset when folder changes

When the user navigates to a different folder, **reset everything**
(files, cursor, hasMore). The hook above does this in the
`useEffect`. Without it, switching folders appends the new folder's
files to the old one's.

### 2. Race conditions

If the user clicks rapidly between folders, you can get late
responses from a previous folder arriving after a new folder's
state. The `cancelled` flag in the hook handles this.

### 3. Optimistic updates after upload

When the user uploads a file, the upload response gives you the
full file record back. Prepend it to `files` directly — don't
re-fetch the whole page. The cursor stays valid.

```ts
const onUploadComplete = (newFile: VaultFile) => {
  setFiles(prev => [newFile, ...prev]);
};
```

### 4. Polling for indexing status

Files are returned with `indexing_status: "pending" | "processing" |
"indexed" | "failed"`. To show live indexing progress, poll the
list endpoint every 5–10s and merge the new statuses by `file_id`
— don't rebuild the whole list.

### 5. 404 on folder list

If a folder gets deleted (by another user or by an admin) while the
user is viewing it, the list endpoint returns **404**. Handle that
gracefully — show an empty state with a "this folder was removed"
toast and a link back to the parent.

### 6. Don't auto-scroll-jack

When `loadMore` appends new files, the browser maintains scroll
position. Don't call `scrollIntoView` or otherwise yank the
viewport — the user will lose their place.

### 7. Empty states

* Empty folder + `has_more: false` → "This folder is empty. Drag
  files here to upload."
* Loading first page → skeleton rows, not a spinner. Spinner is for
  "load more" only.

## API knobs you can pass

```http
GET /v1/vault/files?workspace_id=...&folder_id=...&limit=200&cursor=...
```

| Param | Default | Max | Purpose |
|---|---|---|---|
| `workspace_id` | required | — | scope |
| `folder_id` | none → root | — | UUID; omit for workspace root |
| `limit` | 100 | 200 | files per page |
| `cursor` | none | — | opaque token from previous response's `next_cursor` |

## Sequencing recommendation

1. **Today's hot fix**: read `next_cursor` + `has_more` and
   implement Pattern 1 (a "Load more" button). Two hours of work,
   stops the data-loss perception immediately.
2. **This sprint**: replace the button with Pattern 2 (infinite
   scroll via IntersectionObserver). Half a day.
3. **Next sprint**: introduce Pattern 3 (virtualization) for any
   view that's likely to exceed 500 rows. The hook stays the same;
   only the render layer changes.

## Where it lives

* Backend endpoint: `GET /v1/vault/files` (cyrenza/routers/vault.py)
* Cursor format: opaque base64 of `{created_at}|{file_id}` — don't
  parse it on the FE, just round-trip it
* Default page size: 100
* Hard ceiling: 200 per request
* Total cap on resolution from a folder reference (agent tools, not
  user list): 1000 files (`vault_folder_file_limit` setting)
