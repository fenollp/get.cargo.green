---
description: Build a Rust package's documentation with cargo green, dependencies compiled in a sandbox and cached.
lede: Build your documentation; the compilation it needs comes out of the cache.
---

`cargo doc` compiles your dependencies before `rustdoc` documents them. With `cargo green`, that
compilation happens in sandboxed, cached build steps; `rustdoc` itself runs on your machine.

## With cargo green

```shell
cargo green doc --no-deps
cargo green doc --open

# Short form
cargo green d
```

!!! warning "Not sandboxed"
    `rustdoc`, and so doctests, run on your machine along with the procedural macros they expand.
    See the [security model](security.md).

**See also:** [`cargo green rustdoc`](rustdoc.md), [`cargo green test`](test.md) (doctests).
