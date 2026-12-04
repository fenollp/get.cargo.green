---
description: Publish a Rust crate with cargo green: the verification build runs in sandboxes, out of the cache.
lede: Upload your crate to a registry, after a verification build that runs in sandboxes.
---

Like [`cargo green package`](package.md), `cargo green publish` verifies that the crate builds
before uploading it, and that build goes through `cargo green`. Uploading is `cargo`'s business:
your registry token is used by `cargo`, never handed to a build step.

## With cargo green

```shell
cargo green publish --dry-run
cargo green publish
```

**See also:** [`cargo green package`](package.md), [security](security.md).
