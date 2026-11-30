import 'dart:async';
import 'dart:io';
import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:google_mlkit_face_detection/google_mlkit_face_detection.dart';
import 'package:path_provider/path_provider.dart';

/// Green outline used to mark a detected (and blurred) face.
const faceGuardGreen = Color(0xFF22C55E);

/// Wraps a live camera preview: detects faces on the phone (Google ML Kit, offline) and draws a
/// blurred patch with a green outline over each one.
///
/// This is what people watching the screen see. Independently, the server blurs faces again
/// before anything is stored or sent to the AI (backend/app/face_blur.py, vision/face_blur.py).
class FaceGuard extends StatefulWidget {
  const FaceGuard({
    super.key,
    required this.capture,
    required this.child,
    this.cover = false,
    this.interval = const Duration(milliseconds: 350),
  });

  /// Returns the current camera frame as encoded image bytes (WhipPublisher.captureFrame).
  final Future<Uint8List> Function() capture;

  /// The camera preview (an RTCVideoView).
  final Widget child;

  /// true when the preview uses RTCVideoViewObjectFitCover, false for the default (contain).
  final bool cover;

  /// How often a frame is checked for faces.
  final Duration interval;

  @override
  State<FaceGuard> createState() => _FaceGuardState();
}

class _FaceGuardState extends State<FaceGuard> {
  final FaceDetector _detector = FaceDetector(
    options: FaceDetectorOptions(performanceMode: FaceDetectorMode.fast, minFaceSize: 0.08),
  );
  Timer? _timer;
  bool _busy = false;
  List<Rect> _faces = const [];
  Size? _imageSize;
  File? _file;

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(widget.interval, (_) => _check());
  }

  Future<void> _check() async {
    if (_busy || !mounted) return;
    _busy = true;
    try {
      final bytes = await widget.capture();
      final codec = await ui.instantiateImageCodec(bytes);
      final frame = await codec.getNextFrame();
      final size = Size(frame.image.width.toDouble(), frame.image.height.toDouble());
      frame.image.dispose();
      codec.dispose();
      _file ??= File('${(await getTemporaryDirectory()).path}${Platform.pathSeparator}nazra_face_guard.jpg');
      await _file!.writeAsBytes(bytes, flush: true);
      final faces = await _detector.processImage(InputImage.fromFilePath(_file!.path));
      if (mounted) {
        setState(() {
          _imageSize = size;
          _faces = faces.map((face) => face.boundingBox).toList();
        });
      }
    } catch (_) {
      // Camera not connected yet, stream stopped, or a frame could not be read: show nothing.
      if (mounted && _faces.isNotEmpty) setState(() => _faces = const []);
    } finally {
      _busy = false;
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    unawaited(_detector.close());
    final file = _file;
    if (file != null) unawaited(file.delete().then((_) {}, onError: (Object _) {}));
    super.dispose();
  }

  /// Maps a face box from frame pixels to preview coordinates (cover or contain), padded 25%.
  Rect _toView(Rect face, Size image, Size view) {
    final scale = widget.cover
        ? math.max(view.width / image.width, view.height / image.height)
        : math.min(view.width / image.width, view.height / image.height);
    final dx = (view.width - image.width * scale) / 2;
    final dy = (view.height - image.height * scale) / 2;
    final padded = face.inflate(face.shortestSide * 0.25);
    final rect = Rect.fromLTRB(
      dx + padded.left * scale,
      dy + padded.top * scale,
      dx + padded.right * scale,
      dy + padded.bottom * scale,
    );
    return rect.intersect(Offset.zero & view);
  }

  @override
  Widget build(BuildContext context) => LayoutBuilder(builder: (context, box) {
        final view = Size(box.maxWidth, box.maxHeight);
        final image = _imageSize;
        final rects = image == null
            ? const <Rect>[]
            : _faces.map((face) => _toView(face, image, view)).where((r) => r.width > 0 && r.height > 0).toList();
        return Stack(fit: StackFit.expand, children: [
          widget.child,
          for (final rect in rects)
            Positioned.fromRect(
              rect: rect,
              child: IgnorePointer(
                child: ClipRRect(
                  borderRadius: BorderRadius.circular(12),
                  child: BackdropFilter(
                    filter: ui.ImageFilter.blur(sigmaX: 18, sigmaY: 18),
                    child: DecoratedBox(
                      decoration: BoxDecoration(
                        color: Colors.white10,
                        border: Border.all(color: faceGuardGreen, width: 3),
                        borderRadius: BorderRadius.circular(12),
                      ),
                    ),
                  ),
                ),
              ),
            ),
          if (rects.isNotEmpty)
            Positioned(
              left: 8,
              top: 8,
              child: IgnorePointer(
                child: DecoratedBox(
                  decoration: BoxDecoration(color: Colors.black54, borderRadius: BorderRadius.circular(10)),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                    child: Text(
                      rects.length == 1 ? 'Face blurred' : '${rects.length} faces blurred',
                      style: const TextStyle(color: faceGuardGreen, fontSize: 13, fontWeight: FontWeight.bold),
                    ),
                  ),
                ),
              ),
            ),
        ]);
      });
}
