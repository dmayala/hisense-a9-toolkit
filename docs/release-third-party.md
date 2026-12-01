# LOS24 release package third-party inventory

This is a packaging inventory; it grants no rights to stock binaries. Preserve
upstream file notices and final build NOTICE outputs. The release manifest must
pin the actual RC inputs and include the generated NOTICE collection from that
build; this list does not replace it.

| Component | Source/license and package treatment |
| --- | --- |
| A9 integration | Toolkit/device integration Apache-2.0 except per-file licenses; Linux changes/modules GPL-2.0-only. Include LICENSE/COPYING and this inventory. |
| AOSP and LineageOS | Predominantly Apache-2.0, with BSD/MIT and other component licenses. Preserve module license declarations; collect actual installed modules' generated NOTICE artifacts from the pinned source build. |
| Linux and external modules | GPL-2.0 and per-file SPDX exceptions. See los24-corresponding-source.md; R93/R131 corresponding-source proof remains a distribution blocker. |
| Atkinson Hyperlegible | Four unmodified TTFs, Copyright 2020 Braille Institute of America, SIL OFL 1.1. Device path overlay-eink/fonts/OFL.txt; installed product/etc/licenses/AtkinsonHyperlegible-OFL.txt. |
| Literata | Two unmodified variable TTFs, Copyright 2017 The Literata Project Authors, SIL OFL 1.1. Pin/provenance in fonts/LITERATA-SOURCE.md; installed product/etc/licenses/Literata-OFL.txt. |
| Mesa, libcamera and supporting userspace | Retain each pinned project's notices and license texts, including MIT/Mesa and LGPL/BSD libcamera components. Build source and NOTICE outputs must correspond to final RC selection. |
| MindTheGapps | Optional separate Android 17 arm64 package. Source integration reference 822ff6a8 is not a blanket license for Google applications. RC-B must record exact package/digest and its redistribution decision/terms, or omit it from a public package and direct owners to a separately obtained official package. Preserve bundled licenses/NOTICE if distribution is permitted. |
| Qualcomm/Hisense signed firmware, HALs and trusted applications | Extract from each owner's matching phone/stock package. No general redistribution grant is recorded. Owner runtime provisioning/calibration stays out of images. Inventory: device proprietary/rc1-vendor-inventory.json. Some compatibility libraries are AOSP VNDK30, with separate matching source/build requirements. |
| ath10k firmware-5.bin | Separate linux-firmware qcm2290 input, not stock-extractable. Pin the chosen upstream revision/digest and include its file-specific Qualcomm firmware license if distributed, or require separate owner acquisition. No blob or license grant is added by this change. |
| regulatory.db / regulatory.db.p7s | Separate signed wireless-regdb inputs. Pin the selected upstream release, preserve its license and signature; do not regenerate an unsigned substitute. |
| Artwork/debug helper | Historical wallpaper PNGs, custom bootanimation ZIP and untraceable optional stock E Ink debug server are removed from the RC device source/product. Upstream Lineage wallpaper/boot animation remain governed by upstream notices. |
| TWRP | Upstream recovery and its modules retain their own licenses. Device export uses twrp-self-crypto including R50 4df631a. Narrow legacy stock-blob exception remains distinct from GPL kernel source obligations. |

Do not include donor modem stores, sensor registry archives, provisioned BT/MAC
identities, authorization keys, user data or release signing private keys. RC-A
owns replacing those reference-vendor inputs with owner-local runtime acquisition.
