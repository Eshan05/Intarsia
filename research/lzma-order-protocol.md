# Can a fast LZMA score pick the orders worth a full encode?

Use the [same two prepared instruction streams](priced-order-protocol.md) and the original fast and full controls. Change only the screening step. Score each complete chained carry stream using LZMA1 in fast mode with the HC4 match finder, search depth 16, a 12 MiB dictionary, lc 3, pb 0 and nice length 273. Use preset 6 with these overrides and the LZMA-alone container. Discard both trial encodes. Send the second stream to the original compressor only if its trial length is **no larger** than the first. Ties in the final comparison keep the first winner. No score is needed for a single distinct order.

The 41 earlier updates and the two [zlib](order-gate-protocol.md) [experiments](priced-order-protocol.md) are development data for this decision. This is the final prospective test in this series. Use all 63 projects listed below in order, with no substitutions. Require listings for both platforms in the preliminary PyPI metadata check. Exclude PyMuPDFb because earlier work included PyMuPDF.

```text
arch
blake2b-py
blis
bsdiff4
cassandra-driver
chroma-hnswlib
clarabel
couchbase
cymem
cysignals
cyvcf2
dearpygui
dipy
docling-parse
dukpy
dulwich
fastbencode
fastexcel
fastnumbers
fastremap
fastwarc
fugashi
gmpy2
google-re2
ijson
intbitset
jsonschema-rs
lightgbm
lzokay
mapbox-earcut
mecab-python3
ml-dtypes
murmurhash
nh3
numpy-quaternion
optree
osqp
persistent
preshed
pybase64
pyerfa
pyhmmer
pyinstrument
pymeshfix
pyorc
pyreadstat
pystemmer
pyvips-binary
qiskit
qiskit-aer
rocksdict
scs
soxr
spglib
swiglpk
tables
torchtext
treelite
webrtcvad-wheels
xattr
yara-python
zope.hookable
zope.proxy
```

Apply the original [wheel and release selection](second-order-protocol.md). Freeze both platforms and the generator before measuring any new patch lengths. Keep all missing, identical and infeasible pairs visible. Treat platforms of one project as related. Use the [same three modes, rotating serial trials, verification and thresholds](order-gate-protocol.md#measurements). Include all preparation, both scoring passes, final encoding, verification and patch emission in the timed worker. Stop on any drift, wrong reconstruction, wrong winner or storage violation.

Decide on these eligible updates alone. Keep at least 90% of the full byte savings and avoid at least 50% of the extra generation time, both relative to fast. Require positive denominators. Report the three rounds and sensitivity to the biggest win and slowest full run. Do not change the cutoff, replace projects or repeat the selection process on this set.
