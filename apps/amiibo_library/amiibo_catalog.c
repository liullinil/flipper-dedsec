#include "amiibo_store.h"

#include <stdlib.h>
#include <string.h>
#include <strings.h>

#define CATALOG_DIR EXT_PATH("apps_assets/amiibo_library")
#define GAME_LIMIT 256
#define TERM_LIMIT 24 /* The search keyboard accepts 47 characters. */

typedef struct {
    File* file;
    char block[1024];
    char line[513];
    size_t begin;
    size_t end;
    bool ok;
} CatalogReader;

static CatalogReader* reader_open(Storage* storage, const char* path) {
    CatalogReader* reader = calloc(1, sizeof(CatalogReader));
    reader->file = storage_file_alloc(storage);
    reader->ok = storage_file_open(reader->file, path, FSAM_READ, FSOM_OPEN_EXISTING);
    return reader;
}

static bool reader_line(CatalogReader* reader) {
    size_t used = 0;
    while(reader->ok) {
        if(reader->begin == reader->end) {
            reader->begin = 0;
            reader->end = storage_file_read(reader->file, reader->block, sizeof(reader->block));
            if(!reader->end) {
                reader->ok = storage_file_get_error(reader->file) == FSE_OK;
                break;
            }
        }
        char c = reader->block[reader->begin++];
        if(c == '\n') break;
        if(c == '\r') continue;
        if(!c || used + 1 >= sizeof(reader->line)) {
            reader->ok = false;
            break;
        }
        reader->line[used++] = c;
    }
    reader->line[used] = 0;
    return reader->ok && used;
}

static bool reader_close(CatalogReader* reader) {
    bool ok = reader->ok;
    storage_file_close(reader->file);
    storage_file_free(reader->file);
    free(reader);
    return ok;
}

/* A catalog ID refers to a numbered line in games.tsv, starting at one. */
static bool next_game(const char** list, size_t* index) {
    const char* cursor = *list;
    size_t value = 0;
    while(*cursor >= '0' && *cursor <= '9') {
        value = value * 10 + (*cursor++ - '0');
        if(value > GAME_LIMIT) return false;
    }
    if(!value || (*cursor && (*cursor != ',' || !cursor[1]))) return false;
    *index = value - 1;
    *list = *cursor ? cursor + 1 : cursor;
    return true;
}

typedef struct {
    char text[TERM_LIMIT * 2];
    const char* terms[TERM_LIMIT];
    size_t count;
    size_t game_count;
    uint32_t game_terms[GAME_LIMIT];
} CatalogQuery;

static bool split_query(CatalogQuery* query, const char* text) {
    if(strlen(text) >= sizeof(query->text)) return false;
    strcpy(query->text, text);
    char* term = query->text;
    while(*term) {
        if(*term == ' ') {
            ++term;
            continue;
        }
        query->terms[query->count++] = term;
        term += strcspn(term, " ");
        if(*term) *term++ = 0;
    }
    return true;
}

static uint32_t matched_terms(const CatalogQuery* query, const char* text) {
    uint32_t matches = 0;
    for(size_t i = 0; i < query->count; ++i) {
        size_t length = strlen(query->terms[i]);
        for(const char* start = text; *start; ++start) {
            if(strncasecmp(start, query->terms[i], length) == 0) {
                matches |= 1UL << i;
                break;
            }
        }
    }
    return matches;
}

static bool load_game_terms(Storage* storage, CatalogQuery* query) {
    CatalogReader* reader = reader_open(storage, CATALOG_DIR "/games.tsv");
    while(reader_line(reader)) {
        if(query->game_count == GAME_LIMIT) {
            reader->ok = false;
            break;
        }
        query->game_terms[query->game_count++] = matched_terms(query, reader->line);
    }
    return reader_close(reader) && query->game_count;
}

static bool catalog_row(CatalogReader* reader, const CatalogQuery* query, size_t offset,
                        AmiiboPage* page) {
    char* fields[6];
    fields[0] = reader->line;
    for(size_t i = 1; i < COUNT_OF(fields); ++i) {
        char* tab = strchr(fields[i - 1], '\t');
        if(!tab) return false;
        *tab = 0;
        fields[i] = tab + 1;
    }
    uint32_t matches = 0;
    for(size_t i = 0; i < 5; ++i) matches |= matched_terms(query, fields[i]);
    uint32_t all_terms = (1UL << query->count) - 1;
    bool found = matches == all_terms;
    const char* ids = fields[5];
    while(*ids) {
        size_t game;
        if(!next_game(&ids, &game) || game >= query->game_count) return false;
        if((matches | query->game_terms[game]) == all_terms) found = true;
    }
    if(!found) return true;
    if(page->total++ < offset || page->count == AMIIBO_PAGE_SIZE) return true;
    AmiiboEntry* row = &page->entries[page->count++];
    if(strlen(fields[0]) != 16 || strspn(fields[0], "0123456789abcdef") != 16 ||
       strlen(fields[1]) >= sizeof(row->name) || strlen(fields[2]) >= sizeof(row->amiibo_series) ||
       strlen(fields[3]) >= sizeof(row->game_series) || strlen(fields[4]) >= sizeof(row->type) ||
       strlen(fields[5]) >= sizeof(row->game_ids))
        return false;
    strcpy(row->id, fields[0]);
    strcpy(row->name, fields[1]);
    strcpy(row->amiibo_series, fields[2]);
    strcpy(row->game_series, fields[3]);
    strcpy(row->type, fields[4]);
    strcpy(row->game_ids, fields[5]);
    return true;
}

bool amiibo_search(Storage* storage, const char* text, size_t offset, AmiiboPage* page) {
    page->total = page->count = 0;
    CatalogQuery* query = calloc(1, sizeof(CatalogQuery));
    bool ok = split_query(query, text) && load_game_terms(storage, query);
    if(ok) {
        CatalogReader* reader = reader_open(storage, CATALOG_DIR "/catalog.tsv");
        while(reader_line(reader)) {
            if(!catalog_row(reader, query, offset, page)) {
                reader->ok = false;
                break;
            }
        }
        ok = reader_close(reader);
    }
    free(query);
    if(!ok) page->total = page->count = 0;
    return ok;
}

bool amiibo_games(Storage* storage, const AmiiboEntry* entry, FuriString* titles) {
    furi_string_reset(titles);
    bool selected[GAME_LIMIT] = {false};
    const char* ids = entry->game_ids;
    size_t highest = 0;
    while(*ids) {
        size_t game;
        if(!next_game(&ids, &game)) return false;
        selected[game] = true;
        highest = MAX(highest, game + 1);
    }
    if(!highest) return true;
    CatalogReader* reader = reader_open(storage, CATALOG_DIR "/games.tsv");
    size_t row = 0;
    while(row < highest && reader_line(reader)) {
        if(selected[row]) {
            if(!furi_string_empty(titles)) furi_string_push_back(titles, '\n');
            furi_string_cat_str(titles, reader->line);
        }
        ++row;
    }
    bool ok = reader_close(reader) && row == highest;
    if(!ok) furi_string_reset(titles);
    return ok;
}
