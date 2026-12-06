---
description: Compile a Rust package with cargo green: every crate built in a sandbox, cached, and shared.
lede: Compile your package and its dependencies, each crate in its own sandboxed, cached build step.
---

`cargo green build` runs `cargo build` with `cargo-green` set as `$RUSTC_WRAPPER`. Cargo still
resolves and schedules the build; each `rustc` call and build script then runs in a pinned,
network-less sandbox, and its result goes to the cache. A crate that was already built, by you, a
teammate or CI, is downloaded instead of compiled. The files in `target/` are the same as with
`cargo build`.

## With cargo green

```shell
# Once per project: start from a clean slate
cargo clean

# Then build as usual, with one extra word
cargo green build
cargo green build --release
cargo green build --target aarch64-unknown-linux-gnu

# Any toolchain rustup knows of
cargo green +1.99.1 build --locked
```

When the build is over, `cargo green` sums up what it compiled, what it reused and what it stored.

Write down the whole build as one Containerfile, to read it, archive it or replay it elsewhere:

```shell
CARGOGREEN_FINAL_PATH="$PWD/my-bin.Dockerfile" cargo green build --release --bin my-bin
```

A dependency's build script that needs the network (to download a library, say) has to be granted
it, by name and version:

```toml
# Cargo.toml
[package.metadata.green.deps.openssl-sys]
network = true
```

!!! note
    Before it builds, `cargo green` checks that every dependency setting matches a package of your
    `Cargo.lock`, and prepares the base each `--target` builds on. See
    [crate version expressions](crate-version-expressions.md) and
    [working offline](working-offline.md).

**See also:** [configuration](configuration.md), [caching](caching.md),
[remote execution](remote-execution.md), [`cargo green check`](check.md).
