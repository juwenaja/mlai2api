# Source publication

[English](publishing.md) | [Bahasa Indonesia](publishing.id.md)

This guide covers preparing a source snapshot for public distribution. It does not publish, commit, or upload anything.

## Protect repository identity

Git records author and committer names and email addresses in every commit. `.gitignore` affects untracked files; it does not remove information from existing history. Before making a repository public, inspect its full history, tags, remotes, signing configuration, and hosting account.

If the existing history contains private identity details, do not publish that history. Create a fresh repository from a reviewed source snapshot and set an identity intended for public use before the first commit.

## Review the public source snapshot

The export script uses an explicit file allowlist rather than copying the working tree. It excludes `.git`, runtime state, credentials, local environment files, and databases. To prepare an optional archive in a private staging location:

```sh
python3 -B scripts/export-public.py --out /path/to/private-staging/mlai2api-bridge.zip
unzip -l /path/to/private-staging/mlai2api-bridge.zip
```

Inspect the archive after extraction into a new, empty directory. Confirm that the launchers, documentation, examples, license, and required scripts are present. Do not include generated archives in a routine source update unless you intend to publish a release artifact.

The scanner checks for common patterns such as non-example email addresses, absolute home paths, and signed tokens. Pattern checks cannot identify every private name, alias, domain, or device ID. For additional checks, keep one private literal per line in a deny-list outside the repository and pass it with `--deny-file`. The exporter reports a file and line number without echoing the matched value.

## Start a clean public repository

Use a reviewed source snapshot in a new directory, then initialize a new repository and configure a public identity before the first commit:

```sh
git init -b main
git config --local user.name 'Project Maintainer'
git config --local user.email 'maintainer@example.invalid'
```

Review commit author and committer settings, signing keys, the remote host, and the account that will own the repository. An account or signing key can associate a publication with its owner even when commit email is hidden. The exporter does not create commits, rewrite history, or upload files.
