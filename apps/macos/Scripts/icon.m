#import <AppKit/AppKit.h>

static NSColor *Tint(NSUInteger hex) {
    return [NSColor colorWithSRGBRed:((hex >> 16) & 255) / 255.0
                              green:((hex >> 8) & 255) / 255.0
                               blue:(hex & 255) / 255.0 alpha:1];
}

static void DrawSignal(NSRect bounds) {
    const NSPoint points[] = {{22,50}, {33,50}, {41,65}, {51,35}, {60,58}, {66,50}, {78,50}};
    NSBezierPath *signal = [NSBezierPath bezierPath];
    for (NSUInteger i = 0; i < sizeof(points) / sizeof(points[0]); i++) {
        NSPoint p = NSMakePoint(bounds.origin.x + points[i].x * bounds.size.width / 100,
                                bounds.origin.y + points[i].y * bounds.size.height / 100);
        if (i == 0) [signal moveToPoint:p];
        else [signal lineToPoint:p];
    }
    signal.lineWidth = bounds.size.width * 0.05;
    signal.lineCapStyle = NSLineCapStyleRound;
    signal.lineJoinStyle = NSLineJoinStyleRound;
    [Tint(0xA1E0C4) setStroke];
    [signal stroke];
}

static int MakeIconset(NSString *directory) {
    for (NSNumber *size in @[@16, @32, @128, @256, @512]) {
        for (NSInteger scale = 1; scale <= 2; scale++) {
            NSInteger pixels = size.integerValue * scale;
            NSBitmapImageRep *bitmap = [[NSBitmapImageRep alloc] initWithBitmapDataPlanes:NULL pixelsWide:pixels
                pixelsHigh:pixels bitsPerSample:8 samplesPerPixel:4 hasAlpha:YES isPlanar:NO
                colorSpaceName:NSDeviceRGBColorSpace bytesPerRow:0 bitsPerPixel:0];
            [NSGraphicsContext saveGraphicsState];
            NSGraphicsContext.currentContext = [NSGraphicsContext graphicsContextWithBitmapImageRep:bitmap];
            [Tint(0x202940) setFill];
            NSRect shape = NSInsetRect(NSMakeRect(0, 0, pixels, pixels), pixels * .06, pixels * .06);
            [[NSBezierPath bezierPathWithRoundedRect:shape xRadius:pixels*.21 yRadius:pixels*.21] fill];
            DrawSignal(NSMakeRect(0, 0, pixels, pixels));
            [NSGraphicsContext restoreGraphicsState];
            NSString *file = [NSString stringWithFormat:@"icon_%@x%@%@.png", size, size, scale == 2 ? @"@2x" : @""];
            if (![[bitmap representationUsingType:NSBitmapImageFileTypePNG properties:@{}]
                  writeToFile:[directory stringByAppendingPathComponent:file] atomically:YES]) return 1;
        }
    }
    return 0;
}

int main(int argc, const char *argv[]) {
    @autoreleasepool { return argc == 2 ? MakeIconset(@(argv[1])) : 1; }
}
