# Pure source configuration producer

`produce.py` rebuilds exactly eight vendor configuration files from pinned public
Git blobs, hash-pinned exported toolkit files and explicit source transforms.
`source-map.json` records project, commit, blob and SHA256 identities. For the
two original A9 audio scripts, commit/blob fields record historical attribution;
generation reads their exported relative files under `--a9` with strict root
containment and SHA256 verification. No toolkit `.git` or old commit is required.
The committed output bytes live once under `../integration/etc`; the finite
destination/source/hash map is `binding-contract.json`. Paths in that contract
are relative to this directory. `generation.json` records actual pure generation,
not a native build or source acquisition receipt.

```sh
python3 scripts/los24/vendor-source/config-source/produce.py --los /path/to/los --out /tmp/a9-config-generated
python3 scripts/los24/vendor-source/config-source/test_config_source.py --los /path/to/los
```

`--a9` defaults to the repository containing this script; neither checked-out
HEADs nor ambient installed output files supply upstream source bytes. Python standard
library and local Git are sufficient. No native toolchain, image extraction,
reference payload, private cache or network is used. Tests regenerate to a fresh
temporary directory and compare all eight committed files, verify notices and
source-hash refusal, restrict producer reads to its map/self, two exported
toolkit files and enumerated immutable Git blobs, and regenerate from a minimal
toolkit tree without `.git`. Parent traversal and escaping toolkit symlinks
refuse. Upstream inputs must be exact Git entries of mode 100644 or 100755;
symlinks and other entry types refuse before content is read.

The minimal semantic transforms preserve the known r7 parameters:

- Restore four Assistant aliases to existing media/speaker references and remove
  two unused newer Assistant tables. Execute pinned `volume-policy.py` for
  fourteen explicit stream ranges and restrained MUSIC speaker points. Volumes,
  tables and engine output are byte-identical to r7.
- Apply the published `build.py` BLE broadcast removal: exactly one mix port,
  device port and route. LE unicast/A2DP/hearing-aid entries remain. Bluetooth
  output is byte-identical to r7.
- Remove camera virtual-device metadata and ID 1376262 from the public metadata
  lists. Restore the back dynamic-range tuple `[2,3,0]`. Remove logical front
  concurrent-multiresolution format `[34]` and request/result ID 1703940. Expand
  front size tables using the explicit `FRONT_SIZES`, preserving source raw/input
  entries and logical format versus physical size ordering. Minimum duration is
  33331760 ns; missing JPEG stalls use 6.5 ns/pixel and 1024x768 restores 5111808
  ns. Existing raw/JPEG exceptions and the absent logical format33/176x144 output
  remain. Camera depth is byte-identical; back/front use strict JSON serialization
  with all parsed values and array order equal to r7, fixing old front trailing
  commas.
- BoringSSL init source is unchanged. Its leading public comment is retained;
  all directives match r7.

All four audio outputs and camera depth are byte-identical to r7. Other byte
differences are JSON formatting or the BoringSSL comment. Historical upstream
parents were absent in the local shallow Git repositories; this is a current
public-base reconstruction with authored semantic deltas, not a recovered legacy
checkout. Comparison evidence is not a producer input.

`notices/` contains complete pinned Frameworks AV and BoringSSL notices,
BoringSSL's regular `src/LICENSE` and camera's declared Android-Apache-2.0 text.
The upstream top-level `LICENSE` is a symlink and is never treated as license
text. The full `src/LICENSE` and `NOTICE` texts currently have identical hashes.
`license-declarations/` preserves the upstream module/package declarations.
`MODIFICATIONS.txt` describes the edits. Keep these with the source/output
provenance. The original A9 scripts contain no per-file license header; this
recipe does not invent one. The producer supplies bytes and notice provenance;
existing integration metadata policy and assembled-image/device checks retain
their own scope.
