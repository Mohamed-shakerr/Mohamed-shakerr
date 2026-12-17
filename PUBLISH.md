# Publish this profile

The repository must be named exactly `Mohamed-shakerr`, because GitHub shows a
repo's README on your profile page only when the repo name matches your username.

## Two-line push guide

```bash
git clone https://github.com/Mohamed-shakerr/Mohamed-shakerr.git && cd Mohamed-shakerr
# copy README.md, assets/, tools/ and .github/ from this folder into the clone, then:
git add -A && git commit -m "Add profile README" && git push
```

If the repo does not exist yet: create it public, with no README and no gitignore,
then run the same commands. After the push, open https://github.com/Mohamed-shakerr
and the artwork appears above your pinned repositories.

## What the workflow refreshes on its own

Runs daily at 03:17 UTC and from the Actions tab (Run workflow).

- The public repository count in the stats card.
- The language breakdown: the three largest primary languages plus "Not listed",
  with both the bar chart and the one-percent square grid.
- The snapshot date in the footer, taken from the newest commit among your public repos.
- For every row in `tools/projects.json` that names a public repository: its short
  commit ref and, when the row has no `year`, its month and year.

It commits only when the rendered SVG differs from what is committed, and it
validates both files before writing, so a failed run leaves the artwork untouched.

## What still needs a manual edit

- The hero: monogram, name, tagline and location.
- The stack card: which tools appear, their labels and their pixel icons (`tools/icons.json`).
- Which projects appear, their display names and one-line notes (`tools/projects.json`).
  A new repository shows up only after you add a row for it.
- Private repositories and projects without a public repo keep the `year` you set,
  because the workflow can only read public data.
- Dates for rows that carry a `year` stay as written; remove the `year` to let the
  workflow use the repo's latest commit month instead.
