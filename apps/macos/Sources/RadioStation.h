#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

FOUNDATION_EXPORT NSString *ViceSubLanguage(void);
FOUNDATION_EXPORT NSString *ViceSubLocalized(NSString *key);

typedef NS_ENUM(NSInteger, RadioPhase) {
    RadioPhaseIdle, RadioPhasePermission, RadioPhaseLoading, RadioPhaseListening, RadioPhaseEnded, RadioPhaseFailed
};

typedef NS_ENUM(NSInteger, RadioSource) {
    RadioSourceNone, RadioSourceMicrophone, RadioSourceRecording, RadioSourceExample
};

@interface RadioStation : NSObject
@property (nonatomic, readonly) RadioPhase phase;
@property (nonatomic, readonly) RadioSource source;
@property (nonatomic, readonly) BOOL busy;
@property (nonatomic, readonly) BOOL usingCustomResource;
@property (nonatomic, readonly, nullable) NSURL *database;
@property (nonatomic, readonly, nullable) NSDictionary<NSString *, id> *state;
@property (nonatomic, readonly, nullable) NSDictionary<NSString *, id> *resourceStatus;
@property (nonatomic, readonly, nullable) NSNumber *tracks;
@property (nonatomic, readonly, copy, nullable) NSString *problem;
@property (nonatomic, readonly) NSArray<NSNumber *> *recentLevels;
@property (nonatomic, copy, nullable) void (^onChange)(void);
- (void)chooseDatabase;
- (void)applyManagedResources:(nullable NSURL *)manifest activate:(BOOL)activate NS_SWIFT_NAME(applyManagedResources(_:activate:));
- (void)replayRecording;
- (void)playExample;
- (void)beginListening;
- (void)stop;
@end

NS_ASSUME_NONNULL_END
