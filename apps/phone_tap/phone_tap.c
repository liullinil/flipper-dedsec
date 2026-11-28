#include <furi.h>
#include <dialogs/dialogs.h>
#include <loader/loader.h>
#include <nfc/helpers/nfc_data_generator.h>
#include <storage/storage.h>

#define TAG_DIR  EXT_PATH("apps_data/phone_tap")
#define TAG_FILE TAG_DIR "/DedSec Phone Tap.nfc"

/* A phone binds its automation to this random UID on the first scan.
 * Keep the tag across firmware updates and let the stock NFC app emulate it. */
static bool ensure_phone_tag(Storage* storage) {
    FS_Error status = storage_common_stat(storage, TAG_FILE, NULL);
    if(status != FSE_OK && status != FSE_NOT_EXIST) return false;
    if(!storage_simply_mkdir(storage, EXT_PATH("apps_data")) ||
       !storage_simply_mkdir(storage, TAG_DIR))
        return false;
    NfcDevice* tag = nfc_device_alloc();
    bool saved = status == FSE_OK && nfc_device_load(tag, TAG_FILE);
    if(!saved) {
        /* A partial first write was never presented to the phone.
         * Only write a new UID when there is no readable personal tag. */
        nfc_data_generator_fill_data(NfcDataGeneratorTypeNTAG213, tag);
        saved = nfc_device_save(tag, TAG_FILE) && nfc_device_load(tag, TAG_FILE);
    }
    nfc_device_free(tag);
    return saved;
}

int32_t phone_tap_app(void* context) {
    UNUSED(context);
    Storage* storage = furi_record_open(RECORD_STORAGE);
    bool ready = ensure_phone_tag(storage);
    furi_record_close(RECORD_STORAGE);
    if(ready) {
        Loader* loader = furi_record_open(RECORD_LOADER);
        loader_enqueue_launch(loader, "NFC", TAG_FILE, LoaderDeferredLaunchFlagGui);
        furi_record_close(RECORD_LOADER);
    } else {
        DialogsApp* dialogs = furi_record_open(RECORD_DIALOGS);
        dialog_message_show_storage_error(dialogs, "Could not save phone tag.\nCheck the SD card.");
        furi_record_close(RECORD_DIALOGS);
    }
    return 0;
}
