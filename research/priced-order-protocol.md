# Can pricing reveal which write orders are worth compressing?

Keep the planner and all encodings fixed. Score each distinct order **after** sequence pricing and chained carry prediction, immediately before final LZMA compression. Use the length in bytes of the complete instruction stream compressed with level-1 zlib. The second order reaches LZMA when its score is at most 100.5% of the first score. Compare integers with `200 * second <= 201 * first`. This also admits a second order with a better score. There are no exceptions for reversals, project names, platforms or target size. Keep the first winner on ties.

The [first experiment](order-gate-protocol.md) used the planner's raw scores. This separate rule was chosen using the same 41 development updates. The 50 projects from the first experiment are excluded from this decision. Use these 55 additional projects in order, without substitutions. Candidate selection required compatible wheel listings on at least one platform. Exclude pycryptodomex because earlier work included PyCryptodome.

```text
aioquic
argon2-cffi-bindings
awscrt
biopython
bitstruct
black
cmarkgfm
coincurve
confluent-kafka
crc32c
cryptography
dawg2
fastcrc
fastrlock
fiona
h3
h5py
imagecodecs
jellyfish
libcst
marisa-trie
miniaudio
moderngl
mypy
ninja
openexr
pcre2
pendulum
pillow-avif-plugin
pillow-jxl-plugin
primp
psycopg2-binary
pycapnp
pycurl
pyfastx
pygame
pynacl
pyopencl
pyrodigal
rjsmin
shap
sounddevice
spacy
statsmodels
sudachipy
thinc
tornado
tree-sitter-python
tree-sitter-rust
unicorn
wasmtime
webp
wordcloud
xgboost
xmlsec
```

Use the existing [input selection](second-order-protocol.md), [storage allowance, verification, timing and decision criteria](order-gate-protocol.md#measurements). Pin both platforms before measuring any new patch sizes. Keep missing, unchanged and infeasible pairs visible. Stop on any reconstruction, drift or budget failure.

Compare fast, full and screened in three serial rounds with rotating order. Charge all screening work to the screened mode, including both scores and preparation of the second instruction stream even on a skip. Require the same patch as full when admitted, or fast when skipped. Require positive gains over fast, at least 90% of the full byte savings and at least 50% of the additional generation time avoided on this set. Report individual rounds and sensitivity to the largest gain and longest run. Do not adjust the rule on these results.
