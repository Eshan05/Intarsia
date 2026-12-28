# When should the generator try a second order?

Select the two best distinct block sequences with the existing Rust planner. Try the second sequence if its level-1 zlib score is at most 101% of the first score **or** its block sequence is the exact reverse of the first. Compare actual block indices, including when a weighted schedule happens to run in file order. A single distinct sequence never needs another encode.

The 1% score margin is a heuristic chosen on 41 known updates. It is independent of the 1% storage allowance. Compare this fixed rule on the following 50 new projects, in order, without substitutions.

```text
adbc-driver-manager
ahocorasick-rs
arro3-core
astropy
backports-zstd
blosc2
cftime
ciso8601
clickhouse-driver
curl-cffi
cython
datasketches
dbus-fast
editdistance
faiss-cpu
fastavro
fastparquet
fonttools
gevent
google-crc32c
igraph
immutables
isal
lazrs
levenshtein
lmdb
mmh3
netcdf4
numba
numcodecs
obstore
pillow-heif
protobuf
pycocotools
pygit2
pyogrio
pypdfium2
pyproj
pysam
python-rtmidi
pyzstd
rasterio
selectolax
soundfile
sourmash
thriftpy2
tomli
uarray
unicodedata2
zopfli
```

Use the [previous input rules](second-order-protocol.md) and the same [wheel selection code](second_order_inputs.py). Pin both platforms before measuring any new patch sizes. Include every missing, identical and infeasible pair. Treat platforms from one project as related.

## Measurements

Run three modes on each eligible release pair. Fast tries only the first schedule. Full always tries the next distinct schedule if available. Screened follows the rule above. Retain the first winner on ties. Reconstruct every emitted patch on a disposable copy and check its bytes, growth and peak scratch. Require the screened patch to equal the full patch when admitted and the fast patch otherwise. Stop on drift, invalid output or a storage violation.

Time three rounds per pair in fresh worker processes, one at a time. Rotate the starting mode across pairs and rounds so every mode runs once in each position per pair. Include matching, planning, encoding, generation-time verification and writing the patch. Exclude acquisition, compilation, process startup and independent checks of the saved patches.

## Decision

Let $B_m$ be the total patch bytes in mode $m$ over the same eligible pairs. Let $T_m$ be the sum of per-pair median elapsed times in that mode. Before changing the default, require both denominators to be positive and both conditions to hold.

$$
\frac{B_{\rm fast}-B_{\rm screened}}{B_{\rm fast}-B_{\rm full}}\geq 0.90
\qquad
\frac{T_{\rm full}-T_{\rm screened}}{T_{\rm full}-T_{\rm fast}}\geq 0.50
$$

Report missed savings, individual rounds and sensitivity to the largest saving and most expensive update. The decision uses all eligible pairs. Do not retune on this test set.
