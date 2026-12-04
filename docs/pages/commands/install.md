---
description: Install a Rust binary with cargo green install: every crate compiled in a sandbox, cached, shared.
lede: Install a Rust binary, compiled crate by crate in sandboxes, out of the cache when possible.
---

`cargo green install` builds the binary like `cargo install`, but every crate is compiled in a
pinned, network-less sandbox. That matters most here: installing a tool means building code you
haven't read, and a build script or procedural macro gets to run while it builds. In a sandbox it
can't read your SSH keys or tokens, nor phone home. The installed binary itself runs unsandboxed,
like any program you start.

## With cargo green

```shell
cargo green install --locked cargo-nextest
cargo green install --locked ripgrep@15.1.0

# From git
cargo green install --locked --git https://github.com/fenollp/supergreen.git cargo-green

# Into a directory of your choice
cargo green install --locked --root ~/.local cargo-deny
```

Get a Containerfile that rebuilds the binary from scratch, for anyone with a BuildKit builder:

```shell
CARGOGREEN_FINAL_PATH="$PWD/rg.Dockerfile" cargo green install --locked ripgrep@15.1.0
docker build --output=. - <rg.Dockerfile   # writes ./rg
```

!!! note "Settings come from the environment"
    When installing from a registry or from git, the package's code isn't local yet, so its
    `[package.metadata.green]` isn't read: set what it needs with `$CARGOGREEN_*` variables, such
    as `CARGOGREEN_ADD_APT="libssl-dev,pkg-config"`. Granting network access to dependencies
    (`$CARGOGREEN_DEPS_NETWORK`) isn't supported by `install` yet.

**See also:** [try out code you don't trust](guides/untrusted-code.md),
[ship a binary's Containerfile](guides/containerfile.md).
