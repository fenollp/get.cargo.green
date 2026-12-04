---
description: Lint a Rust package with Clippy through cargo green: dependencies built in a sandbox and cached.
lede: Lint your code with Clippy, while your dependencies come out of the cache.
---

Clippy lints your workspace's crates with `clippy-driver`. With `cargo green`, your dependencies
are compiled in sandboxed, cached build steps as usual, while `clippy-driver` lints your own crates
on your machine, along with the procedural macros it expands.

## With cargo green

```shell
cargo green clippy
cargo green clippy --all-targets --all-features -- -D warnings

# Apply Clippy's suggestions
cargo green clippy --fix --allow-dirty
```

In CI, a cold runner lints right away: it downloads its dependencies' results instead of building them.

```yaml
# .github/workflows/ci.yml
- run: cargo green clippy --locked --all-targets -- -D warnings
```

!!! warning "Not sandboxed"
    `clippy-driver` runs on your machine, not in a sandbox: read the [security model](security.md).

**See also:** [`cargo green check`](check.md).
