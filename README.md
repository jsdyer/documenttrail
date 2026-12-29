# [Document Trail](https://coolcode.ca/documenttrail/)

Choose two saved versions of a government document. See the exact wording added and removed, when we observed it and where it came from.

<!-- coolcode:guide -->
A warning names documents that could not be refreshed. Check the publisher link beside a saved edition. If an older shared link names a missing document or edition, the comparison explains what is available.
Compare two editions of an Environment Canada guide. Search for CRA, NEXUS, passports, bank complaints or the Wireless Code. A first capture becomes comparable when the wording changes.
<!-- /coolcode:guide -->

Use **Two or more editions** to show only documents that can be compared.
**First to latest** selects the whole saved interval. The change navigator
wraps in either direction and retains your passage when you toggle context.
Links continue to include the document, dates and context. The search filter
and current reading position stay local to the tab.

By Jeffrey Dyer. Free access without an account. The public interface reads saved files. Searches stay in the browser. Shared URLs can contain the selection.

## Expand or customize

PDF extracts also retain page boundaries for side-by-side inspection. Blank text pages are flagged and no OCR is attempted. A change in file bytes with matching extracted text is logged separately. It can reflect markup, layout or metadata. The latest page layout for an unchanged text edition is displayed. Publisher links may now point to a newer file.

Add a reviewed public document to sources.json. Provide a stable URL, publisher, format and expected heading or PDF identifier. For an ECCC guide supply its English HTML repository path, canonical URL and expected heading. Check reuse and exclusions for each addition. Sources include Government of Canada pages, Statistics Canada, CRTC and Environment and Climate Change Canada (ECCC). Crown copyright. These are independent extracts with no publisher endorsement. See the original terms at https://www.canada.ca/en/transparency/terms.html and ECCC’s licence at https://eccc-msc.github.io/open-data/en/licence/.

ECCC [changed its documentation format on 18 December 2026](https://github.com/ECCC-MSC/open-data/blob/5de0616e8e8ab1c2834b0629036981715d3c4fd1/CHANGELOG.md). The eight existing guides keep their original Markdown editions. Each continues from the [English HTML build](https://github.com/ECCC-MSC/open-data/commit/b8d99f7d122fdf3f128f013b1ae91d4d2abb355e) included in that release. The displayed date is the publisher’s build commit date. Comparisons across the switch can highlight formatting and link changes. The collector checks the canonical address, article and heading before extracting text. The `legacy_path` field is reserved for this transition.

The first ECCC import took up to nine commits per file. Later runs walk back to the last known commit. Archived Markdown is decoded as UTF-8 without BOM. Its source digest on initial import describes that UTF-8 representation. HTML and PDF hashes cover downloaded bytes. Store normalized text once per SHA-256 and keep ordered edition references, so A → B → A survives. Each version records when first observed and the latest confirmation. For live URLs an earlier link can now show newer content. Saved extracts are the reproducible evidence. HTML page dates are supplied separately when present. Checks with unchanged text update confirmation time without creating a textual edit. Missing history, changed headings or failed extraction retain prior evidence. Large unmatched blocks use whole-passage highlighting to bound memory.

## Recovering a blocked source

The CRTC sometimes returns HTTP 403 to GitHub. A separate check can run the same collector from a network that can read the public documents. Start from current main, run the normal online collection and review every error and changed edition. Test, commit the verified records and check the public deployment. The failed run stays in GitHub history.

To retry only failed CRTC documents on a connection where the publisher permits access, run `python scripts/collect.py --retry-crtc` from the current checkout with the same dependencies. It uses the configured publisher links and extraction checks. A mismatch in the source definitions requires a full collection first. Review the status and edition changes, run the tests and publish the verified files as above. A remaining error exits unsuccessfully. The retry never moves the full archive timestamps or rechecks unaffected documents. Expand the warning for each affected document’s source and last successful check.

If a retry gets another CRTC 403, it can use a successful reading of that same source since the latest 09:41 UTC collection boundary. The page labels the blocked retry. The source check time, text history and last complete direct check keep their real dates. A previous cycle, different source, missing evidence or different error still requires review. Update the boundary in current_crtc_check and its tests if the schedule changes.

## Independent CRTC verification

The optional [VPS collector](https://github.com/jsdyer/jsdyer.github.io/tree/main/services/source-recovery) can check four fixed CRTC documents after a GitHub access denial. Its only adapter file is `scripts/vps_recovery.py`. The collector uses the same public addresses and identification as this archive. It stops on an access denial, redirect, incomplete transfer or failed format check. Only the four identifiers and SHA-256 digests travel to GitHub.

The watchdog App can send a fresh receipt to `vps-recovery.yml` on main. The receiver shares the archive writer lock. It checks the source definitions and the latest raw bytes recorded for each edition. Only an exact match for a document with an outstanding HTTP 403 updates that document’s confirmation time. The recheck preserves all text, page files, version dates, unrelated errors and full-pass timestamps. A changed file, even a change to page markup, requires normal direct collection and review. A same-cycle blocked retry can retain a successful independent check under the rule above.

To add or edit a source, update the matching entry in `sources.json` and the fixed addresses and expected headings in `scripts/vps_recovery.py`. Collect any new edition normally first. Run the offline tests and build below, publish the receiver and update the adapter commit and file digest in the VPS manifest. Install the reviewed collector revision and check its local status. The collector needs no publisher credentials. A GitHub push alone cannot update the installed VPS code.

## Collection and publication

The GitHub Actions schedule is `41 9 * * *` in UTC. Manual runs use the same writer lock. A push builds the saved archive offline. Pull requests cannot update the archive. The workflow checks out current main after acquiring the lock, validates the files, tests the site, then pushes the archive without force. A conflicting push fails safely and the recovery artifact preserves the attempted files. Review and merge only missing observations against the current archive. A skipped or delayed run cannot establish what happened during a gap.

Install Python 3.12, Node 24 and the dependencies in `requirements.txt`. Run `python scripts/collect.py` for an online update. Review changes in `web/data`. Run `python -m unittest discover -s tests`, `node --test tests/*.test.mjs`, then `python scripts/build.py`. Install `tests/browser-requirements.txt` and Playwright Chromium and run `python tests/browser_smoke.py`. Serve `dist/` locally with `python -m http.server -d dist`. GitHub Pages publishes the validated main build. Keep Pages set to GitHub Actions and grant the existing CoolCode watchdog App repository access if its installation is selective.

Source records retain their publishers’ terms. CoolCode is independent of the publishers. Status times describe the checks. The dates shown beside individual records describe the evidence.
