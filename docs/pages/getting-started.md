---
title: "Getting started"
description: "Install cargo green, set it up, and run your first sandboxed, cached Rust build."
---

# Getting started

`cargo green` is a `cargo` plugin that builds each crate of your project in its own sandboxed,
pinned build step, then caches the result. Your commands don't change, they get one extra word:
`cargo green build`. Your teammates and your CI reuse what you built, and you reuse theirs.

* **Same `cargo`**: `cargo` still resolves and schedules builds, and `target/` holds the same files.
* **Cached per crate**: change one crate, rebuild that crate and what depends on it, nothing else.
* **Sandboxed**: build scripts and procedural macros run without network and without your files.
* **Remote-ready**: compile on a bigger machine over SSH, run the result locally.

## 1. Install

```shell
cargo install --locked cargo-green

# Make sure $CARGO_HOME/bin is in your $PATH
which cargo-green
```

Builds run in [BuildKit](https://github.com/moby/buildkit), so the machine needs a
[`docker`](https://github.com/docker/docker-install) or [`podman`](https://podman.io/docs/installation)
client. The daemon can be [another machine](guides/remote.md). See [installation](installation.md)
for the minimum versions.

## 2. Set up

Builds see your `$CARGO_HOME` where the build images keep theirs, `/usr/local/cargo`.
`setup` prints the commands that make it so, for you to run:

```shell
{ cargo green supergreen setup 2>/dev/null || true; } | sudo /bin/sh -xe
```

Then make sure everything is in order:

```shell
cargo green supergreen doctor
```

## 3. Build

```shell
cd my-project
cargo clean        # once: cargo green does more work than cargo, start from a clean slate
cargo green build
cargo green test
```

The first build compiles everything and fills the cache. The next one, on this machine or any
machine that shares the cache, starts from it. Plain `cargo build` keeps working afterwards.

Like it? Make it invisible:

```shell
alias cargo='cargo green'
```

## 4. Share the cache

Point `cargo green` at an image registry you can push to, and everyone who can pull from it skips
what you built:

```toml
# Cargo.toml
[package.metadata.green]
cache-images = [ "docker-image://ghcr.io/you/your-project" ]
```

## Next

<div class="grid cards" markdown>

-   :material-github: **[Your projects on GitHub](guides/github.md)**

    ---

    Build locally and in GitHub Actions, sharing one cache on GHCR.

-   :material-domain: **[At work, with a private GitLab](guides/company.md)**

    ---

    GitLab CI, the GitLab container registry, a shared builder and a team-wide cache.

-   :material-server-network: **[Compile on a bigger machine](guides/remote.md)**

    ---

    Keep the laptop cool: build over SSH, run locally.

-   :material-shield-lock: **[Try out code you don't trust](guides/untrusted-code.md)**

    ---

    Build and install tools without handing their build scripts your machine.

-   :material-file-code: **[Ship a binary's Containerfile](guides/containerfile.md)**

    ---

    One file that rebuilds your binary, anywhere, the same way.

-   :material-console: **[Every command](commands.md)**

    ---

    `cargo green build`, `test`, `install`, `fetch`, … with examples.

</div>
