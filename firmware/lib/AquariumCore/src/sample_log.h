#pragma once

#include <aquarium_core.h>

// Ring of fixed-size samples in raw NOR flash, kept while there is no network.
// Flash provides read/write/eraseSector on byte offsets and is replaced by RAM in host tests.
namespace aquarium {

constexpr std::uint32_t LOG_SECTOR_BYTES = 4096;
constexpr std::uint32_t LOG_WAITING = 0xFFFFFFFF;
constexpr std::int16_t LOG_MISSING = INT16_MIN;

struct LogRecord {
    std::uint32_t id;        // Increases for the lifetime of the log; gives the order after a reboot.
    std::uint32_t epoch;     // UTC seconds when measured.
    std::uint32_t sequence;
    std::int16_t temperature;  // x100
    std::int16_t ph;           // x100
    std::int16_t turbidity;    // x100
    std::int16_t turbidityMv;  // x10
    std::int16_t referenceMv;  // x10
    std::int16_t phMv;         // x10
    std::uint32_t crc;       // Of everything above, seeded by the device ID.
    std::uint32_t waiting;   // Cleared in place once the broker has acknowledged the sample.
};
static_assert(sizeof(LogRecord) == 32 && LOG_SECTOR_BYTES % sizeof(LogRecord) == 0, "Record must fill sectors exactly");
constexpr std::uint32_t LOG_RECORDS_PER_SECTOR = LOG_SECTOR_BYTES / sizeof(LogRecord);

inline std::uint32_t crc32(const void* data, std::size_t length, std::uint32_t seed = 0) {
    const auto* bytes = static_cast<const unsigned char*>(data);
    std::uint32_t crc = ~seed;
    for (std::size_t i = 0; i < length; ++i) {
        crc ^= bytes[i];
        for (int bit = 0; bit < 8; ++bit) crc = (crc >> 1) ^ (0xEDB88320U & (0U - (crc & 1U)));
    }
    return ~crc;
}

inline std::int16_t packValue(float value, float scale) {
    return std::isfinite(value) ? static_cast<std::int16_t>(std::lround(value * scale)) : LOG_MISSING;
}

inline float unpackValue(std::int16_t value, float scale) {
    return value == LOG_MISSING ? missing() : static_cast<float>(value) / scale;
}

inline Sample sampleOf(const LogRecord& record) {
    return {unpackValue(record.temperature, 100), unpackValue(record.ph, 100), unpackValue(record.turbidity, 100),
            unpackValue(record.turbidityMv, 10), unpackValue(record.referenceMv, 10), unpackValue(record.phMv, 10)};
}

template <typename Flash>
class SampleLog {
public:
    explicit SampleLog(Flash& flash) : flash_(flash) {}

    // Finds the write position and the oldest unsent sample left by the previous run.
    bool begin(std::uint32_t sizeBytes, const char* device) {
        capacity_ = sizeBytes / LOG_SECTOR_BYTES * LOG_RECORDS_PER_SECTOR;
        seed_ = crc32(device, std::strlen(device));
        head_ = tail_ = count_ = 0;
        nextId_ = 1;
        ready_ = false;
        if (capacity_ < 2 * LOG_RECORDS_PER_SECTOR) return false;
        std::uint32_t oldest = UINT32_MAX;
        LogRecord block[8];
        for (std::uint32_t slot = 0; slot < capacity_; slot += 8) {
            if (!flash_.read(slot * sizeof(LogRecord), block, sizeof(block))) return false;
            for (std::uint32_t i = 0; i < 8; ++i) {
                if (!valid(block[i])) continue;
                if (block[i].id >= nextId_) {
                    nextId_ = block[i].id + 1;
                    head_ = (slot + i + 1) % capacity_;
                }
                if (block[i].waiting != LOG_WAITING) continue;
                ++count_;
                if (block[i].id < oldest) { oldest = block[i].id; tail_ = slot + i; }
            }
        }
        ready_ = true;
        return true;
    }

    // Overwrites the oldest sector when full. The sample is on flash when this returns true.
    bool append(std::uint32_t epoch, std::uint32_t sequence, Sample sample) {
        if (!ready_) return false;
        sample = normalize(sample);
        LogRecord record{nextId_, epoch, sequence,
                         packValue(sample.temperatureC, 100), packValue(sample.ph, 100),
                         packValue(sample.turbidityPct, 100), packValue(sample.turbidityMv, 10),
                         packValue(sample.turbidityReferenceMv, 10), packValue(sample.phMv, 10), 0, LOG_WAITING};
        record.crc = crc32(&record, offsetof(LogRecord, crc), seed_);
        // A power cut can leave a half-written slot after the last valid one; step over it.
        for (std::uint32_t tries = 0; tries <= LOG_RECORDS_PER_SECTOR; ++tries) {
            const std::uint32_t slot = head_;
            if (slot % LOG_RECORDS_PER_SECTOR == 0 && !freeSector(slot)) return false;
            LogRecord check;
            if (!read(slot, check)) return false;
            if (!blank(check)) { head_ = (slot + 1) % capacity_; continue; }
            head_ = (slot + 1) % capacity_;
            if (!flash_.write(slot * sizeof(LogRecord), &record, sizeof(record)) || !read(slot, check) ||
                std::memcmp(&check, &record, sizeof(record)) != 0) continue;
            if (count_++ == 0) tail_ = slot;
            ++nextId_;
            return true;
        }
        return false;
    }

    // Oldest sample not yet acknowledged.
    bool peek(LogRecord& record) {
        for (std::uint32_t steps = 0; ready_ && count_ > 0 && steps < capacity_; ++steps) {
            if (!read(tail_, record)) return false;
            if (valid(record) && record.waiting == LOG_WAITING) return true;
            tail_ = (tail_ + 1) % capacity_;
        }
        count_ = 0;
        return false;
    }

    // Marks the sample from peek() as sent, unless the ring has already overwritten it.
    void pop(std::uint32_t id) {
        LogRecord record;
        if (!peek(record) || record.id != id) return;
        const std::uint32_t sent = 0;
        flash_.write(tail_ * sizeof(LogRecord) + offsetof(LogRecord, waiting), &sent, sizeof(sent));
        --count_;
        tail_ = (tail_ + 1) % capacity_;
    }

    std::uint32_t pending() const { return count_; }
    std::uint32_t capacity() const { return capacity_; }

private:
    bool read(std::uint32_t slot, LogRecord& record) {
        return flash_.read(slot * sizeof(LogRecord), &record, sizeof(record));
    }
    bool valid(const LogRecord& record) const {
        return record.id != 0 && record.id != UINT32_MAX &&
               record.crc == crc32(&record, offsetof(LogRecord, crc), seed_);
    }
    static bool blank(const LogRecord& record) {
        const auto* bytes = reinterpret_cast<const unsigned char*>(&record);
        for (std::size_t i = 0; i < sizeof(record); ++i) if (bytes[i] != 0xFF) return false;
        return true;
    }
    bool freeSector(std::uint32_t start) {
        bool containsTail = false;
        for (std::uint32_t slot = start; slot < start + LOG_RECORDS_PER_SECTOR; ++slot) {
            LogRecord record;
            if (!read(slot, record)) return false;
            if (count_ > 0 && slot == tail_) containsTail = true;
            if (containsTail && count_ > 0 && valid(record) && record.waiting == LOG_WAITING) --count_;
        }
        if (containsTail) tail_ = (start + LOG_RECORDS_PER_SECTOR) % capacity_;
        return flash_.eraseSector(start * sizeof(LogRecord));
    }

    Flash& flash_;
    std::uint32_t capacity_ = 0, head_ = 0, tail_ = 0, count_ = 0, nextId_ = 1, seed_ = 0;
    bool ready_ = false;
};
}
