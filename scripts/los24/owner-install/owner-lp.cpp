// SPDX-License-Identifier: Apache-2.0
// Recovery-only liblp adapter. No GPT, slot, filesystem, or NV operations.
#include <liblp/builder.h>
#include <liblp/liblp.h>
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <fcntl.h>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>
#include <unistd.h>
#include <sys/stat.h>

namespace lp = android::fs_mgr;
namespace fs = std::filesystem;
// A refusal names the failed check by source line (no paths, no device data) so a
// field report says which rule refused; the line is the only detail ever printed.
static bool g_quiet = false;  // self-test only: expected refusals stay silent
static void need_(bool value, int line) {
    if (!value) { if (!g_quiet) std::cerr << "a9-owner-lp: check failed at owner-lp.cpp:" << line << "\n"; throw std::runtime_error("refused"); }
}
#define need(x) need_(static_cast<bool>(x), __LINE__)
static uint64_t number(const std::string& value) {
    need(!value.empty() && value.size() < 19 &&
         value.find_first_not_of("0123456789") == std::string::npos);
    return std::stoull(value);
}
static std::string slot(const std::string& value) {
    need(value == "a" || value == "b"); return "_" + value;
}
#ifdef A9_LIBLP_NO_VALIDATE_SERIALIZE
// Android 12.1 liblp (the TWRP tree) has no ValidateAndSerializeMetadata. The
// public fd overload of WriteToImageFile emits geometry + serialized metadata
// from the same internal serializer, which is all the equality checks need.
#include <sys/mman.h>
static std::string serial(const lp::LpMetadata& m) {
    int fd = memfd_create("a9-owner-lp-serial", MFD_CLOEXEC); need(fd >= 0);
    std::string result;
    bool ok = lp::WriteToImageFile(fd, m);
    off_t size = ok ? lseek(fd, 0, SEEK_CUR) : -1;
    if (size > 0 && lseek(fd, 0, SEEK_SET) == 0) {
        result.resize(size);
        if (read(fd, result.data(), size) != size) result.clear();
    }
    close(fd); need(ok && !result.empty()); return result;
}
#else
static std::string serial(const lp::LpMetadata& m) {
    auto result = lp::ValidateAndSerializeMetadata(m); need(!result.empty()); return result;
}
#endif
// Compare semantics, not table indices: liblp may renumber extent/group indices.
static std::map<std::string, std::string> records(const lp::LpMetadata& m) {
    std::map<std::string, std::string> result;
    for (const auto& p : m.partitions) {
        need(p.group_index < m.groups.size());
        std::string r = std::to_string(p.attributes) + ":" +
                        lp::GetPartitionGroupName(m.groups[p.group_index]);
        need(p.first_extent_index + uint64_t(p.num_extents) <= m.extents.size());
        for (uint32_t i = 0; i < p.num_extents; ++i) {
            const auto& e = m.extents[p.first_extent_index + i];
            need(e.target_type == LP_TARGET_TYPE_LINEAR && e.target_source == 0);
            r += ":" + std::to_string(e.num_sectors) + "," + std::to_string(e.target_data);
        }
        need(result.emplace(lp::GetPartitionName(p), r).second);
    }
    return result;
}
static void geometry(const lp::LpMetadata& m) {
    // Virtual A/B on Android 11+ ships metadata_slot_count == 3 (the stock A9 super
    // and every layout measured on it); older A/B supers have 2. Slots 0 and 1 are
    // the _a/_b views the installer reads and rewrites; a third slot is left alone.
    need((m.geometry.metadata_slot_count == 2 || m.geometry.metadata_slot_count == 3) &&
         m.block_devices.size() == 1);
    need(lp::GetBlockDevicePartitionName(m.block_devices[0]) == "super");
    need(m.block_devices[0].flags == 0);
    auto all = records(m);
    std::vector<std::pair<uint64_t, uint64_t>> occupied;
    for (const auto& p : m.partitions) {
        const auto name = lp::GetPartitionName(p);
        need(name.find("cow") == std::string::npos &&
             !(p.attributes & ~LP_PARTITION_ATTR_READONLY));
        need(name.size() > 2 && (name.ends_with("_a") || name.ends_with("_b")));
        for (uint32_t i = 0; i < p.num_extents; ++i) {
            const auto& e = m.extents[p.first_extent_index + i];
            need(e.num_sectors && e.target_data >= m.block_devices[0].first_logical_sector);
            need(e.target_data <= m.block_devices[0].size / 512 &&
                 e.num_sectors <= m.block_devices[0].size / 512 - e.target_data);
            occupied.emplace_back(e.target_data, e.target_data + e.num_sectors);
        }
    }
    std::sort(occupied.begin(), occupied.end());
    for (size_t i = 1; i < occupied.size(); ++i) need(occupied[i-1].second <= occupied[i].first);
}
static std::unique_ptr<lp::LpMetadata> live(const std::string& super) {
    auto a = lp::ReadMetadata(super, 0), b = lp::ReadMetadata(super, 1);
    need(a && b); geometry(*a); geometry(*b); need(serial(*a) == serial(*b));
    return a;
}
static void preserved(const lp::LpMetadata& before, const lp::LpMetadata& after,
                      const std::string& suffix) {
    need(std::memcmp(&before.geometry, &after.geometry, sizeof(before.geometry)) == 0);
    need(before.block_devices.size() == after.block_devices.size());
    need(std::memcmp(before.block_devices.data(), after.block_devices.data(),
                     before.block_devices.size() * sizeof(before.block_devices[0])) == 0);
    need(before.groups.size() == after.groups.size());
    need(std::memcmp(before.groups.data(), after.groups.data(),
                     before.groups.size() * sizeof(before.groups[0])) == 0);
    auto a = records(before), b = records(after);
    for (const auto& n : {"system", "vendor", "product", "system_ext"}) {
        a.erase(std::string(n) + suffix); b.erase(std::string(n) + suffix);
    }
    need(!a.empty() && a == b); geometry(after);
}
static std::unique_ptr<lp::LpMetadata> candidate(const lp::LpMetadata& before,
                                               const std::string& suffix,
                                               uint64_t system, uint64_t vendor) {
    need(system && vendor && system % 512 == 0 && vendor % 512 == 0);
    auto builder = lp::MetadataBuilder::New(before); need(bool(builder));
    // Only the disposable destination slot's product/system_ext allocations
    // are released. The source slot and its extents are never moved.
    builder->RemovePartition("product" + suffix);
    builder->RemovePartition("system_ext" + suffix);
    auto find_or_add = [&](const std::string& base) {
        auto p = builder->FindPartition(base + suffix);
        // A factory Virtual A/B super lists the _b partitions with zero extents, but
        // tolerate their absence: the destination group must exist either way.
        if (!p) p = builder->AddPartition(base + suffix, "qti_dynamic_partitions" + suffix,
                                          LP_PARTITION_ATTR_READONLY);
        return p;
    };
    auto s = find_or_add("system"), v = find_or_add("vendor"); need(s && v);
    // Free destination extents in memory first: enough total space alone does
    // not prove either allocation order will succeed.
    need(builder->ResizePartition(s, 0) && builder->ResizePartition(v, 0));
    need(builder->ResizePartition(s, system) && builder->ResizePartition(v, vendor));
    auto after = builder->Export(); need(bool(after)); preserved(before, *after, suffix); return after;
}
static void save(const fs::path& path, const lp::LpMetadata& m) {
    need(!fs::exists(path)); need(lp::WriteToImageFile(path.string(), m));
}
static std::unique_ptr<lp::LpMetadata> load(const fs::path& path) {
    auto m = lp::ReadFromImageFile(path.string()); need(bool(m)); geometry(*m); return m;
}
static void table(const lp::LpMetadata& m, const std::string& name, const std::string& super) {
    auto p = lp::FindPartition(m, name); need(p && p->num_extents);
    uint64_t logical = 0;
    for (uint32_t i = 0; i < p->num_extents; ++i) {
        const auto& e = m.extents[p->first_extent_index + i];
        std::cout << " linear " << logical << " " << e.num_sectors << " " << super << " " << e.target_data;
        logical += e.num_sectors;
    }
    std::cout << "\n";
}
static void idle(const fs::path& metadata) {
    // Positively absent files on the verified physical metadata mount mean
    // idle too. Filesystem errors throw; symlinks are never treated as absence.
    auto snapshots = metadata / "ota/snapshots";
    need(!fs::is_symlink(snapshots));
    if (fs::exists(snapshots)) need(fs::is_directory(snapshots) && fs::is_empty(snapshots));
    need(!fs::is_symlink(metadata / "ota") && !fs::is_symlink(metadata / "ota/state"));
    if (!fs::exists(metadata / "ota/state")) return;
    need(fs::is_regular_file(metadata / "ota/state"));
    std::ifstream f(metadata / "ota/state", std::ios::binary); need(bool(f));
    std::string raw(65537, '\0'); f.read(raw.data(), raw.size());
    need(f.eof() && !f.bad() && f.gcount() <= 65536); raw.resize(f.gcount());
    size_t pos = 0;
    auto varint = [&]() {
        uint64_t value = 0;
        for (unsigned shift = 0; shift < 64; shift += 7) {
            need(pos < raw.size()); uint8_t c = raw[pos++];
            need(shift != 63 || c <= 1);
            value |= uint64_t(c & 127) << shift;
            if (!(c & 128)) return value;
        }
        need(false); return uint64_t(0);
    };
    while (pos < raw.size()) {
        uint64_t key = varint(), field = key >> 3, wire = key & 7; need(field);
        if (wire == 0) { uint64_t v = varint(); if (field == 1) need(v == 0); }
        else {
            need(field != 1);
            uint64_t count = wire == 1 ? 8 : wire == 5 ? 4 : wire == 2 ? varint() : UINT64_MAX;
            need(count <= raw.size() - pos); pos += count;
        }
    }
}
// The shell must not advance beyond a consumed format/return on an unwritten
// journal. This is the same file-fsync / rename / directory-fsync ordering as
// the reviewed R37 host journal, located on physical cache instead of a host.
static void claim(const fs::path& path) {
    int parent = open(path.parent_path().c_str(), O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    need(parent >= 0);
    bool ok = mkdirat(parent, path.filename().c_str(), 0700) == 0 && fsync(parent) == 0;
    int child = openat(parent, path.filename().c_str(), O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    ok = child >= 0 && fsync(child) == 0 && ok;
    if (child >= 0 && close(child)) ok = false;
    if (close(parent)) ok = false;
    need(ok);
}
static void journal(const fs::path& path, const std::string& name, std::string value) {
    need(name == "source-slot" || name == "target-slot" || name == "data-id" ||
         name == "tuple-id" || name == "phase" || name == "backup-id" || name == "slot");
    need(!value.empty() && value.size() <= 128 &&
         value.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789-") == std::string::npos);
    int dir = open(path.c_str(), O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC); need(dir >= 0);
    std::string tmp = "." + name + ".new"; value += '\n';
    int fd = openat(dir, tmp.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
    bool ok = fd >= 0;
    if (fd >= 0) {
        ok = write(fd, value.data(), value.size()) == static_cast<ssize_t>(value.size()) && fsync(fd) == 0;
        if (close(fd)) ok = false;
    }
    if (ok) ok = renameat(dir, tmp.c_str(), dir, name.c_str()) == 0 && fsync(dir) == 0;
    if (close(dir)) ok = false;
    need(ok); // Retain partial .new on failure. No retry or unlink recovery.
}
static void selftest() {
    auto b = lp::MetadataBuilder::New(128 * 1024 * 1024, 65536, 2); need(bool(b));
    need(b->AddGroup("qti_dynamic_partitions_a", 64 * 1024 * 1024));
    need(b->AddGroup("qti_dynamic_partitions_b", 64 * 1024 * 1024));
    for (const auto& suffix : {std::string("_a"), std::string("_b")}) {
        for (const auto& base : {"system", "vendor", "product", "system_ext"}) {
            auto p = b->AddPartition(base + suffix, "qti_dynamic_partitions" + suffix, LP_PARTITION_ATTR_READONLY);
            need(p && b->ResizePartition(p, 8 * 1024 * 1024));
        }
    }
    auto original = b->Export(); need(bool(original)); geometry(*original);
    for (const auto& s : {std::string("_a"), std::string("_b")}) {
        auto after = candidate(*original, s, 32 * 1024 * 1024, 16 * 1024 * 1024);
        preserved(*original, *after, s);
    }
    bool refused = false; g_quiet = true;
    try { candidate(*original, "_a", 100 * 1024 * 1024, 16 * 1024 * 1024); }
    catch (const std::exception&) { refused = true; }
    g_quiet = false;
    need(refused);
    // Virtual A/B layout: 3 metadata slots accepted, empty _b partitions planned,
    // and 1 or 4 slots refused.
    for (uint32_t slots : {2u, 3u, 1u, 4u}) {
        auto v = lp::MetadataBuilder::New(128 * 1024 * 1024, 65536, slots); need(bool(v));
        need(v->AddGroup("qti_dynamic_partitions_a", 64 * 1024 * 1024));
        need(v->AddGroup("qti_dynamic_partitions_b", 64 * 1024 * 1024));
        for (const auto& base : {"system", "vendor", "product", "system_ext"}) {
            auto pa = v->AddPartition(base + std::string("_a"), "qti_dynamic_partitions_a", LP_PARTITION_ATTR_READONLY);
            need(pa && v->ResizePartition(pa, 8 * 1024 * 1024));
            need(v->AddPartition(base + std::string("_b"), "qti_dynamic_partitions_b", LP_PARTITION_ATTR_READONLY) != nullptr);
        }
        auto exported = v->Export(); need(bool(exported));
        bool ok = true; g_quiet = true;
        try { geometry(*exported); } catch (const std::exception&) { ok = false; }
        g_quiet = false;
        need(ok == (slots == 2 || slots == 3));
        if (ok) { auto after = candidate(*exported, "_b", 32 * 1024 * 1024, 16 * 1024 * 1024); preserved(*exported, *after, "_b"); }
    }
    char scratch[] = "/tmp/a9-owner-lp-selftest.XXXXXX";
    need(mkdtemp(scratch) != nullptr);
    struct Cleanup { fs::path path; ~Cleanup() { std::error_code ec; fs::remove_all(path, ec); } } cleanup{scratch};
    auto file = cleanup.path / "roundtrip.lp";
    save(file, *original); need(serial(*load(file)) == serial(*original));
    auto session = cleanup.path / "session"; claim(session);
    journal(session, "phase", "reset-consumed"); journal(session, "phase", "awaiting-initializer");
    std::ifstream phase(session / "phase"); std::string state; std::getline(phase, state);
    need(state == "awaiting-initializer");
    bool duplicate = false; g_quiet = true;
    try { claim(session); } catch (const std::exception&) { duplicate = true; }
    g_quiet = false;
    need(duplicate);
    auto metadata = cleanup.path / "metadata";
    fs::create_directories(metadata / "ota/snapshots"); idle(metadata);
    auto statefile = metadata / "ota/state";
    { std::ofstream stream(statefile, std::ios::binary); stream.write("\x08\x00", 2); }
    idle(metadata);
    for (const auto& raw : {std::string("\x08\x01", 2), std::string("\x80", 1), std::string(65537, 'x')}) {
        { std::ofstream stream(statefile, std::ios::binary); stream.write(raw.data(), raw.size()); }
        bool rejected = false; g_quiet = true;
        try { idle(metadata); } catch (const std::exception&) { rejected = true; }
        g_quiet = false;
        need(rejected);
    }
    std::cout << "LP self-test PASS\n";
}
int main(int argc, char** argv) {
    try {
        need(argc >= 2); std::string cmd = argv[1];
        if (cmd == "self-test" && argc == 2) { selftest(); return 0; }
        if (cmd == "idle" && argc == 3) { idle(argv[2]); return 0; }
        if (cmd == "claim" && argc == 3) { claim(argv[2]); return 0; }
        if (cmd == "journal" && argc == 5) { journal(argv[2], argv[3], argv[4]); return 0; }
        if (cmd == "capture" && argc == 4) { save(argv[3], *live(argv[2])); return 0; }
        if (cmd == "table" && argc == 4) { auto m = live(argv[2]); table(*m, argv[3], argv[2]); return 0; }
        if (cmd == "size" && argc == 4) {
            auto m = live(argv[2]); auto p = lp::FindPartition(*m, argv[3]);
            // An absent logical partition (e.g. no product_<s>/system_ext_<s>) has size 0.
            std::cout << (p ? lp::GetPartitionSize(*m, *p) : 0) << "\n"; return 0;
        }
        if (cmd == "plan" && argc == 8) {
            auto before = live(argv[2]); auto suffix = slot(argv[3]);
            auto after = candidate(*before, suffix, number(argv[4]), number(argv[5]));
            save(argv[6], *before); save(argv[7], *after);
            uint64_t used = 0; for (const auto& e : after->extents) used += e.num_sectors * 512;
            std::cout << "super_free_bytes=" << after->block_devices[0].size -
                after->block_devices[0].first_logical_sector * 512 - used << "\n"; return 0;
        }
        if (cmd == "apply" && argc == 6) {
            auto current = live(argv[2]), before = load(argv[4]), after = load(argv[5]);
            need(serial(*current) == serial(*before)); preserved(*before, *after, slot(argv[3]));
            // Only slots 0 and 1 exist for liblp's consumers: ReadMetadata/UpdatePartitionTable
            // map slot number to the _a/_b suffix and CHECK-abort for any other slot, so a
            // third slot on a Virtual A/B super is never read by Android and not ours to write.
            for (uint32_t i = 0; i < 2; ++i) need(lp::UpdatePartitionTable(argv[2], *after, i));
            need(serial(*live(argv[2])) == serial(*after));
            return 0;
        }
        need(false);
    } catch (const std::exception&) { std::cerr << "a9-owner-lp: invalid, unsupported, busy, or insufficient layout\n"; }
    return 1;
}
