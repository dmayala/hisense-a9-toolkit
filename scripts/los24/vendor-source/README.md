# RC1-M vendor from source producers

Read `docs/release/vendor-from-source.md` in the toolkit export. The host-only
entry point is `coordinator_run.py`; capture the exact reference and run
`reference_diff.py` first. No reference payload is a build input. Missing
native/owner producers or unexplained byte/metadata differences stop before
filesystem creation. `result.json` requires actual offline validation; source
accounting and tests alone do not close R3.

## Qualified LOS source-project files and host tools

The completed LOS receipt pins its exact source manifest. Besides files in its
completed output directory, the resolver accepts a source file only within a
project declared by that manifest, with the same project path and current Git
revision. The selected file must match its pinned regular Git blob or its exact
LFS payload SHA256/size. Producer receipts record the project, revision, blob,
manifest hash and file SHA256. Untracked/changed files, wrong revisions, nested
checkout mismatches and paths outside these roots refuse. Refused metadata
candidates (including Android `/apex` links that are not host files) are recorded;
only a separately qualified candidate can produce an output. Missing/ambiguous
outputs still stop before consuming the materialize directory.

The two offline host verifiers are planned from the hash-verified completed
`otatools.zip`. `host_tools.py` selects exactly `checkvintf`,
`host_init_verifier` and their transitive ZIP library dependencies. Android's ZIP
omits the host C runtime; `host_runtime_files` pins those existing Nix loader,
glibc and libgcc files individually. No ambient build-output library directory
or unpinned runtime fallback is accepted. Planning reads hashes/ELF metadata and
writes nothing. Real materialization stages the qualified files in its fresh
`tools/` directory and records all hashes in `tools/receipt.json`; it never
installs tools into the completed LOS output. The staged loader/library set is
rechecked before and after offline validation, with the loader cache disabled.

The native FOSS input remains mandatory. See
[FOSS-BINDING-SCHEMA.md](FOSS-BINDING-SCHEMA.md) for the exact binding/receipt
shape and all 21 required installed paths. A source/NOTICE collection is not
substituted for native producer outputs. Native project helpers and missing LOS
outputs also retain their explicit refusal gates.

## Immutable native supplements and exact source copies

A profile may pin `qualified_inputs`: the earlier qualified output inventory,
its original profile hash, a successful native supplement receipt and exact
build plan, and an explicit source-copy map. This mode accepts only those
finite selections. It does not discover new outputs from a mutable cache.
The supplement must match every planned row and file, the original LOS source
manifest/completion, and restored-source status; all payload and metadata hashes
are rechecked. Ordinary modules retain the existing license-condition refusal.
APEX containers must carry a nonempty embedded NOTICE, which is separately
hashed in their producer evidence.

Source-copy catalog rows allow only the `repo` producer and exact reference
SHA256. Their map pins a regular Git blob at the manifest's project revision
or this toolkit's source commit. Reading an immutable Git object is separate
from qualifying a working file: `ManifestInputs.describe` still refuses a
checkout at another revision. Source-copy receipts preserve the project,
revision, blob, file hash, and full pinned notices. They make no compilation
claim. Missing, ambiguous, proprietary and unmapped inputs continue to refuse.

`real_materialize.py --check --profile PROFILE --out FRESH_OUT` uses the same
input resolver as materialization and prints exact missing rows without
consuming the output, extracting images or tools, or running native producers.
Exit 75 means inputs remain; it is not permission to omit them.

`helper_compile.py` is a coordinator-only compile/link phase for the 22
standalone project helpers in `helper-recipes.json`. A SHA-pinned plan records
all sources/local headers, compiler files, recipes and the clean source commit.
It never invokes legacy private image/cache staging, builds a kernel, modifies
LOS, starts a container, or runs a target. It needs no LOS lock or cidfile.
Any future container runner must place its cidfile on local disk, never the
root-squashed build NFS export. Its output is an explicitly partial project
binding; the unchanged full `--project-bundle` contract still requires all 31
project paths. A profile can separately declare the helper plan and its exact
partial completion paths. An absent completion leaves those rows missing; a
completed addition must match that plan, source/recipe/tool trace, native receipt
and payload hashes exactly. Compiler success does not establish hardware
qualification.

The MIT owner-RAM helper source is restored verbatim from toolkit commit
`9b2a3cb059b450344a4cefe62b38c35ba8a8eaaa`; its SHA256 remains the value already
pinned by the producer catalog. No runtime mount/credential behavior changed.
