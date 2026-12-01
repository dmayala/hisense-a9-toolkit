# Three public A9 resource producers

Source preparation only; no native build has been run. Integrate these goals
with the coordinator's one locked cached LOS invocation. This directory neither
owns the native runner/catalog nor authorizes a separate build invocation.

| Installed row | Native goal | Source |
| --- | --- | --- |
| vendor/etc/a9-aod/prefs.jar | a9_batch2_prefs | aod/Preferences.java via a9_batch2_prefs_code |
| vendor/overlay/A9Jack.apk | A9Jack | jack/AndroidManifest.xml + jack/res |
| vendor/overlay/A9Wifi.apk | A9Wifi | wifi/AndroidManifest.xml + wifi/res |

`payload/Android.bp` declares the three installed modules and one internal
Java compile module. `native-plan.json` provides the finite target/output map.
Expected installed output base for this GSI is
`$OUT_DIR/target/product/generic_arm64/vendor`. Use actual generated Soong
module/output associations after completion, rather than trusting that expected
path or searching a retained donor tree.

1. Wait for the coordinator's current batch1 invocation to be terminal. Hold
   the existing LOS build lock and perform its existing complete source-plan
   preflight. Do not alter frozen batch1 plans or active source files.
2. Run `python3 -B test_source.py` here. For source-only rehearsal or preparation,
   run `python3 -B stage.py --out FRESH_DIRECTORY`. For shared-tree integration,
   the coordinator stages the same payload at
   `$LOS_SOURCE/device/hisense/hlte556n/rc1m-batch2/project-resources` while holding its lock. The staging
   helper refuses an existing destination. No product recipe edit is needed
   to explicitly build these named goals. If later installing through a full
   product image, select these goals in PRODUCT_PACKAGES as appropriate; that
   separate product change belongs to the coordinator.
3. In the already selected `lineage_a9_gsi-cp2a-user` environment, append goals
   `a9_batch2_prefs A9Jack A9Wifi` to the unified cached `m` invocation. Preserve
   existing OUT_DIR/cache/source-plan flags. No worker invokes m, a compiler,
   container, signing tool or platform helper. Soong uses its pinned javac/D8,
   aapt2 and signing pipeline. Public SDK 36, Java 8 bytecode and minimum API 30
   preserve the legacy recipe's API contract; optimizations and dexpreopt are
   disabled for this helper.
4. Confirm `DefaultAppCertificateDir` is
   `build/make/target/product/security`, using the selected product config. Both
   RROs request `certificate: "testkey"`; compare the resulting APK signer to
   the exact PEM/DER hashes in source-inputs.json. This reuses the inherited
   published upstream testkey policy. No local/private overlay.p12, private
   key generation, key rotation or donor APK is an input. The public upstream
   testkey.pk8 is the matching publicly shipped signing material. Do not
   substitute a private product certificate through a config override.
5. After that same invocation completes, retain commands, source/staged hashes,
   actual outputs and module metadata. `a9_batch2_prefs_code`'s default output
   is the DEX jar (pinned java/base.go outputFile assignment). Its `{.jar}` tag
   would instead select JVM classes and must not be used. prebuilt_etc copies
   the DEX result to the required vendor/etc path. Inspect the shipping jar for
   classes.dex and the a9.aod.Preferences public static main entry point; reject
   a classes-only jar. Exercise get/overlay on synthetic preference XML with
   the compiled Android runtime during coordinator validation: missing file
   defaults to overlay; get only prints mode; overlay replaces all matching
   string entries while retaining unrelated keys; non-map root, wrong aod_mode
   type and invalid argv retain their original exception behavior. The helper
   writes to stdout; the caller remains responsible for atomic installation.
6. Verify both compiled APK manifests remain resource-only, static priority
   100, with min API30/target API36. Jack targets android and sets
   config_useDevInputEventForAudioJack=true. Wi-Fi targets
   com.android.wifi.resources, targetName WifiCustomization, and sets
   config_wifiSwPnoEnabled=true. Use source-built matching idmap2 and actual
   selected source-built target APK resources, enforcing vendor policy. Do not
   extract an old system/APEX to obtain targets, bypass overlayable policy or
   claim a source-only check is a successful idmap. Neither overlay adjusts scan
   intervals, priorities or any other resource. New SDK/compiler output and
   public signer replace legacy bytes; old reference hashes are evidence only.
7. Bind actual module meta_lic plus native textnotice/listshare closure. Retain
   the full Apache license and payload NOTICE with the source/output compliance
   bundle. New compile/resource/signing tool dependencies require the normal
   native compliance collection; this source recipe grants no blanket license
   to those tools or dependencies. The three exact H3 owner-grant entries are
   retained in license-authority.json. Native/transitive license acceptance is
   still pending until actual completed metadata is collected.

The authoritative implementation files and legacy recipe hashes are pinned in
source-inputs.json. Device revision 4f65b45006475917ad31ed45c45b934001a45e7f
supplies the Apache license text and existing GSI build convention, but does not
declare these producers. The toolkit source is the producer input. The old Jack
build script also performs unrelated donor HAL binary patching; the old Wi-Fi
stager extracts donor resource APKs and reads a private signing key. Neither
legacy script is invoked by this recipe.

Four focused source-only test groups cover exact legacy source identity and
fresh staging, overlay contracts, preserved Java source contract, and finite
native plan/license associations. They execute Python/XML checks only. Java/DEX
behavior, resource linking, signer verification, idmap acceptance, transitive
native metadata, binary reproducibility and hardware results remain unproved.

Cleanup: the coordinator owns the newly staged shared-tree directory and its
native outputs. After collection, remove only the exact new source directory
with matching payload hashes under the same lock; do not reset other files or
remove other agents' output. The worker owns only its private source rehearsal
under the coordinator's private batch2-resources evidence directory; no active jobs,
locks, device state or consumed attempts belong to this worker.

Coordinator integration uses the temporary device snapshot at the stage path
above, not a new shared vendor source directory. This payload creates no Soong
namespace; pinned device root Android.bp has none either (gsi's separate
namespace is a sibling). Expose a parent namespace through the existing product
configuration only if the actual temporary snapshot introduces one.

Predicted intermediary and meta_lic paths are enumerated in native-plan.json.
RRO/Java use android_common; prebuilt_etc uses the first device architecture,
expected android_arm64_armv8-a for the selected GSI. Each path remains a
prediction until actual generated module metadata uniquely binds it. There are
no .so outputs in this batch.
