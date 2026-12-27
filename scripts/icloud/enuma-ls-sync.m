// SPDX-License-Identifier: BSD-2-Clause-Patent
#import <Foundation/Foundation.h>
#import <dlfcn.h>
#import <fcntl.h>
#import <stdarg.h>
#import <stdio.h>
#import <sys/stat.h>
#import <unistd.h>

@interface NSObject (EnumaLSSync)
+ (id)defaultWorkspace;
+ (id)containerWithIdentifier:(NSString *)identifier createIfNecessary:(BOOL)create existed:(BOOL *)existed error:(NSError **)error;
- (NSURL *)url;
- (BOOL)applicationIsInstalled:(NSString *)bundleIdentifier;
- (BOOL)registerApplication:(NSURL *)url;
@end

@interface NSObject (UniXNUInstall)
- (BOOL)registerApplicationDictionary:(NSDictionary *)applicationDictionary;
@end

static const char *kLogPath = "/private/var/log/enuma-ls-sync.log";
static NSString *const kAppsRoot = @"/private/var/containers/Bundle/Application";
static NSString *const kDataRoot = @"/private/var/mobile/Containers/Data/Application";
static NSString *const kLegacyPrefix = @"org.unixnu.enuma.";

static FILE *openLogFile(void) {
    int fd = open(kLogPath, O_WRONLY | O_CREAT | O_APPEND | O_NOFOLLOW, 0644);
    if (fd < 0) {
        return NULL;
    }
    struct stat st;
    if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) {
        close(fd);
        return NULL;
    }
    if (st.st_size > 32768) {
        if (ftruncate(fd, 0) == 0) {
            (void)lseek(fd, 0, SEEK_SET);
        }
    }
    (void)fchmod(fd, 0644);
    FILE *f = fdopen(fd, "a");
    if (!f) {
        close(fd);
        return NULL;
    }
    return f;
}

static void logLine(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void logLine(const char *fmt, ...) {
    FILE *f = openLogFile();
    if (!f) {
        return;
    }
    va_list ap;
    va_start(ap, fmt);
    vfprintf(f, fmt, ap);
    va_end(ap);
    fputc('\n', f);
    fclose(f);
}

static NSDictionary<NSString *, NSString *> *buildDataContainerMap(NSFileManager *fm,
                                                                   unsigned int *outDirs,
                                                                   unsigned int *outMetaOk,
                                                                   unsigned int *outMetaFail) {
    NSMutableDictionary<NSString *, NSString *> *map = [NSMutableDictionary dictionary];
    NSError *dirErr = nil;
    NSArray<NSString *> *uuids = [fm contentsOfDirectoryAtPath:kDataRoot error:&dirErr];
    unsigned int dirs = 0, metaOk = 0, metaFail = 0;
    if (!uuids && dirErr) {
        logLine("datacontainer list err: %s", dirErr.localizedDescription.UTF8String);
    }
    for (NSString *uuid in uuids) {
        if ([uuid hasPrefix:@"."]) {
            continue;
        }
        ++dirs;
        NSString *dataPath = [kDataRoot stringByAppendingPathComponent:uuid];
        NSString *metaPath = [dataPath stringByAppendingPathComponent:@".com.apple.mobile_container_manager.metadata.plist"];
        NSError *rErr = nil;
        NSData *raw = [NSData dataWithContentsOfFile:metaPath options:0 error:&rErr];
        NSDictionary *meta = nil;
        if (raw) {
            meta = [NSPropertyListSerialization propertyListWithData:raw options:0 format:NULL error:&rErr];
        }
        if (![meta isKindOfClass:[NSDictionary class]]) {
            if (metaFail == 0 && rErr) {
                logLine("datacontainer first meta err (%s): %s",
                        uuid.UTF8String, rErr.localizedDescription.UTF8String);
            }
            ++metaFail;
            continue;
        }
        ++metaOk;
        NSString *bid = meta[@"MCMMetadataIdentifier"];
        if ([bid isKindOfClass:[NSString class]] && bid.length > 0 && !map[bid]) {
            map[bid] = dataPath;
        }
    }
    if (outDirs) *outDirs = dirs;
    if (outMetaOk) *outMetaOk = metaOk;
    if (outMetaFail) *outMetaFail = metaFail;
    return map;
}

static void migrateAutoLockPrefsIfNeeded(void) {
    static NSString *const kMarkerPath = @"/private/var/mobile/Library/Preferences/.enuma-autolock-migrated-v1";
    static NSString *const kSbPlistPath = @"/private/var/mobile/Library/Preferences/com.apple.springboard.plist";
    static NSString *const kEffPath = @"/private/var/mobile/Library/ConfigurationProfiles/EffectiveUserSettings.plist";
    NSFileManager *fm = [NSFileManager defaultManager];

    // Log EffectiveUserSettings maxInactivity for diagnostics every boot.
    NSDictionary *eff = [NSDictionary dictionaryWithContentsOfFile:kEffPath];
    if ([eff isKindOfClass:[NSDictionary class]]) {
        id restrictedVal = eff[@"restrictedValue"];
        id maxInact = nil;
        if ([restrictedVal isKindOfClass:[NSDictionary class]]) {
            id mi = restrictedVal[@"maxInactivity"];
            if ([mi isKindOfClass:[NSDictionary class]]) {
                maxInact = mi[@"value"];
            }
        }
        logLine("autolock: eff_maxInactivity=%s",
                maxInact ? [[maxInact description] UTF8String] : "(none)");
    } else {
        logLine("autolock: eff_plist missing");
    }

    if ([fm fileExistsAtPath:kMarkerPath]) {
        logLine("autolock: already migrated (marker present)");
        return;
    }

    NSError *err = nil;
    NSData *raw = [NSData dataWithContentsOfFile:kSbPlistPath options:0 error:&err];
    NSMutableDictionary *dict = nil;
    if (raw) {
        id parsed = [NSPropertyListSerialization propertyListWithData:raw
                                                              options:NSPropertyListMutableContainersAndLeaves
                                                               format:NULL
                                                                error:&err];
        if ([parsed isKindOfClass:[NSMutableDictionary class]]) {
            dict = parsed;
        }
    }
    if (!dict) {
        logLine("autolock: sb_plist read fail err=%s",
                err ? err.localizedDescription.UTF8String : "none");
        return;
    }

    static NSString *const kKeys[] = {
        @"SBDisableAutoDim",
        @"SBDontDimOrLockOnAC",
        @"SBDisableIdleSleep",
    };
    int removed = 0;
    for (size_t i = 0; i < sizeof(kKeys) / sizeof(kKeys[0]); ++i) {
        id oldVal = dict[kKeys[i]];
        if (oldVal != nil) {
            logLine("autolock: removing %s (was=%s)",
                    kKeys[i].UTF8String, [[oldVal description] UTF8String]);
            [dict removeObjectForKey:kKeys[i]];
            ++removed;
        }
    }
    if (removed > 0) {
        NSData *outData = [NSPropertyListSerialization dataWithPropertyList:dict
                                                                     format:NSPropertyListBinaryFormat_v1_0
                                                                    options:0
                                                                      error:&err];
        if (outData && [outData writeToFile:kSbPlistPath options:NSDataWritingAtomic error:&err]) {
            (void)chown(kSbPlistPath.UTF8String, 501, 501);
            (void)chmod(kSbPlistPath.UTF8String, 0600);
            logLine("autolock: wrote cleaned sb_plist removed=%d", removed);
        } else {
            logLine("autolock: write sb_plist FAIL removed=%d err=%s",
                    removed, err ? err.localizedDescription.UTF8String : "none");
            return;
        }
    } else {
        logLine("autolock: no legacy keys present in sb_plist");
    }

    int mfd = open(kMarkerPath.UTF8String, O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0644);
    if (mfd >= 0) {
        (void)write(mfd, "v1\n", 3);
        (void)fchown(mfd, 501, 501);
        close(mfd);
        logLine("autolock: marker written");
    }
}

static NSString *resolveDataContainerViaMCM(NSString *bid) {
    Class c = NSClassFromString(@"MCMAppDataContainer");
    if (!c || !bid.length || ![c respondsToSelector:@selector(containerWithIdentifier:createIfNecessary:existed:error:)]) {
        return nil;
    }
    NSError *err = nil;
    BOOL existed = NO;
    id ctr = [c containerWithIdentifier:bid createIfNecessary:NO existed:&existed error:&err];
    if (ctr && [ctr respondsToSelector:@selector(url)]) {
        return [ctr url].path;
    }
    if (err) {
        logLine("mcm lookup err (%s): %s", bid.UTF8String, err.localizedDescription.UTF8String);
    }
    return nil;
}

int main(void) {
    @autoreleasepool {
        migrateAutoLockPrefsIfNeeded();

        void *mcm = dlopen("/System/Library/PrivateFrameworks/MobileContainerManager.framework/MobileContainerManager", RTLD_NOW);
        void *cs = dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices", RTLD_LAZY);
        Class wsCls = NSClassFromString(@"LSApplicationWorkspace");
        id ws = (wsCls && [wsCls respondsToSelector:@selector(defaultWorkspace)])
                    ? [wsCls defaultWorkspace]
                    : nil;
        BOOL hasIsInstalled = ws ? [ws respondsToSelector:@selector(applicationIsInstalled:)] : NO;
        BOOL hasRegDict = ws ? [ws respondsToSelector:@selector(registerApplicationDictionary:)] : NO;
        BOOL hasRegister = ws ? [ws respondsToSelector:@selector(registerApplication:)] : NO;
        logLine("startup: mcm=%d cs=%d ws=%d applicationIsInstalled=%d registerApplicationDictionary=%d registerApplication=%d",
                mcm != NULL ? 1 : 0, cs != NULL ? 1 : 0, ws != nil ? 1 : 0,
                hasIsInstalled ? 1 : 0, hasRegDict ? 1 : 0, hasRegister ? 1 : 0);
        if (!ws || (!hasRegDict && !hasRegister)) {
            return 1;
        }

        // Short probe until lsd finishes system registration instead of blind sleep(20).
        if (hasIsInstalled) {
            for (int w = 0; w < 30; ++w) {
                if ([ws applicationIsInstalled:@"com.apple.Preferences"]) {
                    break;
                }
                sleep(1);
            }
        }

        static const unsigned int kWaits[] = {2, 2, 3, 5, 8, 12};
        const size_t nPasses = sizeof(kWaits) / sizeof(kWaits[0]);
        NSFileManager *fm = [NSFileManager defaultManager];

        for (size_t pass = 0; pass < nPasses; ++pass) {
            if (pass > 0) {
                sleep(kWaits[pass]);
            }
            @autoreleasepool {
                unsigned int found = 0, installed = 0, registered = 0, pending = 0;
                logLine("pass %zu/%zu: scanning %s (direct MCM lookup)",
                        pass + 1, nPasses, kAppsRoot.UTF8String);
                NSArray<NSString *> *uuids = [fm contentsOfDirectoryAtPath:kAppsRoot error:nil];
                for (NSString *uuid in uuids) {
                    if ([uuid hasPrefix:@"."]) {
                        continue;
                    }
                    NSString *container = [kAppsRoot stringByAppendingPathComponent:uuid];
                    NSArray<NSString *> *items = [fm contentsOfDirectoryAtPath:container error:nil];
                    for (NSString *item in items) {
                        if (![item hasSuffix:@".app"]) {
                            continue;
                        }
                        NSString *appPath = [container stringByAppendingPathComponent:item];
                        NSString *plistPath = [appPath stringByAppendingPathComponent:@"Info.plist"];
                        NSDictionary *info = [NSDictionary dictionaryWithContentsOfFile:plistPath];
                        if (![info isKindOfClass:[NSDictionary class]]) {
                            continue;
                        }
                        NSString *bid = info[@"CFBundleIdentifier"];
                        if (![bid isKindOfClass:[NSString class]] || bid.length == 0 ||
                            [bid hasPrefix:kLegacyPrefix]) {
                            continue;
                        }
                        ++found;
                        if (hasIsInstalled && [ws applicationIsInstalled:bid]) {
                            ++installed;
                            continue;
                        }
                        NSString *containerPath = resolveDataContainerViaMCM(bid);
                        BOOL hasContainer = (containerPath.length > 0);
                        BOOL ok = NO;
                        if (hasRegDict) {
                            NSMutableDictionary *dict = [@{
                                @"ApplicationType": @"User",
                                @"BundleContainer": container,
                                @"CFBundleIdentifier": bid,
                                @"Path": appPath,
                                @"IsDeletable": @YES,
                                @"IsContainerized": @YES,
                                @"CompatibilityState": @0,
                                @"LSInstallType": @1,
                                @"CodeInfoIdentifier": bid,
                                @"SignerIdentity": @"Apple iPhone OS Application Signing",
                                @"SignerOrganization": @"Apple Inc.",
                            } mutableCopy];
                            NSString *itunesMetaPath = [container stringByAppendingPathComponent:@"iTunesMetadata.plist"];
                            NSDictionary *itunesMeta = [NSDictionary dictionaryWithContentsOfFile:itunesMetaPath];
                            if ([itunesMeta isKindOfClass:[NSDictionary class]] && itunesMeta.count > 0) {
                                dict[@"iTunesMetadata"] = itunesMeta;
                            }
                            if (hasContainer) {
                                dict[@"Container"] = containerPath;
                                dict[@"EnvironmentVariables"] = @{
                                    @"CFFIXED_USER_HOME": containerPath,
                                    @"HOME": containerPath,
                                    @"TMPDIR": [containerPath stringByAppendingPathComponent:@"tmp"],
                                };
                            }
                            NSString *execName = info[@"CFBundleExecutable"];
                            if ([execName isKindOfClass:[NSString class]] && execName.length > 0) {
                                dict[@"CFBundleExecutable"] = execName;
                            }
                            NSString *bundleVer = info[@"CFBundleVersion"];
                            if ([bundleVer isKindOfClass:[NSString class]] && bundleVer.length > 0) {
                                dict[@"CFBundleVersion"] = bundleVer;
                            }
                            NSString *shortVer = info[@"CFBundleShortVersionString"];
                            if ([shortVer isKindOfClass:[NSString class]] && shortVer.length > 0) {
                                dict[@"CFBundleShortVersionString"] = shortVer;
                            }
                            ok = [ws registerApplicationDictionary:dict];
                            logLine("pass %zu/%zu: regdict %s %s (%s) container=%d",
                                    pass + 1, nPasses, ok ? "OK" : "fail",
                                    bid.UTF8String, item.UTF8String, hasContainer ? 1 : 0);
                        }
                        if (!ok && hasRegister) {
                            ok = [ws registerApplication:[NSURL fileURLWithPath:appPath]];
                            logLine("pass %zu/%zu: regurl %s %s (%s)",
                                    pass + 1, nPasses, ok ? "OK" : "fail",
                                    bid.UTF8String, item.UTF8String);
                        }
                        if (ok) {
                            BOOL postInst = hasIsInstalled ? [ws applicationIsInstalled:bid] : NO;
                            logLine("pass %zu/%zu: post_reg %s installed=%d",
                                    pass + 1, nPasses, bid.UTF8String, postInst ? 1 : 0);
                            ++registered;
                        } else {
                            ++pending;
                        }
                    }
                }
                logLine("pass %zu/%zu: found=%u installed=%u registered=%u pending=%u",
                        pass + 1, nPasses, found, installed, registered, pending);
                if (found > 0 && pending == 0) {
                    return 0;
                }
            }
        }
    }
    return 0;
}
