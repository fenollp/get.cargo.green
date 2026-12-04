---
description: Build a Rust package's documentation with custom rustdoc flags through cargo green.
lede: Build your package's documentation with extra flags for `rustdoc`.
---

Like [`cargo green doc`](doc.md), the compilation it needs runs in sandboxed, cached build steps,
and `rustdoc` itself runs on your machine.

## With cargo green

```shell
cargo green rustdoc --open -- --document-private-items
cargo green rustdoc --lib -- --cfg docsrs
```

!!! warning "Not sandboxed"
    `rustdoc` runs on your machine, with the procedural macros it expands. See the
    [security model](security.md).

**See also:** [`cargo green doc`](doc.md).
