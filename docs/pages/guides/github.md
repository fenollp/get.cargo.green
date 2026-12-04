---
title: "Your projects on GitHub"
description: "Use cargo green on your open source Rust projects, locally and in GitHub Actions, with a shared cache on GHCR."
---

# Your projects on GitHub

You maintain a few Rust projects on GitHub. You build them on your laptop, CI builds them on every
push and pull request, and both compile the same dependencies over and over. This guide gets your
laptop and GitHub Actions to share one cache, kept in the GitHub Container Registry (GHCR) next to
your code.

## On your machine

```shell
cargo install --locked cargo-green
{ cargo green supergreen setup 2>/dev/null || true; } | sudo /bin/sh -xe

cd ~/src/my-project
cargo clean
cargo green build
cargo green test
```

Every crate is now built in a sandbox and stored in your local builder's cache. Switching branches,
or opening a second worktree, reuses it.

## Keep the cache in GHCR

Name an image of your repository's to hold the cache. Everyone who builds the project reads it,
so say so in `Cargo.toml`:

```toml
[package.metadata.green]
cache-from-images = [ "docker-image://ghcr.io/you/my-project/cache" ]
```

Writing to it is for you and your CI only: that's an environment variable, set where it applies.
To push from your machine, log in once with a [personal access token](https://github.com/settings/tokens)
that has the `write:packages` scope:

```shell
echo "$GHCR_TOKEN" | docker login ghcr.io -u you --password-stdin
CARGOGREEN_CACHE_TO_IMAGES=docker-image://ghcr.io/you/my-project/cache cargo green build
```

!!! tip "Let contributors read it"
    A package pushed to GHCR starts private. In the package's settings on GitHub, make it public
    (and link it to the repository): anyone building your project then reads your cache,
    contributors and their forks' CI included.

## In GitHub Actions

Pushes to `main` write the cache, pull requests only read it: a pull request from a fork can't
push packages, and you don't want it to.

```yaml
# .github/workflows/ci.yml
name: CI
on:
  push:
    branches: [main]
  pull_request:

permissions:
  contents: read
  packages: write   # to push the cache, on pushes to main

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
      - uses: dtolnay/rust-toolchain@stable

      - name: Install cargo-green
        run: cargo install --locked cargo-green

      - name: Set up cargo-green
        run: |
          if ! cargo green supergreen setup; then
            { cargo green supergreen setup 2>/dev/null || true; } | sudo /bin/sh -xe
          fi

      - name: Write the cache, on main
        if: github.event_name == 'push'
        run: |
          echo "${{ secrets.GITHUB_TOKEN }}" | docker login ghcr.io -u "${{ github.actor }}" --password-stdin
          echo "CARGOGREEN_CACHE_TO_IMAGES=docker-image://ghcr.io/${GITHUB_REPOSITORY,,}/cache" >>"$GITHUB_ENV"

      - run: cargo green fetch --locked
      - run: cargo green clippy --frozen --all-targets -- -D warnings
      - run: cargo green test --frozen
```

* Every job reads the cache, as `Cargo.toml` says. Only pushes to `main` write it.
* `${GITHUB_REPOSITORY,,}` lowercases `Owner/Repo`: image names must be lowercase.
* A failed cache export fails the build: that's why only jobs that can push are told to.
* There is no cache step to add, nor to key on `Cargo.lock`: bump a dependency and only that crate,
  and what depends on it, gets rebuilt.

!!! note "Installing cargo-green"
    `cargo install` compiles `cargo-green` on every run. To skip that, cache `~/.cargo/bin/cargo-green`
    with [`actions/cache`](https://github.com/actions/cache), keyed on the version you install.

## What's next

* Pass on your cache to the people who build your project: [caching](../caching.md).
* Build for other targets, or offline: [working offline](../working-offline.md).
* Every setting: [configuration](../configuration.md).
