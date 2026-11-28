#pragma once

#include <furi.h>
#include <storage/storage.h>

#define AMIIBO_PAGE_SIZE 10

typedef struct {
    char id[17];
    char name[128];
    char amiibo_series[96];
    char game_series[96];
    char type[32];
    char game_ids[160];
} AmiiboEntry;

typedef struct {
    AmiiboEntry entries[AMIIBO_PAGE_SIZE];
    size_t count;
    size_t total;
} AmiiboPage;

typedef enum {
    AmiiboLinkOk,
    AmiiboLinkWrongFigure,
    AmiiboLinkInvalidFile,
    AmiiboLinkStorageError,
} AmiiboLinkResult;

bool amiibo_search(Storage* storage, const char* query, size_t offset, AmiiboPage* page);
bool amiibo_games(Storage* storage, const AmiiboEntry* entry, FuriString* titles);
bool amiibo_file_id(Storage* storage, const char* nfc_path, char id[17]);
AmiiboLinkResult amiibo_link_file(Storage* storage, const char* id, const char* nfc_path);
bool amiibo_linked_path(Storage* storage, const char* id, FuriString* path);
