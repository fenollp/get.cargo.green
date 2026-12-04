---
description: Download everything a Rust build needs with cargo green fetch, then build offline.
lede: Download your dependencies, and everything else a build needs, so it can run offline.
---

`cargo green fetch` runs `cargo fetch`, then goes further: it checks your dependency settings
against `Cargo.lock`, and prepares ahead of time what builds start from. That is your crates, your
git dependencies and the base stage of each target, with its toolchain and OS packages.

## With cargo green

```shell
# While online
cargo green fetch
cargo green fetch --target aarch64-unknown-linux-gnu

# Later, anywhere
cargo green build --offline
cargo green build --target aarch64-unknown-linux-gnu --frozen
```

In CI, fetch in one step and build in the next, so a network error is easy to tell apart from a
build error:

```yaml
- run: cargo green fetch --locked
- run: cargo green build --frozen
```

!!! note "Cross compiling"
    Each `--target` has a base of its own, with that target's `std`. `fetch` prepares the targets
    given with `--target`, `--config build.target=…` or `$CARGO_BUILD_TARGET`, not those set in
    config files' `build.target` nor in aliases. See [working offline](working-offline.md).

**See also:** [working offline](working-offline.md), [`cargo green update`](update.md).
