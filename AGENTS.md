Intarsia studies how to deliver an existing binary release to a machine with little free storage. Our question is **“Given two versions of a binary and a fixed temporary storage budget, how can we minimize data transfer while guaranteeing correct in-place reconstruction?”**

Both versions are fixed. The generator chooses the order of writes, which old bytes to preserve and which bytes to send. The installer must finish every read of an old block before overwriting it or redirect that read to a preserved copy.

- How much does write order change the compressed patch size at the same budget?
- When several blocks compete for a scratch slot, which saves the most transfer over its lifetime?
- How do generation time, planner memory and installer memory scale with file size?

Count every byte of the compressed patch. Charge peak logical scratch and positive file growth against the installation budget. Report RAM, patch staging and physical filesystem allocation separately. Keep infeasible pairs visible.

Use Rust for the implementation. Keep the reference planner reproducible. Compare against fixed orders and existing in-place tools under equivalent constraints. Freeze choices before testing unseen releases and report losses alongside wins.

Keep each published result's runner, input pins, compact measurements and reporting or figure code in `research/`. Link the commands from the [reproduction guide](research/REPRODUCING.md). For external inputs, document how to obtain them and which checks need the originals.

> [!IMPORTANT]
> Verify every reconstruction byte for byte on disposable files. Correctness after uninterrupted execution leaves authentication and crash recovery open. Keep live installations out of experiments.
