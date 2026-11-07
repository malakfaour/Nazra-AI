import 'dart:async';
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
  StreamStatus status = StreamStatus.idle;
  void Function(StreamStatus)? onStatus;

  void _setStatus(StreamStatus next) {
    status = next;
    onStatus?.call(next);
  }

  Future<void> initialize() => renderer.initialize();

  Future<void> start(String endpoint) async {
    if (status == StreamStatus.connecting || status == StreamStatus.connected) return;
    await stop();
    _endpoint = endpoint;
    _setStatus(StreamStatus.connecting);
    try {
      _stream = await navigator.mediaDevices.getUserMedia({'audio': false, 'video': {'facingMode': 'environment'}});
      renderer.srcObject = _stream;
      _peer = await createPeerConnection({'iceServers': <Map<String, dynamic>>[]});
      _peer!.onConnectionState = (state) {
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
      await stop();
      _setStatus(StreamStatus.failed);
      rethrow;
    }
  }

  Future<void> stop() async {
    final session = _session;
    _session = null;
    if (session != null) {
      try {
        await _dio.deleteUri<void>(session, options: Options(headers: _etag == null ? null : {'If-Match': _etag},
          sendTimeout: const Duration(seconds: 5), receiveTimeout: const Duration(seconds: 5)));
      } catch (_) {
        // Local camera resources must still be released if session deletion fails.
      }
    }
    await _release();
    _setStatus(StreamStatus.idle);
  }

  Future<void> _release() async {
    await _peer?.close();
    _peer = null;
    for (final track in _stream?.getTracks() ?? <MediaStreamTrack>[]) {
      track.stop();
    }
    await _stream?.dispose();
    _stream = null;
    renderer.srcObject = null;
    _etag = null;
  }

  Future<void> dispose() async {
    await stop();
    await renderer.dispose();
  }

  String? get endpoint => _endpoint;
}
