# Next experiment

**How much of the [2.06% saving](research/MATCHING.md) can a cheaper rule retain?**

Compare the existing filter with two simpler variants. First, merge adjacent literals alone. Then allow dropping reads using only instruction lengths and a penalty for discarding exact copies. Keep the same group compression check. This isolates the value of compressing every fragment and pricing its residual.

Freeze the rules before running the 18 regression pairs. Hold the match records, write order, scratch saves and final codec fixed. Measure complete patch bytes and verify every reconstruction. Repeat timings serially on small and large inputs, separating filter time from compression. Check unseen releases before changing the default.
