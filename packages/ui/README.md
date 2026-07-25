# packages/ui — placeholder

Not implemented in milestone 1, and deliberately not part of the pnpm workspace until it holds
something real.

Shared UI components belong here once there is a **second** consumer — the admin app. Extracting
a component library for a single application would be a layer with nothing on the other side of
it.

For now the components live in `apps/web/src/components/ui`, styled with the design tokens in
`apps/web/src/styles.css`. Moving them here later is a file move plus a package boundary.
