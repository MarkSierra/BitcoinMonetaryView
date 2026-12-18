# Working notes for Claude

Monetary View (repo name BitcoinMonetaryView): a read-only dashboard that analyses a Bitcoin Core, Knots or
Roots node with the Monetary Node spam rules. AGPL-3.0-or-later. Independent of the Monetary Node project.

## Ground rules from the maintainer

- Strictly read-only towards bitcoind: RPC/REST whitelist, never change the node's configuration, never
  modify block files (not even when reading them directly). Only bitcoind's `public` volume (its RPC cookie) is
  mounted, read-only.
- The scan databases are never included in backups.
- Never ask for tokens or passwords in chat.
- Security and standard procedures come first. Test everything before it ships.
- No Claude session links (`claude.ai/code/session_...`) in PR descriptions or commit messages.
  The GitHub tool appends one to every PR it creates: remove it right after with an update (updates keep
  the body as written). Older PRs (#1–#65, store #1–#15) still carry it; left as they are.
- Standing permission: merge your own PRs in the `MarkSierra/*` repos once CI is green, and dispatch
  `release.yml`. Nothing is posted on Start9-Community or getumbrel without the maintainer's own action.

## Repositories

| Repo | Role |
|---|---|
| `MarkSierra/BitcoinMonetaryView` (this one) | the app; releases are tagged here (`vX.Y.Z`), image on ghcr.io |
| `Start9-Community/bitcoinmonetaryview-startos` | the StartOS package. **Start9 builds and publishes only from here.** A fork of the repo below |
| `MarkSierra/BitcoinMonetaryView-startos` | our workspace for the package: sync `main` from the Start9-Community fork, branch, test, then open PRs to the fork. Never release from here |
| `MarkSierra/umbrel-community-app-store` (`marksierra-bitcoinmonetaryview/`) | Umbrel community listing; image pinned by digest. No CI; merge directly |
| `MarkSierra/umbrel-apps` (`bitcoinmonetaryview/`, branch `bitcoinmonetaryview`) | fork of `getumbrel/umbrel-apps` for the official Umbrel App Store; kept current with every release, ready to resubmit when Umbrel reopens submissions (see below). PRs to getumbrel are opened by the maintainer |

## The app

Pure Python standard library (3.10+), no runtime dependencies. Layout of `bitcoinmonetaryview/`:

- `node/`: talking to bitcoind. `rpc.py` checks every call against the `ALLOWED` whitelist before sending;
  `rest.py` reads blocks over REST when enabled; `client.py` is the read-only node view on top of both.
  Blocks come only over RPC/REST: the app never opens block files.
- `rules/`: `monetary_rules.py` applies the vendored upstream rules in `rules/upstream/` (unmodified copies,
  checksums verified in CI: never edit them).
- `scanner.py` (scan loop, retries, status/activity), `worker.py` (block analysis in worker processes, no
  I/O), `analytics.py`, `store.py` (SQLite per
  network: WAL, nodatacow), `server.py` (HTTP API + static dashboard, basic auth, CSP), `config.py`
  (settings.json and environment), `diagnostics.py`.
- `static/`: the dashboard (`app.js`, five languages in `i18n/`).

Tests: `python -m unittest discover -s tests -t . -v` (unit, parity with upstream, security, server).
Real-node tests (`tests.test_regtest`, `BMV_BITCOIND`), btrfs (`tests.test_store_fs`, `BMV_BTRFS_DIR`) and
the browser test (`tests.test_browser`, Playwright) run in CI. `python3 -m tests.demo` serves a demo.

CI (`ci.yml`, 15 jobs): tests on Python 3.10/3.12/3.13/3.14/3.15, regtest against Core 29.1/31.1/32.1,
Knots 29.4.1 and Roots 29.4/31.1, btrfs, browser, docker, docker-riscv64. `umbrel.yml`: umbrelOS runtime
test. `release.yml`: multi-arch image to ghcr.io.

## StartOS release flow (through Start9-Community)

1. App change → PR in this repo → CI green → merge → run `release.yml` → note the image digest.
2. Package: sync `MarkSierra/BitcoinMonetaryView-startos` `main` from the Start9-Community fork (a branch
   cut from an unsynced copy reverts Start9's review changes). Branch with the **final** version
   (`X.Y.Z:0`, or `:N+1` for a package-only change), move the `upstream` submodule, copy the `FROM` line of
   `upstream/Dockerfile`, write release notes in all five languages. Every package update (app release or
   package-only fix) also moves to the newest stable start-sdk on npm: read its changelog and fragments for
   breaking changes first. Between updates the SDK is not bumped on its own.
3. **Test build:** a separate branch (`test/X.Y.Z-beta.N`) with one extra commit that only sets the version to
   `X.Y.Z-beta.N:0`; run the **Build** workflow on it (workflow_dispatch) and give the maintainer the
   `.s9pk` artifact link. `X.Y.Z-beta.N:0` < `X.Y.Z:0`, so the published build arrives as a normal update.
   Start9's guide allows a prerelease suffix only on the upstream side, never after the `:` (0.3.13 used
   `0.3.13:0-beta.1`, which built and installed, but is not the documented form).
   The maintainer sideloads and tests: update over the installed version, a clean install, tasks/actions,
   sign-in, health checks. Fixes go on the final-version branch; the next test build is `-beta.N+1`.
   The first test build of a version is `-beta.0` (maintainer's choice, from 0.3.14 on).
4. PR from the final-version branch (never a test branch) to `Start9-Community/bitcoinmonetaryview-startos`
   `main`. This session cannot post or open PRs there (Claude's GitHub App is not installed on that org):
   give the maintainer a prefilled compare link plus the description in a plain code block. Leave
   "Allow edits and access to secrets by maintainers" unchecked.
5. Each merge there publishes to **Community Beta** (`https://community-beta-registry.start9.com`). Promotion
   to the **Community Registry** is the maintainer's call: an issue on the fork (copies the same build).
   The Community Registry already lists the app under Bitcoin (`categories: ["bitcoin"]`); Community Beta
   shows none, which needs no request.
6. After each merge: sync our `main` from the fork; ask the maintainer to delete the merged branches.
7. Umbrel: bump image tag and digest, version and releaseNotes in `umbrel-app.yml` (community store). Run the
   *umbrelOS* workflow first. The same bump on the fork's `bitcoinmonetaryview` branch (official-store package),
   tested by `umbrel.yml` with `official_ref` on a test branch first; no PR to getumbrel while submissions are
   closed (see "Umbrel official App Store").

Reading the fork: `git` works directly; for PR comments/reviews/CI use a helper session that has the fork
attached (read-only).

Practical notes from the first releases through the fork:
- Claude's GitHub App is not installed on Start9-Community: this session and the helper can read the fork but
  cannot comment, review, open PRs or watch PR activity there. The maintainer posts (give texts in a plain
  code block; they copy them on a phone) and opens PRs via a prefilled compare link
  (`.../compare/main...MarkSierra:BitcoinMonetaryView-startos:<branch>?expand=1&title=...`). A PR from our
  branch updates itself on every push; Start9's build checks run on their own. Keep the PR title and
  description in step with the version (the maintainer edits them).
- The maintainer is a collaborator on the Start9-Community repo with the Read role ("view access"; invited by
  Matt Hill, accepted 2026-12-18): no push or merge there, but Start9 can assign issues and request reviews from
  them. The release flow is unchanged. Claude's GitHub App still has no access to that repo.
- A helper session for reading the fork: create one when needed (`create_session` with the fork as source,
  read-only instructions; talk to it with `send_message`) and archive it after the merge.
- Watching a PR or issue there: scheduled tasks (minimum interval one hour; two hourly tasks at different
  minutes give ~30 min) that run `git ls-remote` on the fork and ask the helper for comments; delete them
  after the merge. Matt Hill (Start9) usually answers in the US afternoon/evening; helix-a and helix-white are
  Start9's AI reviewers.
- Review with a proposal (0.3.15:0): helix-white requested changes and pushed a `proposal/<PR>` branch on the
  fork. Check it against the app first, then cherry-pick its commit unchanged onto our branch (keeps our head),
  push, run Build, and give the maintainer a comment for the PR; keep the PR description current (the
  reviewer checks it). After the re-review Matt merged within the hour.
- Registries: query with `curl -X POST https://<registry>/rpc/v0 -d '{"method":"package.get","params":
  {"id":"bitcoinmonetaryview","otherVersions":"short"}}'`; `best` holds the listed version. The proxy
  sometimes drops the connection to community-registry.start9.com: retry later.
- Promotion: a blank issue on the fork (none of the fork's issue templates fits), stating what was tested on
  which build. Check the Community Registry first: Start9
  sometimes promotes on its own soon after merging (0.3.10:1 and 0.3.12:0 needed no issue).
- Version numbers may skip: a package version that never reached a registry can be replaced by a newer one
  in the same PR (0.3.8:0 became 0.3.10:0); the release notes then cover everything since the last
  published version.
- Bitcoin Roots: the dependency range accepts `>=#roots:29.4:1`. Roots is on the Community Registry since
  November 2026 (`#roots:29.4:4`), so from package 0.3.15:0 on the package names it next to Core and Knots
  (manifest description, README/instructions, one release-notes line in 0.3.15:0). Matt's earlier request on
  PR #4 (no Roots in the package texts) predates its registry listing. Say in each PR that the app is tested
  against Roots in CI (regtest), not with the Roots package on StartOS (the maintainer runs Knots).
  Umbrel's Bitcoin Node is Core only: no Roots wording on Umbrel.
- `next` in our StartOS workspace is a copy of Start9-Community's own `next` branch; leave it (not ours).
- Release notes follow the guide (`versions.md`): "Updated Monetary View to X.Y.Z.", then bullets under bold
  headers once several categories are covered (**Security**, **Changes**, **Fixes**; localized), then a link
  to the GitHub release, in all five languages (FR: no-break space before ":" and ";"). Only what users
  observe: no mechanism, no internal package changes, no defect history.

## Umbrel official App Store

Umbrel closed getumbrel/umbrel-apps#6328 unreviewed on 2026-12-08 (Kai Chappel). Kai's follow-up the same day:
closing new submissions is only temporary while Umbrel changes things behind the scenes; submissions reopen
later and they'd like to see Monetary View again then. The maintainer also opened the app request
getumbrel/umbrel-apps#6512 (as developer). The maintainer's decision: keep the official-store package on the
fork current with every release (umbrelOS-tested), so it can be resubmitted as soon as submissions reopen.
At each release, check #6512 and Umbrel's README ("Getting an App on Umbrel") for news and tell the maintainer;
the new PR is opened by the maintainer (`submission:` then needs the new PR link). Until then Umbrel users get
Monetary View from the community store.

- Umbrel requires a runtime test through umbrelOS before a PR. `.github/workflows/umbrel.yml` does it in CI
  (umbrelOS container on amd64/arm64, Bitcoin Node switched to regtest via its `settings.json`
  `{"chain": "regtest"}`, `umbreld client` for install/restart/logs, Playwright through Umbrel's port), plus
  Umbrel's `lint:apps --check-images`.
- Official app IDs have no store prefix; `bitcoinmonetaryview` matches StartOS. No `icon`, `gallery: []`,
  `releaseNotes: ""` for a new app, `submission:` is the PR link. Lint warns about `security_opt`
  (`no-new-privileges`); justify it in the PR as hardening.
- This session cannot fork, comment or open PRs on getumbrel: the maintainer opens the PR from a prefilled
  compare link (leave "Allow edits by maintainers" on there: Umbrel adds the gallery and icon itself).
- umbrelOS 2.0.1 CLI notes: the store is added with `appStore.addRepository`; `docker cp` into the umbrelOS
  container fails for `/home/umbrel/umbrel/...`, pipe a tar through `docker exec` instead.

## Limits of the cloud environment

- Use the cloud environment "Monetary View": it adds docs.start9.com and the two Start9 registries
  (`community-registry.start9.com`, `community-beta-registry.start9.com`). The Default environment blocks them.
- No Docker daemon; Umbrel's lint and third-party node binaries (e.g. a Roots release) are blocked on purpose:
  test those in CI.
- `git push --delete` is refused by the proxy. In this repo GitHub deletes a PR branch on merge; pushing the
  branch again recreates it (use a plain push: `--force-with-lease` fails on the deleted branch).
- GitHub access (from 2026-12): the GitHub MCP tools may be retired; then use `gh api` REST (PRs:
  `gh api repos/O/R/pulls -f ...`, merge: `-X PUT .../pulls/N/merge -f sha=...`, CI: `.../commits/SHA/check-runs`).
  PRs created this way get a generic "Generated by Claude Code" footer, no session link (check anyway).
  Repos outside the session (Start9-Community, getumbrel): `gh api` is refused, but `gh api -X GET
  search/issues -f q='repo:O/R is:pull-request'` returns PR/issue states and bodies, `git ls-remote`/`fetch`
  work, and comments are read with the web-fetch agent on the PR page.
- GitHub sometimes creates a CI run with no jobs or only some ("No jobs were run" email): re-run it once and
  check that all 15 jobs exist before merging.

## State (2026-12-11)

0.3.15 released everywhere and tested (started 2026-12-10, after StartOS 0.4.3 was tagged final; the maintainer's server runs it).
Trigger checked: `start-os/v0.4.3` tag (= rc.7), newest stable start-sdk 5.0.0 (2026-12-08); its changelog
fragments include `patch-fixed-merge-unparseable-file` (#4670).
App v0.3.15 released (PR #88, merge 6e6e4c6, maintainer's OK on the screenshots; image
`ghcr.io/marksierra/bitcoinmonetaryview:0.3.15@sha256:ac7038ee2898b571a736efdc721f71504cf26f8b2a53f092c43e12a1344834a8`,
amd64/arm64/riscv64). Measured on the demo (all pages, five languages, 360-1920 px, light and dark): fixed
header on phones 135 px live, 156 px while scanning (every phase label, every language); no sideways overflow.
StartOS 0.3.15:0: branch `claude/adoring-volta-4huf1j` in our workspace (7c48d1d; start-sdk 5.0.0, upstream
v0.3.15, Roots named, release notes in five languages; Build green). Test build `test/0.3.15-beta.0`
(0.3.15-beta.0:0, Build run 48642948984) is NOT tested: the maintainer's server is unavailable for days or
weeks. On the maintainer's decision the branch went to the fork untested, for Community Beta testers:
Start9-Community/bitcoinmonetaryview-startos#16 "Monetary View 0.3.15:0" (head 7c48d1d), opened 2026-12-10;
its description says what was not tested and asks Start9 to keep it on Community Beta until it is. No watch
tasks (the maintainer checks replies). Promotion only after a test on StartOS 0.4.3:
a) sideload over 0.3.14:2: health checks, sign-in, results kept, "Live · block N", Connection shows
   `http://startos.internal:58332` with REST and no plain-HTTP warning, connection test, the phone UI
   changes, Bitcoin restart without an authentication error.
b) damaged settings.json: FIRST check Actions > Spam Rules is on (from 3e374aa the rebuild leaves the rules
   unknown: with them off, the scan holds and keeps results until Spam Rules is set). Stop the service; over SSH (`start9@`):
   `F=$(sudo find /media/startos -path '*bitcoinmonetaryview*' -name settings.json 2>/dev/null | head -1)`,
   `sudo cp -a "$F" "$F.manual-backup"`, `echo '{ broken' | sudo tee "$F"`; start. Expected: Set Web Password
   task (critical: blocks the start until run), then the service starts, results kept,
   `settings.json.unparseable-<timestamp>` next to it; Scan Settings back to defaults. Recovery: stop,
   `sudo cp -a "$F.manual-backup" "$F"`, start (or `echo '{}' | sudo tee "$F"` and Set Web Password).
c) backup to the maintainer's target: settings.json in it, no network folders (5.0.0 prunes excluded paths).
Not testable by the maintainer: clean install, restore (no second server), Roots on StartOS.
After Start9 merges #16: sync our `main` and `next` from the fork, check Community Beta and the Community
Registry, then ask the maintainer to delete `claude/adoring-volta-4huf1j` and `test/0.3.15-beta.0` in
MarkSierra/BitcoinMonetaryView-startos, `claude/adoring-volta-4huf1j` in MarkSierra/umbrel-apps (already
fast-forwarded into `bitcoinmonetaryview`) and in MarkSierra/umbrel-community-app-store (PR #17 merged).
If testing finds a bug: fix on the final branch (the PR updates itself), next test build `-beta.1`.
Review on #16 (helix-white, changes requested, 2026-12-10): its proposal commit (proposal/16 on the fork) was
cherry-picked unchanged (3e374aa), plus start-sdk 5.0.1 (35b2ce6, maintainer's OK since the PR changed anyway;
5.0.1 only fixes `SubContainer.exec` hangs and DB-dump startup, no API change). PR head 35b2ce6, Build green.
The proposal: package pins `BMV_AUTH_USER=admin` (empty password = dashboard locked, 503); a password watch that
survives malformed JSON (`webPasswordSet`); `carrier_policy` catches to `null` (install seeds `true`), which the app
reads as unknown rules, so a mismatch holds the scan and keeps results until Spam Rules confirms them; the down
migration refuses while rules are unknown; release notes without the "Requires StartOS 0.4.3" line. Test step b
changes accordingly: with Spam Rules off before, expect the scan on hold (results kept) until Spam Rules is set.
The maintainer comments on #16 after the push (the reviewer asked for it).
helix-white then approved for Community Beta (promotion needs the StartOS 0.4.3 checks: clean install, update,
recovery with non-default rules, backup/restore, Roots package); description updated to 5.0.1. Matt Hill merged
#16 on 2026-12-10 (merge cdcf6db, tree = 35b2ce6); our `main` and `next` synced to cdcf6db. 0.3.15:0 is on
Community Beta (tag `v0.3.15_0` = cdcf6db, 2026-12-11); the Community Registry still has 0.3.14:2. No `-beta.1` build this
once (one-time exception, the version is already merged): the maintainer tests 0.3.15:0 by installing it from
Community Beta once it is listed there (test steps a-c above). From the next version on, the test build
(release flow step 3) comes before the PR again.
Start9 promoted 0.3.15:0 to the Community Registry on its own before any test (seen 2026-12-11; no promotion
issue needed). The maintainer tested the published 0.3.15:0 on StartOS 0.4.3 with Knots (2026-12-11): steps a, b and c all
as expected (update over 0.3.14:2 with results kept, health checks, damaged-settings recovery, backup).
Still untested on StartOS: clean install, restore, the Roots package. If a test fails: fix
as package 0.3.15:1 (or app 0.3.16) with a `-beta.0` test build first, then a PR to the fork. Branch cleanup done (2026-12-11): only `main`, plus `next` in the StartOS workspace and `bitcoinmonetaryview`
in umbrel-apps, are left.
Screenshot/measure tooling of 0.3.15 lived only in the session's scratchpad: Playwright scripts that took
before/after shots a-h (390x844 phone, 1440 desktop, 844x390 landscape, de/pl) against two demos (port
8401 normal = live, 8402 slow = scanning) and measured every page x 5 languages x 6 widths x 2 themes x
live/scanning (sideways overflow, `--header-h`, cut phase label). Rewrite them from this description. With 5.x an unparsable settings.json is rebuilt from the `.catch()` defaults, so
auth_password is empty and the critical Set Web Password task blocks the start until it is run;
carrier_policy becomes null (unknown rules, see the review above).
Umbrel 0.3.15: community store PR #17 merged; the fork's `bitcoinmonetaryview` branch fast-forwarded to
f877789 after umbrel.yml (official_ref = test branch) was green on all 5 jobs. getumbrel/umbrel-apps#6512 still
open without comments; Umbrel's README still says submissions reopen "once that work is done" (no date).

Before 0.3.15:

App v0.3.14 released (tag and GitHub release; image `ghcr.io/marksierra/bitcoinmonetaryview:0.3.14@sha256:8523028d9603977d65bbc85d38395ce326980c3c0112c30a84e1e35c67a0e598`,
amd64/arm64/riscv64). 0.3.13 was a full code and security review (findings in `review-report.md`, only in this
session's container, never committed); 0.3.14 adds the missing-cookie wait. Left out on purpose after that review:
deleting gettxoutsetinfo (S1, kept weekly instead), replacing the connection pool (S7) or the second Bloom
bit-layout copy (S8), phase/progress in /api/health (S12), signature checks for CI node binaries (N8), a
lock file against two processes (N11), and refusing state-changing requests on an open LAN bind.

StartOS: 0.3.14:0 merged in Start9-Community/bitcoinmonetaryview-startos#9 (merge 4a527e8; our `main` and
`next` synced to it). Tested by the maintainer as 0.3.14-beta.0:0 on StartOS 0.4.2 with Knots 29.3: update with
results kept, health checks, Bitcoin restart and server reboot without an authentication error; clean install
not tested (no second server). Matt's review removed the package-side settings guard (ab369b2): the SDK will
rebuild unparsable file models from `.catch()` defaults (start-sdk 4.1.1, Start9Labs/start-technologies#4670).
Released on Community Beta and the Community Registry (Start9 promoted it on its own; no issue needed).
All package branches besides `main` and `next` are deleted in our workspace.
Then Matt Hill released 0.3.14:1 and 0.3.14:2 himself (fork PRs #10-#12, merge 092453c, 2026-11-20; on both
registries; our `main` and `next` synced): only bitcoind's `public` volume is mounted (bitcoind copies its
`.cookie` there for dependents) instead of its `main` volume; the bitcoind range is raised to the releases
that publish it (`>=#knotsprerdts:29.3:33`, `>=#roots:29.4:1`, Core `29.5:4`/`30.4:4`/`31.2:4`/`28.4:42`);
with an older Bitcoin the "Bitcoin connection" check fails once with "Update Bitcoin so Monetary View can
connect to it" (`onceTrigger`) and Monetary View starts by itself after the Bitcoin update; start-sdk 4.1.0.
Upstream submodule unchanged (v0.3.14). The next package version is 0.3.15:0.
SECURITY.md (Matt's issue Start9-Community/bitcoinmonetaryview-startos#14, required for every community package):
merged in fork PR #15 (33ab27c, 2026-12-10; our `main` and `next` synced; docs only, no version change). Contacts: the maintainer's SimpleLogin
alias `marksierra.custodian155@simplelogin.com` and GitHub private vulnerability reporting on this repo (enabled
2026-12-09; replying from the alias costs extra, so answer reporters in the advisory).

Umbrel: 0.3.14 merged in the community store (MarkSierra/umbrel-community-app-store#16). Official store:
getumbrel/umbrel-apps#6328 closed by Umbrel on 2026-12-08 (new policy, see "Umbrel official App Store"); app
request getumbrel/umbrel-apps#6512 open; closure temporary per Kai. The fork's `bitcoinmonetaryview` branch was
at 8011111 (0.3.14) and is kept current with each release.
The maintainer tested 0.3.14:2 on the server (after updating Knots): health checks, results kept, sign-in.
Open beyond that: start-sdk 4.1.1 was never published; the #4670 fix (merge() copies an unparsable file to
`<file>.unparseable-<timestamp>` and rebuilds it from `.catch()` defaults) shipped in start-sdk 5.0.0
(2026-12-08). Packages built with 5.0.0 require StartOS 0.4.3 (only `v0.4.3-rc.6` on 2026-12-09). The
maintainer decided (2026-12-09) to wait for StartOS 0.4.3 and do the SDK move together with 0.3.15.
Breaking for us: `buildManifest` named args with `setupI18n` (`index.ts`), `mountVolume` takes the volume
object (`utils.ts`, `main.ts`), `getBridgeAddress` returns `startos.internal:<port>` (feeds `BMV_RPC_URL`),
backups delete excluded paths from the target, text fields reject "", undeclared action input keys are
dropped. Test then by writing invalid JSON into settings.json on the server. The maintainer's server runs
StartOS 0.4.2 with Knots 29.3 (needs `29.3:33` or later for 0.3.14:1+).

Release 0.3.15, agreed with the maintainer on 2026-11-10: app 0.3.15, UI only (CSS and `app.js`),
then package 0.3.15:0 on start-sdk 5.x (see above), then Umbrel.
1. Status strip when up to date: one line ("Live · block N"); the five figures only in other phases.
2. "Analysed blocks" on narrow screens: Height column fixed, fade at the right edge (the table is ~1046 px
   wide in a 309 px `.table-wrap`); no columns removed.
3. History: the three charts together, then Custom range; the "Biggest spam month" tile must still scroll to
   its result.
4. Phones (<720 px, static header today on purpose, commit 77b2155): brand row, tab row and status line
   fixed; outside "up to date" only status text and progress bar are fixed, the figures scroll away. Static
   as today on low screens (height under ~500 px). Scroll targets must land below the fixed header.
5. Latest-block tile font size stays.
6. Blocks page: 16 rows, "Load more" adds 16 (today 50); server limits unchanged.
7. Overview "Spam by carrier": remove the "Show as table" button (the legend shows the same); move the
   "≈" of estimates into the legend. The toggles on the Blocks chart and History stay.
Package 0.3.15:0 also names Bitcoin Roots in the description and release notes (maintainer's OK,
2026-11-21).
Hard stop before any merge: before/after screenshots to the maintainer (phone 390x844 live and scanning, at
the top and scrolled; Blocks table; History; desktop strip; one long-text language; landscape), then wait
for the OK. No 0.4.0 planned: the maintainer declined a mempool view (empty on Knots) and fees paid by spam
(per-transaction fees need prevout data); the share card, history by type, records and exports already exist,
so check the dashboard before proposing features. The next reason for a feature release would be new rules
from the Monetary Node project. `tests.test_browser` `test_biggest_spam_month_opens_as_custom_range` timed
out once in CI (French run, docs-only PR #78) and passed on a re-run; from 0.3.15 the app scrolls with
`scrollIntoView` (scroll-padding-top = fixed header) and the test waits up to 30 s for the position.
Phones (<720 px wide, >=500 px high) move `#status-metrics` and the pause button below the status bar
(`#status-flow`, app.js `placeStatusFigures`); `--header-h` holds the fixed header height. Tests force a
scanning status by intercepting `/api/status` in Playwright (`force_status`): the test chain is fully
scanned, and pausing has no effect then. For screenshots, `python3 -m tests.demo --blocks 3000 --delay 0.2
--profile eco` stays in a real full scan with the whole-chain estimate for ~30 minutes.

Lessons from 0.3.13-0.3.14: `release.yml` checks that `pyproject.toml` and `__init__.py` agree (a test now
checks it in CI too); stage every changed file in a release commit. In shell steps where one step depends
on another (a tag that must exist, a checkout that must succeed), chain with `&&` or `set -e`: a `;` pushed
a test branch with the wrong submodule once. StartOS runs a package's init at every start; a gap in the SDK (FileHelper merge throwing on
unparsable files) is reported to Start9 for the SDK, not guarded per package with raw `fs` (Matt on PR #9).

Lessons from 0.3.10:1-0.3.12: a StartOS user's btrfs data drive went read-only during a first full scan
(fsync of a fragmented copy-on-write SQLite file). The app now creates its per-network directory
nodatacow and checkpoints the WAL every 64 MB (`store.py`, CI job `btrfs`). A StartOS migration that must
still run for users skipping a version stays in a historical version file, not in `current.ts`.

## Before a UI release

Measure texts in all five languages at 360–1920 px with Playwright (`PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers`,
Python 3.15 venv with playwright 1.63.0, or the cloud image's Node Playwright 1.63.0 via
`NODE_PATH=$(npm root -g)`; CI pins 1.56.0 because of ubuntu-24.04) and send screenshots. The
demo server has a 50-block quick pass, so tiles that wait for it are not representative of mainnet.
`docs/screenshot-overview.png` (README) is also the Umbrel community store's gallery image (linked from
`main`); the maintainer supplies it from a fully scanned mainnet node (current one: 0.3.15, PR #96).

## Start9's packaging rules (they hold every registry package to these)

Guide: https://docs.start9.com/packaging (see `versions.md` "Release Notes", `project-structure.md`,
`writing-readmes.md`, `publishing.md`). Read the relevant pages before each PR.

- **Code comments carry one fact, in one line.** History and reasons go in the PR description.
- **Release notes are for users deciding whether to update.** No entries for defects that never reached a
  published community version; no old-behaviour narration. All five languages (en, de, es, fr, pl).
- **`UPDATING.md` is the upstream bump recipe and nothing else.** Our own workflow (the `-beta.N` testing)
  does not go into the package repo, nor into its `AGENTS.md`.
- README follows the guide's section set; no version numbers in it.
- Pre-publish checklist: `tsc --noEmit`, prettier (`--config node_modules/@start9labs/start-sdk/prettier.config.json`),
  pack/build green, tested end-to-end on StartOS (install, start, UI, health checks, uninstall/reinstall).
- The web UI uses the app's own basic auth (`auth_user`/`auth_password` in settings.json); **Set Web
  Password** runs in any state and restarts a running service (an only-stopped action behind a critical
  task deadlocks after an update).
