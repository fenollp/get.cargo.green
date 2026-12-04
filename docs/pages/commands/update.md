---
description: Update Cargo.lock with cargo green update, and check dependency settings still match.
lede: Update your `Cargo.lock`, and check your per-dependency settings still match it.
---

`cargo green update` runs `cargo update` without building anything, so it needs no runner. Then:

* it checks your [dependency settings](crate-version-expressions.md) against the new lockfile, and
  warns about those that no longer match a package (a build would fail on them);
* when the update moved dependencies known to be flaky, it runs `cargo update` a second time.

## With cargo green

```shell
cargo green update
cargo green update --precise 1.0.219 serde
cargo green update --dry-run
```

**See also:** [crate version expressions](crate-version-expressions.md),
[`cargo green fetch`](fetch.md).
