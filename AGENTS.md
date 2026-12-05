# AGENTS.md

Omarchy shell plugin (`io.github.filipechagas.mxmaster`): a Quickshell bar widget
and background service backed by a pure-stdlib Python HID++ 2.0 + `/dev/uinput`
bridge (`bridge/`) for managing Logitech MX Master 3S mice.

## Checks

Run both check scripts before every commit or release:

- `tests/check.sh` — local full suite: `omarchy plugin validate .`, Qt 6 QML syntax
  check (`qmlformat`), Python unit tests (`tests/python`), and Node `Model.js`
  unit tests (`tests/qml/test_model.mjs`).
- `tests/ci.sh [version]` — CI-portable subset: marketplace manifest contract,
  required root files (`README.md`, `LICENSE`, `preview.png`, `CHANGELOG.md`),
  matching `CHANGELOG.md` section, Python unit tests, and Node `Model.js` tests.

## Live testing

When installed as a symlink into `~/.config/omarchy/plugins/io.github.filipechagas.mxmaster`,
`omarchy-shell` may keep serving previously compiled QML (it logs
`Module path … is outside of the config folder`). After editing QML or the bridge,
run `omarchy restart shell` before verifying live behavior.

## Preview screenshot (`preview.png`)

The root `preview.png` is used both in `README.md` and as the listing card image
on <https://plugins.omarchy.org>.

- Keep `preview.png` at the repository root (PNG, under 50 MB and 40 MP).
- Render it from `Panel.qml` against the Omarchy shell theme using deterministic,
  privacy-safe fixture data (never real hostnames or personal data).
- Regenerate `preview.png` whenever the main panel layout or controls change
  significantly, and visually inspect it before committing.

## Creating a release

1. Add a `## <version>` section (exact `MAJOR.MINOR.PATCH`, no `v` prefix) to
   `CHANGELOG.md` describing the changes — its body becomes the GitHub release notes.
   Commit your changes and push to `main`.
2. Run `scripts/release.sh <version>`. It:
   - Verifies `main` is clean, synced with `origin/main`, and the tag does not exist.
   - Updates `"version"` in `manifest.json` if needed.
   - Runs `tests/check.sh` and `tests/ci.sh <version>`.
   - Commits the version bump (if modified), creates an annotated `v<version>` tag,
     and pushes `main` and `refs/tags/v<version>` atomically.
   - Prints the full 40-character release commit SHA and a prefilled marketplace
     verification link.
3. Wait for the `CI` and `Release` workflows to finish green:
   ```bash
   gh run list --workflow ci.yml
   gh run list --workflow release.yml
   ```
   The `Release` workflow re-runs `tests/ci.sh` for the tagged version and creates
   the GitHub release from the matching `CHANGELOG.md` section.
4. If the user has the git-installed plugin (not a dev symlink), update it locally
   with `omarchy plugin update io.github.filipechagas.mxmaster --yes` and
   `omarchy restart shell`.
5. Never rewrite or delete a pushed tag; if a release has a problem, fix it on
   `main` and cut the next patch version.

## Omarchy plugin marketplace (`omacom/omarchy-plugin-marketplace`)

Listings at <https://plugins.omarchy.org> are pinned to an exact 40-character
commit SHA and managed through GitHub issues on `omacom/omarchy-plugin-marketplace`.
Always read the current upstream `SUBMISSION.md` and issue templates before
submitting, as form fields and automation rules can evolve:

- <https://github.com/omacom/omarchy-plugin-marketplace/blob/main/SUBMISSION.md>
- <https://github.com/omacom/omarchy-plugin-marketplace/blob/main/.github/ISSUE_TEMPLATE/submit-plugin.yml>
- <https://github.com/omacom/omarchy-plugin-marketplace/blob/main/.github/ISSUE_TEMPLATE/verify-plugin.yml>

### First-time plugin submission

Submit a new listing using the `[Plugin]: MX Master 3S` issue format (all six
headings in exact order, one allowed category, 1–3 allowed tags, and all five
checklist statements checked):

```markdown
### Repository URL

https://github.com/filipechagas/omarchy-mx-master-3s

### Category

Hardware

### Tags

bar, hyprland, quickshell

### Suggest a missing tag

_No response_

### Maintainer notes

Requires a one-time udev rule (`scripts/60-omarchy-mxmaster.rules`) granting `TAG+="uaccess"` to Logitech HID++ `/dev/hidraw*` devices; users can apply it via the optional in-panel `pkexec` button (runs only fixed system binaries with the rule embedded; nothing from the plugin checkout runs as root) or manually via the `sudo tee` command in the README.

### Submission checklist

- [x] The repository is public and contains installation and removal instructions.
- [x] I have documented the plugin license and any external dependencies.
- [x] I confirm that I own or have permission to submit this plugin and its preview assets.
- [x] The plugin does not overwrite user configuration without explicit consent.
- [x] I understand that approval is for listing and is not a security review.
```

Show the completed title and body to the owner and confirm every checklist item
before creating the issue:

```bash
gh issue create \
  --repo omacom/omarchy-plugin-marketplace \
  --title "[Plugin]: MX Master 3S" \
  --body-file /tmp/omarchy-plugin-submission.md
```

### Updating the listing for new releases (`[Verify]`)

After the plugin is listed and a new `vX.Y.Z` release is green on `main`, submit
a **Plugin verification** issue targeting the exact 40-character commit SHA of
the released `main` `HEAD` (never a branch or tag name).

Check for an existing open verification issue first; if one exists for an older
commit, edit its title and body with the new SHA (editing retriggers validation)
rather than opening a duplicate.

Create an issue titled `[Verify]: MX Master 3S X.Y.Z` with these exact headings
and order (put release notes or CI links in a separate comment, not in the body,
because extra headings fail validation):

```markdown
### Verification action

Verify and publish a newer upstream commit

### Plugin ID

io.github.filipechagas.mxmaster

### Repository URL

https://github.com/filipechagas/omarchy-mx-master-3s

### Target commit

FULL_40_CHARACTER_RELEASE_COMMIT_SHA

### Verification acknowledgment

- [x] I understand that only the exact target commit can become a verified marketplace snapshot and that verification is not a security audit.

### Standard installation acknowledgment

- [ ] I confirm that this listed root plugin supports the standard Omarchy installation path and does not require manual setup.
```

Show the completed issue to the owner for approval, then submit:

```bash
gh issue create \
  --repo omacom/omarchy-plugin-marketplace \
  --title "[Verify]: MX Master 3S X.Y.Z" \
  --body-file /tmp/omarchy-plugin-verify.md
```

Watch the bot's validation and Automated Security Baseline comments. Wait for
checks to settle; publication requires a maintainer to apply `approved-and-verified`.

### Keep the repository listable

- `manifest.json` `id` (`io.github.filipechagas.mxmaster`) is permanent; never rename it.
- Keep root `manifest.json`, `README.md` (with Install, Update, and Remove sections),
  `LICENSE`, and `preview.png` in place.
- Do not add symlinks inside the repository (`omarchy plugin validate .` rejects symlinks).
- Because this plugin offers an optional `pkexec` trigger for udev permissions,
  expect the Automated Security Baseline to report `review-required` and keep
  `Standard installation acknowledgment` unchecked unless udev setup is no longer required.
- Never run, source, or copy files from the plugin checkout as root (marketplace
  review finding on #16426). The `pkexec` path (`Model.udevInstallCommand()`) runs
  only fixed `/usr/bin` binaries with the rule embedded as `Model.UDEV_RULE`;
  `scripts/60-omarchy-mxmaster.rules` is a reference copy kept byte-identical by
  `tests/qml/test_model.mjs`, as is the README manual `sudo tee` block.
