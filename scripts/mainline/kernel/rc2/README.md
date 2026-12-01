# RC2 kernel: exact source and build recipe

The `Image.gz` and the 103 modules shipped with LineageOS 24 RC2 (`kernel/` of the owner kit) are built by
`build.py` in this directory, from this repository's public export:

1. `../rc1g/prepare.py`: Linux v7.2.10 plus the published patches, configuration inputs and module sources (the clean RC1-G effective source).
2. `overlay/`: 75 files copied over that tree (sleep policy `kernel/a9_sleep.c`, boot deadline, pstore sizes, PSCI/cpuidle, MPM
   mailbox compatible, regulator/clock/UFS observability, RC1-G device tree edits), including the
   a9-fix11 battery sources as shipped. Upstream files keep their upstream author lines.
3. `kernel.config`: the final configuration; `olddefconfig` must not change it (the build stops if it does).
4. `make Image.gz modules qcom/sm6115-a9-rc1g.dtb` with the toolchain of `../rc1g/toolchain.nix` and the path-map rules of `../rc1g/reproducibility.py`
   (`LOCALVERSION=+`, `KBUILD_BUILD_USER=a9`, `KBUILD_BUILD_HOST=release`, `KBUILD_BUILD_TIMESTAMP=1970-01-01 00:00:00 UTC`).

```sh
export EXPORT=<this repository, as exported>  UPSTREAM=<local clone of linux-stable at v7.2.10 (7b20d05fd38de8e0be168956f6fd241d750c7d69)>
export WORK=<new empty directory, 40 GiB free>
nix-shell --pure --keep EXPORT --keep UPSTREAM --keep WORK "$EXPORT/scripts/mainline/kernel/rc1g/toolchain.nix" --run \
  'python3 "$EXPORT/scripts/mainline/kernel/rc2/build.py" --export-root "$EXPORT" --upstream "$UPSTREAM" --work-dir "$WORK" --jobs 10'
```

Result: `$WORK/package/Image.gz` (sha256 `3626294f7432771c5881293b6a248f15cdc4d1b6a864e09e05a2ed45716be392`), `$WORK/package/native-modules/*.ko`
(unstripped, as shipped), `kernel.config`, `Module.symvers`.

Reproduction status (measured 2026-12-01): `Image.gz` is byte-identical to the shipped file. 102 of the 103 modules are byte-identical to the
shipped ones; `msm.ko` differs only because the shipped one carried a wrong MODULE_AUTHOR (an identity rewrite of the author line had been
compiled in); the corrected source restores upstream's author line. Its `.text` is identical; `.modinfo`,
`.note.gnu.build-id`, `.symtab` and the DWARF array bound of the author string differ.
