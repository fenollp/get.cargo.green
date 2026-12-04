---
description: Package a Rust crate with cargo green: the verification build runs in sandboxes, out of the cache.
lede: Assemble your crate into a `.crate` file, and verify it builds, in sandboxes.
---

`cargo package` builds the packaged crate to make sure it compiles. With `cargo green`, that
verification build runs crate by crate in sandboxed, cached build steps, so its dependencies are
usually already built.

## With cargo green

```shell
cargo green package
cargo green package --list        # what goes into the .crate
cargo green package --no-verify   # skip the verification build
```

**See also:** [`cargo green publish`](publish.md).
