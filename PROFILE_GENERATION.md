# Dynamic GitHub profile panels

## Architecture

`scripts/generate_profile.py` fetches public profile/repository details, language byte totals, and the GraphQL contribution calendar; renders standalone dark and light SVGs; and writes them to `assets/profile/`. The profile README embeds the checked-in assets using `<picture>` elements. `.github/workflows/profile-panels.yml` refreshes panels daily, on relevant changes to the generator/configuration, or manually.

## Data and curation

`.github/profile-projects.json` is the hand-maintained curation list: it decides which repositories represent the portfolio, while the generator fetches each repository's current description, language, stars, homepage, and URL. Current categories include web development, Linux/systems, open-source contribution, and collaborative team projects. No security engineering project is claimed: public membership in Devsecops-Filkom-2026 was found, but no public organization repositories were available to verify a specific project.

Language distribution aggregates GitHub's language-byte API for public repositories owned by the account, excluding forks and archived repositories. Contribution totals and daily heatmap levels come from GitHub GraphQL's contribution calendar for the preceding 365 days. The calendar's total is shown as returned; active days and the peak date are derived directly from returned daily values. The flight log does not invent a current streak or lifetime totals.

## Permissions and secret handling

The workflow uses only the repository-scoped Actions token with `contents: write` so it can commit refreshed SVGs. No personal access token or extra secret should be necessary for this public profile's user contribution calendar and public repositories. If GitHub changes access behavior and a separate credential becomes necessary, use a fine-grained, read-only token limited to the required public profile data and store it as an Actions secret; never commit credentials.

## Local generation

Run `python3 scripts/generate_profile.py` from the repository root. The optional `GITHUB_USERNAME` environment variable selects a profile (defaults to `dvsalmah`); `GITHUB_TOKEN` is optional and used to authenticate API requests when set. The generator stages a complete validated set before replacing outputs, so API/render failures do not leave a partial panel set. Generated files are artifacts and are checked in for stable README rendering.
