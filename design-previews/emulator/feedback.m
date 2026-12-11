// Public macOS GameController/Core Haptics adapter. JSON lines in, JSON lines out.
#import <CoreHaptics/CoreHaptics.h>
#import <Foundation/Foundation.h>
#import <GameController/GameController.h>
#import <math.h>
#import <signal.h>

static GCController *activeController;
static GCDualSenseAdaptiveTrigger *activeTrigger;
static CHHapticEngine *activeEngine;
static id<CHHapticPatternPlayer> activePlayer;
static NSUInteger playbackGeneration;

static void stopPlayback(void) {
    ++playbackGeneration;
    [activeTrigger setModeOff];
    [activePlayer stopAtTime:0 error:nil];
    [activeEngine stopWithCompletionHandler:nil];
    activeTrigger = nil;
    activePlayer = nil;
    activeEngine = nil;
    activeController = nil;
}

static NSDictionary *unavailable(NSString *reason) {
    return @{@"ok" : @NO, @"effects" : @[], @"message" : reason};
}

static NSString *kind(GCController *controller) {
    NSString *vendor = (controller.vendorName ?: @"").lowercaseString;
    NSString *name =
        [[NSString stringWithFormat:@"%@ %@", controller.productCategory, vendor] lowercaseString];
    if ([name containsString:@"dualsense"] && [name containsString:@"edge"])
        return @"edge";
    if ([vendor containsString:@"dualsense"])
        return @"ds5";
    if ([name containsString:@"dualsense"])
        return @"unknownSony";
    if ([name containsString:@"joy-con"] || [name containsString:@"joycon"]) {
        BOOL left = [name containsString:@"(l)"] || [name containsString:@"left"];
        BOOL right = [name containsString:@"(r)"] || [name containsString:@"right"];
        if ((left && right) || [name containsString:@"(l/r)"] || [name containsString:@"pair"])
            return @"pair";
        if (left)
            return @"left";
        if (right)
            return @"right";
        return @"unknownJoy";
    }
    if ([name containsString:@"pro controller"] &&
        ([name containsString:@"nintendo"] || [name containsString:@"switch"]))
        return @"pro";
    return nil;
}

// Map each physical side to one proven device. Two identically named devices are ambiguous.
static NSDictionary<NSString *, GCController *> *match(NSString *model, NSString *side) {
    NSMutableDictionary<NSString *, NSMutableArray *> *groups = [NSMutableDictionary dictionary];
    for (GCController *controller in GCController.controllers) {
        if (controller.isSnapshot)
            continue;
        NSString *key = kind(controller);
        if (!key)
            continue;
        if (!groups[key])
            groups[key] = [NSMutableArray array];
        [groups[key] addObject:controller];
    }
    if (![model isEqual:@"joycon"]) {
        if (([model isEqual:@"ds5"] || [model isEqual:@"edge"]) && groups[@"unknownSony"].count)
            return nil;
        if (![@[ @"ds5", @"edge", @"pro" ] containsObject:model] || groups[model].count != 1)
            return nil;
        GCController *only = groups[model].firstObject;
        return @{@"left" : only, @"right" : only};
    }
    if (groups[@"unknownJoy"].count || groups[@"pair"].count > 1 || groups[@"left"].count > 1 ||
        groups[@"right"].count > 1)
        return nil;
    if ([side isEqual:@"pair"]) {
        GCController *pair = groups[@"pair"].firstObject;
        if (pair && !groups[@"left"].count && !groups[@"right"].count)
            return @{@"left" : pair, @"right" : pair};
        if (!pair && groups[@"left"].count && groups[@"right"].count)
            return
                @{@"left" : groups[@"left"].firstObject, @"right" : groups[@"right"].firstObject};
    } else if (([side isEqual:@"left"] || [side isEqual:@"right"]) && !groups[@"pair"].count &&
               groups[side].count == 1) {
        return @{side : groups[side].firstObject};
    }
    return nil;
}

// All state and stdout writes below belong to the main dispatch queue.
static GCController *motionController;
static dispatch_source_t motionTimer;
static BOOL activatedMotion, freshPose;
static GCQuaternion latestPose;
static NSUInteger motionGeneration;
static NSDictionary *motionIdentity;

static void writeJSON(NSDictionary *message) {
    NSData *json = [NSJSONSerialization dataWithJSONObject:message options:0 error:nil];
    if (json) {
        fwrite(json.bytes, 1, json.length, stdout);
        fputc('\n', stdout);
        fflush(stdout);
    }
}

static void stopMotion(void) {
    ++motionGeneration;
    if (motionTimer) {
        dispatch_source_cancel(motionTimer);
        motionTimer = nil;
    }
    GCMotion *m = motionController.motion;
    m.valueChangedHandler = nil;
    if (activatedMotion)
        m.sensorsActive = NO;
    motionController = nil;
    motionIdentity = nil;
    freshPose = NO;
    activatedMotion = NO;
}

// GCMotion uses a right-handed controller frame. Model X is right, Y is the
// shoulder end, and Z points out of the button face, so the basis is unchanged.
static BOOL normalizedPose(GCQuaternion raw, GCQuaternion *out) {
    double norm = sqrt(raw.x * raw.x + raw.y * raw.y + raw.z * raw.z + raw.w * raw.w);
    if (!isfinite(norm) || norm < 0.000001)
        return NO;
    *out = (GCQuaternion){raw.x / norm, raw.y / norm, raw.z / norm, raw.w / norm};
    return YES;
}

static NSDictionary *startMotion(NSDictionary *request, NSDictionary *devices) {
    stopMotion();
    NSString *model = request[@"model"];
    if (!devices.count)
        return unavailable(@"macOS 未能唯一识别这个实体手柄");
    BOOL rateOnly = NO;
    for (NSString *half in @[ @"left", @"right" ]) {
        GCController *candidate = devices[half];
        if (candidate.motion.hasAttitude) {
            motionController = candidate;
            break;
        }
        rateOnly |= candidate.motion.hasRotationRate;
    }
    if (!motionController)
        return unavailable(rateOnly ? @"仅有角速度，无稳定姿态" : @"系统未提供该手柄的姿态");
    NSString *source = @"macOS 姿态";
    NSString *actual = kind(motionController);
    if ([actual isEqual:@"left"])
        source = @"左 Joy-Con 姿态";
    if ([actual isEqual:@"right"])
        source = @"右 Joy-Con 姿态";
    if ([actual isEqual:@"pair"])
        source = @"Joy-Con 组合姿态";
    motionIdentity = @{
        @"model" : model,
        @"side" : request[@"side"] ?: NSNull.null,
        @"stream" : request[@"stream"] ?: @0
    };
    NSUInteger generation = motionGeneration;
    GCMotion *m = motionController.motion;
    m.valueChangedHandler = ^(GCMotion *sample) {
      GCQuaternion q;
      if (!normalizedPose(sample.attitude, &q))
          return;
      dispatch_async(dispatch_get_main_queue(), ^{
        if (generation == motionGeneration) {
            latestPose = q;
            freshPose = YES;
        }
      });
    };
    if (m.sensorsRequireManualActivation && !m.sensorsActive) {
        m.sensorsActive = YES;
        activatedMotion = YES;
    }
    // Publish at most one newly received hardware sample per tick. An idle sensor
    // never produces synthetic identity samples or extrapolated rotations.
    motionTimer =
        dispatch_source_create(DISPATCH_SOURCE_TYPE_TIMER, 0, 0, dispatch_get_main_queue());
    dispatch_source_set_timer(motionTimer, dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC / 30),
                              NSEC_PER_SEC / 30, NSEC_PER_MSEC * 2);
    dispatch_source_set_event_handler(motionTimer, ^{
      if (!freshPose || generation != motionGeneration)
          return;
      freshPose = NO;
      NSMutableDictionary *detail = [motionIdentity mutableCopy];
      detail[@"event"] = @"pose";
      detail[@"x"] = @(latestPose.x);
      detail[@"y"] = @(latestPose.y);
      detail[@"z"] = @(latestPose.z);
      detail[@"w"] = @(latestPose.w);
      writeJSON(detail);
    });
    dispatch_resume(motionTimer);
    return @{@"ok" : @YES, @"source" : source};
}

static GCHapticsLocality locality(GCController *c, NSString *side) {
    if (!c.haptics)
        return nil;
    GCHapticsLocality preferred =
        [side isEqual:@"left"] ? GCHapticsLocalityLeftHandle : GCHapticsLocalityRightHandle;
    NSSet *supported = c.haptics.supportedLocalities;
    if ([supported containsObject:preferred])
        return preferred;
    // A separately identified Joy-Con has exactly one physical handle of its own.
    if ([kind(c) isEqual:side] && [supported containsObject:GCHapticsLocalityDefault])
        return GCHapticsLocalityDefault;
    return nil;
}

static NSDictionary *handle(NSDictionary *request) {
    NSString *action = request[@"action"], *model = request[@"model"], *effect = request[@"effect"];
    if ([action isEqual:@"motionStart"])
        return startMotion(request, match(model, request[@"side"]));
    if ([action isEqual:@"motionStop"]) {
        stopMotion();
        return @{@"ok" : @YES};
    }
    if ([action isEqual:@"stop"]) {
        stopPlayback();
        return @{@"ok" : @YES};
    }
    if (![@[ @"capabilities", @"play" ] containsObject:action])
        return unavailable(@"不支持的操作");
    NSDictionary *devices = match(model, request[@"side"]);
    if (!devices.count)
        return unavailable(@"macOS 未能唯一识别这个实体手柄");
    NSMutableArray *effects = [NSMutableArray array];
    for (NSString *side in @[ @"left", @"right" ]) {
        GCController *c = devices[side];
        BOOL left = [side isEqual:@"left"];
        if (locality(c, side))
            [effects addObject:left ? @"vibeL" : @"vibeR"];
        if (([model isEqual:@"ds5"] || [model isEqual:@"edge"]) &&
            [c.extendedGamepad isKindOfClass:GCDualSenseGamepad.class])
            [effects addObject:left ? @"triggerL" : @"triggerR"];
    }
    if ([action isEqual:@"capabilities"])
        return @{@"ok" : @YES, @"effects" : effects};
    if (![effects containsObject:effect])
        return unavailable(@"系统未提供这个输出位置");
    stopPlayback();
    NSString *side = [effect hasSuffix:@"L"] ? @"left" : @"right";
    activeController = devices[side];
    if ([effect hasPrefix:@"trigger"]) {
        GCDualSenseGamepad *pad = (GCDualSenseGamepad *)activeController.extendedGamepad;
        activeTrigger = [side isEqual:@"left"] ? pad.leftTrigger : pad.rightTrigger;
        [activeTrigger setModeFeedbackWithStartPosition:0.35f resistiveStrength:0.18f];
    } else {
        NSError *error = nil;
        activeEngine =
            [activeController.haptics createEngineWithLocality:locality(activeController, side)];
        CHHapticEventParameter *strength = [[CHHapticEventParameter alloc]
            initWithParameterID:CHHapticEventParameterIDHapticIntensity
                          value:0.32f];
        CHHapticEvent *event =
            [[CHHapticEvent alloc] initWithEventType:CHHapticEventTypeHapticContinuous
                                          parameters:@[ strength ]
                                        relativeTime:0
                                            duration:0.28];
        CHHapticPattern *pattern = [[CHHapticPattern alloc] initWithEvents:@[ event ]
                                                                parameters:@[]
                                                                     error:&error];
        if (pattern && [activeEngine startAndReturnError:&error])
            activePlayer = [activeEngine createPlayerWithPattern:pattern error:&error];
        if (!activePlayer || ![activePlayer startAtTime:0 error:&error]) {
            stopPlayback();
            return unavailable(@"macOS 未能启动该握把的振动");
        }
    }
    NSUInteger generation = playbackGeneration;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 1800 * NSEC_PER_MSEC),
                   dispatch_get_main_queue(), ^{
                     if (generation == playbackGeneration)
                         stopPlayback();
                   });
    return @{@"ok" : @YES};
}

int main(void) {
    @autoreleasepool {
        signal(SIGPIPE, SIG_IGN);
        // The foreground window belongs to the simulator process.
        GCController.shouldMonitorBackgroundEvents = YES;
        (void)GCController.controllers;
        [NSNotificationCenter.defaultCenter addObserverForName:GCControllerDidDisconnectNotification
                                                        object:nil
                                                         queue:NSOperationQueue.mainQueue
                                                    usingBlock:^(NSNotification *n) {
                                                      if (n.object == activeController)
                                                          stopPlayback();
                                                      if (n.object == motionController) {
                                                          NSMutableDictionary *event =
                                                              [motionIdentity mutableCopy];
                                                          event[@"event"] = @"motionEnd";
                                                          event[@"message"] = @"姿态来源已断开";
                                                          stopMotion();
                                                          writeJSON(event);
                                                      }
                                                    }];
        // Node closes stdin on exit. TERM/INT also release any active trigger before quitting.
        static dispatch_source_t signals[2];
        int numbers[] = {SIGTERM, SIGINT};
        for (int i = 0; i < 2; ++i) {
            signal(numbers[i], SIG_IGN);
            signals[i] = dispatch_source_create(DISPATCH_SOURCE_TYPE_SIGNAL, numbers[i], 0,
                                                dispatch_get_main_queue());
            dispatch_source_set_event_handler(signals[i], ^{
              stopPlayback();
              stopMotion();
              exit(0);
            });
            dispatch_resume(signals[i]);
        }
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
          char *line = NULL;
          size_t size = 0;
          ssize_t n;
          while ((n = getline(&line, &size, stdin)) >= 0) {
              @autoreleasepool {
                  NSData *data = [NSData dataWithBytes:line length:n];
                  id request = [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
                  if (![request isKindOfClass:NSDictionary.class] ||
                      ![request[@"id"] isKindOfClass:NSNumber.class])
                      continue;
                  dispatch_sync(dispatch_get_main_queue(), ^{
                    NSMutableDictionary *reply = [handle(request) mutableCopy];
                    reply[@"id"] = request[@"id"];
                    writeJSON(reply);
                  });
              }
          }
          free(line);
          dispatch_async(dispatch_get_main_queue(), ^{
            stopPlayback();
            stopMotion();
            exit(0);
          });
        });
        dispatch_main();
    }
}
