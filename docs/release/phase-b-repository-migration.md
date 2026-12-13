# Phase B: repository migration to `perturbevidence`

> **Approved plan; nothing here has been carried out except Stage 0.** The owner deletes
> the Streamlit app by hand, and the migration waits for the owner's confirmation that it
> is gone. Renaming the repository, publishing v0.1.2 and deploying the website each need
> separate authorization, in that order: **v0.1.2 is published before the new website is
> deployed**. The old project page address is accepted to stop working: no replacement
> repository and no redirect on the personal website. Prepared 2026-12-13, after the
> Phase A rename to PerturbEvidence was merged.

| | Before | After |
| --- | --- | --- |
| Repository | `github.com/Danny4277/bioresearch-copilot` | `github.com/Danny4277/perturbevidence` |
| Project page | `danny4277.github.io/bioresearch-copilot/` | `danny4277.github.io/perturbevidence/` |
| Clone folder | `bioresearch-copilot/` | `perturbevidence/` |
| Streamlit app (private) | `bioresearch-copilot.streamlit.app` | deleted; not redeployed for now |

Unchanged by Phase B: the code, the research pipeline, models, retrieval and validation; the
`BIOCOPILOT_*` settings and `biocopilot.metrics` logger; all hosting code (`app/`,
`docs/hosting.md`, the `step6-deployment-testing` branch) and historical measurements; the
v0.1.1 tag and release.

## What GitHub and Streamlit do on a rename

From GitHub's [renaming a repository](https://docs.github.com/en/repositories/creating-and-managing-repositories/renaming-a-repository)
page and Streamlit's [rename your app in GitHub](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/rename-your-app)
and [delete your app](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/delete-your-app)
pages (read 2026-12-13):

- **Redirected by GitHub:** web pages, issues, wikis, stars and followers; `git clone`,
  `fetch` and `push` to the old address keep working. GitHub still recommends
  `git remote set-url origin NEW_URL` for existing clones.
- **Not redirected:** GitHub Pages project site URLs. `danny4277.github.io/bioresearch-copilot/`
  stops serving the project page at the moment of the rename.
- **Never reuse the old name.** If a new repository named `bioresearch-copilot` is created
  under the account, GitHub's redirects to the renamed repository stop working. A
  placeholder repository must therefore **not** be used to redirect the old Pages URL.
- **Actions hosted in a renamed repository** are not redirected. This repository hosts
  none, and its workflows use only `actions/*`, so CI and Pages are not affected.
- **Streamlit Community Cloud** identifies an app by owner, repository, branch and file.
  Renaming the repository first leaves the app view-only: it can no longer be edited,
  rebooted or deleted until the rename is reverted. Streamlit's recommended order is
  *delete the app, make the change in GitHub, redeploy*. **So the app is deleted before
  the rename.**
- **Source archives.** GitHub generates "Source code" archives on request, with the
  repository name as their top folder (`bioresearch-copilot-0.1.1/`). After the rename,
  those downloads are expected to carry `perturbevidence-0.1.1/` and different checksums.
  This is why the original archives were preserved first (Stage 0). Neither page covers
  release assets or tags; they are checked after the rename (Stage 2).

## Stage 0 — Preserve the v0.1.1 archives (done 2026-12-13)

The archives GitHub served for tag `v0.1.1` (commit `bbc19250d7db49d1456ae361c50a7d4581ff5ff7`)
were downloaded and compared file by file with `git archive v0.1.1`: identical, 176 files,
top folder `bioresearch-copilot-0.1.1/`. They match the checksums recorded before the
Phase A rename. They are attached to the v0.1.1 release as assets, with a `SHA256SUMS`
file:

| Asset | Bytes | SHA-256 |
| --- | ---: | --- |
| `bioresearch-copilot-0.1.1.tar.gz` | 17,233,782 | `4d51de92b641c3ac12d45650f3b48cd58226e855a666c588852903db5a26d28a` |
| `bioresearch-copilot-0.1.1.zip` | 17,322,103 | `d44f4a5bce21d968bcf9262be15752bd70a8758ec44615813a6fee1244eab504` |

The assets were downloaded again from the release and checked with `shasum -a 256 -c
SHA256SUMS`: both OK. The release's title, notes, date and tag were compared before and
after the upload and are unchanged. To check at any time:

```bash
mkdir v011 && cd v011
for f in bioresearch-copilot-0.1.1.tar.gz bioresearch-copilot-0.1.1.zip SHA256SUMS; do
  curl -sSfLO "https://github.com/Danny4277/bioresearch-copilot/releases/download/v0.1.1/$f"
done
shasum -a 256 -c SHA256SUMS
```

## Stage 1 — Delete the private Streamlit app (owner, by hand)

The owner does this **before** the rename, and confirms it; nothing in Stage 2 starts
without that confirmation. The app is private and credential-free; deleting it removes
the deployment and its stored settings, not any code.

1. **Record the settings to redeploy later.** At [share.streamlit.io](https://share.streamlit.io),
   signed in with the GitHub account that deployed the app, open the app's ⋮ menu →
   *Settings*. Note:
   - the repository, branch (`step6-deployment-testing`), main file
     (`app/streamlit_app.py`) and Python version (3.12);
   - the **names** of the secrets and the non-credential values, for example
     `BIOCOPILOT_DISABLE_ALL_GENERATION` and `BIOCOPILOT_DISABLE_SHARED_GENERATION`;
   - the sharing setting (private, and who is invited).

   No API key is stored; if you see one, do not copy it anywhere. `docs/hosting.md` and
   `docs/release/v0.1.1-deployment-runbook.md` already describe the full deployment.
2. **Delete.** In the workspace at share.streamlit.io, click ⋮ next to
   `bioresearch-copilot` → **Delete**, type the confirmation text shown, and click
   **Delete**.

   Alternatively, from the app: **Manage app** (lower right) → ⋮ → **Delete app**.
3. **Check.** `https://bioresearch-copilot.streamlit.app/` no longer reaches the app
   (today it redirects to Streamlit sign-in), and the app is gone from the workspace.
4. **Keep:** the `step6-deployment-testing` branch, all hosting code and docs, and the
   recorded measurements. Do not change repository visibility.

Deletion cannot be undone. Streamlit is not redeployed as part of Phase B; any later
redeployment (see Rollback) needs separate approval.

## Stage 2 — Rename the repository (owner or Claude; needs authorization)

1. **Pre-checks**
   - `Danny4277/perturbevidence` does not exist.
   - The owner has confirmed that the Streamlit app is deleted.
   - No open pull requests depend on the old address.
   - `main` is green.
2. **Rename.** Choose one:
   - *Settings → General → Repository name* → `perturbevidence` → **Rename**;
   - or `gh repo rename perturbevidence --repo Danny4277/bioresearch-copilot`.
3. **Check immediately**
   - `https://github.com/Danny4277/bioresearch-copilot` redirects to the new name.
   - `git ls-remote https://github.com/Danny4277/bioresearch-copilot` still works.
   - The `v0.1.1` tag still resolves to `bbc19250…`.
   - The three v0.1.1 assets still download, through the old and new URLs, and pass
     `shasum -a 256 -c SHA256SUMS`.
   - Record the new "Source code" archive checksums. They are expected to differ, and the
     preserved assets are the reference.
   - CI runs on a no-op push or re-run.
   - `danny4277.github.io/bioresearch-copilot/` returns 404 (expected).
4. **Local clones**
   - Run `git remote set-url origin https://github.com/Danny4277/perturbevidence.git`.
   - Renaming the local folder is optional.
5. **Repository settings to review**
   - Description: it still says "research assistant … Gemini"; suggested: *Literature-
     grounded interpretation of single-cell perturbation predictions*.
   - Homepage field: currently empty; set it at Stage 5.
   - The Pages source stays "GitHub Actions"; the `github-pages` environment rule carries
     over.

From the rename until Stage 5, there is no project page. Stages 3–5 are best done close
together.

## Stage 3 — Update addresses in the repository (pull request, merged after Stage 2)

This is prepared on the branch `repo-migration-urls` (draft pull request) before the
rename and merged only after it. Without the
rename, the new links would 404. Historical records keep their original addresses, which
GitHub redirects.

**Current files to update**

| File | What changes |
| --- | --- |
| `app/content.py` | `REPO_URL` (used by the app's links and quickstart) |
| `app/access.py` | local-install clone command and folder |
| `tests/test_access.py` | `QUICKSTART_URL` assertion (`/perturbevidence#quickstart`) |
| `src/retrieval/europe_pmc.py` | URL inside the User-Agent (also in `docs/data-privacy.md`, `docs/reproducibility.md`) |
| `README.md` | clone command and folder; "Formerly" notice (repository no longer legacy) |
| `docs/install.md` | clone commands, folder names, the legacy-names table row for the repository, upgrade steps (`cd perturbevidence`) |
| `docs/reproducibility.md` | clone command |
| `docs/step2-access-modes.md` | quickstart link (a current guide, not a record) |
| `docs/hosting.md` | the deploy checklist's repository line |
| `.github/ISSUE_TEMPLATE/bug_report.yml`, `config.yml` | troubleshooting and security-advisory links |
| `CITATION.cff` | `repository-code` and `url` for 0.1.2. The v0.1.1 `references` entry keeps the old address, its original record |
| `site/index.html` | 22 lines: canonical, `og:url`, GitHub links, clone commands, citation block; the release link points to the v0.1.2 release itself |
| `docs/articles/01-beyond-cellgemma.md` | 8 lines |
| `docs/release/linkedin-announcement.md` | repository address (both variants) |
| `docs/release/v0.1.2-release-notes.md` | "addresses unchanged" paragraph, clone and upgrade commands |
| `CHANGELOG.md` | the `[0.1.2]` entry's "kept" item about the address |
| `tests/test_branding.py` | add a guard: no old repository or Pages address in the current files |

**Kept as historical records:**
- `docs/release/v0.1.0-release-notes.md`, `v0.1.1-*`;
- `docs/step*.md` measurement and deployment records;
- past CHANGELOG entries;
- `docs/release/v0.1.1-project-page-and-articles.md`.

Checks: tests, lint and the four CI jobs. Also check every new link: a fresh clone into
`perturbevidence/`, `verify_offline.py`, and the app in example mode.

## Stage 4 — Publish v0.1.2 (needs authorization)

v0.1.2 is published **before** the new website is deployed, so that the website's release
link, version and citation all point to a release that exists.

1. On a release branch from `main` (after Stage 3):
   - add `date-released` to `CITATION.cff` (version stays `0.1.2`);
   - change the CHANGELOG heading `[0.1.2] — Unreleased` to the release date;
   - finalize `docs/release/v0.1.2-release-notes.md` (remove "Draft").
2. Merge it with the four CI jobs green.
3. Create the annotated tag `v0.1.2` on that merge commit and publish the release from the
   notes. No tag is moved or recreated.
4. Check that these agree:

   | Where | Must say |
   | --- | --- |
   | Release page `…/perturbevidence/releases/tag/v0.1.2` | v0.1.2, published, release date |
   | `/releases/latest` | redirects to v0.1.2 |
   | `pyproject.toml` | `version = "0.1.2"` |
   | `CITATION.cff` and "Cite this repository" | new title, `version: 0.1.2`, `date-released` = release date |
   | CHANGELOG | `[0.1.2] — <release date>` |
   | `site/index.html` (deployed in Stage 5) | chip and footer `v0.1.2`, citation block "Version 0.1.2", release link to `releases/tag/v0.1.2` |

   The v0.1.1 release, tag and three assets must be untouched.

The release archives will carry `perturbevidence-0.1.2/`. Between this stage and Stage 5,
the `url` in `CITATION.cff` (the new project page) is not live yet, so deploy Stage 5 soon
after. No announcement is part of this stage.

## Stage 5 — Deploy the new project page (needs authorization)

1. Run the *Project page* workflow on `main`. The `github-pages` environment accepts
   deployments from `main` only.
2. Check `https://danny4277.github.io/perturbevidence/`:
   - byte-identical to the build;
   - every link returns 200, including the v0.1.2 release link;
   - the version and citation agree with the table in Stage 4;
   - desktop and phone layouts;
   - GIF loads only on Play;
   - no cookies or outside requests.
3. Set the repository's Homepage field to the new URL.

**The old project page address.** After the rename, `danny4277.github.io/bioresearch-copilot/`
returns 404. This is accepted. It is **not** redirected: no repository named
`bioresearch-copilot` is created (that would also break GitHub's redirects for the renamed
repository), and the personal website is not changed.

## URL migration checklist

| Address or reference | After the rename | Action | Stage |
| --- | --- | --- | --- |
| `github.com/Danny4277/bioresearch-copilot` (pages, issues, PRs, releases) | redirects | update current links | 3 |
| `git clone`/`fetch`/`push` to the old URL | keeps working | `git remote set-url` in local clones | 2 |
| `…/releases/download/v0.1.1/*` (preserved assets) | expected to redirect; checksums fixed | verify | 2 |
| `…/archive/refs/tags/v0.1.1.*` (generated source archives) | expected new top folder and checksums | rely on preserved assets | 2 |
| `danny4277.github.io/bioresearch-copilot/` | **404** | accepted; no redirect | — |
| `danny4277.github.io/perturbevidence/` | new | deploy after v0.1.2 and verify | 5 |
| `bioresearch-copilot.streamlit.app` | — | deleted by the owner beforehand | 1 |
| `CITATION.cff` `repository-code`, `url`, `date-released` | redirect / 404 | update for 0.1.2; keep v0.1.1 reference | 3, 4 |
| App `REPO_URL`, quickstart, clone commands | redirect | update | 3 |
| Europe PMC User-Agent URL | redirects | update | 3 |
| Issue templates | redirect | update | 3 |
| Site canonical and `og:url` | 404 | update | 3 |
| Article drafts, LinkedIn draft | redirect / 404 | update; not published | 3 |
| Repository description and homepage | — | update | 2, 5 |
| Personal website links to the project, if any | redirect / 404 | owner's decision; not modified | — |
| Local folder names and memory notes | — | optional rename | 2 |

## Rollback

| If | Then |
| --- | --- |
| Problems right after the rename (Stage 2) | Rename back to `bioresearch-copilot` in Settings (or `gh repo rename bioresearch-copilot --repo Danny4277/perturbevidence`). This works because no other repository took the old name. Re-run the Project page workflow to restore the old Pages URL, and `git remote set-url` back. |
| The address-update PR is wrong (Stage 3) | Revert it with a new revert PR; no force-push or history rewrite. |
| v0.1.2 is wrong after publishing (Stage 4) | Do not move or delete the tag. Publish a corrected v0.1.3; edit the release notes to point to it. |
| The new project page is wrong (Stage 5) | See *Rolling back the website* below. |
| The Streamlit app is needed again | Redeploy, after separate approval, from the `step6-deployment-testing` branch of the renamed repository, with the recorded settings and both kill switches on. It is private and credential-free, as described in `docs/release/v0.1.1-deployment-runbook.md`. The subdomain is expected to be available again, but this is not guaranteed. |

### Rolling back the website

The website is built from `site/` on whatever ref the *Project page* workflow runs on, and
the `github-pages` environment accepts only `main`. Either way below needs authorization,
like any deployment.

1. **Preferred: a revert commit on `main`.**
   - Open a pull request that reverts the commit(s) that broke the site
     (`git revert <sha>` on a new branch; no force-push or history rewrite).
   - Merge it with CI green.
   - Run the *Project page* workflow on `main`.
   - Check the live site as in Stage 5.
2. **Alternative: an authorized rollback branch.** Use this when `main` cannot be changed
   quickly.
   - Create a branch such as `pages-rollback` from the last good commit; no existing branch
     is moved.
   - The owner temporarily adds `pages-rollback` to the `github-pages` environment's
     allowed deployment branches (*Settings → Environments → github-pages*).
   - Run the workflow on that branch and check the live site.
   - Then remove the branch from the allowed list. Fix `main` with a normal pull request
     before the next deployment from `main`.

Re-running an old workflow run is not used: it is easy to pick the wrong run.

Whatever happens, the v0.1.1 tag (`bbc19250…`), its release and its three assets are not
modified.
