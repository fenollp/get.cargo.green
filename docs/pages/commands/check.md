---
description: Check a Rust package for errors with cargo green, every crate's metadata cached and shared.
lede: Check your package for errors, without producing binaries: cached, crate by crate.
---

`cargo check` runs `rustc` without code generation. With `cargo green`, those `rustc` calls are
wrapped like any other: each dependency is checked once in a sandbox, then everyone reuses the
result. Pull a branch that bumps one dependency and only that crate, and what depends on it, gets
checked again.

## With cargo green

```shell
cargo green check
cargo green check --all-targets --all-features
cargo green check --workspace --locked

# Short form
cargo green c
```

!!! tip
    `cargo green check` and `cargo green build` don't share results: a check emits metadata only,
    a build emits code. Both are cached.

**See also:** [`cargo green clippy`](clippy.md), [`cargo green build`](build.md).
