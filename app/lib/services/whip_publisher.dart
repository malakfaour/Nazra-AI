import 'dart:async';
import 'dart:typed_data';
import 'package:dio/dio.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';

enum StreamStatus { idle, connecting, connected, failed }

class WhipPublisher {
  WhipPublisher({Dio? dio}) : _dio = dio ?? Dio();
  final Dio _dio;
  final renderer = RTCVideoRenderer();
  MediaStream? _stream;
  RTCPeerConnection? _peer;
  Uri? _session;
  String? _etag;
  String? _endpoint;
  Future<void> _operations = Future<void>.value();
  Future<void>? _initialization;
  bool _disposed = false;
  bool _stopping = false;
  StreamStatus status = StreamStatus.idle;
  void Function(StreamStatus)? onStatus;

  void _setStatus(StreamStatus next) {
    status = next;
    onStatus?.call(next);
  }

  Future<void> initialize() => _initialization ??= renderer.initialize();

  Future<void> startPreview() => _enqueue(() async {
    if (_disposed) throw StateError('Camera is closed.');
    await _stop();
    _setStatus(StreamStatus.connecting);
    try {
      _stream = await navigator.mediaDevices.getUserMedia({'audio': false, 'video': {'facingMode': 'environment'}});
      renderer.srcObject = _stream;
      _setStatus(StreamStatus.connected);
    } catch (_) {
      await _stop();
      _setStatus(StreamStatus.failed);
      rethrow;
    }
  });

  Future<Uint8List> captureFrame() async {
    final tracks = _stream?.getVideoTracks() ?? <MediaStreamTrack>[];
    if (status != StreamStatus.connected || tracks.isEmpty) throw StateError('Camera is not ready.');
    final buffer = await tracks.first.captureFrame();
    return buffer.asUint8List();
  }

  Future<void> _enqueue(Future<void> Function() action) {
    final result = _operations.then((_) => action());
    _operations = result.then((_) {}, onError: (Object error, StackTrace stack) {});
    return result;
  }

  Future<void> start(String endpoint) => _enqueue(() => _start(endpoint));

  Future<void> _start(String endpoint) async {
    if (_disposed) throw StateError('Camera is closed. Open it again.');
    if (status == StreamStatus.connecting || status == StreamStatus.connected) return;
    await _stop();
    _endpoint = endpoint;
    _setStatus(StreamStatus.connecting);
    try {
      _stream = await navigator.mediaDevices.getUserMedia({'audio': false, 'video': {'facingMode': 'environment'}});
      renderer.srcObject = _stream;
      _peer = await createPeerConnection({'iceServers': <Map<String, dynamic>>[]});
      final peer = _peer!;
      peer.onConnectionState = (state) {
        if (_disposed || _stopping || _peer != peer) return;
        if (state == RTCPeerConnectionState.RTCPeerConnectionStateConnected) {
          _setStatus(StreamStatus.connected);
        } else if (state == RTCPeerConnectionState.RTCPeerConnectionStateFailed ||
            state == RTCPeerConnectionState.RTCPeerConnectionStateDisconnected) {
          _setStatus(StreamStatus.failed);
        }
      };
      for (final track in _stream!.getVideoTracks()) {
        await _peer!.addTrack(track, _stream!);
      }
      final gathered = Completer<void>();
      _peer!.onIceGatheringState = (state) {
        if (state == RTCIceGatheringState.RTCIceGatheringStateComplete && !gathered.isCompleted) gathered.complete();
      };
      final offer = await _peer!.createOffer();
      await _peer!.setLocalDescription(offer);
      if (_peer!.iceGatheringState != RTCIceGatheringState.RTCIceGatheringStateComplete) {
        await gathered.future.timeout(const Duration(seconds: 15));
      }
      final sdp = (await _peer!.getLocalDescription())!.sdp!;
      final response = await _dio.post<String>(endpoint, data: sdp, options: Options(
        contentType: 'application/sdp', responseType: ResponseType.plain,
        sendTimeout: const Duration(seconds: 15), receiveTimeout: const Duration(seconds: 20),
        headers: {'Accept': 'application/sdp'},
      ));
      if (response.statusCode != 201 || response.data == null) {
        throw StateError('WHIP server did not create a session.');
      }
      final location = response.headers.value('location');
      if (location == null) throw StateError('WHIP response has no session location.');
      _session = Uri.parse(endpoint).resolve(location);
      _etag = response.headers.value('etag');
      await _peer!.setRemoteDescription(RTCSessionDescription(response.data, 'answer'));
      // Connection state, rather than HTTP success, determines the visible success state.
    } catch (_) {
      await _stop();
      _setStatus(StreamStatus.failed);
      rethrow;
    }
  }

  Future<void> stop() => _enqueue(_stop);

  Future<void> _stop() async {
    _stopping = true;
    final session = _session;
    _session = null;
    final etag = _etag;
    await _release();
    if (session != null) {
      try {
        await _dio.deleteUri<void>(session, options: Options(headers: etag == null ? null : {'If-Match': etag},
          sendTimeout: const Duration(seconds: 5), receiveTimeout: const Duration(seconds: 5)));
      } catch (_) {
        // Local camera resources must still be released if session deletion fails.
      }
    }
    _setStatus(StreamStatus.idle);
    _stopping = false;
  }

  Future<void> _release() async {
    final peer = _peer;
    _peer = null;
    final stream = _stream;
    _stream = null;
    renderer.srcObject = null;
    peer?.onConnectionState = null;
    for (final track in stream?.getTracks() ?? <MediaStreamTrack>[]) {
      try { track.stop(); } catch (_) { /* Continue releasing resources. */ }
    }
    try { await peer?.close(); } catch (_) { /* Continue releasing resources. */ }
    try { await stream?.dispose(); } catch (_) { /* Continue releasing resources. */ }
    _etag = null;
  }

  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    await _enqueue(() async {
      try { await _initialization; } catch (_) { /* Renderer initialization failed. */ }
      await _stop();
      await renderer.dispose();
    });
  }

  String? get endpoint => _endpoint;
}
