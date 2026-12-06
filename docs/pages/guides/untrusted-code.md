---
title: "Try out code you don't trust"
description: "Build and install Rust tools and projects with cargo green, without handing their build scripts and proc-macros your machine."
---

# Try out code you don't trust

You found a promising crate, or a tool someone recommended. Building it runs code: its build
scripts and procedural macros, and those of its hundreds of dependencies, with your files, your
secrets and your network. One compromised or typosquatted package is enough to read your SSH keys
and cloud credentials, and send them off.

`cargo green` builds each crate in a sandbox instead: no network, no home directory, read-only
sources. Here's how to make the most of it, and where it stops.

## Install a tool

```shell
# Instead of: cargo install --locked some-tool
cargo green install --locked some-tool
```

While it builds, no build script or proc-macro can reach the Internet, read `~/.ssh`, `~/.aws` or
your registry tokens, or modify another crate. Once installed, the binary is a program like any
other: it runs as you, unsandboxed.

## Build a project you cloned

Before building, read what the project asks of `cargo green`. Its own `[package.metadata.green]`
is trusted: it can pick the base image, add OS packages and grant network access to dependencies.

```shell
git clone https://github.com/someone/something && cd something
grep -n -A10 'metadata.green' Cargo.toml */Cargo.toml
```

Then build it, and only build it:

```shell
cargo green build
```

`cargo green test`, `run` and `bench` execute what was built, and `cargo green doc` and `clippy`
run `rustdoc` and `clippy-driver` on your machine. Hold off on those until you trust the code.

## Where the sandbox stops

* `cargo` itself runs on your machine, and reads the project's `.cargo/config.toml`.
* A local crate's sandbox sees its whole directory but what `.dockerignore` excludes, files you
  don't commit included.
* Base stages have network access, and OS packages added with `add.apt` or `add.apk` aren't locked.
* Cached results are trusted: only use caches that people you trust can write.
* These are containers, not virtual machines: the kernel is shared.
* `CARGOGREEN_RUNNER=none` is **not** a sandbox: it compiles and runs everything on your machine.

The full list, and what the sandbox does guarantee, is in the [security model](../security.md).

## Tighter still

Compile on another machine, so nothing foreign even runs on your laptop's kernel:

```shell
DOCKER_HOST=ssh://throwaway-vm cargo green install --locked some-tool
```

See [compile on a bigger machine](remote.md).
