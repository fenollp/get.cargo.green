---
description: Compile a Rust package with extra rustc flags through cargo green, crate by crate, cached.
lede: Compile your package, passing extra flags to the final `rustc` call.
---

`cargo rustc` passes flags to the compiler for your package only. With `cargo green`, every `rustc`
call, that one included, runs in a sandbox and is cached under its flags: change the flags and only
your crate is rebuilt.

## With cargo green

```shell
cargo green rustc --release -- -C target-cpu=native
cargo green rustc --lib -- --emit=llvm-ir
cargo green rustc --crate-type=cdylib
```

**See also:** [`cargo green build`](build.md).
