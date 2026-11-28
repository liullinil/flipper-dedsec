#pragma once

#include <furi.h>
#include <nfc/nfc_poller.h>
#include <toolbox/bit_buffer.h>
#include <stdatomic.h>
#include "nfc_eink_screen_infos.h"

/* The NFC worker publishes one value to the UI thread. Writing spans 0-100%. */
typedef enum {
    InkWaiting,
    InkUpdating,
    InkDone,
    InkError,
    InkWriting = 100,
} InkStatus;

typedef struct {
    const NfcEinkScreenInfo* profile;
    uint8_t* pixels;
    size_t block_total;
    BitBuffer* tx_buf;
    BitBuffer* rx_buf;
    void* driver;
    atomic_uint status;
    NfcPoller* poller;
} NfcEinkScreen;

size_t ink_file_profile(const char* path);
NfcEinkScreen* ink_prepare(const NfcEinkScreenInfo* profile, const char* path, const char** error);
void ink_start(NfcEinkScreen* screen, Nfc* nfc);
void ink_free(NfcEinkScreen* screen);
