# Private runtime dependency corrections

The first complete source-built vendor reached SurfaceFlinger but the next boot
exposed real audio, Widevine, camera, and Wi-Fi loader failures. The corrections
preserve the existing kernel, owner extraction selection, service definitions,
SELinux policy, signer, and diagnostic capture.

- Select normal vendor libxml2 for both audio and Wi-Fi. Its vendor target
  excludes ICU; the accidentally selected platform variant requires libandroidicu.
- Include six current audio AIDL dependency libraries beside the standalone
  audio service's existing private dependencies. Include vendor libui and its
  allocator 3.0/4.0 and mapper 2.1 dependencies beside the camera dependencies.
- Restore the finite private RUNPATHs lost during native rebuilding. RUNPATH is
  not transitive: a main executable's path does not fix libhidlmemory's children.
  `private-runpaths.json` records the existing contracts and new private libraries.
  Transform qualified copies with pinned patchelf, preserving the original native
  outputs. Receipts explicitly distinguish raw compiler output from post-link
  output and retain both hashes, tool hash, recipe hash, and original provenance.
- Select the exact public libcrypto.so from the pinned LOS manifest project
  prebuilts/vndk/v33. The owner Widevine plugin imports CBS_init, which current
  BoringSSL makes inline. The public VNDK library exports the older ABI. Its Git
  revision, file hash, and project NOTICE are verified; no private cache supplies
  this native library.

`runtime_inputs.py` records a finite selection from completed native production.
The original restored build log and source manifest corroborate these files;
its descriptor seals their current bytes and license metadata honestly. These
were dependencies of the earlier build, not individually sealed outputs in its
original receipt. Fresh outsider builds should record their outputs directly.
AOSP's unchanged notice generator resolves their inherited licenses. The public
VNDK notice joins the existing kernel/firmware/FOSS appendix.

`phone_linker_report.py` consumes the phone's saved generated ld.config.txt and
an explicitly hashed comparison system image. It reports namespace-resolved
DT_NEEDED and strong symbols, init preloads and known service plugin contexts.
It reports both secure modes; policy/auxv evidence must determine which applies.
Unclassified DSOs are listed rather than assigned an invented namespace. The
report is informational: hardware must still prove dynamic loading, service
startup, data ABI, KeyMint operations, and boot completion.
