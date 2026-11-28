#include "nfc_eink_screen_infos.h"
#include "nfc_eink_screen/waveshare/eink_waveshare_config.h"

#define NFC_EINK_SCREEN_PROTOCOL_FIELD_UNUSED (0)

const NfcEinkScreenInfo screen_descriptors[] = {
    {
        .name = NFC_EINK_SCREEN_UNKNOWN,
        .width = 0,
        .height = 0,
        .screen_size = NfcEinkScreenSizeUnknown,
        .screen_manufacturer = NfcEinkManufacturerUnknown,
        .protocol_type_field = NFC_EINK_SCREEN_PROTOCOL_FIELD_UNUSED,
        .data_block_size = 0,
    },
    {
        .name = NFC_EINK_SCREEN_WAVESHARE_2n13,
        .width = 250,
        .height = 122,
        .screen_size = NfcEinkScreenSize2n13inch,
        .screen_manufacturer = NfcEinkManufacturerWaveshare,
        .protocol_type_field = EinkScreenTypeWaveshare2n13inch,
        .data_block_size = 16,
    },
    {
        .name = NFC_EINK_SCREEN_WAVESHARE_2n7,
        .width = 264,
        .height = 176,
        .screen_size = NfcEinkScreenSize2n7inch,
        .screen_manufacturer = NfcEinkManufacturerWaveshare,
        .protocol_type_field = EinkScreenTypeWaveshare2n7inch,
        .data_block_size = 121,
    },
    {
        .name = NFC_EINK_SCREEN_WAVESHARE_2n9,
        .width = 296,
        .height = 128,
        .screen_size = NfcEinkScreenSize2n9inch,
        .screen_manufacturer = NfcEinkManufacturerWaveshare,
        .protocol_type_field = EinkScreenTypeWaveshare2n9inch,
        .data_block_size = 16,
    },
    {
        .name = NFC_EINK_SCREEN_WAVESHARE_4n2,
        .width = 300,
        .height = 400,
        .screen_size = NfcEinkScreenSize4n2inch,
        .screen_manufacturer = NfcEinkManufacturerWaveshare,
        .protocol_type_field = EinkScreenTypeWaveshare4n2inch,
        .data_block_size = 100,
    },
    {
        .name = NFC_EINK_SCREEN_WAVESHARE_7n5,
        .width = 480,
        .height = 800,
        .screen_size = NfcEinkScreenSize7n5inch,
        .screen_manufacturer = NfcEinkManufacturerWaveshare,
        .protocol_type_field = EinkScreenTypeWaveshare7n5inch,
        .data_block_size = 120,
    },
    {
        .name = NFC_EINK_SCREEN_GDEY0154D67,
        .width = 200,
        .height = 200,
        .screen_size = NfcEinkScreenSize1n54inch,
        .screen_manufacturer = NfcEinkManufacturerGoodisplay,
        .protocol_type_field = NFC_EINK_SCREEN_PROTOCOL_FIELD_UNUSED,
        .data_block_size = 0xFA,
    },
    {
        .name = NFC_EINK_SCREEN_GDEY0213B74,
        .width = 250,
        .height = 122,
        .screen_size = NfcEinkScreenSize2n13inch,
        .screen_manufacturer = NfcEinkManufacturerGoodisplay,
        .protocol_type_field = NFC_EINK_SCREEN_PROTOCOL_FIELD_UNUSED,
        .data_block_size = 0xFA,
    },
    {
        .name = NFC_EINK_SCREEN_GDEY029T94,
        .width = 296,
        .height = 128,
        .screen_size = NfcEinkScreenSize2n9inch,
        .screen_manufacturer = NfcEinkManufacturerGoodisplay,
        .protocol_type_field = NFC_EINK_SCREEN_PROTOCOL_FIELD_UNUSED,
        .data_block_size = 0xFA,
    },
    {
        .name = NFC_EINK_SCREEN_GDEY037T03,
        .width = 416,
        .height = 240,
        .screen_size = NfcEinkScreenSize3n71inch,
        .screen_manufacturer = NfcEinkManufacturerGoodisplay,
        .protocol_type_field = NFC_EINK_SCREEN_PROTOCOL_FIELD_UNUSED,
        .data_block_size = 0xFA,
    },
};

size_t nfc_eink_profile_count(void) {
    return COUNT_OF(screen_descriptors) - 1;
}

const NfcEinkScreenInfo* nfc_eink_profile(size_t index) {
    return index > 0 && index < COUNT_OF(screen_descriptors) ? &screen_descriptors[index] : NULL;
}
