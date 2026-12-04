---
title: "Commands"
description: "Every cargo subcommand cargo green wraps, with examples, and Cargo's own reference for each."
---

# Commands

`cargo green` is a `cargo` plugin: put `green` after `cargo` and the command works as it always
did, its `rustc` calls and build scripts now running in sandboxed, cached build steps. Each page
below says what `cargo green` adds, shows examples, then carries Cargo's own reference for the
command. Its address is the command: `cargo green build` is documented at
[cargo.green/build](build.md).

{{ commands }}

Other `cargo` subcommands (`add`, `tree`, `fmt`, `new`, …) have nothing to build: `cargo green`
hands them to `cargo` untouched.
