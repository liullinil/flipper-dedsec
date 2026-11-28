#pragma once

#include "../nfc_eink_screen_i.h"
#include <nfc/helpers/iso14443_crc.h>
#include <nfc/protocols/nfc_generic_event.h>
#include <nfc/protocols/iso14443_4a/iso14443_4a.h>

#define eink_goodisplay_on_done(instance) \
    atomic_store(&(instance)->status, InkDone)

#define eink_goodisplay_on_target_detected(instance) \
    atomic_store(&(instance)->status, InkWriting)

#define eink_goodisplay_on_updating(instance) \
    atomic_store(&(instance)->status, InkUpdating)

typedef struct {
    uint8_t CLA_byte;
    uint8_t CMD_code;
    uint8_t P1;
    uint8_t P2;
} FURI_PACKED APDU_Header;

typedef enum {
    EinkGoodisplayPollerStateSendC2Cmd,
    EinkGoodisplayPollerStateSelectNDEFTagApp,
    EinkGoodisplayPollerStateSelectNDEFFile,
    EinkGoodisplayPollerStateReadFIDFileData,
    EinkGoodisplayPollerStateSelect0xE104File,
    EinkGoodisplayPollerStateRead0xE104FileData,
    EinkGoodisplayPollerStateSendConfigCmd,
    EinkGoodisplayPollerStateDuplicateC2Cmd,
    EinkGoodisplayPollerStateSendDataCmd,
    EinkGoodisplayPollerStateApplyImage,
    EinkGoodisplayPollerStateWaitUpdateDone,
    EinkGoodisplayPollerStateSendDataDone,

    EinkGoodisplayPollerStateError,
    EinkGoodisplayPollerStateNum
} EinkGoodisplayPollerState;

typedef struct {
    EinkGoodisplayPollerState poller_state;
    uint8_t reset_count;
    uint16_t block_number;
    size_t data_index;
} NfcEinkScreenSpecificGoodisplayContext;

NfcCommand eink_goodisplay_poller_callback(NfcGenericEvent event, void* context);
