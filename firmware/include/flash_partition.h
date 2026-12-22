#pragma once

#include <esp_partition.h>

// Raw access to the data partition that the default ESP32 table reserves for SPIFFS (unused here).
class PartitionFlash {
public:
    std::uint32_t begin(std::uint32_t wantedBytes) {
        partition_ = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_DATA_SPIFFS, nullptr);
        if (!partition_) return 0;
        return partition_->size < wantedBytes ? partition_->size : wantedBytes;
    }
    bool read(std::uint32_t offset, void* out, std::size_t length) {
        return esp_partition_read(partition_, offset, out, length) == ESP_OK;
    }
    bool write(std::uint32_t offset, const void* data, std::size_t length) {
        return esp_partition_write(partition_, offset, data, length) == ESP_OK;
    }
    bool eraseSector(std::uint32_t offset) {
        return esp_partition_erase_range(partition_, offset, aquarium::LOG_SECTOR_BYTES) == ESP_OK;
    }

private:
    const esp_partition_t* partition_ = nullptr;
};
