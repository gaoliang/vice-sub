#import "RadioStation.h"
#import <AppKit/AppKit.h>
#import <AVFoundation/AVFoundation.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>

NSString *ViceSubLanguage(void) {
    NSString *preference = [NSUserDefaults.standardUserDefaults stringForKey:@"interfaceLanguage"];
    if ([preference isEqualToString:@"en"] || [preference isEqualToString:@"zh-Hans"]) return preference;
    return [NSLocale.preferredLanguages.firstObject hasPrefix:@"zh"] ? @"zh-Hans" : @"en";
}

NSString *ViceSubLocalized(NSString *key) {
    static NSDictionary<NSString *, NSBundle *> *bundles;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        NSMutableDictionary *result = [NSMutableDictionary dictionary];
        for (NSString *language in @[@"en", @"zh-Hans"]) {
            NSString *path = [NSBundle.mainBundle pathForResource:language ofType:@"lproj"];
            if (path) result[language] = [NSBundle bundleWithPath:path];
        }
        bundles = result.copy;
    });
    NSString *english = [bundles[@"en"] localizedStringForKey:key value:key table:nil] ?: key;
    return [bundles[ViceSubLanguage()] localizedStringForKey:key value:english table:nil] ?: english;
}

static NSString *Text(id value) {
    return [value isKindOfClass:NSString.class] ? value : @"";
}

static NSNumber *Number(id value) {
    return [value isKindOfClass:NSNumber.class] ? value : nil;
}

static NSData *MonoPCM(AVAudioPCMBuffer *buffer) {
    float * const *channels = buffer.floatChannelData;
    NSUInteger frames = buffer.frameLength;
    NSUInteger count = buffer.format.channelCount;
    if (!channels || !frames || !count) return nil;
    if (count == 1) return [NSData dataWithBytes:channels[0] length:frames * sizeof(float)];
    NSMutableData *data = [NSMutableData dataWithLength:frames * sizeof(float)];
    float *mono = data.mutableBytes;
    for (NSUInteger c = 0; c < count; c++) {
        for (NSUInteger f = 0; f < frames; f++) mono[f] += channels[c][f * buffer.stride] / count;
    }
    return data;
}

@interface RadioWorker : NSObject
@property (nonatomic, strong) NSTask *task;
@property (nonatomic, strong) NSPipe *input;
@property (nonatomic, strong) NSPipe *output;
@property (nonatomic, strong) dispatch_queue_t writes;
@property (nonatomic, strong) dispatch_semaphore_t capacity;
@property (nonatomic, strong) NSMutableData *remainder;
@property (nonatomic, copy) NSString *lastDiagnostic;
@property (nonatomic, copy) void (^onMessage)(NSDictionary *message);
@property (nonatomic, copy) void (^onExit)(NSString *diagnostic);
@property (nonatomic) BOOL closed;
- (instancetype)initWithDatabase:(NSURL *)url rate:(NSInteger)rate;
- (BOOL)start:(NSError **)error;
- (BOOL)submit:(NSData *)pcm;
- (void)finish;
- (void)cancel;
@end

@implementation RadioWorker
- (instancetype)initWithDatabase:(NSURL *)url rate:(NSInteger)rate {
    if ((self = [super init])) {
        NSURL *resources = NSBundle.mainBundle.resourceURL;
#if defined(__aarch64__)
        NSString *runtime = @"Runtime/arm64/bin/python3.12";
#else
        NSString *runtime = @"Runtime/x86_64/bin/python3.12";
#endif
        self.task = [[NSTask alloc] init];
        self.task.executableURL = [resources URLByAppendingPathComponent:runtime];
        NSString *sourceFlag = [url.pathExtension.lowercaseString isEqualToString:@"json"] ? @"--resources" : @"--db";
        self.task.arguments = @[@"-E", @"-B", @"-s", @"-u", [resources URLByAppendingPathComponent:@"Worker/bridge.py"].path,
                                sourceFlag, url.path, @"--rate", @(rate).stringValue];
        NSMutableDictionary *environment = [NSProcessInfo.processInfo.environment mutableCopy];
        environment[@"OPENBLAS_NUM_THREADS"] = @"1";
        environment[@"OMP_NUM_THREADS"] = @"1";
        environment[@"VICESUB_UI_LANGUAGE"] = ViceSubLanguage();
        self.task.environment = environment;
        self.input = [NSPipe pipe];
        self.output = [NSPipe pipe];
        self.task.standardInput = self.input;
        self.task.standardOutput = self.output;
        self.task.standardError = self.output;
        self.writes = dispatch_queue_create("local.sideband.pcm", DISPATCH_QUEUE_SERIAL);
        self.capacity = dispatch_semaphore_create(12);
        self.remainder = [NSMutableData data];
    }
    return self;
}

- (BOOL)start:(NSError **)error {
    if (![self.task launchAndReturnError:error]) return NO;
    __weak RadioWorker *weakSelf = self;
    self.output.fileHandleForReading.readabilityHandler = ^(NSFileHandle *handle) {
        NSData *chunk = handle.availableData;
        if (!chunk.length) handle.readabilityHandler = nil;
        dispatch_async(dispatch_get_main_queue(), ^{ [weakSelf receive:chunk]; });
    };
    return YES;
}

- (void)receive:(NSData *)chunk {
    if (!chunk.length) {
        if (self.onExit) self.onExit(self.lastDiagnostic ?: @"");
        return;
    }
    [self.remainder appendData:chunk];
    for (;;) {
        const unsigned char *bytes = self.remainder.bytes;
        const unsigned char *line = memchr(bytes, '\n', self.remainder.length);
        if (!line) break;
        NSUInteger length = line - bytes;
        NSData *json = [self.remainder subdataWithRange:NSMakeRange(0, length)];
        [self.remainder replaceBytesInRange:NSMakeRange(0, length + 1) withBytes:NULL length:0];
        id value = [NSJSONSerialization JSONObjectWithData:json options:0 error:NULL];
        if ([value isKindOfClass:NSDictionary.class]) {
            if (self.onMessage) self.onMessage(value);
        } else {
            self.lastDiagnostic = [[NSString alloc] initWithData:json encoding:NSUTF8StringEncoding];
        }
    }
}

- (BOOL)submit:(NSData *)pcm {
    if (dispatch_semaphore_wait(self.capacity, DISPATCH_TIME_NOW) != 0) return NO;
    dispatch_async(self.writes, ^{
        if (!self.closed) {
            uint32_t frames = (uint32_t)(pcm.length / sizeof(float));
            NSFileHandle *file = self.input.fileHandleForWriting;
            if (![file writeData:[NSData dataWithBytes:&frames length:sizeof(frames)] error:NULL]
                || ![file writeData:pcm error:NULL]) [self closeInput];
        }
        dispatch_semaphore_signal(self.capacity);
    });
    return YES;
}

- (void)closeInput {
    if (self.closed) return;
    self.closed = YES;
    [self.input.fileHandleForWriting closeAndReturnError:NULL];
}

- (void)finish {
    dispatch_async(self.writes, ^{ [self closeInput]; });
}

- (void)cancel {
    self.onMessage = nil;
    self.onExit = nil;
    self.output.fileHandleForReading.readabilityHandler = nil;
    if (self.task.running) [self.task terminate];
    [self finish];
}
@end

@interface RadioStation ()
@property (nonatomic, readwrite) RadioPhase phase;
@property (nonatomic, readwrite) RadioSource source;
@property (nonatomic, strong, readwrite) NSURL *database;
@property (nonatomic, readwrite) BOOL usingCustomResource;
@property (nonatomic, strong) RadioWorker *worker;
@property (nonatomic, strong) AVAudioEngine *engine;
@property (nonatomic, strong) id engineChanges;
@property (nonatomic) BOOL tapInstalled;
@property (nonatomic, strong) AVAudioPlayer *player;
@property (nonatomic, strong) AVAudioFile *file;
@property (nonatomic, strong) NSTimer *timer;
@property (nonatomic, strong) AVAudioPCMBuffer *playbackBuffer;
@property (nonatomic, strong, readwrite) NSDictionary<NSString *, id> *state;
@property (nonatomic, strong, readwrite) NSDictionary<NSString *, id> *resourceStatus;
@property (nonatomic, strong, readwrite) NSNumber *tracks;
@property (nonatomic, copy, readwrite) NSString *problem;
@property (nonatomic, strong) NSMutableArray<NSNumber *> *levels;
@property (nonatomic) NSUInteger generation;
@end

@implementation RadioStation
- (instancetype)init {
    if ((self = [super init])) {
        self.levels = [NSMutableArray arrayWithCapacity:34];
        NSString *saved = [NSUserDefaults.standardUserDefaults stringForKey:@"database"];
        NSURL *support = [NSFileManager.defaultManager URLForDirectory:NSApplicationSupportDirectory
            inDomain:NSUserDomainMask appropriateForURL:nil create:NO error:NULL];
        NSString *managedPrefix = [[support URLByAppendingPathComponent:@"Sideband"].path stringByAppendingString:@"/"];
        NSString *custom = [NSUserDefaults.standardUserDefaults stringForKey:@"customDatabase"];
        if (!custom && saved && ![saved hasPrefix:managedPrefix]) custom = saved;
        if (custom && [NSFileManager.defaultManager isReadableFileAtPath:custom]) {
            self.database = [NSURL fileURLWithPath:custom];
            self.usingCustomResource = YES;
            [NSUserDefaults.standardUserDefaults setObject:custom forKey:@"customDatabase"];
        }
        [NSUserDefaults.standardUserDefaults removeObjectForKey:@"database"];
    }
    return self;
}

- (NSArray<NSNumber *> *)recentLevels { return self.levels; }

- (BOOL)busy { return self.phase == RadioPhasePermission || self.phase == RadioPhaseLoading || self.phase == RadioPhaseListening; }

- (void)update { if (self.onChange) self.onChange(); }

- (void)stop {
    [self tearDown:YES];
    [self clear];
    self.phase = RadioPhaseIdle;
    [self update];
}

- (void)open:(NSString *)title types:(NSArray<UTType *> *)types completion:(void (^)(NSURL *))completion {
    NSWindow *window = NSApp.keyWindow ?: NSApp.mainWindow;
    if (self.busy || !window) return;
    NSOpenPanel *panel = [NSOpenPanel openPanel];
    panel.title = title;
    panel.prompt = ViceSubLocalized(@"file.open");
    panel.allowedContentTypes = types;
    panel.canChooseDirectories = NO;
    [panel beginSheetModalForWindow:window completionHandler:^(NSModalResponse response) {
        if (response == NSModalResponseOK && panel.URL) completion(panel.URL);
    }];
}

- (void)chooseDatabase {
    NSMutableArray<UTType *> *types = [NSMutableArray array];
    for (NSString *extension in @[@"json", @"sqlite", @"sqlite3", @"db"]) {
        UTType *type = [UTType typeWithFilenameExtension:extension];
        if (type) [types addObject:type];
    }
    [self open:ViceSubLocalized(@"file.chooseLibrary") types:types completion:^(NSURL *url) {
        if (![NSFileManager.defaultManager isReadableFileAtPath:url.path]) return;
        self.usingCustomResource = YES;
        [NSUserDefaults.standardUserDefaults setObject:url.path forKey:@"customDatabase"];
        [self setRecognitionSource:url];
    }];
}

- (void)applyManagedResources:(NSURL *)manifest activate:(BOOL)activate {
    if (self.busy || (self.usingCustomResource && !activate)) return;
    if (activate) {
        self.usingCustomResource = NO;
        [NSUserDefaults.standardUserDefaults removeObjectForKey:@"customDatabase"];
    }
    if ([self.database isEqual:manifest] || (!self.database && !manifest)) {
        if (activate) [self update];
        return;
    }
    [self setRecognitionSource:manifest];
}

- (void)setRecognitionSource:(NSURL *)manifest {
    self.database = manifest;
    [self clear];
    self.phase = RadioPhaseIdle;
    [self update];
}

- (void)replayRecording {
    [self open:ViceSubLocalized(@"file.chooseAudio") types:@[UTTypeAudio] completion:^(NSURL *url) {
        [self prepareReplay:url database:self.database source:RadioSourceRecording];
    }];
}

- (void)playExample {
    NSURL *root = [NSBundle.mainBundle.resourceURL URLByAppendingPathComponent:@"Example"];
    [self prepareReplay:[root URLByAppendingPathComponent:@"preview.wav"]
               database:[root URLByAppendingPathComponent:@"preview.sqlite"] source:RadioSourceExample];
}

- (void)prepareReplay:(NSURL *)recording database:(NSURL *)database source:(RadioSource)source {
    [self clear];
    self.source = source;
    NSError *error = nil;
    self.file = [[AVAudioFile alloc] initForReading:recording commonFormat:AVAudioPCMFormatFloat32 interleaved:NO error:&error];
    if (self.file) self.player = [[AVAudioPlayer alloc] initWithContentsOfURL:recording error:&error];
    if (!self.file || !self.player || self.file.length <= 0) {
        [self fail:error.localizedDescription ?: ViceSubLocalized(@"error.noAudio")];
        return;
    }
    [self start:database rate:lround(self.file.processingFormat.sampleRate)];
}

- (void)beginListening {
    if (self.busy) return;
    if (!self.database) return;
    [self clear];
    self.source = RadioSourceMicrophone;
    self.phase = RadioPhasePermission;
    [self update];
    NSUInteger idAtStart = ++self.generation;
    AVAuthorizationStatus permission = [AVCaptureDevice authorizationStatusForMediaType:AVMediaTypeAudio];
    if (permission == AVAuthorizationStatusAuthorized) {
        [self prepareMicrophone];
    } else if (permission == AVAuthorizationStatusNotDetermined) {
        [AVCaptureDevice requestAccessForMediaType:AVMediaTypeAudio completionHandler:^(BOOL granted) {
            dispatch_async(dispatch_get_main_queue(), ^{
                if (self.generation != idAtStart) return;
                if (granted) [self prepareMicrophone];
                else [self requestPermissionMessage];
            });
        }];
    } else {
        [self requestPermissionMessage];
    }
}

- (void)requestPermissionMessage {
    [self fail:ViceSubLocalized(@"error.microphonePermission")];
}

- (void)prepareMicrophone {
    self.engine = [[AVAudioEngine alloc] init];
    AVAudioFormat *format = [self.engine.inputNode outputFormatForBus:0];
    if (!format.channelCount || format.commonFormat != AVAudioPCMFormatFloat32) {
        [self fail:ViceSubLocalized(@"error.noMicrophone")];
        return;
    }
    [self start:self.database rate:lround(format.sampleRate)];
}

- (void)start:(NSURL *)database rate:(NSInteger)rate {
    if (rate < 8000 || rate > 192000) {
        [self fail:ViceSubLocalized(@"error.sampleRate")];
        return;
    }
    self.phase = RadioPhaseLoading;
    [self update];
    self.worker = [[RadioWorker alloc] initWithDatabase:database rate:rate];
    __weak RadioStation *weakSelf = self;
    NSUInteger generation = ++self.generation;
    self.worker.onMessage = ^(NSDictionary *message) {
        RadioStation *owner = weakSelf;
        if (owner && owner.generation == generation) [owner receive:message];
    };
    self.worker.onExit = ^(NSString *diagnostic) {
        RadioStation *owner = weakSelf;
        if (owner && owner.generation == generation) [owner fail:diagnostic.length ? diagnostic : ViceSubLocalized(@"error.workerExited")];
    };
    NSError *error = nil;
    if (![self.worker start:&error]) [self fail:error.localizedDescription ?: ViceSubLocalized(@"error.workerStart")];
}

- (void)receive:(NSDictionary *)message {
    NSString *event = Text(message[@"event"]);
    if ([event isEqualToString:@"ready"]) {
        self.tracks = Number(message[@"tracks"]);
        self.phase = RadioPhaseListening;
        if (self.source == RadioSourceMicrophone) [self capture];
        else [self play];
    } else if ([event isEqualToString:@"resources"]) {
        self.resourceStatus = message;
    } else if ([event isEqualToString:@"state"]) {
        self.state = message;
        if (self.levels.count == 34) [self.levels removeObjectAtIndex:0];
        [self.levels addObject:Number(message[@"level_db"]) ?: @(-100)];
    } else if ([event isEqualToString:@"finished"]) {
        [self tearDown:NO];
        self.phase = RadioPhaseEnded;
    } else if ([event isEqualToString:@"error"]) {
        [self fail:Text(message[@"diagnostic"])];
    }
    [self update];
}

- (void)capture {
    AVAudioInputNode *input = self.engine.inputNode;
    RadioWorker *worker = self.worker;
    __weak RadioStation *weakSelf = self;
    NSUInteger generation = self.generation;
    [input installTapOnBus:0 bufferSize:4096 format:[input outputFormatForBus:0]
                     block:^(AVAudioPCMBuffer *buffer, __unused AVAudioTime *time) {
        NSData *pcm = MonoPCM(buffer);
        if (pcm && ![worker submit:pcm]) {
            dispatch_async(dispatch_get_main_queue(), ^{
                RadioStation *owner = weakSelf;
                if (owner && owner.generation == generation) [owner fail:ViceSubLocalized(@"error.liveBacklog")];
            });
        }
    }];
    self.tapInstalled = YES;
    [self.engine prepare];
    NSError *error = nil;
    if (![self.engine startAndReturnError:&error]) {
        [self fail:error.localizedDescription ?: ViceSubLocalized(@"error.microphoneStart")];
        return;
    }
    self.engineChanges = [NSNotificationCenter.defaultCenter addObserverForName:AVAudioEngineConfigurationChangeNotification
        object:self.engine queue:NSOperationQueue.mainQueue usingBlock:^(__unused NSNotification *note) {
        RadioStation *owner = weakSelf;
        if (owner && owner.generation == generation && !owner.engine.running) [owner fail:ViceSubLocalized(@"error.deviceChanged")];
    }];
}

- (void)play {
    AVAudioFrameCount capacity = (AVAudioFrameCount)self.file.processingFormat.sampleRate / 8;
    self.playbackBuffer = [[AVAudioPCMBuffer alloc] initWithPCMFormat:self.file.processingFormat frameCapacity:capacity];
    if (!self.playbackBuffer || ![self.player prepareToPlay] || ![self.player play]) {
        [self fail:ViceSubLocalized(@"error.replayStart")];
        return;
    }
    self.timer = [NSTimer timerWithTimeInterval:.0625 target:self selector:@selector(feed:) userInfo:nil repeats:YES];
    [NSRunLoop.mainRunLoop addTimer:self.timer forMode:NSRunLoopCommonModes];
}

- (void)feed:(NSTimer *)timer {
    AVAudioFramePosition target = self.player.isPlaying ? floor(self.player.currentTime * self.file.processingFormat.sampleRate) : self.file.length;
    AVAudioFramePosition owed = target - self.file.framePosition;
    if (owed > 0) {
        AVAudioFrameCount count = (AVAudioFrameCount)MIN(owed, self.playbackBuffer.frameCapacity);
        NSError *error = nil;
        if (![self.file readIntoBuffer:self.playbackBuffer frameCount:count error:&error]) {
            [self fail:error.localizedDescription ?: ViceSubLocalized(@"error.audioRead")];
            return;
        }
        NSData *pcm = MonoPCM(self.playbackBuffer);
        if (pcm && ![self.worker submit:pcm]) {
            [self fail:ViceSubLocalized(@"error.replayBacklog")];
            return;
        }
    }
    if (self.file.framePosition >= self.file.length || (owed > 0 && self.playbackBuffer.frameLength == 0)) {
        [self.timer invalidate];
        self.timer = nil;
        [self.worker finish];
    }
}

- (void)tearDown:(BOOL)cancel {
    self.generation++;
    if (self.engineChanges) [NSNotificationCenter.defaultCenter removeObserver:self.engineChanges];
    self.engineChanges = nil;
    if (self.tapInstalled) [self.engine.inputNode removeTapOnBus:0];
    self.tapInstalled = NO;
    [self.engine stop];
    self.engine = nil;
    [self.timer invalidate];
    self.timer = nil;
    [self.player stop];
    self.player = nil;
    self.file = nil;
    self.playbackBuffer = nil;
    if (cancel) [self.worker cancel];
    self.worker = nil;
}

- (void)clear {
    self.state = self.resourceStatus = nil;
    self.problem = nil;
    self.tracks = nil;
    self.source = RadioSourceNone;
    [self.levels removeAllObjects];
}

- (void)fail:(NSString *)message {
    [self tearDown:YES];
    self.phase = RadioPhaseFailed;
    self.problem = message.length ? message : ViceSubLocalized(@"error.recognitionStart");
    [self update];
}
@end
