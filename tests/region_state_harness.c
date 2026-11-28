/* HOST-only persistence/ownership checks. The pytest runner stages the F7 HAL and
 * this release's region service beside the small storage shim. */
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
#define COUNT_OF(x) (sizeof(x) / sizeof((x)[0]))
#define furi_assert assert
#define furi_check assert
#define INT_PATH(x) x
#define RECORD_STORAGE "storage"
typedef int FuriMutex;
typedef int Storage;
enum { FuriWaitForever, FuriStatusOk = 0, FuriMutexTypeNormal, FSAM_READ, FSAM_WRITE,
       FSOM_OPEN_EXISTING, FSOM_CREATE_ALWAYS };
typedef enum { FuriHalVersionRegionUnknown, FuriHalVersionRegionEuRu,
               FuriHalVersionRegionUsCaAu, FuriHalVersionRegionJp,
               FuriHalVersionRegionWorld } FuriHalVersionRegion;
static FuriHalVersionRegion furi_hal_version_get_hw_region(void) { return FuriHalVersionRegionWorld; }
static int furi_mutex_acquire(FuriMutex* m, int timeout) {
    (void)timeout; assert(!*m); *m=1; return FuriStatusOk;
}
static int furi_mutex_release(FuriMutex* m) { assert(*m); *m=0; return FuriStatusOk; }
static FuriMutex* furi_mutex_alloc(int mode) { (void)mode; return calloc(1,sizeof(FuriMutex)); }
static int storage;
static void* furi_record_open(const char* name) { assert(strcmp(name,RECORD_STORAGE)==0); return &storage; }
static void furi_record_close(const char* name) { assert(strcmp(name,RECORD_STORAGE)==0); }
static const void* service_record;
static void furi_record_create(const char* name, void* s) {
    assert(strcmp(name,"region_profiles")==0); service_record=s;
}
static size_t qa_strlcpy(char* dst,const char* src,size_t cap) {
    size_t n=strlen(src); assert(n<cap); memcpy(dst,src,n+1); return n;
}
#define strlcpy qa_strlcpy
static uint32_t crc32_calc_buffer(uint32_t crc,const void* p,size_t size) {
    const uint8_t* b=p;
    crc=~crc;
    while(size--) {
        crc ^= *b++;
        for(int i=0;i<8;i++) crc=(crc>>1)^((0u-(crc&1))&0xedb88320u);
    }
    return ~crc;
}
typedef struct { char data[32]; size_t size; bool exists; } DiskFile;
typedef struct { DiskFile* disk; } File;
static DiskFile disk[2];
static bool fail_write;
static File* storage_file_alloc(Storage* s) { assert(s==&storage); return calloc(1,sizeof(File)); }
static void storage_file_free(File* f) { free(f); }
static bool storage_file_close(File* f) { (void)f; return true; }
static bool storage_file_open(File* f,const char* name,int access,int mode) {
    size_t slot=strcmp(name,".tx_profile.a")==0?0:1;
    assert(slot==0 || strcmp(name,".tx_profile.b")==0);
    f->disk=&disk[slot];
    if(mode==FSOM_CREATE_ALWAYS) {
        assert(access==FSAM_WRITE); f->disk->exists=true; f->disk->size=0;
    } else assert(access==FSAM_READ && mode==FSOM_OPEN_EXISTING);
    return f->disk->exists;
}
static uint64_t storage_file_size(File* f) { return f->disk->size; }
static size_t storage_file_read(File* f,void* data,size_t n) {
    assert(n<=f->disk->size); memcpy(data,f->disk->data,n); return n;
}
static size_t storage_file_write(File* f,const void* data,size_t n) {
    if(fail_write) n/=2;
    assert(n<=sizeof(f->disk->data)); memcpy(f->disk->data,data,n); f->disk->size=n; return n;
}
static bool storage_file_sync(File* f) { return f->disk->exists; }

#include "furi_hal_region.c"
#include "region_profiles.c"

static void restart_service(void) {
    /* Simulate a new boot with existing internal storage, zero initialized RAM. */
    free(settings_mutex); settings_mutex=NULL; selected=&modes[0];
    current_generation=0; next_slot=0;
    region_profiles_init(&storage);
}

static FuriHalRegion* copy_region(const FuriHalRegion* rom) {
    size_t n=sizeof(*rom)+rom->bands_count*sizeof(FuriHalRegionBand);
    FuriHalRegion* copy=malloc(n); memcpy(copy,rom,n); return copy;
}

int main(void) {
    furi_hal_region_init();
    region_profiles_provision(copy_region(&region_profile_CY));
    restart_service();
    assert(service_record==&service);
    assert(!strcmp(service.get_selected(),"AUTO") && !strcmp(furi_hal_region_get_name(),"CY"));
    assert(service.count()==134 && !service.select("not-a-country"));
    assert(service.select("US") && furi_hal_region_is_frequency_allowed(915000000));
    assert(service.select("FULL") && furi_hal_region_is_frequency_allowed(779000000));
    assert(!furi_hal_region_is_frequency_allowed(700000000));
    restart_service();
    assert(!strcmp(service.get_selected(),"FULL"));
    fail_write=true;
    assert(!service.select("CY") && !strcmp(service.get_selected(),"FULL"));
    fail_write=false;
    restart_service();
    assert(!strcmp(service.get_selected(),"FULL"));
    assert(service.select("CY") && !furi_hal_region_is_frequency_allowed(915000000));
    disk[next_slot^1].data[0]^=1;
    restart_service();
    assert(!strcmp(service.get_selected(),"FULL"));
    const FuriHalRegion* borrowed=service.preview(0);
    region_profiles_provision(copy_region(&region_profile_US));
    assert(!strcmp(borrowed->country_code,"CY") && !strcmp(furi_hal_region_get_name(),"HW"));
    assert(service.select("AUTO") && !strcmp(furi_hal_region_get_name(),"US"));
    FuriHalRegion* unusual=copy_region(&region_profile_US);
    unusual->bands[0].start+=2;
    region_profiles_provision(unusual);
    const FuriHalRegion* old=furi_hal_region_get();
    FuriHalRegion* second=copy_region(old);
    second->bands[0].duty_cycle=19;
    region_profiles_provision(second);
    assert(old->bands[0].duty_cycle!=19 && furi_hal_region_get()->bands[0].duty_cycle==19);
    region_profiles_provision(copy_region(old));
    assert(furi_hal_region_get()==old);
    printf("PASS: storage recovery, live Auto/US/FULL, provision updates and snapshot lifetime\n");
    return 0;
}
